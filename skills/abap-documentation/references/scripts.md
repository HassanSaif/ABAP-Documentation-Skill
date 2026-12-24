# Scripts — commands, options, exit codes, and what each check means

> **Read this when:** a script exits non-zero and the message is not enough; before using `--paths`,
> `--namespace`, `--sicf-handler-namespace` or the config file; when a doc is flagged `hollow` / `partial` / `short` and you need the
> exact rule; before running Phase 5 (DOCX); and before or after editing any script (`selftest.py`).
> Reference file of the `abap-documentation` skill. All scripts are stdlib-only and live in `scripts/`.

Run every script from the repository root, or pass `--repo-root`. `$SKILL_DIR` is the skill folder.

| Script | Phase | Command | Exit codes |
|---|---|---|---|
| `extract.py` | 1 | `python "$SKILL_DIR"/scripts/extract.py [--repo-root .] [--output docs/_index/raw] [--starting-folder /src/] [--strict]` | 0 ok · 1 `--strict` and a file failed to parse · 2 no objects found |
| `render_indices.py` | 1, 4 | `python "$SKILL_DIR"/scripts/render_indices.py [--repo-root .] [--index docs/_index/raw] [--output docs/_index] [--docs docs] [--namespace /ABC/]` | 0 ok · 2 no index |
| `check_template_compliance.py` | 3.5 | `python "$SKILL_DIR"/scripts/check_template_compliance.py [--repo-root .] [--strict] [--paths <doc-or-folder> ...] [--json] [--no-content]` | 0 pass (always 0 without `--strict`) · 1 `--strict` and a failing doc · 2 nothing could be audited |
| `validate.py` | 4 | `python "$SKILL_DIR"/scripts/validate.py [--repo-root .] [--index docs/_index/raw] [--docs docs] [--strict] [--skip-compliance] [--namespace /ABC/] [--sicf-handler-namespace XYZ]` | 0 ok / issues without `--strict` · 1 `--strict` and any issue · 2 index or docs missing |
| `render_docx.py` | 5 | `python "$SKILL_DIR"/scripts/render_docx.py [--repo-root .] [--docs docs] [--out docs_docx] [--force]` | 0 ok · 1 a file failed · 2 no pandoc / no docs |
| `selftest.py` | — | `python "$SKILL_DIR"/scripts/selftest.py [-v]` | 0 all checks pass · 1 a check failed |

`abapdoc_common.py` is the shared module (doc areas, namespaces, layout detection, coverage model,
tolerant file reading). It is imported by the others, not run.

What each one is for:

- `extract.py` — Phase-1 inventory harness. Walks the repository, emits one TSV per object family into
  `docs/_index/raw/`, prints a hidden-alias report (objects whose on-disk name differs from their logical name).
  It also writes `census.tsv` — every object type present in the export, with the number of objects and
  files and its status (`indexed`, `satellite`, `index-only`, `UNCLASSIFIED`) — and names the unclassified
  types in its output. `incl.tsv` carries `included_by`: the objects of the export whose source has an
  `INCLUDE` statement for the include (chained statements and statements inside function groups, classes
  and enhancements are read). `clas.tsv` carries `generated` (`model` for a class the system generated for
  a published CDS view).
- `render_indices.py` — renders the TSVs into navigable `docs/_index/*.md` tables (on-disk name and friendly
  name both visible; `Doc` column on host-family pages). It writes only its own pages: the hand-kept
  `docs/_index/sap_standard.md` (the shared table of SAP-standard lookups, hard rule 2) is never touched.
- `check_template_compliance.py` — the Phase-3.5 gate: 11-section structure and content checks per doc.
- `validate.py` — Phase-4 validator: coverage gaps, orphan docs, broken markdown links, stale pending
  notes, template compliance.
  `--strict` for a closing gate or CI. When docs fail the template check it prints the path of
  `reviewer_agent_prompt.md` inside the installed skill.
- `render_docx.py` — Phase-5 (optional) DOCX renderer. Mirrors `docs/**/*.md` to `docs_docx/**/*.docx` via
  pandoc, incremental by modification time.

## Repository layouts (`extract.py`)

Detected without a flag, in this order: a **single abapGit repo** (`.abapgit.xml` at the root — its
`STARTING_FOLDER` is honoured — or a `src/` folder at the root); **package-per-folder** (`<package>/src/…`,
or a package folder with its own `.abapgit.xml`, or `<package>/` holding the files directly); a **flat
export** (object files directly in the root). The first output line names the layout found. If the sources
sit somewhere else, pass `--starting-folder` or set `"starting_folder"` in the config file. Sub-packages are
sub-folders and are walked recursively; the `package` column is the top-level package folder.

A file that cannot be parsed is reported on stderr, listed in a final warning, and counted in
`summary.tsv` (`parse_errors`): it is a **missing inventory row**. `--strict` turns that into exit 1.

New TSV columns are only ever appended after the existing ones.

## Config file — `docs/_abapdoc.json` (optional)

```json
{
  "namespaces":  ["/ABC/"],
  "sicf_handler_namespaces": ["/XYZ/"],
  "extra_areas": ["aif"],
  "skip_files":  ["FINDINGS_REGISTER.md"],
  "starting_folder": "/src/"
}
```

- `namespaces` — the namespaces in scope besides the defaults **Z and Y**. Same effect as
  `--namespace /ABC/` on `validate.py` / `render_indices.py`. A namespaced object `/ABC/NAME` is filed as
  `#ABC#NAME.md` (abapGit's own convention; a slash cannot be in a file name).
- `sicf_handler_namespaces` — partner / add-on namespaces whose handler classes put a SICF node in scope.
  Same effect as `--sicf-handler-namespace XYZ` on `validate.py`; `render_indices.py` reads it from this file.
- `extra_areas` — further `docs/<area>/` folders whose docs must pass the template check.
- `skip_files` — file names inside area folders that are registers or indexes, not object docs.
- Record why each entry exists in `docs/_methodology.md`.

## Namespaces in scope — one list, two places

Which namespaces are drilled and counted is the user's decision (hard rule 1 in `SKILL.md`). It is recorded
under **"Namespaces in scope"** in `docs/_methodology.md`, and that list is **authoritative**. The scripts do
not read prose; they take the same list from `docs/_abapdoc.json` (`"namespaces"`), or from `--namespace` for
a single run. Add a namespace to both in the same edit. If they differ, `docs/_methodology.md` wins and the
JSON file is corrected. Z and Y are always in scope and need no entry.

| You want | Record in `docs/_methodology.md` | Tell the scripts |
|---|---|---|
| A namespace drilled and counted in every family (`/ABC/` programs, classes, …) | "Namespaces in scope" | `"namespaces": ["/ABC/"]` in `docs/_abapdoc.json`, or `--namespace /ABC/` |
| Only the SICF nodes published on a vendor's handler classes (`/XYZ/CL_…`); the vendor's own objects stay out | the choice, next to the list | `"sicf_handler_namespaces": ["/XYZ/"]`, or `validate.py --sicf-handler-namespace XYZ` (repeatable) |

A namespace under `namespaces` needs no `sicf_handler_namespaces` entry: its handler classes already count.

**Writing a namespace on the command line.** `--namespace` takes `/ABC/` (or a plain name prefix such as
`Z`); `--sicf-handler-namespace` takes `XYZ` or `/XYZ/`. Git Bash on Windows rewrites an argument that begins
with a slash into a file path (`/ABC/` becomes `C:/Program Files/Git/ABC/`); both options undo that, so
either spelling works in any shell. The config file is not affected.

## Doc areas and what feeds them (`validate.py`)

| `docs/<area>/` | Inventory families | In scope |
|---|---|---|
| `tcodes/` | `tran` | custom namespace |
| `programs/` | `prog` (`SUBC` 1, M, S) | custom namespace, or a customer program range that does not begin with Z or Y: `SAPMZ*` `SAPMY*` `SAPDZ*` `SAPDY*` `SAPFZ*` `SAPFY*` `SAPUZ*` `SAPUY*` `SAPLZ*` `SAPLY*` `MP9*`. **Includes (`SUBC = I`) are folded into their parent: counted, never a gap, never an orphan** — unless loose, see below |
| `classes/` | `clas` | custom namespace, not a generated `*_DPC` / `*_MPC` base class, not a generated CDS model class (`generated` column) |
| `function_groups/` | `fugr` | custom namespace |
| `enhancements/` | `enho` + `sxci` (minus migrated twins) + `enhc` + `cmod` | custom namespace |
| `cds/` | `ddls` | custom namespace |
| `odata/` | `iwsv` + `srvb` | custom namespace |
| `sicf/` | `sicf` | alias, or any handler in the chain, in a custom namespace — or a handler in a namespace named with `--sicf-handler-namespace` |
| `forms/` | `sfpf` + `ssfo` + `form` | custom namespace. A form interface (`sfpi`) needs no doc of its own; one written for it is accepted, not an orphan |
| `queries/` | `aqqu` | every serialized query |
| `workflow/` | `smtg` (e-mail templates) | every serialized template |
| `bsp/` | `wapa` | custom namespace |
| `bor/` | `sobj` | custom namespace |

An object is **documented** when a doc named after it exists in its own area folder; when a `**Covers:**`
line names it (for the families the entry's kind words say, or for every family holding that name when it
says none — a document's own name without a kind stays in its own area); or through the T-Code ↔ program
and BOR type ↔ program links, when the crediting document names the linked object and is not a pointer doc
(see `object-families.md` → "Naming and placing a document"). A doc of the same name in another area is
**not** a credit by itself; such gaps are printed with a hint. The report says how each area was covered
(`own doc`, `via Covers`, `via linked host`). **Orphan** = a doc whose name is no inventory object, with no `**Covers:**` line naming
a real object and no `<!-- family-doc: … -->` marker. A doc named after a real object of another family is
accepted and noted. `--strict` fails on any gap, orphan, broken link, stale pending note or non-compliant
doc — and passes on a correctly documented repository.

**Loose includes.** An include is loose when no `INCLUDE` chain leads to it from a program, function group,
class or enhancement of the export: an include that only another loose include includes is loose too.
Typical cases are customer-exit includes (an SAP program includes them), parts of an object that was not
exported, and dead code. A loose include is folded into no parent document, so the validator accounts for
it by itself: `own doc`, `via Covers`, or `named in a document`. One that no document names is listed and
counted as a gap. The check needs the `included_by` column; with an inventory written by an older
`extract.py` the report says "not measured" and nothing is counted.

**Out of scope by name.** Each area prints the objects that are out of scope only because their name is in
no namespace or range in scope (SICF nodes and OData services are left out of this line: standard
activations are expected there). The real name is always taken from inside the file, never from the file
name — but a customer object can still carry a name that looks like SAP's. If a listed object is yours, add
its prefix to `namespaces` in `docs/_abapdoc.json`; a plain prefix such as `XZ` is accepted.

**Pending notes.** A note in the fixed form `` `ZXX_NAME` (document pending) `` — the note directly behind
the backticked name — is stale once that object has a document: it is listed and fails `--strict`. A note
in free wording ("doc pending", "pending drill-down", …) is matched by position — in a table row with the
first object named in the row, else with the nearest object named before it — and listed as *probably
stale*; because that match is a guess, it never fails `--strict`.

**Covers line, kinds.** A kind beside a name limits the credit to that family: in words (`T-Code`,
`program`, `class`, `form`, `Adobe form`, …) or as the abapGit type code (`TRAN`, `PROG`, `CLAS`, `FUGR`,
`ENHO`, `DDLS`, `IWSV`, `SICF`, `SFPF`, `SSFO`, `AQQU`, `WAPA`, `SOBJ`, …). A name in backticks is taken
exactly as written, including an underscore at its end.

**Objects that deserve no document of their own** (generated proxy classes, trivial wrappers, a Gateway
SICF node whose whole story is in its service's doc): name them on the `**Covers:**` line of the host they
belong to, or of one catalogue document (`**Tier:** Catalogue`). That is how an "index-only" member of a host
family is accounted for; leaving it unlisted keeps it a gap, which is the honest state until someone has
decided where it belongs.

Links: relative links are resolved against the file system; `%20` is decoded; links inside code spans and
fenced blocks are ignored; `http:`, `mailto:` and other schemes are skipped.

## The compliance gate (`check_template_compliance.py`)

| Result | Meaning | Fails `--strict` |
|---|---|---|
| `compliant` | all 11 headers, in order, every content check passes | no |
| `intentional` | carries an explicit **tier marker** and does not have the 11 sections (a pointer, stub, delta or catalogue doc) — not checked further | no |
| `partial` | one or more of the 11 numbered headers missing | yes |
| `hollow` | headers present, a content check failed | yes |
| `short` | under 30 lines and **no** tier marker | yes |

**Tier markers** — the only two forms recognised, in the first 20 or last 15 lines, case-insensitive:

```markdown
*Doc version: v1 (Thin — pointer to ZXX_TARGET) — <date>*
**Tier:** Stub
```

with the tier one of `Delta`, `Thin`, `Stub` (also `pointer stub`), `Index-only`, `Catalogue`; a
`<!-- family-doc: <reason> -->` comment counts as `Catalogue`. The tier word in running prose is not a
marker ("Delta loads from the branch system" marks nothing). The marker waives the 11-section
*structure*, not the content checks: a doc that declares a tier and still has all 11 headers — "(thin
parameter transaction, all 11 sections)" — is checked like any other doc and reported as compliant or
hollow; only H7 is waived for it.

| Check | Fails when |
|---|---|
| H1 | a section body has under 40 meaningful characters and is not `Not applicable — <reason>`; or the section **is** a bare "Not applicable" with no reason. A section counts as "Not applicable" only when it *opens* with those words and says little else (under 300 characters) — the words inside a bullet or sentence of a section with other content ("- **CDS:** not applicable.") are ordinary content. Anything after the statement is a reason: after a dash, colon or comma, "at form level — …", or in the next sentence; only filler ("for this object") is not |
| H2 | a template placeholder is left in the doc; or `TODO` / `TBD` / `{{placeholder}}` appears as unquoted prose (inside a code span or fence they are quotes of the source and are fine; `TBD` inside a longer word such as a table name is not a match) |
| H3 | the object name (the file stem) does not appear in the doc |
| H4 | section 4 has neither a line reference (`line 30`, `ll.30-42`, a range in parentheses `(120–164)`, `file.abap:120`) nor any ABAP token |
| H5 | the same section-4 body appears in two or more docs — **across all area folders**, also against docs outside a `--paths` selection |
| H6 | a section talks about the section instead of the object ("to be documented", "this section describes…"), or only restates its title |
| H7 | six or more of the 11 sections are "Not applicable", or section 1, 3 or 4 is — such a doc is a Thin or Stub doc and must carry the tier marker instead |
| H8 | the 11 headers are not in ascending order |

`--paths`: files or folders (folders recurse). A relative path is tried against the current directory,
then against the repo root. A path that does not exist, a file that is not directly inside an audited
`docs/<area>/` folder, or a run that audits zero docs exits **2** — a gate that checked nothing is not a
pass. The same applies to `--strict` on a tree with no object docs.

## Phase 5 — DOCX rendering (`render_docx.py`), details

If the project hands off `.docx` files to non-technical stakeholders (PMs, business analysts, auditors who don't read GitHub), render every markdown file to a parallel DOCX tree via pandoc:

```bash
python "$SKILL_DIR"/scripts/render_docx.py --repo-root . --docs docs --out docs_docx
```

- Mirrors the `docs/` folder structure into `docs_docx/` (`.md` → `.docx`).
- Incremental — skips files whose `.docx` is already newer than the source `.md`.
- Relative links between docs are rewritten from `.md` to `.docx`, so links work inside the DOCX tree.
- `--force` re-renders everything.
- Requires `pandoc` on PATH. Install from https://pandoc.org/installing.html. Tested with pandoc 3.9+ on Windows/macOS/Linux.

When to run Phase 5:
- After every per-object doc is written or modified (incremental mode handles this — re-run cheaply).
- Before any handoff to non-technical reviewers.
- After bulk methodology edits (`_methodology.md`, area READMEs) so the DOCX tree stays in sync.

When **not** to run Phase 5:
- During the per-object drill-down phase itself — wait until docs stabilise, then bulk-render at the end.
- If the project lives entirely in GitHub / GitLab and stakeholders read the rendered markdown directly. DOCX is dead weight in that case.

Whether the DOCX tree is versioned is the user's decision: keeping it beside the markdown tree suits deliverables whose non-technical reviewers open `.docx` without pandoc; `docs_docx/` belongs in `.gitignore` only if every consumer can render on demand. Propose the commit; commit either tree only after the user's explicit OK (hard rule 9).

## Self-test (`selftest.py`)

`python "$SKILL_DIR"/scripts/selftest.py` builds a small synthetic repository in a temporary folder (all
three layouts plus a custom `STARTING_FOLDER`), runs every script against it and asserts the behaviour
described on this page — one line per check, then `N passed, M failed`. It needs no network, writes
nothing outside the temp folder and removes it. **Run it after any edit to a script, and do not use the
scripts on a repository while a check fails.** `-v` prints the output of failing commands.

## Encoding

Docs are read as UTF-8 (with or without BOM), UTF-16 (what Windows PowerShell 5 redirection writes) or
cp1252 — also a UTF-8 file with stray cp1252 bytes, such as a pasted 0x97 dash. Output is safe for any character when piped. Index pages are written as UTF-8 with LF line ends.
