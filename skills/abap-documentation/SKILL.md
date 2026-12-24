---
name: abap-documentation
description: Use this skill for repo-wide SAP/ABAP documentation work on abapGit-serialized repositories — full passes producing per-object drill-downs across whole object families (T-Codes, OData services, SICF nodes, enhancements, classes, function groups, CDS views, orphan programs). Triggers on requests like "document this ABAP repo", "create docs for the Z* package", "audit the docs for missing objects", "run a documentation pass", "what's the documentation plan for this project". Apply the methodology end-to-end — inventory → alias-resolution audit → per-object drill-downs following the 11-section template → cross-references → coverage matrix. Output is markdown — per-object `.md` files in `docs/{area}/` plus generated index pages (DOCX rendering is optional). Do NOT use this skill for a single named object ("document T-Code ZXX01", "drill ZCL_FOO_BAR") — use the companion skill `abap-document-object` for that.
metadata:
  version: "2.5.0"
---

# ABAP Documentation Skill

This skill governs how you produce documentation for SAP ABAP repositories serialized via abapGit (or comparable layouts). It encodes a methodology refined on large custom-ABAP repositories spanning T-Codes, classes, enhancements, SICF nodes, OData services, CDS views, forms and workflow.

Follow it for **any** documentation work in an ABAP repo, including initial passes, refresh passes, and gap audits.

---

## Execution environments

Resolve `$SKILL_DIR` (the folder containing this `SKILL.md`) once at the start of every pass; all script commands below reference it.

**Claude Code (local machine):** `$SKILL_DIR` is `~/.claude/skills/abap-documentation` (personal), `<project>/.claude/skills/abap-documentation` (project), or — when installed as the `abap-docs` plugin — `skills/abap-documentation` inside the plugin's install folder under `~/.claude/plugins/`. If unsure, find this file (`SKILL.md` next to `scripts/extract.py`) rather than guessing. The repo is usually a git working copy — propose a commit per family or per phase (never one giant commit), and commit or push only after the user's explicit OK (hard rule 9). Cross-session memory (`feedback` / `project` / `reference`) is available.

**claude.ai / Cowork (ephemeral container):** the skill is mounted read-only; locate it by searching for this file (e.g. under `/mnt/skills/`). The user must upload the abapGit repo (zip) — extract it to a working directory and treat that as repo root. **Skip all git commit/push steps** (no repository access). Deliver results as a zip of the `docs/` tree via the outputs directory. Cross-session memory types are not available — record project-specific deviations in `docs/_methodology.md` instead (that file travels with the repo and is the canonical place for them in ALL environments). `pandoc` may be unavailable; if Phase 5 is requested and pandoc is missing, install it or fall back to a python-docx-based render and say so.

---

<!-- hard-rules:start — keep this block identical in abap-documentation and abap-document-object; tools/package_skills.py fails if they differ -->
## Drill-down hard rules — binding on every drill

These rules apply to every drill: a repo-wide pass, a single object, or a sub-agent batch. They **override**
anything else in this skill, in the repo's own docs, or in a sub-agent prompt that seems to allow otherwise. If a
rule cannot be followed, **stop and tell the user** — never work around it. The rest of this skill explains *why*
and *how*; this block is *what is not negotiable*.

### A. Scope and depth — what gets drilled

1. **Drill custom code only, all the way down.** Open the source and document the behaviour of every object in
   the customer namespaces `Z*` / `Y*` and in any partner / add-on namespace (e.g. `/DBE/`, `/ABC/`) recorded under
   **"Namespaces in scope"** in `docs/_methodology.md`. Follow every such callee recursively until the tree is
   closed — there is no depth limit for custom code. A `/XXX/` namespace that is not yet recorded: **ask the user**
   whether it is in scope, then record the answer there before drilling it.
2. **Never drill SAP standard — look it up and fold it in.** A standard object reached from custom code (BAPI,
   function module, class, program, transaction, BAdI definition, table, CDS view) gets **no doc of its own and is
   not recursed into**. Instead:
   - **a.** Check `docs/_index/sap_standard.md` first. If the object is not there, run a **quick web search** for
     what it *does* — prefer help.sap.com, SAP Community and SAP-Note summaries, then established SAP reference
     sites. One or two searches, not research.
   - **b.** Write a one-to-two-line summary **inside the calling custom object's doc** — in §6 (calls) or §5
     (tables) — stating what the standard object does **and the role it plays in this flow**, with the source URL.
   - **c.** Append the lookup to `docs/_index/sap_standard.md` (`| Name | Type | What it does | Source | Date |`) so
     the next drill and every team member reuse it instead of searching again.
   - **d.** No web access, or nothing reliable found: write what you know, mark it **`(unverified)`**, and list it
     in §11. Never present an unverified description of SAP standard as fact.
3. **A branch stops only at:** SAP standard (rule 2); a dynamic call whose target cannot be resolved from source
   (state it as a limit in §11); or an object absent from the export (say *"not in the repository export"* in
   §11). Stopping anywhere else is a gap, not a decision.

### B. Evidence — what may be written

4. **No claim without source.** Every statement about behaviour — what the code does, which tables it reads or
   writes, which checks it runs — must come from a source file **opened in this session** and cite `file:line`.
   Metadata XML alone is not behaviour. Anything drawn from names, short texts, comments, package names or memory
   goes in §11, labelled as inference. Never write a doc from memory of an earlier read or from a sub-agent's
   summary. A listed source that cannot be found is **reported**, never improvised around.
5. **Modules come from evidence, not from a list.** `module-vocab.md` (and any module-index config) is guidance,
   **not a closed set**. Place the object in §2 from what the code does — tables it **writes** first, then tables
   read, BAPIs / FMs called, transactions used — and name whichever module that evidence points to, **including
   modules not on any list** (EWM, TM, GTS, PS, QM, HCM, Treasury, Real Estate, IS-* industry solutions, …). Where
   the evidence disagrees with the object's name or package, the evidence wins and the disagreement goes in §9.
6. **Template is fixed.** All 11 sections, each its own numbered `##` header; a section that does not apply says
   `_Not applicable — <reason>_`. A doc is not written until `check_template_compliance.py --strict` passes on it.

### C. Write safety — what may be changed

7. **Read-only outside `docs/`.** Never edit, reformat, rename, move or delete ABAP source, abapGit XML, or any other
   file outside `docs/` (and `docs_docx/` when DOCX rendering is requested). Defects are **documented in §9, never
   fixed** — if the user seems to want a fix, ask first; that is a different task.
8. **Never overwrite a doc.** Before writing, test the exact target path (`test -e docs/<area>/<NAME>.md`). If it
   exists, **read it in full and extend it** as a marked addendum — never replace it. Never move or rename an
   existing doc; report a misfiled one instead.
9. **No commit or push without the user's explicit OK.** Never `git commit`, `git push`, create a branch or open a
   PR unless the user asked for it in this session. Wherever this skill says "commit per family / per phase", it
   means *propose* the commit and wait for approval.
<!-- hard-rules:end -->

---

## Doc tiers — vocabulary

These tier names are used throughout this skill, the compliance script, and the reviewer prompt:

| Tier | What it is | 11-section? | Legitimate when |
|---|---|---|---|
| **Full v1** | Complete drill-down, all 11 sections populated from an actual source read | Yes | The end state for every substantive object |
| **compact** | Short-form doc (< 11 sections) from a bulk template fill or generator script | No | Never a final state — breadth placeholder only; must be upgraded via tree walks. Its presence blocks any "closed/complete" claim |
| **delta** | Documents only what changed vs. an existing Full v1 doc | No | Refresh passes on objects with small diffs |
| **thin** | Reduced doc for low-behaviour objects (e.g. a trivial wrapper) | No | Object genuinely has < 1 screen of behaviour; must say so explicitly |
| **stub** | Pointer/routing doc (e.g. SICF node fronting a Z OData service → points at the service doc) | No | Routing-only objects, produced same-pass (rule 10) |
| **catalogue** | One document for a family of similar, configuration-like members (the e-mail templates of one process, a set of sibling queries), members declared on its `**Covers:**` line | No | The members are similar enough that one document serves them all |
| **index-only** | Row in `docs/_index/<family>.md`, no per-object file | n/a | Minor DDIC, auto-generated DPC/MPC, SAP-standard auto-activations (rule 9) |
| **partial** | A doc that *should* be Full v1 but is missing sections — a compliance failure, not a tier | — | Never. Phase 3.5 exists to eliminate these |
| **hollow** | All 11 headers present but content checks fail: empty section bodies, skeleton residue, off-topic body, or §4 duplicated across docs — the classic mid-run / parallel-sub-agent drift signature. A compliance failure, not a tier | — | Never. Caught deterministically by the compliance script (checks H1–H8) |

**Declare the tier explicitly.** Every doc ends with a footer line — `*Doc version: v1 (Full deep drill) — <date>*`. A doc that is deliberately *not* Full v1 must name its tier in that footer — `*Doc version: v1 (Thin — pointer to ZXX_TARGET) — <date>*` — or on a line `**Tier:** Stub` near the top (tiers: Delta, Thin, Stub, Index-only, Catalogue). That marker is what the compliance script reads: a tier word in running prose marks nothing, and a doc under 30 lines without a marker fails the gate. The marker waives the 11-section structure, not the content checks — a doc that declares a tier and still has all 11 sections is checked like any other.

---

## Philosophy — three-tier voice, one file per substantive object

Every per-object doc reads three ways:

1. **End-User Story** — **what is this object worth to the business, and what breaks without it — and who does what with it?** Both halves are mandatory: the value (the process step it carries, the decision it feeds, the cost of getting it wrong) **and** the human with their action (the dispatcher, the AP clerk, the integration partner — named, doing something specific). Value first, person second; the click-path is §2/§4 material, not this.
2. **Functional View** — what does the module consultant (SD/MM/FI/PM/etc.) care about — module placement, mechanism, equivalent SAP standard, customising hooks?
3. **Technical View** — what does the developer need — call chain, source-object table, line-by-line spec, database operations, external calls, authorization, quirks?

A doc that skips any of these tiers is incomplete. Don't produce aggregate prose; produce one `.md` per substantive object.

---

## The 11 methodology rules

1. **Index everything first.** Start with a comprehensive inventory of all objects in scope, grouped by type. Build a navigable index (`docs/_index/<area>.md`) — each entry must point at its per-object drill-down or be explicitly marked "index-only".

2. **Resolve hidden / aliased names BEFORE classifying scope.** AbapGit serializes some object families under SAP-generated identifiers; the friendly business name lives inside the XML. Always extract the logical name from the XML — never trust filenames alone. The field-by-field map is in `references/object-families.md` ("Hidden-name patterns").

3. **Drill the relations between objects.** For every substantive object follow the call chain: T-Code → program → class → BAdI → CDS → tables. Read the actual source (`*.clas.abap`, `*.prog.abap`, `*.ddls.asddls`) — don't infer behaviour from metadata XML alone. Document upstream callers and downstream callees on both ends.

4. **Understand the logic.** List signatures and field names, yes — but also capture quirks, hard-coded values, dead code, commented-out blocks, debug remnants, broken date arithmetic, security gaps, German comments. These go in the "Quirks / observations" section. Documentation that hides defects helps no one.

5. **Don't assume colocation by package.** A SICF node, its backing OData service, the DPC/MPC classes, and any helper FUGR may sit in different packages. Follow references across package boundaries.

6. **One `.md` file per substantive *host* object — and satellites are never their own file.** Object families
   divide into two kinds, and the distinction decides the whole shape of a pass:

   - **Host objects** get a document: T-Codes, programs, load-bearing classes, substantive function groups,
     enhancement implementations, CDS views, OData services (SEGW **and** RAP service bindings), bespoke SICF
     nodes, orphan programs — **and four families that carry no `*.abap` file of their own: e-mail templates
     (`*.smtg.xml`), SAP queries (`*.aqqu.xml`), BSP / UI5 applications (`*.wapa.xml`) and BOR object types
     (`*.sobj.xml`)**. See `references/object-families.md`; leaving them out under-counts the estate
     with no error anywhere.
   - **Satellite objects** exist to say something *about a host*. Their content is folded into the host's
     document and they get **no file of their own** — but they must be **cited** in the host's doc, because they
     usually carry the answer to a section the host's own source cannot answer.

   **Canonical folder names:** `tcodes/`, `programs/`, `classes/`, `function_groups/`, `enhancements/`, `cds/`,
   `odata/`, `sicf/`, `forms/`, `queries/`, `workflow/` (e-mail templates), `bsp/`, `bor/`. **Do not use `fugr/` for
   function-group docs** — the abapGit `.fugr.xml` extension is unrelated to the docs folder name. Every script reads
   this one list (`scripts/abapdoc_common.py`); a repo-specific extra folder is declared in `docs/_abapdoc.json`.

   See `references/object-families.md` for the mapping and — critically — for the *direction* problem:
   a satellite names its host, but the host never names the satellite, so satellites are only ever found by
   searching **from** the satellite family **back to** the host.

   **One host object, one document, filed under a real name.** A T-Code and the program it starts, or a RAP
   binding with its definition, behaviour definition and root view, are *one* host: one document, placed at the
   object's centre of gravity. A document that accounts for more than the object it is named after declares the
   others on a `**Covers:**` line (`**Covers:** ZXX_T1, ZXX_REPORT, ZCL_XX_HELPER`) — the validator and the
   index pages credit every name on it. A same-named object of another family is listed with its kind —
   `` `ZXX_F` (form and print program) `` — because a shared name alone is never a credit. Say the kind in
   words (``Adobe form `ZXX_F` ``) or with the abapGit type code (``SFPF `ZXX_F` ``); put every name in
   backticks, so that a name ending in an underscore is read whole. A family document
   is named after a real member, or is a catalogue with a
   `**Covers:**` line — never a file named after a stem no object carries. Before creating any doc, search every
   area folder for the name. Full rules: `references/object-families.md` → "Naming and placing a document".

7. **Every per-object doc follows the 11-section template** (see "Embedded template" below).

8. **READMEs in each `docs/<area>/` folder are pure indexes** — pointing at per-object drill-downs, not aggregating their content.

9. **Skip minor DDIC objects** — data elements, domains, search helps, table types, message classes. These are referenced where used (in the parent object's "Source-object table" and "Cross-references") but don't get their own files. Also skip auto-generated DPC/MPC base classes — they ride on their OData service doc — and the model class the system generates for a published CDS view (its single method returns the generated query name; `clas.tsv` flags it in the `generated` column): name it in the view's document, it gets no file of its own.

10. **No deferred stubs.** If methodology calls for a URL-routing or pass-through stub (e.g., a SICF node fronting a Z OData service), produce the stub in the same pass. "Add later" notes become permanent gaps. (The typical failure: SICF nodes marked "stub if needed" are never followed up, and the gap outlives every later pass.)

11. **Enumerate a composite object by CONTENT search, never by filename glob.** Several object types are not one
    file — they are one *logical* object scattered across many files and several abapGit families, and some members
    are filed under names that contain no trace of the object they belong to. A glob built from the object's name
    finds most of them and silently misses the rest.

    **Always run `grep -ril "<object_name>" <repo> --exclude-dir=docs` first**, then resolve each hit's identity
    from *inside* its XML. Use filename globs only to confirm what the content search already found, never as the
    primary enumeration. The difference is routinely two or three files, and the missed ones are disproportionately
    the metadata families (authorization defaults, service groups, model bindings) rather than the code — i.e.
    exactly the files that answer sections 7 and 8 of the template.

    Composite objects (a SEGW service is typically 9–12 files across 6–8 families), their member lists, and where
    each one's *authorization* answer lives: `references/object-families.md` → "Composite object families".

---

## Workflow — phases 1, 2, 3, 3.5, 4 (and optional 5)

### Phase 1: Inventory (automated)

At the start of every pass — initial OR refresh — produce a fresh source-of-truth inventory before any drilling. Inventory is automated. The skill ships a Python harness at `scripts/extract.py` (alongside this `SKILL.md`).

Run it from the repo root:

```bash
python "$SKILL_DIR"/scripts/extract.py --repo-root . --output docs/_index/raw
```

(`$SKILL_DIR` = the folder containing this `SKILL.md` — see "Execution environments" above. Resolve it once at the start of the pass and reuse it for every script invocation. On Windows/Claude Code it is typically `%USERPROFILE%\.claude\skills\abap-documentation`.)

The harness is stdlib-only (no third-party deps), detects the repository layout — a single abapGit repo (`.abapgit.xml` / `src/` at the root), package-per-folder (`<package>/src/`) or a flat export — walks it recursively, and emits one TSV per object family. Its first output line names the layout it found; a file it cannot parse is listed in a closing warning and is a missing inventory row. **Critically**, for every family that hides its friendly name behind an SAP-generated identifier, the TSV has both columns populated (on-disk name AND logical name). At the end it prints a "hidden-alias report" enumerating every object whose disk-name differs from its logical-name.

For each object family, the scan captures **both** the on-disk filename AND every hidden friendly-name field from inside the XML (field map: `references/object-families.md`).

**Before trusting the harness output, read the object-type census.** `extract.py` writes `census.tsv` (rendered as `docs/_index/object_types.md`): every object type present in the export, with its status — `indexed`, `satellite` (folded into a named host), `index-only`, or **`UNCLASSIFIED`**. A type the extractor does not know produces no error anywhere else — it simply never appears, and neither do the facts it carries. For every unclassified type, decide what it is (host, satellite, index-only or out of scope — `references/object-families.md` → "Object-type census") and record the decision in `docs/_methodology.md` before the pass starts.

If the repo already has `docs/_index/raw/*.tsv`, regenerate them — don't trust the snapshot. Compare new vs old; flag any objects added or removed since the last pass.

Output of Phase 1:
- `docs/_index/raw/<family>.tsv` — one row per object, all logical-name columns populated.
- `docs/_index/raw/summary.tsv` — counts per family.
- `docs/_index/raw/census.tsv` — every object type in the export and how it is treated.

Immediately after `extract.py`, render the human-navigable indexes:

```bash
python "$SKILL_DIR"/scripts/render_indices.py --repo-root . --index docs/_index/raw --output docs/_index
```

This produces one page per inventory TSV in `docs/_index/` (`tcodes.md`, `programs.md`, `function_modules.md`, …), with both `on-disk-name` and `friendly-name` columns visible. Pages of host families carry a **`Doc` column**: a link to the document that accounts for each object, or **MISSING**. The pages are regenerated — never edit them by hand; re-run after the TSVs change and after writing docs. The one hand-kept file in that folder is `docs/_index/sap_standard.md`, the shared table of SAP-standard lookups (hard rule 2): the renderer never writes or removes it.

### Phase 2: Coverage audit

Compare inventory against existing per-object `.md` files in `docs/<area>/`. Produce a coverage matrix:

| Area | Source objects | Per-object .md exists | Gap (substantive) | Action this pass |

For each gap, classify:
- **Substantive** → needs per-object doc this pass.
- **Routing-only** → needs thin stub this pass (rule 10).
- **Auto-generated / minor DDIC** → index-only per rule 9.

This matrix goes into `docs/_methodology.md` (or `docs/COVERAGE.md`) and drives the pass.

**Reconcile the plan with the inventory — before the first drill and again before closing.** Every inventory row sits in exactly one bucket: own document, covered by a named host, index-only, or out of scope. Family by family, the buckets add up to the row count of the TSV, and every source file on disk belongs to an object type the census has classified. A row in no bucket, or a total that is off by one, is a planning error to find now, not at hand-over. On a long pass, hold this with a small script in the repository that places every row or fails; take the document counts from `validate.py`, never from memory.

### Phase 3: Per-object drill-down

There are **two orthogonal ordering axes** — pick one to structure the pass:

#### 3a. Family order (default for greenfield passes)

Work through the coverage matrix in family priority order:

1. Entry points first — T-Codes, then SICF nodes, then OData services.
2. Enhancements (BAdI / Hook / CLASENH implementations) — high behaviour density.
3. Load-bearing classes (action dispatchers, helper classes, BAdI impl classes, AMDP classes).
4. Substantive function groups (SM30-dialog FGs, action dispatchers, RFC-enabled FMs).
5. Orphan programs (background jobs, RFC APIs, print drivers, uploaders).
6. CDS views referenced from any of the above but not yet drilled.

Use family order when the repo has NO existing docs — you're building coverage breadth first. The user may choose the tree walk for such a repository instead; 3b says what that needs.

#### 3b. Tree-walk order (default for deep-drill escalations after breadth coverage exists)

When breadth coverage already exists (every object has at least a compact, thin or stub doc), escalate to Full v1 tier via **tree walks** — one entry-point at a time, exhaustively:

1. **Pick a T-Code** (or other entry point — SICF node, OData service, RFC-enabled FM).
2. **Deep-drill its target program** to Full v1 tier.
3. **Follow every custom callee recursively** (Z / Y / in-scope partner namespace — hard rule 1) — for each downstream custom program / include / class / FM found in the source. SAP-standard callees are looked up and folded into the caller's doc, never drilled (hard rule 2):
   - If a Full v1 doc already exists, only update its reciprocal cross-references.
   - If a compact / delta / thin / stub doc exists, upgrade to the tier the code warrants.
   - If no doc exists, create one at the correct tier.
4. **For every Function Module found, walk into its function group** — write/upgrade the FG doc; the FMs fold into it. Then recurse on the FG's own outbound calls.
5. **Only mark the tree "closed"** when every transitive custom callee has a doc, every SAP-standard callee is summarised in its caller's doc, AND every reciprocal cross-reference is bidirectional (validator green).
6. **When entry-point trees are exhausted**, do standalone / orphan programs (programs with no upstream entry point).
7. **After orphans**, do enhancements, bespoke SICF nodes, OData services, then any remaining host families — in that order.

**Realistic capacity per session:** 1-3 T-Code trees, or one large-fan-in shared-code cluster.

**Tree walk on a repository with no documents** — allowed when the user chooses it. The plan then stands in for breadth coverage: before the first drill, write the tree plan (every entry point, the hosts each tree reaches, and a leftovers list for the hosts no tree reaches) and reconcile it with the inventory (Phase 2). No in-scope object may be outside the plan.

**Order of the trees** is the user's decision — ask: by go-live wave, by process, by module, by the team that is waiting. Without a preference: trees in productive use first, then by the number of in-scope hosts a tree reaches, largest first. Record the order in `docs/_methodology.md`.

**An object reached by several trees** belongs to the first tree in that order that reaches it. Later trees link to its document and never rewrite it. Fix the owner in the plan, before any work is handed out: two workers must never hold the same object.

**A tree with more than 8 documents** is cut into a chain of parts of at most 8, caller before callee. Part *n+1* starts only after part *n* has passed the gate and its sample check. Parts of one tree never run at the same time.

**Token-budget rules (apply in every phase):**
- For source files > 2000 LOC, do NOT full-read: grep for structure first (`FORM|METHOD|FUNCTION|SELECT|UPDATE|INSERT|MODIFY|DELETE|CALL FUNCTION|AUTHORITY-CHECK|SUBMIT|BREAK-POINT`), then read only the routines that matter for §4.
- When context is running low mid-tree: STOP cleanly at a doc boundary. Update the coverage matrix in `docs/_methodology.md` with exactly where the walk stopped (last closed object + remaining callees), run Phase 3.5 on what was written, and report the checkpoint. Never emit a partial doc to "get further".
- Do not paste large source excerpts into docs — §4 describes behaviour with line-number references; it does not mirror the code.

**Anti-patterns for tree walks:**
- Do NOT dispatch parallel sub-agents to drill different objects in the same tree — token cost is ~5× inline, and reciprocal cross-references become race-prone.
- Do NOT drill a downstream callee before its upstream caller — the caller's context (why is this called?) informs the callee's End-User Story.
- Do NOT skip cross-reference updates between tree-walk steps. A doc with dangling "pending drill-down" links is only half done.

For each object, use the **embedded 11-section template** below. Read the actual source — `.clas.abap` / `.prog.abap` / `.ddls.asddls` / FM `.abap` files inside FUGR folders — not just the XML metadata.

**Before reading any source: select the reading grammar.** `reading-grammars.md` (sibling file) opens with a dispatch table — entry point → grammar → first file to open — and defines the deterministic reading order per flavor (T-Code report / dialog / parameter / variant / OO, SEGW OData, RAP, CDS, enhancement, class, and the host families without ABAP). Consult it at the start of every drill.

In every classic drill, also grep for the **side doors** (SUBMIT, CALL TRANSACTION, CALL CUSTOMER-FUNCTION, ENHANCEMENT-POINT, BAdI calls, VOFM, BTE, `PERFORM ... IN PROGRAM`) — behaviour hiding there is a common cause of incomplete §4/§6 sections. Sub-agent dispatch prompts MUST name the applicable grammar per object.

### Phase 3.5: Compliance gate (mandatory)

After every drill session, bulk generation, or sub-agent batch that produces or modifies per-object docs:

1. Run the compliance script on the affected docs:
   ```bash
   python "$SKILL_DIR"/scripts/check_template_compliance.py --repo-root . --strict
   ```
2. If the script exits `0` (zero `partial`, zero `hollow` and zero untiered-short docs — every substantive doc has all 11 headers with real, on-topic, non-duplicated content): proceed to Phase 4.
3. If the script exits `1` (any `partial`, `hollow` or untiered-short doc remains): dispatch the compliance-reviewer agent per `$SKILL_DIR/reviewer_agent_prompt.md`. The reviewer either fixes the docs in-place or reports specific manual fixes required.
4. Exit `2` means the gate **could not run** — a `--paths` argument that does not exist or lies outside the docs areas, or nothing to audit. Fix the command; it is never a pass.
5. Do **NOT** proceed to Phase 4 with any `partial`, `hollow` or untiered-short doc still in the session output. A doc is not "written" until it passes this gate.

**Two-stage gate rationale:** the compliance script is a deterministic check (fast, free) that catches both structural failures (merged / missing headers → `partial`) and content-drift failures (`hollow`, checks H1–H8: empty sections or "Not applicable" without a reason, template residue, off-topic body, filler §4, §4 duplicated across docs in any area, meta-filler/title-echo text, a doc that is mostly "Not applicable", sections out of order). Use `--paths <files-or-folder>` to gate a single sub-agent batch cheaply without re-auditing the whole repo. The reviewer agent is dispatched only when the script fails, and is responsible for content-level fixes (populating missing sections with real source-read content or marking `_Not applicable — <reason>_`). Never dispatch the agent as a routine post-write step for every doc — the script does that check for free. What each check means, the tier-marker syntax and the exit codes: `references/scripts.md`.

### Phase 4: Cross-reference & validate

After each per-object doc is written:
- Update the **reciprocal** docs on the other end of every cross-reference (caller side AND callee side). A doc that links to a class must trigger an edit on the class doc to link back.
- Update the area README index to add the new entry.
- Update `docs/_methodology.md` coverage matrix.
- Put a `**Covers:**` line on any doc that accounts for more than the object it is named after (rule 6).
- An object whose document does not exist yet is marked in one fixed form — `` `ZXX_NAME` (document pending) `` — and in no other wording. When its document is written, replace the note with the link in the same step. The validator reports every pending note whose object is documented by now.

Validate at end of pass — run the validator:

```bash
python "$SKILL_DIR"/scripts/validate.py --repo-root . [--strict]
```

When `docs/` lies beside the source folder instead of inside it, give the paths relative to `--repo-root`: `validate.py --repo-root <sources> --index ../docs/_index/raw --docs ../docs` (the same options on `render_indices.py`; `extract.py --output ../docs/_index/raw`). `check_template_compliance.py` needs no sources: give it the folder that holds `docs/` as `--repo-root`.

It produces five reports:

1. **Coverage** — per doc area, the in-scope objects a document accounts for vs gaps. An object is accounted for by a doc named after it in its own area folder, by a `**Covers:**` line, or — a program — by its T-Code's doc when that doc names it (and the reverse). **Includes are folded into their parent program: counted, never gaps** — except a **loose include**, one that no `INCLUDE` chain reaches from a program, function group or class of the export (a customer-exit include that an SAP program includes, a part of an object that was not exported, or dead code). It has no parent document, so it is accounted for itself: say what it does — or that it is unused — in the document it belongs to (the enhancement project for an exit include), and name it on that document's `**Covers:**` line. The validator lists the loose includes that no document names and counts them as gaps. Out-of-scope rows (SAP-standard auto-activations, generated `*_DPC`/`*_MPC` base classes, generated CDS model classes, DDIC) are excluded automatically. Scope is the namespaces in scope (hard rule 1) — **Z and Y by default**, the customer program ranges that do not begin with Z or Y (module pools `SAPMZ*` / `SAPMY*` and their siblings, the infotype range `MP9*`), plus every namespace listed under "Namespaces in scope" in `docs/_methodology.md`; see "Namespaces in scope — where the list lives" below.
   **Read the line "out of scope by name".** It lists the objects left out only because of their name. A customer object can carry a name that looks like SAP's; if one of yours is on that line, add its prefix to `docs/_abapdoc.json` — the inventory takes the real name from inside the file, but only you know that the name is yours.
2. **Orphan docs** — `.md` files in `docs/<area>/` that match no inventory object and declare no members. Usually an outdated name, or stale TSVs (re-run `extract.py`).
3. **Broken links** — every relative markdown link is resolved against the filesystem.
4. **Pending notes** — every "document pending" note that stands beside an object which has a document by now.
5. **Template compliance** — the Phase 3.5 check over the whole tree.

With `--strict` the validator exits non-zero on any gap, orphan, broken link, stale pending note or non-compliant doc — and exits `0` on a correctly documented repository, so "validator green" is a reachable closing condition. Areas, scope rules, the config file and exit codes: `references/scripts.md`.

**Namespaces in scope — where the list lives.** Which namespaces are drilled is the user's decision, recorded under **"Namespaces in scope"** in `docs/_methodology.md` (hard rule 1). That list is authoritative. The scripts cannot read prose, so the same list is kept in `docs/_abapdoc.json` — `{"namespaces": ["/ABC/"]}` — which `validate.py` and `render_indices.py` read on every run; `--namespace /ABC/` adds one for a single run. An entry is a reserved namespace (`/ABC/`) or a plain name prefix (`XZ`); both are compared with the start of the object's real name. Whenever a namespace is recorded in `docs/_methodology.md`, add it to `docs/_abapdoc.json` in the same edit; if the two ever differ, `docs/_methodology.md` wins and the JSON file is corrected. Without that entry the validator reports the namespace's objects as out of scope and their docs as orphans.

SICF nodes are in scope when their alias or a handler class is in a namespace in scope. If the repo publishes handlers from a partner / add-on namespace that is *not* itself in scope (e.g. `/DBE/`, `/DBME/` — the node is yours, the handler class is the vendor's), add `--sicf-handler-namespace DBE --sicf-handler-namespace DBME` (write the namespace without slashes — Git Bash on Windows rewrites `/DBE/` into a file path; the script normalises either form), or list them under `"sicf_handler_namespaces"` in `docs/_abapdoc.json`, and record that choice in `docs/_methodology.md` so every later pass uses the same scope. This widens the SICF handler test only; the namespace's other objects stay out of scope.

Manual checks still recommended at end of pass:
- Every TSV row maps to either a per-object `.md`, an explicit stub, or an "index-only" classification.
- Every cross-reference link round-trips (caller links to callee AND callee links back to caller).

### Phase 5: DOCX rendering (optional)

Only when the project hands `.docx` files to stakeholders who do not read markdown:

```bash
python "$SKILL_DIR"/scripts/render_docx.py --repo-root . --docs docs --out docs_docx
```

Mirrors `docs/` into `docs_docx/` via pandoc, incrementally. Run it once docs have stabilised, not during drilling. Options, when to run it and when not: `references/scripts.md`.

---

## Reference files — read the one the task needs

The catalogue material lives in `references/` and is loaded on demand. Read the file named here **when its
condition applies** — not all of them, and not none.

| File | Read it when |
|---|---|
| `references/object-families.md` | Classifying scope (Phase 1/2); deciding whether an object gets its own doc; enumerating the files of a composite object; any unfamiliar family in the object-type census. Holds: naming and placing a document + the `**Covers:**` line, executable ABAP outside `*.abap`, the hidden-name field map, host / satellite families, the four host families without ABAP, classes as satellites, the direction problem, the census command, composite families and the three sources of an authorization answer |
| `references/rap-applications.md` | The census shows `bdef` / `srvb` / `srvd` / `ddlx` / `dcls`, or a CDS view carries `@OData.publish` |
| `references/sicf-transactions-maintenance.md` | Classifying a SICF node; a T-Code with no program (`target_kind` ≠ `program` in `tran.tsv`); a table maintained via SM30 or a generated maintenance function group |
| `references/defect-patterns.md` | Writing §9 of any doc; a suspicious `SELECT`, join, lock or wait; before a repo-wide defect sweep |
| `references/anti-patterns.md` | Before dispatching sub-agents; when a batch looks too clean; before writing down any count or "none found"; as the end-of-pass review list |
| `references/scripts.md` | A script exits non-zero; before using `--paths`, `--namespace`, `--sicf-handler-namespace` or `docs/_abapdoc.json`; a doc is flagged and you need the exact rule; Phase 5; before or after editing a script |
| `reading-grammars.md` | Start of **every** drill — which file to open first |
| `module-vocab.md` | Filling §2 "Functional View" |
| `example_doc.md` | Once per pass, to calibrate depth and tone |
| `reviewer_agent_prompt.md` | The compliance gate exits `1` |

---

## Embedded 11-section template

Use this skeleton for every per-object drill-down. A fully worked example of a compliant Full v1 doc ships as `example_doc.md` alongside this SKILL.md — consult it once per pass to calibrate depth and tone, especially for §4, §9, and §11. Fill every section; if a section truly does not apply (e.g. a CDS view has no "Authorization" entry), explicitly write "Not applicable — <reason>" so readers know the section was considered. The gate enforces this: "Not applicable" needs a reason; §1, §3 and §4 can never be "Not applicable"; and a doc with six or more such sections is a Thin or Stub doc and must carry that tier marker instead.

```markdown
# <Object type> `<NAME>` — <One-line purpose>

> **Quick facts** · Module: <SD/MM/FI/PM/PS/...> · Type: <T-Code / SICF / OData / BAdI / etc.> · Package: <Z...> · <Key URL or T-Code path> · Handler/Class/CDS: <ZCL_... / standard / etc.> · Source: `<package>/src/<file>`

**Covers:** <only when this document accounts for more than `<NAME>`: every other object it documents, comma-separated — the program behind a T-Code, the classes of a BAdI implementation. Names in backticks; for a same-named object of another family add the kind, in words or as the abapGit type code. Delete the line otherwise.>

---

## 1. End-User Story

<**State the business value first, and the interaction second.** Open with the business problem this object exists to solve: which process step it carries, which decision it feeds, who downstream depends on its output, and what it costs the business when it is wrong, late or skipped. Quantify wherever the source allows (volumes, amounts, how many people are blocked). Only then, and only as much as a business reader needs, say who touches it and what they get back.

**Both halves are required: the business benefit AND the human with their action.** Name the actual person — the parts adviser, the AP clerk, the branch stock controller, the buyer — and say concretely what they do and what they get back. Where no human is present (RFC, webhook, scheduled job), name the human who **triggers** it upstream: the service advisor booking in the other system, the cashier taking the deposit. "No SAP user" is a fact about the interface, never the whole answer. A section that gives the value but not the person is as incomplete as one that gives the person but not the value.

What is **not** an End-User Story is a walkthrough of the selection screen, the buttons and the output columns — that is §2 and §4 material and belongs there. If a reader finishes §1 knowing how to operate the object but not why the business runs it, the section has failed. If end users never see it (back-end callback / RFC / job), the value statement still applies: name the business process the integration serves and what breaks when it stops.

Where a defect changes the business outcome, close §1 with that consequence in business terms — what the wrong number causes, not which line produces it.>

---

## 2. Functional View *(for <SD/MM/FI/PM/...> consultants)*

> *Use the per-module cheat sheet in `module-vocab.md` (sibling file) to pick the right tables, BAPIs, and customising hooks for the module the object belongs to.*

### 2.1 Module placement
- **Primary:** <module + sub-module>
- **Cross-functional:** <other modules touched>
- **Equivalent standard:** <SAP standard FM / BAPI / Fiori app this replaces or wraps, if any>

### 2.2 Inputs
<entity keys, screen fields, URL params, file uploads>

### 2.3 Outputs
<documents posted, fields updated, files generated, JSON returned>

### 2.4 Customising
<config tables, transaction codes for setup, BC sets — high-level only; details in §8>

---

## 3. Technical Overview

| Field | Value |
|---|---|
| Object type | <T-Code / Program / Class / SICF / OData / BAdI / FUGR / CDS> |
| Object name | `<NAME>` |
| Package | `<Z...>` |
| Source path | `<package>/src/<file>` |
| Entry-point (if applicable) | <T-Code / URL / RFC FM name> |
| Handler / driver | <ZCL_... / program name / standard handler> |

### 3.1 Source-object table
<every Z-source file touched — programs, includes, classes, FMs, CDS views, tables. Skip minor DDIC.>

### 3.2 External dependencies
<partner / add-on namespace code / SAP standard FMs / RFC destinations / OS-level files / external HTTP endpoints>

---

## 4. Detailed Technical Spec

<Line-by-line or block-by-block walkthrough of the implementation. Don't paraphrase comments — describe what the code does. For long code, group by routine and include line numbers. Capture every branch.>

---

## 5. Database operations

| Table | Operation | When | Notes |
|---|---|---|---|
| <TABLE> | SELECT / INSERT / UPDATE / DELETE / MODIFY | <trigger condition> | <indexes hit, locks taken, batch size> |

---

## 6. External calls

<RFC / HTTP / function modules called outside this object. For each: target, parameters, error handling.>

---

## 7. Authorization

<Auth objects checked, S_TCODE / Z_AUTH_xxx, what happens on failure. Check three sources and say which you found: `AUTHORITY-CHECK` in the ABAP, framework-level defaults (`*.sush.xml`), any CDS `@AccessControl`. If none, write "No explicit auth check — relies on T-Code/SICF gating".>

---

## 8. Customising / Configuration dependencies

<config tables read at runtime, IMG paths, BC sets, view clusters, parameter IDs (SPA/GPA). Each entry: what the config controls and what breaks if missing.>

---

## 9. Quirks / observations *(developer punch-list)*

<Honest list: hard-coded values (GL accounts, plant codes, dates), dead code, commented-out blocks, debug remnants (e.g. `BREAK-POINT IF sy-uname = 'DEVELOPER'`), German comments in an English-only system, naming inconsistencies, security gaps, broken date arithmetic, race conditions, places where new requirements would break the design. One bullet per quirk.>

---

## 10. Cross-references

- **Upstream callers:** <docs that reference this object>
- **Downstream callees:** <docs for objects this calls into>
- **Sister objects:** <related per-object docs in the same area>
- **Related enhancements:** <BAdI / Hook impls that touch this>
- **Related CDS:** <views consumed or exposed>
- **Object set and method:** <how this object's files were enumerated (content search, rule 11) and over which file set>

---

## 11. Inferences & assumptions

| Inference | Basis |
|---|---|
| <claim that cannot be verified from code alone but is best-guess> | <observed code pattern + naming + cross-reference that supports it> |

---

*Doc version: v1 (Full deep drill) — <YYYY-MM-DD>*
```

---

## Coverage matrix — paste-in template

Use this in `docs/_methodology.md` after Phase 2:

```markdown
| Area | Source objects | Per-object .md exists | Gap (substantive) | Action this pass |
|---|---:|---:|---:|---|
| T-Codes | <n> | <n> | <n> | <maintain / fill gaps / new> |
| Orphan programs | <n> | <n> | <n> | <…> |
| OData services | <n> | <n> | <n> | <…> |
| SICF nodes | <n> | <n> | <n> | <…> |
| Enhancements | <n> | <n> | <n> | <…> |
| Classes | <n> | <n> | <n> | <…> |
| Function groups | <n> | <n> | <n> | <…> |
| CDS views | <n> | <n> | <n> | <…> |
| Forms (Adobe / Smart Forms / SAPscript) | <n> | <n> | <n> | <…> |
| SAP queries · e-mail templates · BSP/UI5 apps · BOR types | <n> | <n> | <n> | <…> |
| Includes | <n> | n/a — folded into parent (the validator counts them, never as gaps) | n/a | n/a |
| DDIC (minor) | <n> | n/a — folded into parent | n/a | n/a |
```

---

## Failure modes — the short list

Full text with the measurement traps and grep recipes: `references/anti-patterns.md`. Recurring *code*
defects worth grepping for (lock breaking, wrong-alias joins, empty range tables, …): `references/defect-patterns.md`.

1. Trusting filenames over XML content (rule 2).
2. "Add stub later" deferral (rule 10).
3. One aggregate doc instead of per-object docs (rule 6).
4. Assuming colocation by package (rule 5).
5. Documenting metadata, not behaviour — read the source (rule 3).
6. Hiding defects — they go in §9 (rule 4).
7. One-way cross-references — always update both ends.
8. Running a pass against a stale inventory.
9. Skipping the End-User Story for back-end objects — or writing it as a click-path (*"opens the transaction, fills the selection screen, sees an ALV"*) instead of business value.
10. Treating §11 "Inferences" as filler.
11. Merged numbered sections (`## 4-8. …`) — each of the 11 is its own header.
12. Treating short-form (compact) output as a finished doc.
13. Trusting a sub-agent's "CLOSED" claim without the gate and a sample check.
14. Header-shell drift — 11 headers over hollow bodies.
15. Wrong-grammar reads — select the grammar from `reading-grammars.md` first.
16. Reporting a count without the file set it was measured over, or without re-deriving it a second way.
17. Asserting SAP standard behaviour from memory — look it up, cite it, fold it into the caller (hard rule 2).
18. Claiming that a condition never matches, always matches or is dead code without the three checks: the operator and the literals copied from the source line (quote the line), the table alias of every field resolved (one field name in two joined tables is two fields), and every branch that fills a variable in the condition followed. A claim that has not passed all three is an inference — §11, not §9 (`references/defect-patterns.md`).

---

## Sub-agent dispatch rules

When dispatching sub-agents that generate or upgrade docs — **and equally when the work goes to separate worker sessions** (other Claude sessions started for the pass). A worker session inherits this skill no more reliably than a sub-agent does: every rule below binds it, and its brief carries what a dispatch prompt carries.

1. **Every sub-agent prompt MUST require sample-header evidence.** Include this line in every dispatch prompt: *"In your final report, paste the exact `##` section headers of 3 random docs you wrote. This is required — reports without it will be treated as unverified."*
2. **The parent MUST verify the samples** contain all 11 required numbered section headers before accepting a "CLOSED" claim. If any sample is missing a section, treat the entire batch as unverified and re-run `check_template_compliance.py` on the sub-agent's output paths.
3. **The parent MUST run the compliance script** on the sub-agent's output paths as part of Phase 3.5, regardless of the sub-agent's own report. Two-stage gate: script always runs; reviewer agent dispatched only on script failure.
4. **Parallel sub-agents are allowed across object families only where those families do not reference each other in this repository.** Many do — SICF nodes front OData services, classes implement enhancements, CDS views feed services — so either give linked families to one agent, or have every agent write docs only and let the parent add the reciprocal cross-references afterwards, inline. Workers that run at the same time — sub-agents or sessions — never edit a file outside their own list: not a linked document, not a README, not an index page. Each reports the links it needs (from, to, one sentence); the parent adds them after the batch.
5. **Parallel workers within a single tree walk are forbidden.** Reciprocal cross-references become race-prone. A tree is walked by one worker at a time — inline by default; on a pass too large for one session, one worker per tree (or per part of a chain, Phase 3b), and only trees that share no object run side by side.
6. **When a sub-agent hits an API error or timeout mid-batch**, do NOT accept its partial output as CLOSED. Re-dispatch or continue inline. Run the compliance script on whatever it managed to write before deciding.
7. **Batch-size cap: ≤ 8 docs and ≤ 2 T-Code trees per dispatch, whichever is reached first** (a tree of more than 8 documents is cut into a chain — Phase 3b). Long batches are where drift happens — the agent stops re-reading source and starts emitting filler. Multiple small dispatches cost roughly the same tokens as one big one but each stays anchored, and a drifted batch loses at most 8 docs instead of 40.
8. **Every dispatch prompt MUST enumerate, per object: the object name, its exact source file path(s), AND the applicable reading grammar** (from `reading-grammars.md` — e.g. "classic 1b dialog txn", "SEGW grammar 2", "RAP grammar 3"). The agent must open the source file immediately before writing each doc — never write a doc from memory of an earlier read. An agent that cannot find a listed source path must report it as source-missing, not improvise content.
9. **Every dispatch prompt MUST include a mid-batch self-gate:** after every 4 docs, the agent runs `check_template_compliance.py --strict --paths <the docs it just wrote>` and fixes any partial/hollow finding before continuing. This costs one cheap script run and stops drift from compounding across the rest of the batch.
10. **The parent gates each batch with `--paths` on arrival** (not just the end-of-session repo-wide run): `python "$SKILL_DIR"/scripts/check_template_compliance.py --repo-root . --strict --paths <batch docs>`. Hollow findings mean the batch drifted — re-dispatch ONLY the flagged docs with their source paths restated, not the whole batch.
11. **Every dispatch prompt MUST paste the "Drill-down hard rules" block verbatim.** A sub-agent does not inherit this skill; rules it never saw do not bind it.

---

## Memory and cross-session continuity

When working in a repo for the first time:
- Save a `feedback` memory if you discover any project-specific deviation from this methodology — and write it into `docs/_methodology.md`, which travels with the repo. A namespace in scope is recorded there under "Namespaces in scope" and mirrored in `docs/_abapdoc.json`; an extra docs folder goes into `docs/_abapdoc.json`.
- Save a `project` memory if you learn who owns what, deadlines, or compliance constraints.
- Save a `reference` memory if there are external systems the docs reference (Linear projects, Confluence pages, Grafana dashboards).

When resuming work in a repo on a later session:
- Check `docs/_methodology.md` coverage matrix first — that's the live worklist.
- Re-run Phase 1 inventory before assuming the matrix is current.
- Check the area's TSV vs the area's `.md` folder for newly-added objects.

---

## Companion skill — single-object drill-downs

For one-off "document this single object" requests, the companion skill `/abap-document-object` applies the same 11-section template without running the full inventory or coverage-audit dance. Use it for ad-hoc requests like "drill T-Code ZXX01" or "write the doc for `ZCL_FOO_BAR`". It still updates reciprocal cross-references on linked existing docs.

When to escalate from `/abap-document-object` to a full `/abap-documentation` pass:
- The repo's `docs/_index/raw/*.tsv` is stale or absent.
- The single-object drill exposes a hidden-alias pattern affecting many objects in the same family.
- Multiple linked objects also lack docs (more than 2–3 dangling pointers).

---

## Files in this skill

- `scripts/extract.py`, `scripts/render_indices.py`, `scripts/check_template_compliance.py`, `scripts/validate.py`, `scripts/render_docx.py` — the phase scripts used above; `scripts/abapdoc_common.py` is their shared module (doc areas, namespaces, layout detection, coverage model). All stdlib-only (`render_docx.py` shells out to `pandoc`). Flags, exit codes and config: `references/scripts.md`.
- `scripts/selftest.py` — **run it after any edit to a script**: `python "$SKILL_DIR"/scripts/selftest.py` builds a synthetic repo in a temp folder, exercises every script and prints `N passed, M failed`. Do not use an edited script on a repository while a check fails.
- `reading-grammars.md`, `module-vocab.md` (cheat sheets: SD / MM / FI / CO / PM / PS / PP / HR / VSS / add-on namespaces / cross-cutting — guidance, not a closed list), `example_doc.md` (a compliant Full v1 doc of a fictional object — calibration only, never copy it into a repo), `reviewer_agent_prompt.md`.
- The `references/` folder — see "Reference files" above.

---

## Quick-start checklist

When asked to document a new ABAP repo or extend an existing one:

- [ ] Re-read the **Drill-down hard rules** at the top of this skill — they bind every step below.
- [ ] Read `docs/_methodology.md` if it exists — apply repo-specific deviations. Confirm its **"Namespaces in scope"** list (Z, Y, plus any partner namespace); if the repo holds an unrecorded `/XXX/` namespace, ask the user and record the answer. Keep `docs/_abapdoc.json` (`namespaces`) in step with that list — it is what the scripts read.
- [ ] Check `docs/_index/sap_standard.md` (create it if absent) — the shared SAP-standard lookup table (hard rule 2).
- [ ] Phase 1: `extract.py` — regenerate TSVs; check the layout line, any parse warning, the hidden-alias report and the object-type census line; classify every `UNCLASSIFIED` type.
- [ ] Phase 1: `render_indices.py` — render the index pages.
- [ ] Phase 2: build/refresh the coverage matrix. Classify every TSV row as substantive / stub / index-only, and reconcile the buckets with the row counts.
- [ ] Phase 3: drill substantive objects in priority order — grammar selected first, 11-section template each.
- [ ] Phase 3: produce same-pass stubs for routing-only objects (no deferrals), each with its tier marker.
- [ ] **Phase 3.5 (mandatory): `check_template_compliance.py --repo-root . --strict` — exit `0` required. On exit `1` dispatch the reviewer per `reviewer_agent_prompt.md`; exit `2` means the gate did not run.**
- [ ] Phase 4: reciprocal cross-references on every linked doc; `**Covers:**` lines; area READMEs.
- [ ] Phase 4: `validate.py --strict` — coverage (read "out of scope by name" and the loose includes), orphans, links, pending notes and compliance all green; then `render_indices.py` again to refresh the `Doc` column.
- [ ] Phase 5 (optional, before stakeholder handoff): `render_docx.py`.
- [ ] Report what was done and what is still open. Propose a commit per family or per phase (never one giant commit). Commit and push **only after the user's explicit OK** (hard rule 9).
