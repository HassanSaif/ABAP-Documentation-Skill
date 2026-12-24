# Changelog

## 1.3.0 — 2026-12-24 — loose includes, customer name ranges, pending notes, worker sessions

Plugin `abap-docs` 1.3.0: `abap-documentation` 2.5.0, `abap-document-object` 2.2.1, `abap-module-index` 1.9.1.

Additions to scope detection, the coverage checks and the rules for parallel work. No command, flag, config key, TSV column, workbook
sheet or sheet column was renamed or removed; two TSV columns and one TSV file are new.

### abap-documentation 2.5.0, abap-document-object 2.2.1

**Scripts**

- **Customer objects whose name does not begin with Z or Y.** The real name was always read from inside the
  file; scope was then decided on the Z / Y prefix alone. Programs in the customer ranges for module pools
  (`SAPMZ*`, `SAPMY*`, `SAPDZ*`, `SAPDY*`, `SAPFZ*`, `SAPFY*`, `SAPUZ*`, `SAPUY*`, `SAPLZ*`, `SAPLY*`) and
  the infotype range `MP9*` are now in scope. Every area prints an **"out of scope by name"** line with the
  objects left out because of their name, so that nothing is dropped silently, and `namespaces` /
  `--namespace` accept a plain name prefix besides `/ABC/`.
- **Loose includes.** `extract.py` records in `incl.tsv` (`included_by`) which objects include an include;
  chained `INCLUDE: a, b.` statements and statements inside function groups, classes and enhancements are
  read. An include that no chain reaches from a host has no parent document: `validate.py` reports how each
  is accounted for and counts the ones no document names as gaps. An inventory from an older `extract.py`
  is reported as "not measured".
- **Object-type census.** `extract.py` writes `census.tsv` (page `object_types.md`): every object type in
  the export, its number of objects and files, and whether it is indexed, a satellite, index-only or
  unclassified. Unclassified types are named in the output.
- **Generated CDS model classes** are flagged (`clas.tsv`, column `generated`) and out of scope, like
  generated DPC / MPC base classes.
- **Covers line.** A name in backticks is taken as written, so a name ending in an underscore is credited.
  abapGit type codes (`SFPF`, `PROG`, `TRAN`, …) are kind words: `SFPF ZX` credits the form ZX when a
  program has the same name.
- **Pending notes.** `validate.py` reports every "document pending" note that stands beside an object which
  has a document by now, and `--strict` fails on them.
- The `programs` line no longer counts folded includes as out of scope.
- `render_indices.py` no longer fails on Windows when the index pages are written to another drive than
  the docs.

**Skill text**

- Tree walk on a repository without documents; order of the trees; an object reached by several trees; a
  tree larger than one batch (chain of parts).
- The dispatch rules bind separate worker sessions as well as sub-agents. Workers that run at the same time
  write only their own files and report the links; the parent adds them.
- Reconciling the plan with the inventory, before the first drill and before closing.
- Where the object types without an inventory of their own are documented (transaction and screen variants,
  dialog modules, transformations, change document and number range objects, and others).
- `docs/` beside the source folder: which paths to pass.
- A fixed wording for pending notes.
- Three checks before a document claims that a condition never matches; and, for OData updates, the HTTP
  method to establish before reporting that unsent fields are cleared.

### abap-module-index 1.9.1

- `init` writes the config where `--config` says; the option used to be ignored by this one command.

## 1.2.0 — 2026-12-24 — script fixes, self-tests, module-index 1.9

Plugin `abap-docs` 1.2.0: `abap-documentation` 2.4.0, `abap-document-object` 2.2.0, `abap-module-index` 1.9.0.

Every script now has a self-test (`scripts/selftest.py` in `abap-documentation` and in `abap-module-index`) that
builds a synthetic repository in a temporary folder, needs no network and leaves nothing behind. No command,
flag, config key, TSV column, workbook sheet or sheet column was renamed or removed.

### abap-documentation 2.4.0, abap-document-object 2.2.0

#### Added
- `scripts/selftest.py`: builds a synthetic repository in a temp folder, runs every script and reports pass/fail.
  Run it after any script edit.
- `scripts/abapdoc_common.py`: one shared module for doc areas, namespaces, layout detection, tolerant file
  reading and the coverage model.
- `references/` folder (object families, RAP applications, SICF / transactions / maintenance objects, defect
  patterns, anti-patterns, scripts). `SKILL.md` loads these on demand and is much shorter.
- Repository layouts: single abapGit repo (`.abapgit.xml` / `src/` at the root) and flat exports, besides
  package-per-folder. `extract.py --starting-folder`, `--strict`.
- `**Covers:**` line: a document declares the other objects it accounts for; `validate.py` and the index pages
  credit them. T-Code and program, and BOR type and program, count as one host when the document names both.
- Doc areas `forms/`, `queries/`, `workflow/`, `bsp/`, `bor/` in every script.
- `docs/_abapdoc.json` (optional): `namespaces`, `sicf_handler_namespaces`, `extra_areas`, `skip_files`,
  `starting_folder`. `--namespace` on `validate.py` and `render_indices.py`.
- Index pages: one page per inventory TSV, a `Doc` column on host-family pages, figures computed from the
  repository being rendered.
- Compliance gate: explicit tier markers (footer or `**Tier:**` line), checks H7 (overuse of "Not applicable")
  and H8 (section order), exit code 2 when nothing could be audited.
- `abap-document-object`: step 4b runs the compliance gate on the document just written; area table for all
  host families.

#### Changed
- "Namespaces in scope" in `docs/_methodology.md` stays authoritative; `docs/_abapdoc.json` is the copy the
  scripts read. Y is a customer namespace in every family.
- `validate.py --sicf-handler-namespace` now also reads `sicf_handler_namespaces` from `docs/_abapdoc.json`,
  checks the whole handler chain, and prints the namespaces in use.
- `validate.py`: four reports (coverage, orphans, links, template compliance); `--strict` passes on a correctly
  documented repository; includes are counted but never gaps.
- A tier word in running prose no longer exempts a document from the template check; a short document without
  a tier marker fails `--strict`.
- New TSV columns (transaction target, RFC flag, CDS entity name, maintenance-object details and others) are
  appended; existing columns and flags are unchanged.
- The End-User Story (section 1) states business value first; the example document follows it.
- `reviewer_agent_prompt.md`: dispatched only on exit 1; carries the hard rules block; correct script path.

#### Fixed
- RFC flag is read from the function group's XML; it was never set before.
- `--paths` naming a missing file no longer passes the gate.
- Scripts no longer crash on UTF-16 or cp1252 documents or on non-Latin file names when output is piped.
- Enhancement, SEGW, transaction, program-title and maintenance-object fields use the names abapGit writes.
- `--namespace /ABC/` works from Git Bash on Windows.
- Duplicate section-4 detection works across all area folders.
- `TBD` inside a table name and quoted `{{placeholders}}` are no longer flagged as template residue.
- An unescaped host variable named like a column is described as obsolete syntax, not as an always-true
  predicate.

### abap-module-index 1.9.0

#### Added
- Workbook: a `Dashboard` sheet computed from the other sheets, a `Not Indexed` sheet for objects whose
  file type the knowledge base does not model, and a `Build` sheet carrying the build id and skill version.
- "Who calls it": code SAP starts through configuration is labelled by what starts it (BAdI
  implementation, HR infotype class, workflow class or agent rule, RAP query provider, generated
  table-maintenance dialog, BTE, infotype module pool, payment-medium / correspondence / validation-exit
  program) and T-Codes by kind (SM30/SM34 maintenance, SAP Query, standard report). "No entry point" is
  left for the units with no known caller.
- New edges: a CDS extension to the view it extends, a custom entity to its query class, an Adobe form
  to its interface and the interface to its parameter types, a maintenance object to its function
  group, ABAP inside form-interface XML, `PERFORM f(p)`, and includes named in generated code.
- `exclusions` (label and mandatory reason; pattern, names or names file) and `third_party.keep_names`.
  Excluded by decision is an accounted state on the Objects sheet, not a gap.
- Rule R7C, `tuning.content_corroboration` (off by default): a module named by a naming, family, anchor
  or entry rule and confirmed by the unit's own data becomes HIGH.
- HR master data written through the infotype API counts as a write to its `PAnnnn` table; generated
  customer-infotype objects are custom code.
- Namespaces: `#ns#name` files are read as `/NS/NAME`; `naming.custom_namespaces` marks a namespace as
  custom code, `init` proposes it, and a gate names any namespace nobody classified.
- OO transactions are linked to the class they start.
- `packages.map`: `null` means not decided, `[]` means decided with no module meaning. `init` writes
  `null`; `discover --adopt` never touches a decided package.
- Every render has a build id and keeps its own baseline; `overrides --ingest` compares a returned
  workbook with the build it came from (`--legacy-baseline` for a workbook without an id).
- Matrix column `ruled_out_named`.
- The manual spot-check is on record: verdicts survive re-runs, and the workbook, appendix and
  validation report state the outcome, including "NOT PERFORMED".
- Gates: every object file is of a type the index models; every namespace is classified; an empty
  package mapping is a recorded decision; manual spot-check done and within its acceptance levels.
- `modindex.py --version`, and `scripts/selftest.py` (a synthetic estate; run it after any change to
  the scripts or the knowledge file).
- Knowledge: more standard-name wrappers, the `@TECHNICAL` token, `std_call_prefixes_any_suffix`,
  `std_call_prefixes_code_only`, `std_name_wrapper_stop`, `sap_namespaces`.
- `traps.md`: a symptom index, and traps 21i and 31-50.

#### Changed
- Table writes (R10): `MODIFY t`, `DELETE t` and `INSERT t.` count only when `t` is not declared as data
  in the object or its includes, or a `TABLES t` statement exists; `INSERT wa INTO TABLE itab` is not a
  write. The `tables:` evidence is unchanged: every standard table the code references.
- Standard-name wrappers (R9): in a custom name, a segment must have the shape of a transaction code
  (`F4`, `MD5`, `CO2` are words). The FI report pattern no longer matches `RFID...`.
- Standard calls: for a function-module-shaped name a two-letter prefix needs a digit or separator next
  (`MESSAGE_TEXT_BUILD` is nothing); transaction- and program-shaped targets match by prefix.
- `MAINT`, `MNT` and the keyword `MAINTENANCE` no longer mean Plant Maintenance by default.
- `primary_module`: the first module of a multi-module wrapper entry wins a tie.
- Sub-packages: under `FOLDER_LOGIC=FULL` the innermost folder is the package.
- Objects sheet: a unit root shows the unit's own confidence, a member the unit's capped at MEDIUM.
- `modindex.py validate` exits 1 on any FAIL; a held-out source that is configured but unreadable is a
  FAIL, not "not configured".
- Step fingerprints cover more inputs and the order the steps ran in; documented restart points are the
  ones the tool accepts (`--from graph` after an exclusions change).
- Site-specific knowledge goes in the site config's `knowledge` block; the shipped file changes only as
  a skill change.

#### Fixed
- Ingest no longer records rule changes made during a review as reviewer corrections.
- "A ruled-out module never silences a unit" reads a structured column and can no longer pass while a
  unit has no tick; the framework-noise gate tests the objects an evidence clause cites, not the text.
- A package nobody decided no longer counts as mapped.
- A called function module that a function group in the tree defines is typed `FUNC`, not reported as
  missing code.
- A T-Code named after its own program is no longer labelled "parameterised - no custom code".
- A namespaced enhancement anchor (`/IWPGW/`, `/IWWRK/`) is no longer read as a Plant Maintenance call.
- Before the first full run the discovery report says "Not computed yet" instead of "None".
- XML entities in short texts are decoded; comment stripping respects string literals; `edges_raw.csv`
  is deterministic; config backups go to the work folder.

## 1.1.0 — 2026-11-23 — generic, publishable release

Plugin `abap-docs` 1.1.0: `abap-documentation` 2.3.1, `abap-document-object` 2.1.1, `abap-module-index` 1.8.1.

### Added
- MIT `LICENSE` (and `"license": "MIT"` in `plugin.json`) — required for the Claude plugin directory.
- Plugin icon `.claude-plugin/icon.png`.

### Changed
- All three skills are now fully generic. Removed from comments, docstrings and reference docs:
  - counts and measurements taken from the original client estates (object, unit and edge counts, and signal-accuracy percentages, which are now a ranking plus "measure with `measure_signals.py`")
  - internal fix history and dates
  - client-flavoured object names, entity codes, folders, and industry or country hints
  Every rule keeps its generic rationale.
- `render_indices.py`: the SXCI index note no longer prints one estate's counts; it states the general dedup formula.
- `validate.py`: a comment that contradicted the code on subroutine-pool scope now matches the code.
- No code behaviour changed. This was verified by an AST comparison and by identical output on a sample repo.

## 1.0.0 — 2026-11-22 — first shared release

Plugin `abap-docs` 1.0.0, containing `abap-documentation` 2.3.0, `abap-document-object` 2.1.0 and `abap-module-index` 1.8.0.

### Added
- **Drill-down hard rules** — a binding MUST / MUST NOT block at the top of `abap-documentation` and
  `abap-document-object`. It covers custom-namespace-only drilling with no depth limit, web lookup of SAP-standard
  objects folded into the calling doc, no claim without a `file:line` source, modules decided from evidence,
  read-only outside `docs/`, no overwriting docs, and no commit/push without approval.
- `docs/_index/sap_standard.md` — a shared, per-repo table of SAP-standard lookups.
- Sub-agent dispatch rule 11: every dispatch prompt carries the hard rules verbatim.
- `abap-module-index`: a non-negotiable that the module list is guidance, never a boundary.
- `module-vocab.md`: explicit "open list" note.
- `validate.py --sicf-handler-namespace NS` (repeatable) for partner-namespace SICF handlers.
- Plugin + marketplace manifests, copy installers (`tools/install.ps1`, `tools/install.sh`), and
  `tools/package_skills.py` (claude.ai upload validation + zips).

### Changed
- Partner namespaces `/DBE/` and `/DBME/` are no longer hard-wired into `validate.py`. Pass
  `--sicf-handler-namespace DBE --sicf-handler-namespace DBME` to get the previous behaviour.
- `render_indices.py`: the TOBJ index banner no longer prints one client repository's counts and file names.
- "Commit per family / push when complete" became "propose the commit, wait for approval".
- Tree walks follow every *custom* callee (Z / Y / in-scope partner namespace), not just `Z*`.
- Frontmatter: `version` moved under `metadata`, and angle brackets were removed from descriptions (claude.ai upload rules).
  The `abap-module-index` description was shortened to fit within 1024 characters.
- Client object names in code comments were replaced with neutral placeholders (`ZXX_…`).
- Script paths printed by `validate.py` resolve relative to the installed skill instead of `~/.claude/skills`.

### Removed
- `.bak` snapshots and `__pycache__` from the shipped skills.
