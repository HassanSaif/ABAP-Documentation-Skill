#!/usr/bin/env python3
"""
abap-documentation DOCX Renderer -- Phase 5 of the methodology (optional).

For every `.md` file under `docs/`, ensure a parallel `.docx` exists under
`docs_docx/` with the same folder structure. Skips files whose `.docx`
is already newer than the source `.md` (incremental -- only converts what
actually changed).

Relative links between docs are rewritten from `.md` to `.docx`, so the links
inside the DOCX tree point at the DOCX files. Source files are read tolerant of
BOM / UTF-16 / cp1252.

Uses pandoc as the rendering engine. Requires pandoc on PATH.

Usage:
    python render_docx.py [--repo-root .] [--docs docs] [--out docs_docx] [--force]

    --force   Re-render every file regardless of timestamp.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abapdoc_common as common  # noqa: E402

# [text](relative/path.md#anchor) -> .docx ; URLs with a scheme are left alone
_MD_LINK_RE = re.compile(r"(\]\((?![a-zA-Z][a-zA-Z0-9+.\-]*:)[^)\s]*?)\.md((?:#[^)\s]*)?(?:\s+\"[^\"]*\")?\))")


def main() -> int:
    common.safe_stdout()
    ap = argparse.ArgumentParser(description="Render every docs/**/*.md to docs_docx/**/*.docx via pandoc.")
    ap.add_argument("--repo-root", default=".", help="Repo root.")
    ap.add_argument("--docs", default="docs", help="Markdown source directory (relative to repo-root).")
    ap.add_argument("--out", default="docs_docx", help="DOCX output directory (relative to repo-root).")
    ap.add_argument("--force", action="store_true", help="Re-render every file, ignore mtime.")
    args = ap.parse_args()

    if not shutil.which("pandoc"):
        print("ERROR: pandoc not found on PATH. Install from https://pandoc.org/installing.html", file=sys.stderr)
        return 2

    repo_root = Path(args.repo_root).resolve()
    docs_dir = (repo_root / args.docs).resolve()
    out_dir = (repo_root / args.out).resolve()

    if not docs_dir.exists():
        print(f"ERROR: docs dir not found: {docs_dir}", file=sys.stderr)
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)

    n_total = 0
    n_converted = 0
    n_skipped = 0
    failures = []

    for md in sorted(docs_dir.rglob("*.md")):
        if out_dir in md.parents:
            continue
        n_total += 1
        rel = md.relative_to(docs_dir)
        docx = (out_dir / rel).with_suffix(".docx")
        docx.parent.mkdir(parents=True, exist_ok=True)

        if not args.force and docx.exists() and docx.stat().st_mtime >= md.stat().st_mtime:
            n_skipped += 1
            continue

        try:
            text = _MD_LINK_RE.sub(r"\1.docx\2", common.read_text(md))
            subprocess.run(
                ["pandoc", "-f", "gfm", "-t", "docx", "--resource-path", str(md.parent),
                 "-o", str(docx)],
                input=text.encode("utf-8"), check=True, capture_output=True,
            )
            n_converted += 1
            print(f"  OK   {rel}")
        except subprocess.CalledProcessError as e:
            err = e.stderr.decode("utf-8", errors="replace").strip()
            failures.append((rel, err))
            print(f"  FAIL {rel}: {err[:120]}", file=sys.stderr)
        except OSError as e:
            failures.append((rel, str(e)))
            print(f"  FAIL {rel}: {e}", file=sys.stderr)

    print("")
    print(f"Total MD files: {n_total}")
    print(f"Converted:      {n_converted}")
    print(f"Skipped (up-to-date): {n_skipped}")
    print(f"Failed:         {len(failures)}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
