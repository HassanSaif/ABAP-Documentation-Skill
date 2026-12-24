#!/usr/bin/env python3
"""
Shared definitions for the abap-documentation scripts.

One place for the things every script has to agree on:

  * the doc areas (`docs/<area>/`) and which inventory families feed each one;
  * which names count as custom (namespaces);
  * how a repository's source folders are found (three abapGit layouts);
  * how docs are read (BOM / UTF-16 / cp1252 tolerant) and how output is
    printed (never crashes on non-ASCII when piped);
  * the coverage model: `**Covers:**` lines, T-Code <-> program, includes.

Stdlib only. Imported by extract.py, render_indices.py, validate.py,
check_template_compliance.py and render_docx.py.
"""
from __future__ import annotations

import codecs
import csv
import json
import os
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

# ---------------------------------------------------------------------------
# Doc areas -- the single list every script and SKILL.md use.

# (folder under docs/, label)
DOC_AREAS = [
    ("tcodes",          "T-Codes"),
    ("programs",        "Programs"),
    ("classes",         "Classes"),
    ("function_groups", "Function groups"),
    ("enhancements",    "Enhancements"),
    ("cds",             "CDS views"),
    ("odata",           "OData services"),
    ("sicf",            "SICF nodes"),
    ("forms",           "Forms"),
    ("queries",         "SAP queries"),
    ("workflow",        "E-mail templates"),
    ("bsp",             "BSP / UI5 applications"),
    ("bor",             "BOR object types"),
]

# Folders that older passes used. They have no inventory family of their own;
# docs found in them are still checked against the 11-section template.
LEGACY_AREAS = [
    ("aif",         "AIF"),
    ("webdynpro",   "Web Dynpro"),
    ("webservices", "Web services"),
    ("interfaces",  "Interfaces"),
]

# Files inside an area folder that are never object docs.
SKIPPED_FILENAMES = {"README.md", "INDEX.md", "MASTER_INDEX.md", "COVERAGE.md",
                     "METHODOLOGY.md"}

# A doc that describes a family / surface instead of one object opts out of the
# orphan check and the 11-section check with this comment in its first 30 lines.
FAMILY_MARKER = "<!-- family-doc:"

CONFIG_NAME = "_abapdoc.json"      # optional, at docs/_abapdoc.json
DEFAULT_NAMESPACES = ("Z", "Y")
# Customer name ranges for programs that do NOT begin with Y or Z (SAP Note
# 16466, "Customer name range for SAP objects"): module pools for screens,
# dialogs, subroutines and update tasks, the infotype range MP9*, and -- by the
# SAPL / L naming of function pools -- the main program of a customer function
# group. A name in one of these ranges is a customer object whatever it looks like.
CUSTOMER_PROGRAM_PREFIXES = ("SAPMZ", "SAPMY", "SAPDZ", "SAPDY", "SAPFZ", "SAPFY",
                             "SAPUZ", "SAPUY", "SAPLZ", "SAPLY", "MP9")
CUSTOMER_INCLUDE_PREFIXES = ("MZ", "MY", "DZ", "DY", "FZ", "FY", "UZ", "UY", "LZ", "LY", "MP9")

# ---------------------------------------------------------------------------
# Output and input encoding


def safe_stdout() -> None:
    """Make print() safe for any character.

    On Windows a piped stdout is cp1252 and a single Arabic letter or arrow in a
    file name raises UnicodeEncodeError in the middle of a report. Piped output
    is switched to UTF-8; a console keeps its encoding. Unencodable characters
    are replaced in both cases, never raised.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def read_text(path) -> str:
    """Read a text file whatever a Windows tool saved it as.

    UTF-8 with or without BOM, UTF-16 with BOM (what Windows PowerShell 5 writes
    by default), UTF-16 without BOM (detected by NUL bytes), else cp1252. A file
    that is UTF-8 except for a few stray cp1252 bytes (a pasted 0x97 dash) keeps
    its UTF-8 text and has only those bytes read as cp1252.
    Never raises on content; OSError is the caller's to handle.
    """
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    head = data[:400]
    if head and head.count(b"\x00") > len(head) // 4:
        enc = "utf-16-le" if head[1:2] == b"\x00" else "utf-16-be"
        return data.decode(enc, errors="replace")
    # Valid UTF-8 sequences are kept; every byte that is not part of one is read
    # as cp1252. That reads a pure cp1252 file correctly and also a UTF-8 file
    # with stray cp1252 bytes.
    return data.decode("utf-8", errors=_CP1252_FALLBACK)


_CP1252_FALLBACK = "abapdoc_cp1252"


def _cp1252_fallback(err):
    bad = err.object[err.start:err.end]
    return bad.decode("cp1252", errors="replace"), err.end


codecs.register_error(_CP1252_FALLBACK, _cp1252_fallback)


def read_tsv(path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


# ---------------------------------------------------------------------------
# Configuration and namespaces


def load_config(repo_root, docs_dir=None) -> dict:
    """Optional per-repository settings, `docs/_abapdoc.json`.

        {
          "namespaces":  ["/ABC/"],          namespaces in scope, added to Z and Y
          "sicf_handler_namespaces": ["/XYZ/"],   SICF nodes on these handler classes are in scope
          "extra_areas": ["aif"],            more docs/<area>/ folders to audit
          "skip_files":  ["REGISTER.md"],    file names that are not object docs
          "starting_folder": "/src/"         only if .abapgit.xml is missing or wrong
        }
    """
    docs_dir = Path(docs_dir) if docs_dir else Path(repo_root) / "docs"
    path = docs_dir / CONFIG_NAME
    cfg = {"namespaces": [], "sicf_handler_namespaces": [], "extra_areas": [], "skip_files": [],
           "starting_folder": None}
    if path.exists():
        try:
            data = json.loads(read_text(path))
        except ValueError as e:
            raise SystemExit(f"ERROR: {path} is not valid JSON: {e}")
        if not isinstance(data, dict):
            raise SystemExit(f"ERROR: {path} must contain a JSON object.")
        for key in ("namespaces", "sicf_handler_namespaces", "extra_areas", "skip_files"):
            val = data.get(key) or []
            if isinstance(val, str):
                val = [val]
            cfg[key] = [str(v) for v in val]
        if data.get("starting_folder"):
            cfg["starting_folder"] = str(data["starting_folder"])
    return cfg


_NAMESPACE_RE = re.compile(r"^/[^/]+/[^/]*$")


def norm_namespace(ns) -> str:
    """A namespace or name prefix as the scripts compare it: `Z`, `/ABC/`.

    A value that contains a slash without having the form `/NS/` is a path:
    Git Bash on Windows rewrites the argument `/ABC/` into
    `C:/Program Files/Git/ABC/`. It is reduced to its last segment, `/ABC/`.
    """
    ns = norm_name(ns).replace("\\", "/")
    if "/" in ns and not _NAMESPACE_RE.match(ns):
        parts = [p for p in ns.split("/") if p]
        ns = "/" + parts[-1] + "/" if parts else ""
    return ns


def namespaces(cfg: dict | None = None, extra=None) -> tuple[str, ...]:
    """Name prefixes that mean "custom object": Z, Y and the namespaces in scope.

    An entry is a reserved namespace (`/ABC/`) or a plain name prefix (`MP9`,
    `XZ`): both are compared with the start of the object's real name.
    """
    out = list(DEFAULT_NAMESPACES)
    for ns in list((cfg or {}).get("namespaces") or []) + list(extra or []):
        ns = norm_namespace(ns)
        if ns and ns not in out:
            out.append(ns)
    return tuple(out)


def sicf_handler_namespaces(cfg: dict | None = None, extra=None) -> tuple[str, ...]:
    """Partner / add-on namespaces whose SICF handler classes count as bespoke.

    A node published on such a handler is in scope although the namespace
    itself is not. Normalised to `/NS/`: accepts `XYZ`, `/XYZ/`, and the path
    Git Bash on Windows turns `/XYZ/` into.
    """
    out: list[str] = []
    for ns in list((cfg or {}).get("sicf_handler_namespaces") or []) + list(extra or []):
        parts = [p for p in str(ns).replace("\\", "/").strip().upper().split("/") if p]
        ns = "/" + parts[-1] + "/" if parts else ""
        if ns and ns not in out:
            out.append(ns)
    return tuple(out)


def norm_name(name) -> str:
    """Canonical object key: upper case, abapGit's `#ns#name` read as `/NS/NAME`."""
    return (name or "").strip().upper().replace("#", "/")


def is_custom(name, ns: tuple[str, ...] = DEFAULT_NAMESPACES) -> bool:
    return norm_name(name).startswith(ns)


def doc_stem_key(stem: str) -> str:
    """A doc for `/NS/OBJ` is filed as `#NS#OBJ.md` (a slash cannot be in a file name)."""
    return norm_name(stem)


# ---------------------------------------------------------------------------
# Repository layout

_SKIP_DIRS = {"docs", "docs_docx", "node_modules", "__pycache__"}
_ABAPGIT_FILE_RE = re.compile(
    r"^[^.]+\.[a-z0-9]{3,4}\.(xml|abap|asddls|asbdef|asdcls|asddlxs|srvdsrv|json)$",
    re.IGNORECASE)


def _starting_folder(folder: Path):
    """STARTING_FOLDER from a `.abapgit.xml`, or None when there is no such file."""
    meta = folder / ".abapgit.xml"
    if not meta.is_file():
        return None
    try:
        root = ET.parse(meta).getroot()
    except (ET.ParseError, OSError):
        return "/src/"
    for el in root.iter():
        if el.tag.split("}")[-1].upper() == "STARTING_FOLDER":
            return (el.text or "").strip() or "/"
    return "/src/"


def _join_starting(folder: Path, starting: str) -> Path:
    rel = (starting or "").strip().strip("/\\")
    return folder / rel if rel else folder


def _has_abapgit_files(folder: Path, direct_only: bool = False) -> bool:
    if not folder.is_dir():
        return False
    for dirpath, dirnames, filenames in os.walk(folder):
        if any(_ABAPGIT_FILE_RE.match(f) for f in filenames):
            return True
        if direct_only:
            break
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
    return False


def find_source_roots(repo_root, starting_folder=None) -> tuple[list[tuple[str, Path]], str]:
    """Locate the folders that hold serialized objects.

    Returns ([(package_label, source_dir), ...], layout_description). Three
    layouts are recognised, in this order:

      single repo        `.abapgit.xml` at the root (its STARTING_FOLDER is
                         honoured), or a `src/` folder at the root
      package-per-folder `<pkg>/src/` (or `<pkg>/<STARTING_FOLDER>` when the
                         package folder carries its own `.abapgit.xml`), or
                         `<pkg>/` holding the files directly
      flat export        object files directly in the root

    A root that has both `src/` and package folders yields all of them.
    """
    repo_root = Path(repo_root)
    roots: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    kinds: list[str] = []

    def add(label: str, path: Path, kind: str) -> None:
        rp = path.resolve()
        if rp not in seen:
            seen.add(rp)
            roots.append((label, path))
            if kind not in kinds:
                kinds.append(kind)

    sf = starting_folder or _starting_folder(repo_root)
    if sf is not None:
        src = _join_starting(repo_root, sf)
        if src.is_dir() and src.resolve() != repo_root.resolve() and _has_abapgit_files(src):
            add(repo_root.resolve().name, src, f"single repo (starting folder {sf})")
    if not roots and (repo_root / "src").is_dir() and _has_abapgit_files(repo_root / "src"):
        add(repo_root.resolve().name, repo_root / "src", "single repo (src/ at the root)")

    try:
        children = sorted(p for p in repo_root.iterdir() if p.is_dir())
    except OSError:
        children = []
    for child in children:
        if child.name.startswith(".") or child.name.lower() in _SKIP_DIRS:
            continue
        if child.resolve() in seen:
            continue
        csf = _starting_folder(child)
        cand = _join_starting(child, csf if csf is not None else "/src/")
        if cand.is_dir() and cand.resolve() != child.resolve() and _has_abapgit_files(cand):
            add(child.name, cand, "package-per-folder")
        elif (child / "package.devc.xml").is_file() and _has_abapgit_files(child, direct_only=True):
            add(child.name, child, "package-per-folder (no src/)")

    if not roots and _has_abapgit_files(repo_root, direct_only=True):
        add(repo_root.resolve().name, repo_root, "flat export")
    return roots, " + ".join(kinds) if kinds else "none"


def list_source_files(src_dir: Path, is_repo_root: bool = False) -> list[Path]:
    """Every file under a source root, recursively (sub-packages are sub-folders)."""
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(src_dir):
        here = Path(dirpath)
        if here.resolve() == Path(src_dir).resolve() and is_repo_root:
            # flat export: the docs tree and tool folders sit beside the objects
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d.lower() not in _SKIP_DIRS]
        else:
            dirnames[:] = [d for d in dirnames if d != ".git"]
        dirnames.sort()
        for f in sorted(filenames):
            out.append(here / f)
    return out


# ---------------------------------------------------------------------------
# Docs: markers, Covers lines

# `**Covers:** A, B, C` -- the objects one document accounts for besides the one
# it is named after. Names may contain spaces and hyphens (e-mail template IDs),
# so the list is split on commas and semicolons only.
_COVERS_RE = re.compile(r"^\s*(?:>\s*)?(?:[-*]\s+)?\*{0,2}Covers\s*:\*{0,2}\s*(.+?)\s*$",
                        re.IGNORECASE)
COVERS_SCAN_LINES = 60


_BACKTICKED_RE = re.compile(r"`([^`]+)`")
# a token that looks like an object name: upper case, 3+ characters
_NAME_TOKEN_RE = re.compile(r"(?<![\w/#])([A-Z/#][A-Z0-9_/#\-]{2,})(?![\w/#])")


def parse_covers(text: str) -> list[str]:
    """Candidate object names on a doc's `**Covers:**` line(s).

    Real docs write the line in several ways, and all of them must work:

        **Covers:** ZXX_A, ZXX_B, ZZ1_XX APPROVAL        plain list (a name may contain spaces)
        **Covers:** `ZXX_A` (T-Code and program)          kinds in parentheses
        **Covers:** `ZXX_A` (T-Code, table, generated function group `ZXX_FG`)
        > **Covers:** form `ZXX_F` and its form interface `ZXX_I`

    So three kinds of candidate are collected: each comma/semicolon-separated
    part with its parentheses removed, every backticked token, and every
    upper-case token of three or more characters. A candidate only ever counts
    when it is the name of an inventory object, so the extra candidates
    ("CDS", "SM30") are harmless.
    """
    names: list[str] = []

    def add(raw: str, literal: bool = False) -> None:
        for n in _candidates(raw, literal):
            if n not in names:
                names.append(n)

    for line in text.splitlines()[:COVERS_SCAN_LINES]:
        m = _COVERS_RE.match(line)
        if not m:
            continue
        rest = m.group(1)
        for part in re.split(r"[;,]", re.sub(r"\([^)]*\)", " ", rest)):
            add(part)
        for tok in _BACKTICKED_RE.findall(rest):
            add(tok, literal=True)
        for tok in _NAME_TOKEN_RE.findall(rest.replace("`", " ")):
            add(tok, literal=True)
    return names


def _candidates(raw: str, literal: bool = False) -> list[str]:
    """The object name(s) a piece of a Covers line may stand for.

    Backticks, asterisks and spaces are markdown, never part of a name. An
    underscore can be either: a name may END in one (`ZXX_FORM_`), while
    `_ZXX_A_` in running text is emphasis. So a `literal` piece -- text inside
    backticks, or a token already cut out as a name -- keeps its underscores,
    and any other piece is offered both ways. A candidate only ever counts when
    it is the name of an inventory object.
    """
    base = raw.strip().strip("`* ").strip()
    forms = [base] if literal else [base.lstrip("_"), base.strip("_")]
    out: list[str] = []
    for f in forms:
        n = norm_name(f.strip().strip("`* ").strip())
        if n and n not in out:
            out.append(n)
    return out


# Kind words on a Covers line -> the doc area they mean. "`ZX` (T-Code and
# program)" accounts for the T-Code ZX and the program ZX; "`ZX` (form)" for the
# form only, even if a program of the same name exists.
_KIND_WORDS = [
    ("tcodes",          r"t-?codes?|transactions?"),
    ("programs",        r"programs?|reports?|module\s+pools?|includes?"),
    ("classes",         r"class(?:es)?"),
    ("function_groups", r"function\s+groups?|function\s+modules?"),
    ("enhancements",    r"enhancements?|badi|implementations?|cmod|composites?"),
    ("cds",             r"cds|view\s+entit(?:y|ies)|ddl\s+sources?"),
    ("odata",           r"odata|services?|bindings?"),
    ("sicf",            r"sicf|icf\s+nodes?|http\s+nodes?"),
    ("forms",           r"forms?|smart\s*forms?|sapscript"),
    ("queries",         r"quer(?:y|ies)|infosets?"),
    ("workflow",        r"templates?"),
    ("bsp",             r"bsp|ui5|fiori"),
    ("bor",             r"bor|business\s+objects?"),
]
_KIND_RES = [(area, re.compile(r"(?<![\w-])(?:" + pat + r")(?![\w-])", re.IGNORECASE))
             for area, pat in _KIND_WORDS]

# abapGit object type codes say the kind as well: "SFPF `ZX`" is the Adobe form
# ZX, "PROG `ZX`" the program. Written in capitals they look like names, so they
# are read from the name tokens, not from the remaining words.
_TYPE_CODE_AREAS = {
    "TRAN": "tcodes", "PROG": "programs", "CLAS": "classes", "FUGR": "function_groups",
    "ENHO": "enhancements", "ENHC": "enhancements", "SXCI": "enhancements", "CMOD": "enhancements",
    "DDLS": "cds", "IWSV": "odata", "SRVB": "odata", "SICF": "sicf",
    "SFPF": "forms", "SSFO": "forms", "FORM": "forms",
    "AQQU": "queries", "SMTG": "workflow", "WAPA": "bsp", "SOBJ": "bor",
}
_TYPE_CODE_RE = re.compile(r"(?<![\w-])(" + "|".join(_TYPE_CODE_AREAS) + r")(?![\w-])", re.IGNORECASE)


def _split_top_level(rest: str) -> list[str]:
    """Split on commas / semicolons that are not inside parentheses."""
    parts, depth, cur = [], 0, []
    for ch in rest:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch in ",;" and depth == 0:
            parts.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p for p in parts if p.strip()]


def parse_covers_entries(text: str) -> list[tuple[str, frozenset]]:
    """(name, areas) for every candidate name on the doc's Covers line(s).

    `areas` is the set of doc areas the entry is limited to, taken from the kind
    words written beside the name -- in parentheses after it, or as a word
    before it ("class `ZCL_X`"). An empty set means the entry says no kind.
    """
    out: list[tuple[str, frozenset]] = []
    seen = set()
    for line in text.splitlines()[:COVERS_SCAN_LINES]:
        m = _COVERS_RE.match(line)
        if not m:
            continue
        for part in _split_top_level(m.group(1)):
            names: list[str] = []

            def add(raw: str, literal: bool = False) -> None:
                for n in _candidates(raw, literal):
                    if n not in names:
                        names.append(n)

            backticked = _BACKTICKED_RE.findall(part)
            no_ticks = _BACKTICKED_RE.sub(" ", part)
            tokens = _NAME_TOKEN_RE.findall(no_ticks)
            # the words of the part with every name removed: that is where kinds are
            words = _NAME_TOKEN_RE.sub(" ", no_ticks)
            # ... and in the capitals themselves: "the BSP application and SICF node"
            # names two kinds, although both words look like names
            areas = frozenset([a for a, rx in _KIND_RES if rx.search(words) or rx.search(no_ticks)]
                              + [_TYPE_CODE_AREAS[c.upper()] for c in _TYPE_CODE_RE.findall(no_ticks)])
            for tok in backticked:
                add(tok, literal=True)
            for tok in tokens:
                add(tok, literal=True)
            # the whole part without its parentheses: a name with spaces (template IDs)
            add(re.sub(r"\([^)]*\)", " ", part))
            for n in names:
                if (n, areas) not in seen:
                    seen.add((n, areas))
                    out.append((n, areas))
    return out


# --- tier markers (read by the compliance check and by the coverage model) -----
# Explicit forms only, whole words, in a footer "Doc version ... (<tier> ...)"
# line or a "Tier: <tier>" line -- never a bare word in prose.
_TIER = r"(pointer\s+stub|delta|thin|stub|index[-\s]only|catalogue|catalog)"
TIER_FOOTER_RX = re.compile(r"\bdoc\s+version\s*:[^\n]*?\(\s*" + _TIER + r"\b", re.IGNORECASE)
TIER_LINE_RX = re.compile(r"\btier\b[\s*_`]*:[\s*_`]*" + _TIER + r"\b", re.IGNORECASE)
TIER_HEAD_LINES = 20
TIER_FOOT_LINES = 15
_NUMBERED_HEADER_RE = re.compile(r"^##\s*(\d{1,2})\.", re.MULTILINE)


def find_tier_marker(text: str) -> str:
    """The declared tier ('thin', 'stub', ...) or '' when the doc declares none."""
    lines = text.splitlines()
    zone = "\n".join(lines[:TIER_HEAD_LINES] + lines[-TIER_FOOT_LINES:])
    m = TIER_FOOTER_RX.search(zone) or TIER_LINE_RX.search(zone)
    if m:
        return re.sub(r"\s+", " ", m.group(1).lower())
    if has_family_marker(text):
        return "catalogue"
    return ""


def is_pointer_doc(text: str) -> bool:
    """A doc that declares a Thin / Stub / Delta / Index-only tier AND does not
    carry the 11 numbered sections: it points at another document instead of
    describing an object in full. (A doc whose footer says "thin ..." but which
    has all 11 sections is a full-structure doc, not a pointer.)"""
    tier = find_tier_marker(text)
    if not tier or tier in ("catalogue", "catalog"):
        return False
    have = {int(n) for n in _NUMBERED_HEADER_RE.findall(text) if 1 <= int(n) <= 11}
    return len(have) < 11


def has_family_marker(text: str) -> bool:
    return FAMILY_MARKER in "\n".join(text.splitlines()[:30])


def area_folders(cfg: dict | None = None) -> list[tuple[str, str]]:
    """(folder, label) for every docs/<area>/ the template check audits."""
    out = list(DOC_AREAS) + list(LEGACY_AREAS)
    have = {f for f, _ in out}
    for extra in (cfg or {}).get("extra_areas") or []:
        if extra not in have:
            out.append((extra, extra))
            have.add(extra)
    return out


def skipped_filenames(cfg: dict | None = None) -> set[str]:
    return {n.upper() for n in SKIPPED_FILENAMES} | {
        n.upper() for n in ((cfg or {}).get("skip_files") or [])}


def list_area_docs(docs_dir: Path, cfg: dict | None = None) -> list[tuple[str, Path]]:
    """(area, path) for every object doc in every audited area folder."""
    skip = skipped_filenames(cfg)
    out = []
    for folder, _ in area_folders(cfg):
        d = Path(docs_dir) / folder
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            if p.name.upper() in skip:
                continue
            out.append((folder, p))
    return out


# ---------------------------------------------------------------------------
# Coverage model


def _col(row: dict, *cols: str) -> str:
    for c in cols:
        v = (row.get(c) or "").strip()
        if v:
            return v
    return ""


def inventory(index_dir: Path, ns: tuple[str, ...], sicf_handler_ns: tuple[str, ...] = ()) -> dict:
    """Read the TSVs into {area: {"in_scope": {name: family}, "known": set, ...}}.

    in_scope  objects that need a document (or a Covers / link credit)
    known     every name of that area present in the inventory, in scope or not
              -- a doc named after one of these is never an orphan
    """
    index_dir = Path(index_dir)
    inv = {area: {"in_scope": {}, "known": set(), "out_of_scope": 0, "families": [],
                  "named_out": []}
           for area, _ in DOC_AREAS}
    prog_ns = tuple(ns) + CUSTOMER_PROGRAM_PREFIXES
    incl_ns = prog_ns + CUSTOMER_INCLUDE_PREFIXES

    def feed(area, tsv, name_cols, scope, family=None):
        rows = read_tsv(index_dir / tsv)
        fam = family or tsv[:-4]
        if (index_dir / tsv).exists():
            inv[area]["families"].append(tsv)
        for r in rows:
            name = norm_name(_col(r, *name_cols))
            if not name:
                continue
            inv[area]["known"].add(name)
            if scope(r, name):
                inv[area]["in_scope"].setdefault(name, fam)
            else:
                inv[area]["out_of_scope"] += 1
                # left out because of its NAME: shown by the validator, so that a
                # customer object in a range nobody listed is never dropped silently
                if area not in ("sicf", "odata") and not is_custom(
                        name, prog_ns if area == "programs" else ns):
                    inv[area]["named_out"].append(name)
        return rows

    custom = lambda r, n: is_custom(n, ns)

    # T-Codes
    tran = feed("tcodes", "tran.tsv", ("tcode",), custom)
    # Programs: executables, module pools and subroutine pools are hosts.
    # Includes (SUBC = I) are folded into their parent: known, never a gap.
    prog = feed("programs", "prog.tsv", ("progname",),
                lambda r, n: is_custom(n, prog_ns) and (r.get("subc") or "").strip() in ("1", "M", "S"))
    is_incl = lambda r: (r.get("subc") or "").strip() == "I"
    includes = {norm_name(r.get("progname")) for r in prog
                if is_incl(r) and is_custom(r.get("progname"), incl_ns)}
    # an include is folded into its parent: neither out of scope nor a host
    inv["programs"]["out_of_scope"] -= sum(1 for r in prog if is_incl(r) and norm_name(r.get("progname")))
    include_names = {norm_name(r.get("progname")) for r in prog if is_incl(r)}
    inv["programs"]["named_out"] = [n for n in inv["programs"]["named_out"] if n not in include_names]
    incl_rows = read_tsv(index_dir / "incl.tsv")
    included_by: dict[str, list[str]] = {}
    for r in incl_rows:
        n = norm_name(r.get("include_name"))
        if n:
            inv["programs"]["known"].add(n)
            include_names.add(n)
            if is_custom(n, incl_ns):
                includes.add(n)
            included_by[n] = [norm_name(p) for p in (r.get("included_by") or "").split(",") if p.strip()]
    inv["programs"]["includes"] = includes
    # Loose includes: no INCLUDE chain leads to them from a program, function
    # group or class of this export. Known only when the inventory carries the
    # `included_by` column (extract.py of this version); None = not measured.
    if incl_rows and "included_by" in incl_rows[0]:
        reached: set[str] = set()
        changed = True
        while changed:
            changed = False
            for n, parents in included_by.items():
                if n not in reached and any(p not in include_names or p in reached for p in parents):
                    reached.add(n); changed = True
        inv["programs"]["loose_includes"] = {n for n in includes if n not in reached}
    else:
        inv["programs"]["loose_includes"] = None
    # Classes: generated Gateway base classes ride on their service's doc.
    # ... and so do the model classes the system generates for a published CDS
    # view (`generated` column): nothing in them is hand-written.
    feed("classes", "clas.tsv", ("clsname",),
         lambda r, n: is_custom(n, ns) and not (r.get("is_dpc_mpc") or "").strip()
         and not (r.get("generated") or "").strip())
    feed("function_groups", "fugr.tsv", ("fugr_name",), custom)
    # Enhancements: four families. A migrated classic BAdI is serialized twice
    # (SXCI and ENHO) under names that may differ; the ENHO's mig_badi_impl
    # column names its SXCI twin, so the twin is not counted a second time.
    enho = feed("enhancements", "enho.tsv", ("enh_name",), custom)
    migrated = {norm_name(r.get("mig_badi_impl")) for r in enho} - {""}
    feed("enhancements", "sxci.tsv", ("sxci_name",),
         lambda r, n: is_custom(n, ns) and n not in migrated)
    feed("enhancements", "enhc.tsv", ("enhc_name",), custom)
    feed("enhancements", "cmod.tsv", ("cmod_name",), custom)
    ddls = feed("cds", "ddls.tsv", ("view_name",), custom)
    # A classic CDS view's entity name may differ from its DDL source name; a
    # doc filed under either accounts for the view.
    cds_alias = []
    for r in ddls:
        src_name, entity = norm_name(r.get("view_name")), norm_name(r.get("entity_name"))
        if entity and entity != src_name:
            inv["cds"]["known"].add(entity)
            cds_alias.append((src_name, entity))
    # OData: SEGW registrations plus RAP service bindings (V4 bindings appear in
    # no iwsv row at all).
    feed("odata", "iwsv.tsv", ("external_name", "tech_service_name"), custom)
    feed("odata", "srvb.tsv", ("srvb_name",), custom)
    # SICF: a node is in scope when its alias, or any handler in its chain, is
    # custom -- or the handler is in a namespace named with --sicf-handler-namespace.
    handler_ns = tuple(ns) + tuple(sicf_handler_ns)

    def sicf_scope(r, n):
        if is_custom(r.get("icf_altnme"), ns):
            return True
        handlers = (r.get("handlers") or r.get("handler") or "").split(",")
        return any(is_custom(h, handler_ns) for h in handlers if h.strip())
    feed("sicf", "sicf.tsv", ("icf_altnme", "icf_name"), sicf_scope)
    # Forms: Adobe, Smart Forms, SAPscript.
    feed("forms", "sfpf.tsv", ("form_name",), custom)
    feed("forms", "ssfo.tsv", ("form_name",), custom)
    feed("forms", "form.tsv", ("form_name",), custom)
    # An Adobe form INTERFACE is part of its form(s) and needs no document of its
    # own -- but it is a real object, so a doc written for one is not an orphan.
    feed("forms", "sfpi.tsv", ("interface_name",), lambda r, n: False)
    # Host families without ABAP files. Queries and templates are customer
    # objects whatever their name, so everything serialized is in scope.
    feed("queries", "aqqu.tsv", ("query",), lambda r, n: True)
    feed("workflow", "smtg.tsv", ("template_id",), lambda r, n: True)
    feed("bsp", "wapa.tsv", ("app_name",), custom)
    sobj = feed("bor", "sobj.tsv", ("obj_type",), custom)

    inv["_links"] = {
        # T-Code <-> the program it starts: one host, one document (rule 6)
        "tcode_program": [(norm_name(r.get("tcode")), norm_name(r.get("pgmna")))
                          for r in tran if (r.get("pgmna") or "").strip()],
        # BOR object type <-> its program
        "bor_program": [(norm_name(r.get("obj_type")), norm_name(r.get("program")))
                        for r in sobj if (r.get("program") or "").strip()],
        "cds_alias": cds_alias,
    }
    return inv


def scan_docs(docs_dir: Path, cfg: dict | None = None) -> dict:
    """{area: {stem_key: {"path", "covers", "family_doc"}}} for the DOC_AREAS."""
    out: dict = {}
    for area, path in list_area_docs(docs_dir, cfg):
        try:
            text = read_text(path)
        except OSError:
            text = ""
        out.setdefault(area, {})[doc_stem_key(path.stem)] = {
            "path": path,
            "covers": parse_covers(text),
            "covers_entries": parse_covers_entries(text),
            "family_doc": has_family_marker(text),
            "pointer": is_pointer_doc(text),
            "text": norm_name(text),
        }
    return out


def compute_coverage(index_dir, docs_dir, ns, cfg=None) -> dict:
    """Decide, for every in-scope object, whether a document accounts for it.

    An object is covered when
      * a doc named after it exists in its own area folder, or
      * some doc names it on a `**Covers:**` line -- in the families the entry
        says ("`ZX` (T-Code and program)"), or in every family that has the
        name when the entry says no kind. A doc's OWN name, written without a
        kind, stays within the doc's own area: `forms/ZX.md` with
        "**Covers:** `ZX`" does not account for a program that happens to be
        called ZX too. A shared name alone is never a credit; or
      * it is a program and the T-Code that starts it is covered (and the
        reverse), or a BOR type and its program likewise -- provided the
        crediting doc names it and is not a pointer doc (Thin / Stub without
        the 11 sections).
    Includes are folded into their parent: never a gap, never an orphan -- except
    a LOOSE include, one that nothing in the export includes. It has no parent
    document to be folded into, so it must be accounted for itself: a doc of its
    name, a Covers line, or at least a document that names it.

    Returns {"areas": {area: {...}}, "how": {(area, name): (kind, doc_path)}}.
    """
    inv = inventory(Path(index_dir), ns, sicf_handler_namespaces(cfg))
    docs = scan_docs(Path(docs_dir), cfg)
    links = inv.pop("_links")
    home_areas = [a for a, _ in DOC_AREAS]

    by_stem: dict[str, Path] = {}
    # name -> [(covering doc, areas the entry is limited to or None = any)]
    covers_of: dict[str, list] = {}
    for area in docs:
        for stem, info in docs[area].items():
            by_stem.setdefault(stem, info["path"])
    for area in docs:
        for stem, info in docs[area].items():
            for name, kinds in info["covers_entries"]:
                if kinds:
                    allowed = kinds
                elif name == stem and stem in inv.get(area, {}).get("known", ()):
                    allowed = frozenset((area,))      # own name, no kind: own area only
                else:
                    allowed = None
                covers_of.setdefault(name, []).append((info["path"], allowed))

    how: dict[tuple[str, str], tuple[str, Path]] = {}

    pointer_paths = {info["path"] for area in docs for info in docs[area].values() if info["pointer"]}
    text_of = {info["path"]: info["text"] for area in docs for info in docs[area].values()}

    def names_it(path, name: str) -> bool:
        """Does the doc mention `name` as a whole token? A link credit needs that:
        a program is accounted for by its T-Code's doc only if that doc names it."""
        return re.search(r"(?<![A-Z0-9_/#])" + re.escape(name) + r"(?![A-Z0-9_/#])",
                         text_of.get(path, "")) is not None

    def credit(name: str, area: str):
        """How `name` (an object of `area`) is accounted for, or None.

        doc     a doc of that name in the object's own area folder
        covers  named on some doc's **Covers:** line, for this family
        A doc of the same name in ANOTHER area folder is not a credit by itself:
        same-named objects of different families are often one host, but only
        the doc can say so -- with a kind on its Covers line, or through the
        T-Code <-> program and BOR <-> program links below.
        """
        own = docs.get(area, {}).get(name)
        if own:
            return ("doc", own["path"])
        for path, allowed in covers_of.get(name, ()):
            if allowed is None or area in allowed:
                return ("covers", path)
        return None

    for area in home_areas:
        for name in inv[area]["in_scope"]:
            c = credit(name, area)
            if c:
                how[(area, name)] = c

    def link(area_a, area_b, pairs, label_ab, label_ba, need_mention=True):
        changed = False
        for a, b in pairs:
            ka, kb = (area_a, a), (area_b, b)
            a_cov = how.get(ka) or credit(a, area_a)
            b_cov = how.get(kb) or credit(b, area_b)
            # a pointer doc accounts for the object it is named after, not for
            # the objects linked to it
            if a_cov and a_cov[1] in pointer_paths:
                a_cov = None
            if b_cov and b_cov[1] in pointer_paths:
                b_cov = None
            if (a_cov and kb not in how and b in inv[area_b]["in_scope"]
                    and (not need_mention or names_it(a_cov[1], b))):
                how[kb] = (label_ab, a_cov[1]); changed = True
            if (b_cov and ka not in how and a in inv[area_a]["in_scope"]
                    and (not need_mention or names_it(b_cov[1], a))):
                how[ka] = (label_ba, b_cov[1]); changed = True
        return changed

    for _ in range(3):
        c1 = link("tcodes", "programs", links["tcode_program"], "via T-Code doc", "via program doc")
        c2 = link("bor", "programs", links["bor_program"], "via BOR doc", "via program doc")
        # a DDL source and its entity are one object under two names: no mention needed
        c3 = link("cds", "cds", links["cds_alias"], "via DDL source doc", "via entity-name doc",
                  need_mention=False)
        if not (c1 or c2 or c3):
            break

    all_known: set[str] = set()
    for area in home_areas:
        all_known |= inv[area]["known"]

    # loose includes: where is each one accounted for?
    loose = inv["programs"].get("loose_includes")
    loose_report = None
    if loose is not None:
        mentioned: set[str] = set()
        for text in text_of.values():
            mentioned.update(re.findall(r"[A-Z0-9_/#]{3,}", text))
        kinds = {"doc": 0, "covers": 0, "mention": 0}
        unaccounted = []
        for n in sorted(loose):
            c = credit(n, "programs")
            if c:
                kinds[c[0]] += 1
            elif n in mentioned:
                kinds["mention"] += 1
            else:
                unaccounted.append(n)
        loose_report = {"total": len(loose), "by_kind": kinds, "unaccounted": unaccounted}

    areas = {}
    for area in home_areas:
        a = inv[area]
        in_scope = a["in_scope"]
        covered = {n for n in in_scope if (area, n) in how}
        gaps = sorted(set(in_scope) - covered)
        orphans, misfiled, family_docs = [], [], []
        for stem, info in sorted(docs.get(area, {}).items()):
            if info["family_doc"]:
                family_docs.append(stem)
                continue
            if stem in a["known"]:
                continue
            if stem in all_known:
                misfiled.append(stem)       # a real object, filed under another area
                continue
            if any(n in all_known for n in info["covers"]):
                continue                    # a family doc that declares its members
            orphans.append(stem)
        areas[area] = {
            "families": a["families"],
            "in_scope": len(in_scope),
            "covered": len(covered),
            "by_kind": _count_kinds(how, area),
            # in-scope gaps for which a doc of the same name sits in another area
            "samename_hint": sorted(n for n in gaps if n in by_stem),
            "gaps": gaps,
            "out_of_scope": a["out_of_scope"],
            "named_out": sorted(set(a["named_out"])),
            "loose_includes": loose_report if area == "programs" else None,
            "orphans": orphans,
            "misfiled": misfiled,
            "family_docs": family_docs,
            "includes": len(a.get("includes", ())),
            "docs": len(docs.get(area, {})),
        }
    return {"areas": areas, "how": how, "by_stem": by_stem, "covers_of": covers_of,
            "known": all_known, "docs": docs}


def _count_kinds(how: dict, area: str) -> dict:
    out: dict[str, int] = {}
    for (a, _), (kind, _) in how.items():
        if a == area:
            key = kind if kind in ("doc", "covers") else "link"
            out[key] = out.get(key, 0) + 1
    return out
