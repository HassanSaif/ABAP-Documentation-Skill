#!/usr/bin/env python3
"""
abap-documentation Coverage & Link Validator -- Phase 4 of the methodology.

Reads `docs/_index/raw/*.tsv` plus the `docs/<area>/*.md` files and reports:

  1. Coverage per area -- which in-scope objects a document accounts for.
  2. Orphan docs -- `.md` files in `docs/<area>/` that match no inventory object.
  3. Broken markdown links -- every relative link in every `docs/**/*.md`.
  4. Template compliance -- the 11-section check (check_template_compliance.py).

What counts as "accounted for" (see abapdoc_common.compute_coverage):
  * a doc named after the object, in the object's own area folder;
  * a `**Covers:**` line in any doc that names the object. A kind beside the
    name -- "`ZX` (T-Code and program)" -- limits the credit to those families;
    a doc's own name without a kind counts in its own area only;
  * a program whose T-Code is documented, and the reverse (one host, one doc);
    a BOR object type and its program likewise -- when the crediting doc names
    the linked object and is not a pointer doc (Thin/Stub without sections).
A doc of the same name in another area folder is not a credit by itself; such
gaps are printed with a hint.
Includes (SUBC = I) are folded into their parent program: they are counted and
shown, never reported as gaps, and a doc written for one is not an orphan.

Scope: names in the namespaces in scope -- Z and Y by default. Add the others
the project lists under "Namespaces in scope" in `docs/_methodology.md` with
`--namespace /ABC/` (repeatable) or in `docs/_abapdoc.json`
({"namespaces": ["/ABC/"]}).

SICF nodes are in scope when their alias or a handler class is in one of those
namespaces. `--sicf-handler-namespace XYZ` (repeatable; or
"sicf_handler_namespaces" in `docs/_abapdoc.json`) adds a partner / add-on
namespace for the handler test only: nodes published on its handler classes
come into scope, its other objects do not.

A doc that describes a family or surface instead of one object opts out of the
orphan check with `<!-- family-doc: <reason> -->` in its first 30 lines, or by
declaring its members on a `**Covers:**` line.

No third-party dependencies.

Usage:
    python validate.py [--repo-root .] [--index docs/_index/raw] [--docs docs]
                       [--strict] [--skip-compliance] [--namespace /ABC/ ...]
                       [--sicf-handler-namespace XYZ ...]

Exit code:
    0  no issues, or issues found without --strict
    1  --strict and any gap / orphan / broken link / non-compliant doc
    2  the index or docs folder is missing, or the index holds no TSVs
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Optional
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abapdoc_common as common  # noqa: E402

MAX_LIST = 15


def _rel(path: Path, base: Path) -> str:
    try:
        return str(path.relative_to(base)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def coverage_report(index_dir: Path, docs_dir: Path, ns, cfg) -> tuple[int, int, dict]:
    """Prints the coverage report. Returns (n_gaps, n_orphans, coverage)."""
    print("=" * 78)
    print("COVERAGE REPORT")
    print("=" * 78)
    print(f"Custom namespaces: {', '.join(ns)}")
    handler_ns = common.sicf_handler_namespaces(cfg)
    if handler_ns:
        print(f"SICF handler namespaces: {', '.join(handler_ns)}")
    cov = common.compute_coverage(index_dir, docs_dir, ns, cfg)
    total_gaps = 0
    total_orphans = 0
    for area, label in common.DOC_AREAS:
        a = cov["areas"][area]
        if not (a["in_scope"] or a["out_of_scope"] or a["docs"] or a["includes"]):
            continue                     # nothing of this family in the repo, no docs
        src = " + ".join(a["families"]) if a["families"] else "(no inventory TSV)"
        print(f"\n[{src}] -> docs/{area}/   ({label})")
        kinds = a["by_kind"]
        via = ", ".join(f"{kinds[k]} {name}" for k, name in
                        (("doc", "own doc"), ("covers", "via Covers"), ("link", "via linked host"))
                        if kinds.get(k))
        print(f"  in scope: {a['in_scope']}  documented: {a['covered']}"
              f"{' (' + via + ')' if via else ''}  gaps: {len(a['gaps'])}  "
              f"out-of-scope: {a['out_of_scope']}  orphan docs: {len(a['orphans'])}")
        if area == "programs" and a["includes"]:
            print(f"  includes: {a['includes']} (folded into their parent program -- "
                  "informational, not gaps)")
            loose = a["loose_includes"]
            if loose is None:
                print("  loose includes: not measured -- this inventory has no `included_by` "
                      "column; re-run extract.py")
            elif loose["total"]:
                k = loose["by_kind"]
                print(f"  loose includes: {loose['total']} (nothing in this export includes them, so "
                      f"no parent document covers them) -- {k['doc']} own doc, {k['covers']} via "
                      f"Covers, {k['mention']} named in a document, "
                      f"{len(loose['unaccounted'])} named nowhere")
                if loose["unaccounted"]:
                    un = loose["unaccounted"]
                    print(f"  loose includes named in no document ({min(len(un), MAX_LIST)} of {len(un)}) "
                          "-- say what each does, or that it is unused:")
                    for g in un[:MAX_LIST]:
                        print(f"    - {g}")
                    if len(un) > MAX_LIST:
                        print(f"    ... and {len(un) - MAX_LIST} more")
                    total_gaps += len(un)
        if a["named_out"]:
            shown = ", ".join(a["named_out"][:8]) + (" ..." if len(a["named_out"]) > 8 else "")
            print(f"  out of scope by name ({len(a['named_out'])}): {shown}\n"
                  "    If these are customer objects, add their prefix to \"namespaces\" in "
                  "docs/_abapdoc.json (or --namespace).")
        if a["gaps"]:
            print(f"  gaps ({min(len(a['gaps']), MAX_LIST)} of {len(a['gaps'])}):")
            for g in a["gaps"][:MAX_LIST]:
                print(f"    - {g}")
            if len(a["gaps"]) > MAX_LIST:
                print(f"    ... and {len(a['gaps']) - MAX_LIST} more")
            total_gaps += len(a["gaps"])
        if a["orphans"]:
            print("  orphan docs (no inventory object of this name, no Covers line, "
                  "no family-doc marker):")
            for o in a["orphans"][:MAX_LIST]:
                print(f"    ? docs/{area}/{o.replace('/', '#')}.md")
            if len(a["orphans"]) > MAX_LIST:
                print(f"    ... and {len(a['orphans']) - MAX_LIST} more")
            total_orphans += len(a["orphans"])
        if a["samename_hint"]:
            shown = ", ".join(a["samename_hint"][:8]) + (" ..." if len(a["samename_hint"]) > 8 else "")
            print(f"  hint: {len(a['samename_hint'])} of these gaps have a doc of the SAME NAME in another "
                  f"area folder. If that doc covers this object too, say so on its Covers line, "
                  f"e.g. `NAME` (T-Code and program): {shown}")
        if a["misfiled"]:
            shown = ", ".join(a["misfiled"][:8]) + (" ..." if len(a["misfiled"]) > 8 else "")
            print(f"  note: {len(a['misfiled'])} doc(s) here are named after an object of "
                  f"another family (accepted): {shown}")
    return total_gaps, total_orphans, cov


# "document pending" beside an object's name: a promise that a document will
# follow. Once that document exists, the note is wrong and must go.
_PENDING_RE = re.compile(
    r"(?:DOCUMENT(?:ATION)?|DOC|DRILL[- ]?DOWN)S?\s+(?:IS\s+|STILL\s+)?PENDING"
    r"|PENDING\s+(?:DOCUMENT(?:ATION)?|DOC|DRILL[- ]?DOWN)")
_TICKED_RE = re.compile(r"`([^`\n]+)`")
# the fixed form: the note stands directly behind the name -- `ZXX_A` (document pending)
_ADJACENT_RE = re.compile(r"`([^`\n]+)`[\s(\[*_:,;\u2014\u2013-]*$")


def _pending_subject(line: str, start: int, end: int, known) -> tuple[str, bool]:
    """(object the note is about, exact?) for a pending note at line[start:end].

    Exact when the note stands directly behind a backticked name. Otherwise a
    guess: in a table row the first object named in the row, else the nearest
    object named before the note, else the first one after it.
    """
    m = _ADJACENT_RE.search(line[:start])
    if m:
        name = m.group(1).strip()
        return (name if name in known else ""), True
    names = [(t.start(), t.group(1).strip()) for t in _TICKED_RE.finditer(line)]
    names = [(pos, n) for pos, n in names if n in known]
    if not names:
        return "", False
    if line.lstrip().startswith("|"):
        return names[0][1], False
    before = [n for pos, n in names if pos < start]
    return (before[-1] if before else names[0][1]), False


def pending_check(repo_root: Path, cov: dict) -> int:
    """Pending notes whose object has a document by now.

    Returns the number of stale notes in the fixed form. Notes in free wording
    are matched by a guess, so they are listed but never fail `--strict`.
    """
    print("\n" + "=" * 78)
    print("PENDING NOTES")
    print("=" * 78)
    known = cov["known"]
    documented = {name for (_area, name) in cov["how"]} | set(cov["by_stem"])
    stale, probable, n_notes, n_unresolved = [], [], 0, 0
    for area in sorted(cov["docs"]):
        for stem, info in sorted(cov["docs"][area].items()):
            for no, line in enumerate(info["text"].splitlines(), 1):   # upper-cased text
                for m in _PENDING_RE.finditer(line):
                    n_notes += 1
                    name, exact = _pending_subject(line, m.start(), m.end(), known)
                    if not name:
                        n_unresolved += 1
                    elif name != stem and name in documented:
                        (stale if exact else probable).append((_rel(info["path"], repo_root), no, name))
    print(f"  {n_notes} pending note(s) in the object documents; {n_unresolved} name no inventory "
          "object.")
    for label, rows in ((f"STALE ({len(stale)}) -- the object has a document now; link to it and "
                         "remove the note:", stale),
                        (f"PROBABLY STALE ({len(probable)}) -- free wording, matched by position; "
                         "check each, and write `NAME` (document pending) from now on:", probable)):
        if rows:
            print("  " + label)
            for src, no, name in rows[:40]:
                print(f"    {src}:{no}  {name}")
            if len(rows) > 40:
                print(f"    ... and {len(rows) - 40} more")
    if not stale and not probable:
        print("  No pending note points at an object that is documented.")
    return len(stale)


# [text](target) -- target may be <in angle brackets> and may carry a "title"
_LINK_RE = re.compile(r"\[([^\]\n]*)\]\(\s*(<[^>\n]+>|[^)\s]+)(?:\s+\"[^\"\n]*\")?\s*\)")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")
_FENCE_RE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.S | re.M)
_CODE_SPAN_RE = re.compile(r"`[^`\n]*`")


def _strip_code(text: str) -> str:
    """Blank out fenced blocks and inline code: `[x](y)` inside code is not a link."""
    text = _FENCE_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return _CODE_SPAN_RE.sub("", text)


def _resolve_link(md_path: Path, target: str, repo_root: Path) -> Optional[Path]:
    target = target.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1]
    if _SCHEME_RE.match(target) and not re.match(r"^[a-zA-Z]:[\\/]", target):
        return None                               # http:, mailto:, tel:, ...
    target = target.split("#", 1)[0].split("?", 1)[0].strip()
    if not target:
        return None                               # in-page anchor
    target = unquote(target)                      # My%20File.md -> My File.md
    if target.startswith("/"):
        return (repo_root / target.lstrip("/")).resolve()
    return (md_path.parent / target).resolve()


def link_check(repo_root: Path, docs_dir: Path) -> int:
    print("\n" + "=" * 78)
    print("LINK CHECK")
    print("=" * 78)
    broken = []
    n_links = 0
    n_files = 0
    for md in sorted(docs_dir.rglob("*.md")):
        n_files += 1
        try:
            text = common.read_text(md)
        except OSError:
            continue
        for m in _LINK_RE.finditer(_strip_code(text)):
            target = m.group(2)
            resolved = _resolve_link(md, target, repo_root)
            if resolved is None:
                continue
            n_links += 1
            if not resolved.exists():
                broken.append((_rel(md, repo_root), target))
    print(f"  Checked {n_links} relative links across {n_files} markdown files.")
    if broken:
        print(f"  BROKEN ({len(broken)}):")
        for src, tgt in broken[:40]:
            print(f"    {src}  ->  {tgt}")
        if len(broken) > 40:
            print(f"    ... and {len(broken) - 40} more")
    else:
        print("  All relative links resolve.")
    return len(broken)


def compliance_check(docs_dir: Path, cfg) -> tuple[int, int]:
    """Run the template-compliance check. Returns (failing_count, compliant_count)."""
    try:
        import check_template_compliance as ctc
    except ImportError:
        print("\n  [compliance] check_template_compliance.py not found -- skipping "
              "compliance check.", file=sys.stderr)
        return 0, 0

    print("\n" + "=" * 78)
    print("TEMPLATE COMPLIANCE CHECK (11-section)")
    print("=" * 78)
    results = ctc.audit_all(docs_dir, cfg)
    failing_total = 0
    compliant_total = 0
    for r in results:
        if not r["exists"]:
            continue
        compliant_total += r["counts"].get("compliant", 0)
        bad = ([f"{i['doc']} [partial]" for i in r["non_compliant"]]
               + [f"{i['doc']} [hollow]" for i in r["hollow"]]
               + [f"{d} [short, no tier marker]" for d in r["short"]])
        failing_total += len(bad)
        if bad:
            print(f"  [{r['family']}] {len(bad)} doc(s) fail the template check:")
            for d in bad[:10]:
                print(f"    ! docs/{r['area']}/{d}")
            if len(bad) > 10:
                print(f"    ... and {len(bad) - 10} more")
    if failing_total == 0:
        print("  All substantive docs pass 11-section compliance.")
    else:
        print(f"\n  TOTAL failing docs: {failing_total}  (compliant: {compliant_total})")
        print("  Run check_template_compliance.py for the reasons, then dispatch the compliance "
              f"reviewer per {Path(__file__).resolve().parent.parent / 'reviewer_agent_prompt.md'}")
    return failing_total, compliant_total


def main() -> int:
    common.safe_stdout()
    ap = argparse.ArgumentParser(description="abap-documentation coverage, link and compliance validator.")
    ap.add_argument("--repo-root", default=".", help="Repo root.")
    ap.add_argument("--index", default="docs/_index/raw", help="TSV directory (relative to repo-root).")
    ap.add_argument("--docs", default="docs", help="Docs directory (relative to repo-root).")
    ap.add_argument("--strict", action="store_true",
                    help="Exit non-zero on any gap / orphan / broken link / non-compliant doc.")
    ap.add_argument("--skip-compliance", action="store_true",
                    help="Skip the 11-section template compliance check.")
    ap.add_argument("--namespace", action="append", default=[], metavar="PREFIX",
                    help="Extra customer namespace or name prefix, e.g. /ABC/ or XZ (repeatable). "
                         "Z and Y are always in.")
    ap.add_argument("--sicf-handler-namespace", action="append", default=[], metavar="NS",
                    help="Extra namespace whose SICF handler classes are in scope, e.g. XYZ for /XYZ/. Repeatable.")
    args = ap.parse_args()

    repo_root = Path(args.repo_root).resolve()
    index_dir = (repo_root / args.index).resolve()
    docs_dir = (repo_root / args.docs).resolve()

    if not index_dir.exists():
        print(f"ERROR: index dir not found: {index_dir}", file=sys.stderr)
        print("  Run extract.py first to generate the TSVs.", file=sys.stderr)
        return 2
    if not any(index_dir.glob("*.tsv")):
        print(f"ERROR: no TSV files in {index_dir} -- nothing to validate against.", file=sys.stderr)
        print("  Run extract.py first to generate the TSVs.", file=sys.stderr)
        return 2
    if not docs_dir.exists():
        print(f"ERROR: docs dir not found: {docs_dir}", file=sys.stderr)
        return 2

    cfg = common.load_config(repo_root, docs_dir)
    ns = common.namespaces(cfg, args.namespace)
    cfg["sicf_handler_namespaces"] = list(cfg["sicf_handler_namespaces"]) + args.sicf_handler_namespace

    gaps, orphans, cov = coverage_report(index_dir, docs_dir, ns, cfg)
    broken = link_check(repo_root, docs_dir)
    stale = pending_check(repo_root, cov)
    failing = 0
    if not args.skip_compliance:
        failing, _ = compliance_check(docs_dir, cfg)

    print("\n" + "=" * 78)
    print(f"SUMMARY: {gaps} gaps  |  {orphans} orphan docs  |  {broken} broken links  |  "
          f"{failing} non-compliant docs  |  {stale} stale pending notes")
    print("=" * 78)

    if args.strict and (gaps or orphans or broken or failing or stale):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
