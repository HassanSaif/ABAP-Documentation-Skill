#!/usr/bin/env python3
"""
Template-compliance checker for the abap-documentation skill.

Reads every per-object doc and reports whether it follows the 11-section
template -- BOTH structurally (all 11 headers present, in order) AND
content-wise (sections populated, on-topic, not templated).

The 11 required top-level section headers (SKILL.md, "Embedded 11-section template"):

  ## 1. End-User Story            ## 7. Authorization
  ## 2. Functional View           ## 8. Customising / Configuration dependencies
  ## 3. Technical Overview        ## 9. Quirks / observations
  ## 4. Detailed Technical Spec   ## 10. Cross-references
  ## 5. Database operations       ## 11. Inferences & assumptions
  ## 6. External calls

Result per doc:
  compliant    all 11 headers present and every content check passes
  partial      one or more of the 11 headers missing (structural failure)
  hollow       headers present, content checks failed (drift failure)
  too_short    fewer than 30 lines and no tier marker -- fails --strict
  intentional  carries an explicit tier marker (see below) and does not have
               the 11 sections: legitimately not an 11-section doc. A doc that
               declares a tier but still has all 11 headers is content-checked
               like any other (only H7 is waived) and reported as compliant or
               hollow

Tier markers. A doc that is deliberately not a Full v1 doc must SAY so, in its
first 20 or last 15 lines, in one of two explicit forms (case-insensitive):

  *Doc version: v1 (Thin -- pointer to ZXX_TARGET) -- <date>*     footer line
  **Tier:** Stub                                                tier line

with the tier one of: Delta, Thin, Stub (also "pointer stub"), Index-only,
Catalogue. A doc carrying `<!-- family-doc: <reason> -->` in its first 30 lines
is treated as a catalogue. The words alone, in running prose, mean nothing.

Content checks (deterministic, zero-token):
  H1 empty-section: a section body < 40 meaningful chars that is not marked
     "Not applicable -- <reason>"; or a section that consists of a bare
     "Not applicable" with no reason after it. (A section counts as "Not
     applicable" only when it OPENS with those words and says little else; the
     words inside a bullet or sentence of a section with other content are
     ordinary content. Anything after the statement is a reason: after a dash,
     colon or comma, "at form level -- ...", or in the next sentence.)
  H2 template-residue: skeleton placeholder fragments left in the body; TODO /
     TBD / {{placeholder}} as unquoted prose (inside code spans they are quotes
     of the documented source and are fine).
  H3 off-topic: the object name (doc filename stem) absent from the doc body.
  H4 no-substance-section-4: section 4 has neither a line reference nor any
     ABAP token.
  H5 duplicate-section-4: the same normalized section-4 body appears in 2+ docs,
     in any area folder.
  H6 meta-filler / title-echo: a section whose text talks ABOUT the section
     instead of documenting the object.
  H7 not-applicable overuse: 6 or more of the 11 sections are "Not applicable",
     or section 1, 3 or 4 is. A doc with that little to say is a Thin or Stub
     doc and must carry the tier marker instead.
  H8 section order: the 11 headers are not in ascending order.

Usage:
    python check_template_compliance.py [--repo-root .] [--json] [--strict]
        [--no-content] [--paths <doc-or-folder> ...]

    --paths limits the audit to specific files / folders (folders recurse). A
    relative path is tried against the current directory first, then against
    the repo root. A path that does not exist, a file that is not inside an
    audited docs/<area>/ folder, or a selection that audits zero docs is an
    ERROR (exit 2) -- a gate that checked nothing must not look like a pass.

Exit codes:
    0  without --strict: always (the report is the result).
       with --strict: zero partial, hollow and untiered-short docs.
    1  --strict and at least one such doc.
    2  docs folder missing, a bad --paths argument, or (with --strict or
       --paths) nothing was audited.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abapdoc_common as common  # noqa: E402


# Required section headers -- wording tolerant
REQUIRED_SECTIONS = [
    (1,  r"^##\s*1\.\s*End[-\s]?User\s+Story"),
    (2,  r"^##\s*2\.\s*Functional\s+View"),
    (3,  r"^##\s*3\.\s*Technical\s+Overview"),
    (4,  r"^##\s*4\.\s*Detailed\s+Technical\s+Spec"),
    (5,  r"^##\s*5\.\s*Database\s+operations"),
    (6,  r"^##\s*6\.\s*External\s+calls"),
    (7,  r"^##\s*7\.\s*Authori[sz]ation"),
    (8,  r"^##\s*8\.\s*Customi[sz]ing"),
    (9,  r"^##\s*9\.\s*Quirks"),
    (10, r"^##\s*10\.\s*Cross[-\s]?references"),
    (11, r"^##\s*11\.\s*Inferences"),
]

SECTION_SPLIT_RX = re.compile(r"^##\s*(\d{1,2})\.\s*[^\n]*$", re.MULTILINE)

NOT_APPLICABLE_RX = re.compile(r"not\s+applicable", re.IGNORECASE)
# A section IS "Not applicable" only when that statement opens the section and
# is essentially all the section says. The words inside a bullet or a sentence
# of a section that has other content ("- **CDS:** not applicable.") are just
# content. A reason is whatever follows the statement -- after any dash, a
# colon, a comma, "because", "at form level --", or in the next sentence.
NA_OPEN_RX = re.compile(r"not\s+applicable\b", re.IGNORECASE)
# words that do not make a reason on their own ("Not applicable for this object.")
NA_FILLER = {"for", "to", "this", "the", "object", "objects", "here", "section", "doc",
             "document", "in", "at", "of", "na", "it", "is", "as", "such"}
NA_MAX_CHARS = 300          # a longer section that merely mentions the words is content
NA_MAX_SECTIONS = 5         # 6 or more N/A sections of 11 = not a Full v1 doc
NA_FORBIDDEN = (1, 3, 4)    # every object has a purpose, an identity and behaviour

# Skeleton fragments that must never survive into a real doc (H2). Matched
# against the raw text: they are not legitimate anywhere.
TEMPLATE_RESIDUE = [
    "<One-line purpose>",
    "<Object type>",
    "<only when this document accounts for more than",
    "<how this object's files were enumerated",
    "<YYYY-MM-DD>",
    "<**State the business value first",
    "<2\u20134 sentences",
    "<2-4 sentences",
    "<every Z-source file touched",
    "<Line-by-line or block-by-block",
    "<RFC / HTTP / function modules",
    "<Auth objects checked",
    "<claim that cannot be verified",
    "<trigger condition>",
    "<entity keys",
    "<documents posted",
    "<config tables read at runtime",
    "<Honest list:",
    "<docs that reference this object>",
]
# Word markers and {{placeholders}}: residue only as unquoted prose. A punch-list
# that reports the TODO comments found in the source, or a doc quoting a UI5
# `{{i18nKey}}`, is doing its job -- inside a code span or fence.
RESIDUE_WORD_RX = re.compile(r"\b(TODO|TBD)\b")
RESIDUE_BRACE_RX = re.compile(r"\{\{[^{}\n]*\}\}")
RESIDUE_PHRASES = ["lorem ipsum"]

# ABAP-ish substance tokens for section 4 (H4)
ABAP_TOKENS_RX = re.compile(
    r"\b(SELECT|INSERT|UPDATE|MODIFY|DELETE|CALL\s+FUNCTION|CALL\s+METHOD|"
    r"CALL\s+TRANSACTION|CONCATENATE|MESSAGE|CATCH|ENQUEUE\w*|DEQUEUE\w*|"
    r"METHOD|FORM|PERFORM|LOOP|AUTHORITY-CHECK|SUBMIT|COMMIT|ROLLBACK|"
    r"BAPI_\w+|CL_\w+|ZCL_\w+|IF_\w+|ZIF_\w+)\b|sy-\w+")
# Line citations: "line 30", "lines 30-42", the short forms "l.30" / "ll.30-42",
# a bare range in parentheses "(120-164)" and "file.abap:120".
LINE_REF_RX = re.compile(
    r"\blines?\s+\d+|\bll?\.\s?\d+|\(\s*\d{1,6}\s*[\u2013\u2014-]\s*\d{1,6}\s*\)|\.\w{2,8}:\d+\b",
    re.IGNORECASE)

# Meta-filler phrases -- text ABOUT the section instead of documentation (H6)
META_FILLER_RX = re.compile(
    r"(this\s+section\s+(is\s+for|describes|covers|contains|provides|will|"
    r"documents|outlines|explains)|"
    r"to\s+be\s+(documented|filled|completed|added|written)|"
    r"documentation\s+(pending|to\s+follow|will\s+be\s+added)|"
    r"placeholder|coming\s+soon|"
    r"as\s+per\s+the\s+template|refer\s+to\s+the\s+template|"
    r"content\s+goes\s+here|section\s+intentionally|"
    r"details?\s+(will\s+be|to\s+be)\s+(added|provided|documented))",
    re.IGNORECASE)

# Stopwords for the title-echo check
_STOP = {"the", "a", "an", "of", "for", "and", "or", "to", "in", "on", "is", "this",
         "that", "section", "view", "overview", "operations", "spec", "story",
         "references", "observations", "assumptions", "calls", "dependencies"}

SECTION_TITLE_WORDS = {
    1: {"end", "user", "story"}, 2: {"functional", "view"},
    3: {"technical", "overview"}, 4: {"detailed", "technical", "spec"},
    5: {"database", "operations"}, 6: {"external", "calls"},
    7: {"authorization", "authorisation"},
    8: {"customising", "customizing", "configuration", "dependencies"},
    9: {"quirks", "observations"}, 10: {"cross", "references"},
    11: {"inferences", "assumptions"},
}

MIN_SECTION_CHARS = 40   # meaningful chars below which a section is "empty" (H1)
MIN_LINES_TO_AUDIT = 30  # a shorter doc must carry a tier marker

# Explicit tier markers (see module docstring). Whole words, in a footer
# "Doc version ... (<tier> ...)" line or a "Tier: <tier>" line -- never a bare
# word in prose: "Delta loads from the branch system" is not a tier.
# (the patterns live in abapdoc_common so the coverage model reads the same markers)
TIER_FOOTER_RX = common.TIER_FOOTER_RX
TIER_LINE_RX = common.TIER_LINE_RX
TIER_HEAD_LINES = common.TIER_HEAD_LINES
TIER_FOOT_LINES = common.TIER_FOOT_LINES

# Kept for callers of the old API (validate.py of an older install).
FAMILIES = [(label, folder) for folder, label in common.DOC_AREAS + common.LEGACY_AREAS]
SKIPPED_FILENAMES = set(common.SKIPPED_FILENAMES)


find_tier_marker = common.find_tier_marker


def is_title_echo(num: int, body: str, obj_name: str) -> bool:
    """Body that only restates the section title (+ object name) is filler."""
    meaningful = _meaningful(body)
    if len(meaningful) >= 200:
        return False
    tokens = {t for t in re.findall(r"[a-z]+", meaningful.lower()) if len(t) > 1}
    tokens -= _STOP
    tokens -= SECTION_TITLE_WORDS.get(num, set())
    tokens -= {t for t in re.findall(r"[a-z]+", obj_name.lower())}
    # fewer than 4 substantive tokens left => the body said nothing
    return len(tokens) < 4


def split_sections(text: str) -> dict[int, str]:
    """Return {section_number: body_text} for top-level `## N.` headers."""
    sections: dict[int, str] = {}
    matches = list(SECTION_SPLIT_RX.finditer(text))
    for i, m in enumerate(matches):
        num = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        if 1 <= num <= 11 and num not in sections:
            sections[num] = text[start:end]
    return sections


def _meaningful(body: str) -> str:
    """Strip markdown noise so length reflects real content."""
    body = re.sub(r"[|\-=*_#>`\s]+", " ", body)
    return body.strip()


def _unquoted(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"~~~.*?~~~", " ", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", " ", text)


def normalize_for_hash(body: str) -> str:
    return re.sub(r"\s+", " ", body).strip().lower()


def na_state(body: str) -> str:
    """'' = real content; 'reason' = Not applicable with a reason; 'bare' = without."""
    plain = _meaningful(body)            # markup, rules and list dashes removed
    m = NA_OPEN_RX.match(plain)
    if not m:
        return ""                        # the words do not open the section: content
    if len(plain) >= NA_MAX_CHARS:
        return ""                        # opens with the words but goes on at length: content
    words = [w for w in re.findall(r"[^\W\d_]{2,}", plain[m.end():]) if w.lower() not in NA_FILLER]
    return "reason" if len(words) >= 2 else "bare"


def section_order_ok(text: str) -> bool:
    pos = []
    for num, pattern in REQUIRED_SECTIONS:
        m = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
        if m:
            pos.append(m.start())
    return pos == sorted(pos)


def content_check(path: Path, text: str, declared_tier: str = "") -> tuple[list[str], str]:
    """Content checks on a structurally complete doc.
    Returns (list_of_failure_reasons, sec4_hash_for_H5).

    `declared_tier`: a doc that declares itself Thin / Stub / Delta but still has
    all 11 headers is checked like any other, except H7 -- such a doc may
    legitimately say "Not applicable -- <reason>" in most sections."""
    reasons: list[str] = []
    sections = split_sections(text)
    na = {num: na_state(sections.get(num, "")) for num in range(1, 12)}

    # H1 -- empty sections, and "Not applicable" without a reason
    empty = [num for num in range(1, 12)
             if not na[num] and len(_meaningful(sections.get(num, ""))) < MIN_SECTION_CHARS]
    if empty:
        reasons.append("H1 empty-section(s): " + ",".join(map(str, empty)))
    bare = [num for num in range(1, 12) if na[num] == "bare"]
    if bare:
        reasons.append("H1 'Not applicable' without a reason in section(s): "
                       + ",".join(map(str, bare))
                       + "  (write: Not applicable \u2014 <why>)")

    # H7 -- Not applicable overuse
    na_all = [num for num in range(1, 12) if na[num]]
    forbidden = [num for num in NA_FORBIDDEN if na[num]]
    if declared_tier:
        pass                                   # H7 does not apply to a declared Thin/Stub/Delta doc
    elif len(na_all) > NA_MAX_SECTIONS:
        reasons.append(f"H7 {len(na_all)} of 11 sections are 'Not applicable' "
                       f"({','.join(map(str, na_all))}) -- this is a Thin/Stub doc: "
                       "declare the tier, or document the object")
    elif forbidden:
        reasons.append("H7 section(s) " + ",".join(map(str, forbidden))
                       + " cannot be 'Not applicable' in a full doc -- declare a "
                         "Thin/Stub tier, or document the object")

    # H2 -- template residue
    plain = _unquoted(text)
    residue = [frag for frag in TEMPLATE_RESIDUE if frag in text]
    residue += sorted(set(RESIDUE_WORD_RX.findall(plain)))
    residue += sorted(set(RESIDUE_BRACE_RX.findall(plain)))[:2]
    residue += [p for p in RESIDUE_PHRASES if p in plain.lower()]
    if residue:
        reasons.append("H2 template-residue: " + "; ".join(residue[:3]))

    # H3 -- off-topic: object name must appear in the body
    stem = path.stem.upper()
    upper = text.upper()
    if len(stem) >= 4 and stem not in upper and stem.replace("#", "/") not in upper:
        reasons.append(f"H3 off-topic: object name '{stem}' absent from doc body")

    # H6 -- meta-filler / title-echo: text ABOUT the section, not documentation
    meta = []
    for num in range(1, 12):
        body = sections.get(num, "")
        if not body or na[num]:
            continue
        m = _meaningful(body)
        if len(m) < MIN_SECTION_CHARS:
            continue  # already handled by H1
        if (META_FILLER_RX.search(body) and len(m) < 300) or \
                is_title_echo(num, body, path.stem):
            meta.append(num)
    if meta:
        reasons.append("H6 meta-filler/title-echo section(s): "
                       + ",".join(map(str, meta)))

    # H4 -- section 4 substance
    sec4 = sections.get(4, "")
    if sec4 and not na[4]:
        if not (ABAP_TOKENS_RX.search(sec4) or LINE_REF_RX.search(sec4)):
            reasons.append("H4 no-substance-\u00a74: no ABAP token or line reference")

    # H8 -- section order
    if not section_order_ok(text):
        reasons.append("H8 section order: the 11 headers are not in ascending order")

    sec4_hash = ""
    if sec4 and not na[4] and len(_meaningful(sec4)) >= MIN_SECTION_CHARS:
        sec4_hash = hashlib.md5(normalize_for_hash(sec4).encode()).hexdigest()

    return reasons, sec4_hash


def classify_doc(path: Path, content_checks: bool = True):
    """Returns (tier, missing_sections, hollow_reasons, sec4_hash).

    Order of classification:
      1. A doc carrying the short-form generator footer ("v1 (compact ...") with
         headers missing is partial, whatever else it says.
      2. An explicit tier marker AND headers missing -> intentional: the marker
         waives the 11-section structure. (A catalogue / family-doc is always
         intentional.)
      3. No marker and fewer than MIN_LINES_TO_AUDIT lines -> too_short (fails
         --strict: a stub must say it is a stub).
      4. No marker and any of the 11 headers missing -> partial.
      5. All 11 headers present, with or without a marker -> content checks,
         hollow if any fail. A doc that says "(Thin ..., all 11 sections)" is a
         full-structure doc and is checked as one; only H7 is waived for it.
         (H5 is applied by the caller across all docs, using sec4_hash.)
    """
    try:
        text = common.read_text(path)
    except OSError:
        return ("unreadable", list(range(1, 12)), [], "")

    def _missing(t):
        return [num for num, pattern in REQUIRED_SECTIONS
                if not re.search(pattern, t, re.MULTILINE | re.IGNORECASE)]

    if ("v1 (compact" in text or "compact \u2014 grep-based analysis" in text
            or "compact - grep-based" in text):
        missing = _missing(text)
        if missing:
            return ("partial", missing, [], "")

    tier = find_tier_marker(text)
    missing = _missing(text)
    if tier and (missing or tier == "catalogue"):
        return ("intentional", [], [], "")

    if not tier and len(text.splitlines()) < MIN_LINES_TO_AUDIT:
        return ("too_short", [], [], "")

    if missing:
        return ("partial", missing, [], "")

    if content_checks:
        reasons, sec4_hash = content_check(path, text, declared_tier=tier)
        if reasons:
            return ("hollow", [], reasons, sec4_hash)
        return ("compliant", [], [], sec4_hash)

    return ("compliant", [], [], "")


def audit_all(docs_dir: Path, cfg: dict | None = None, content_checks: bool = True,
              only_paths: set[Path] | None = None) -> list[dict]:
    """Audit every area folder. `only_paths` limits what is REPORTED; the
    duplicate check (H5) still compares against every doc in the tree, so a
    batch that copies an existing doc's section 4 is caught."""
    docs_dir = Path(docs_dir)
    skip = common.skipped_filenames(cfg)
    results = []
    records = []          # every classified doc, selected or not
    for area, label in common.area_folders(cfg):
        folder = docs_dir / area
        res = {"family": label, "area": area, "folder": str(folder),
               "exists": folder.is_dir(), "counts": {}, "non_compliant": [],
               "hollow": [], "short": [], "audited": 0}
        results.append(res)
        if not res["exists"]:
            continue
        counts = defaultdict(int)
        for path in sorted(folder.glob("*.md")):
            if path.name.upper() in skip:
                counts["skipped_index"] += 1
                continue
            selected = only_paths is None or path.resolve() in only_paths
            if not selected and not content_checks:
                continue
            tier, missing, reasons, sec4_hash = classify_doc(path, content_checks)
            rec = {"res": res, "name": path.name, "tier": tier, "missing": missing,
                   "reasons": list(reasons), "hash": sec4_hash, "selected": selected}
            records.append(rec)
        res["_counts"] = counts

    # H5 -- duplicate section-4 bodies, across ALL area folders
    if content_checks:
        by_hash: dict[str, list[dict]] = defaultdict(list)
        for rec in records:
            if rec["hash"]:
                by_hash[rec["hash"]].append(rec)
        for group in by_hash.values():
            if len(group) < 2:
                continue
            for rec in group:
                others = ", ".join(f"{o['res']['area']}/{o['name']}" for o in group if o is not rec)
                rec["reasons"].append("H5 duplicate-\u00a74: identical body shared with " + others)
                if rec["tier"] == "compliant":
                    rec["tier"] = "hollow"

    for rec in records:
        if not rec["selected"]:
            continue
        res = rec["res"]
        res["_counts"][rec["tier"]] += 1
        res["audited"] += 1
        if rec["tier"] == "partial":
            res["non_compliant"].append({"doc": rec["name"], "missing_sections": rec["missing"],
                                         "missing_count": len(rec["missing"])})
        elif rec["tier"] == "hollow":
            res["hollow"].append({"doc": rec["name"], "reasons": rec["reasons"]})
        elif rec["tier"] == "too_short":
            res["short"].append(rec["name"])

    for res in results:
        counts = res.pop("_counts", defaultdict(int))
        counts["_total_audited"] = res["audited"]
        res["counts"] = dict(counts)
        res["non_compliant"].sort(key=lambda x: -x["missing_count"])
        # keys older consumers read
        res["non_compliant_sample"] = res["non_compliant"][:20]
        res["hollow_sample"] = res["hollow"][:20]
    return results


def audit_family(family_name: str, folder: Path, content_checks: bool = True,
                 only_paths: set[Path] | None = None) -> dict:
    """Old single-folder API, kept for compatibility (H5 then compares within
    the folder only). Prefer audit_all()."""
    folder = Path(folder)
    cfg = {"extra_areas": [folder.name], "skip_files": [], "namespaces": []}
    for res in audit_all(folder.parent, cfg, content_checks, only_paths):
        if res["area"] == folder.name:
            res["family"] = family_name
            return res
    return {"family": family_name, "folder": str(folder), "exists": False, "counts": {},
            "non_compliant_sample": [], "hollow_sample": []}


def render_text_report(results: list[dict]) -> str:
    """Human-readable report."""
    lines = []
    lines.append("=" * 88)
    lines.append("ABAP-DOCUMENTATION TEMPLATE-COMPLIANCE REPORT")
    lines.append("=" * 88)
    lines.append("")
    lines.append("compliant  = all 11 headers present AND content checks pass")
    lines.append("partial    = header(s) missing (structural failure)")
    lines.append("hollow     = headers present but empty/templated/off-topic/duplicated content")
    lines.append("intent.    = explicit tier marker (Delta/Thin/Stub/Index-only/Catalogue)")
    lines.append("short      = under 30 lines and NO tier marker (fails --strict)")
    lines.append("")
    lines.append("-" * 88)
    lines.append(f"{'Family':<26} {'Compliant':>9} {'Partial':>8} {'Hollow':>7} "
                 f"{'Intent.':>8} {'Short':>6} {'Comply%':>9}")
    lines.append("-" * 88)

    totals = defaultdict(int)
    for r in results:
        if not r["exists"]:
            continue
        c = r["counts"]
        compliant = c.get("compliant", 0)
        partial = c.get("partial", 0)
        hollow = c.get("hollow", 0)
        intent = c.get("intentional", 0)
        short = c.get("too_short", 0)
        if not (compliant or partial or hollow or intent or short):
            continue
        substantive = compliant + partial + hollow + short
        pct = (compliant / substantive * 100) if substantive > 0 else 100
        lines.append(f"{r['family']:<26} {compliant:>9} {partial:>8} {hollow:>7} "
                     f"{intent:>8} {short:>6} {pct:>8.1f}%")
        for key, val in (("compliant", compliant), ("partial", partial), ("hollow", hollow),
                         ("intent", intent), ("short", short)):
            totals[key] += val

    lines.append("-" * 88)
    total_substantive = (totals["compliant"] + totals["partial"] + totals["hollow"]
                         + totals["short"])
    total_pct = (totals["compliant"] / total_substantive * 100
                 if total_substantive > 0 else 100)
    lines.append(f"{'TOTAL':<26} {totals['compliant']:>9} {totals['partial']:>8} "
                 f"{totals['hollow']:>7} {totals['intent']:>8} {totals['short']:>6} "
                 f"{total_pct:>8.1f}%")
    lines.append(f"Docs audited: {sum(r.get('audited', 0) for r in results)}")
    lines.append("=" * 88)
    lines.append("")

    for r in results:
        if not r["exists"]:
            continue
        if r["non_compliant"]:
            lines.append(f"[{r['family']}] partial docs (missing headers):")
            for item in r["non_compliant"][:20]:
                missing_str = ",".join(str(n) for n in item["missing_sections"])
                lines.append(f"  {item['doc']:<50} missing sections: {missing_str}")
            if len(r["non_compliant"]) > 20:
                lines.append(f"  ... and {len(r['non_compliant']) - 20} more")
            lines.append("")
        if r["hollow"]:
            lines.append(f"[{r['family']}] hollow docs (content failures):")
            for item in r["hollow"][:20]:
                lines.append(f"  {item['doc']}")
                for reason in item["reasons"]:
                    lines.append(f"      - {reason}")
            if len(r["hollow"]) > 20:
                lines.append(f"  ... and {len(r['hollow']) - 20} more")
            lines.append("")
        if r["short"]:
            lines.append(f"[{r['family']}] short docs without a tier marker:")
            for name in r["short"][:20]:
                lines.append(f"  {name}")
            if len(r["short"]) > 20:
                lines.append(f"  ... and {len(r['short']) - 20} more")
            lines.append("  (a pointer/stub doc must say so: add a footer "
                         "'*Doc version: v1 (Stub -- <why>) -- <date>*' or a '**Tier:** Stub' line)")
            lines.append("")

    return "\n".join(lines)


def resolve_paths(args_paths: list[str], root: Path, docs_root: Path, cfg) -> tuple[set[Path], list[str]]:
    """Turn --paths arguments into a set of doc files. Returns (paths, errors)."""
    audited_dirs = {(docs_root / area).resolve() for area, _ in common.area_folders(cfg)}
    skip = common.skipped_filenames(cfg)
    selected: set[Path] = set()
    errors: list[str] = []
    for raw in args_paths:
        cands = [Path(raw)] if Path(raw).is_absolute() else [Path.cwd() / raw, root / raw]
        found = next((c for c in cands if c.exists()), None)
        if found is None:
            errors.append(f"path not found: {raw}  (tried: "
                          + ", ".join(str(c) for c in cands) + ")")
            continue
        found = found.resolve()
        if found.is_dir():
            hits = [f.resolve() for f in found.rglob("*.md")
                    if f.resolve().parent in audited_dirs and f.name.upper() not in skip]
            if not hits:
                errors.append(f"no auditable docs under folder: {raw}  "
                              "(docs must sit directly in a docs/<area>/ folder)")
            selected.update(hits)
        else:
            if found.parent not in audited_dirs:
                errors.append(f"not inside an audited docs/<area>/ folder: {raw}  (audited: "
                              + ", ".join(sorted(a for a, _ in common.area_folders(cfg))) + ")")
            elif found.name.upper() in skip:
                errors.append(f"index/README files are not object docs: {raw}")
            else:
                selected.add(found)
    return selected, errors


def main() -> int:
    common.safe_stdout()
    parser = argparse.ArgumentParser(
        description="Check per-object docs against the 11-section template "
                    "(structure + content).")
    parser.add_argument("--repo-root", default=".",
                        help="Project root (contains docs/).")
    parser.add_argument("--json", action="store_true",
                        help="Output machine-readable JSON instead of text.")
    parser.add_argument("--strict", action="store_true",
                        help="Exit 1 if ANY partial, hollow or untiered-short doc exists "
                             "(100%% gate, per SKILL.md Phase 3.5).")
    parser.add_argument("--no-content", action="store_true",
                        help="Skip content checks (structural headers only).")
    parser.add_argument("--paths", nargs="*", default=None,
                        help="Limit audit to these doc files/folders (folders recurse). "
                             "Relative paths: current directory first, then the repo root.")
    args = parser.parse_args()

    root = Path(args.repo_root).resolve()
    docs_root = root / "docs"
    if not docs_root.exists():
        print(f"ERROR: docs folder not found at {docs_root}", file=sys.stderr)
        return 2
    cfg = common.load_config(root, docs_root)

    only_paths = None
    if args.paths is not None:
        if not args.paths:
            print("ERROR: --paths given without any path.", file=sys.stderr)
            return 2
        only_paths, errors = resolve_paths(args.paths, root, docs_root, cfg)
        if errors:
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            print("Nothing was audited. Fix the --paths arguments and run again.", file=sys.stderr)
            return 2

    results = audit_all(docs_root, cfg, content_checks=not args.no_content,
                        only_paths=only_paths)
    audited = sum(r["audited"] for r in results)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print(render_text_report(results))

    if audited == 0:
        msg = ("0 docs audited -- no object docs found in " +
               ", ".join(f"docs/{a}/" for a, _ in common.area_folders(cfg)[:len(common.DOC_AREAS)]))
        if args.strict or args.paths is not None:
            print(f"ERROR: {msg}. A gate that checked nothing is not a pass.", file=sys.stderr)
            return 2
        print(f"NOTE: {msg}.", file=sys.stderr)

    if args.strict:
        bad = sum(r["counts"].get("partial", 0) + r["counts"].get("hollow", 0)
                  + r["counts"].get("too_short", 0) for r in results if r["exists"])
        if bad > 0:
            print(f"\nSTRICT: {bad} partial/hollow/untiered-short doc(s) remain. "
                  f"Gate requires zero.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
