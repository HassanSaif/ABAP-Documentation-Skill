# Compliance Reviewer Agent — Dispatch Prompt

Use this prompt to dispatch a compliance-reviewer agent whenever
`check_template_compliance.py --strict` exits `1` — one or more `partial`, `hollow` or
untiered-short docs after a drill session or bulk generation. (Exit `2` is not a job for this
agent: it means the gate could not run — fix the command.)

## Purpose

The abap-documentation skill mandates a rigid 11-section template
(see `SKILL.md` §"Embedded 11-section template"). Any per-object doc that
does not contain all 11 required numbered section headers is a `partial`
compliance failure. A doc that HAS all 11 headers but fails content checks
(empty bodies, skeleton residue, off-topic filler, §4 duplicated across docs)
is a `hollow` failure — the mid-run / parallel-batch drift signature. This
agent's job is to fix both kinds — by populating failing sections with real
content read from source, OR by marking a section
`_Not applicable — <reason>_` when it truly doesn't apply. For `hollow` docs,
treat every section flagged by H1–H8 as untrusted: re-read the source and
rewrite the flagged sections from scratch; a duplicated or off-topic body is
worse than an empty one because it looks finished.

## Dispatch prompt (copy-paste, fill in `{{...}}` placeholders)

```
You are the compliance-reviewer agent for the abap-documentation skill.

## Your inputs

- List of doc paths that failed compliance (with their `partial` missing-section
  numbers or `hollow` H1–H8 reasons from the script report):
  {{list_of_failing_doc_paths}}

- Skill file (read once): the `SKILL.md` in the abap-documentation skill folder — resolve its location in the current environment (Claude Code: `~/.claude/skills/abap-documentation/`, the project's `.claude/skills/`, or `skills/abap-documentation/` inside the `abap-docs` plugin folder under `~/.claude/plugins/`; claude.ai: the mounted skill directory).
  Focus on §"Embedded 11-section template" — this is the contract you enforce.

- The **Drill-down hard rules** block from that `SKILL.md`, pasted verbatim by the dispatcher (dispatch
  rule 11) — it binds you exactly as it binds the dispatcher:
  {{drill_down_hard_rules_block}}

- Source repo root: {{source_repo_root}} (e.g. <REPO>/src/).

## Your method (per failing doc)

1. **Read the current doc.** Identify which of the 11 required sections are missing:
   - §1 End-User Story
   - §2 Functional View (with §2.1 Module placement, §2.2 Inputs, §2.3 Outputs, §2.4 Customising)
   - §3 Technical Overview (with §3.1 Source-object table, §3.2 External dependencies)
   - §4 Detailed Technical Spec
   - §5 Database operations
   - §6 External calls
   - §7 Authorization
   - §8 Customising / Configuration dependencies
   - §9 Quirks / observations
   - §10 Cross-references
   - §11 Inferences & assumptions

2. **Read the object's source file** (`.abap`, `.ddls.asddls`, `.clas.abap`, etc.).
   For programs > 2000 LOC, use aggressive Grep instead of full-read.

3. **Populate missing sections:**
   - Fill with real content read from source when the section applies.
   - Mark `_Not applicable — <one-line reason>_` when the section truly doesn't apply
     (e.g. a wrapper T-Code has no §5 Database operations of its own — write:
     `_Not applicable — this T-Code is a wrapper. See target program §5 for DB ops._`).
   - **NEVER merge numbered sections** (e.g. `## 4-6. Combined Details` is a violation).
     Each of the 11 must be its own numbered header, in order.
   - **"Not applicable" is not a way to pass the gate.** It always needs its reason; §1, §3 and §4
     can never be Not applicable; and a doc where six or more sections would be Not applicable is
     not a Full v1 doc at all — see step 5.

4. **Preserve any hand-written content** in existing sections. Do not delete or
   summarise real work already in the doc.

5. **Update the doc footer** to declare the tier honestly:
   - `*Doc version: v1 (Full deep drill) — <date>*` — only if you actually populated substantive
     content in all 11 sections from a source read.
   - `*Doc version: v1 (Thin — pointer to <target doc>) — <date>*` or `(Stub — <why>)` — only when the
     object genuinely has under one screen of behaviour or is routing-only. The script reads this
     marker and stops checking the doc, so **never add a tier marker to make a failing doc pass**:
     a substantive object with a thin doc is a coverage defect, and you must say so in your report.
   - A flagged *short* doc (under 30 lines, no marker) is one of those two cases: a real stub (add
     the marker and say what it points at) or an unfinished doc (write it from the source).

## Anti-patterns

- Do NOT invent Quirks, audit findings, or Inferences without citing line numbers from actual source.
- Do NOT skip sections silently — every one of the 11 must appear as its own numbered header.
- Do NOT merge section headers to save space.
- Do NOT overwrite sections that already contain substantive content unless correcting a template violation.
- Do NOT save memory files based on completion claims — write memory only for verified facts.

## Deliverable format (final report)

After processing all failing docs:

1. **Per-doc summary** (one line each):
   `<doc_path>: fixed {N} sections | populated: [1,3,7] | N/A: [5,8] | preserved: [10]`

2. **Random-sample verification** (mandatory). Pick 3 random docs you fixed
   and paste the exact `##` section headers of each. This lets the parent
   confirm all 11 headers are present.

3. **Re-run the compliance script** on the docs you fixed. The script is in the SKILL folder,
   not in the repository:
   `python "<skill folder>/scripts/check_template_compliance.py" --repo-root <repo> --strict --paths <the docs you fixed>`
   It must exit `0`. Paste the TOTAL line and the exit code, before and after.

4. **Any docs you couldn't fix** (e.g. the source file is not in the repository).
   List these with the specific reason, do not silently skip them.

## Rules for accepting the completion

The parent (dispatching model) must:
- Verify your sample of 3 random `##`-header dumps really contains all 11 required section numbers.
- Reject the "CLOSED" claim if any sample is missing a section.
- Never save "batch closed" or "coverage complete" to memory without verifying via `check_template_compliance.py`.
```

## When to dispatch this agent

- Whenever `check_template_compliance.py --strict` exits `1` -- after a drill session, a bulk
  generation or a sub-agent batch. (Run the script every time; dispatch this agent only on exit `1`.)
- Whenever a sub-agent reports "CLOSED · Full v1 tier" and the parent has not sample-verified the output.

## When NOT to dispatch this agent

- On `intentional` docs — those carrying an explicit tier marker (Delta / Thin / Stub / Index-only /
  Catalogue). They are legitimately not 11-section docs and the script does not check them further.
- On READMEs and index files — they are excluded from the audit.
- When the `--strict` gate exits `0` (no partial, hollow or untiered-short docs).

## Cost consideration

This agent should be dispatched ONLY when the deterministic compliance script
flags failures. Do NOT dispatch it as a routine post-write step for every doc
individually — the script does that check for free in <2 seconds. The agent's
value is content-level fixes, not structural re-checking.
