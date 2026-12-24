# Anti-patterns — common failure modes (full text)

> **Read this when:** before dispatching sub-agents, when a batch comes back and something about it looks
> too clean, when a count or a "none found" is about to be written down, and at the end of a pass as a
> review checklist. Reference file of the `abap-documentation` skill.

## Method and measurement traps

- **Giving a satellite its own document.** One file per *host*, satellites folded in — rule 6 and
  `object-families.md` → "Host and satellite families".
- **Describing the same shape three times instead of counting it.** When a pattern turns up in three
  unrelated drills — a hard-coded user check, a leading-wildcard `LIKE`, a pre-exit that exits, a posting date
  taken from the wrong document — stop writing it up locally and measure it across the repository. Three local
  observations are three anecdotes; one census is a finding with a denominator, and it usually takes a single
  script over a few hundred files. The census also reveals the *shape* of the habit: which packages, which
  vendor objects, whether it concentrates on one function group.

- **Reporting a count without stating what it was measured over.** Any repository-wide number — occurrences,
  "none found", objects in a family — is only meaningful with its file set named. Three traps recur:
  *(a)* a `*.abap` glob misses ABAP embedded in form/Smart Form XML; *(b)* a display limit is not a result —
  printing the first N of M matches and reasoning from them will invent conclusions the data contradicts, so
  count first and print second; *(c)* a raw diff line count is not a divergence measurement unless it is
  case-normalised — a file that was pretty-printed with a different case setting can report hundreds of
  "changed" lines that carry no semantic difference at all.

- **Asserting SAP standard behaviour from memory** (hard rule 2 — look it up, cite it, fold it into the caller). A claim about what an SAP statement, exit or BAPI
  does is as much a finding as a claim about the custom code, and carries the same obligation to verify. These
  claims are especially dangerous because they propagate: an unverified sentence about a language construct gets
  copied into every document that meets the construct again, and into the findings register, before anyone
  checks it. Look it up, cite the source in the doc, and when a later drill contradicts an earlier claim,
  correct every place it was written - not just the newest one. Distinctions that sound like detail and are not:
  `BREAK-POINT` versus `BREAK-POINT ID` (the second is inert in background/update sessions and switchable at
  runtime; the first is neither), `SELECT SINGLE` with and without `ORDER BY`, aggregate `SELECT`s returning
  `sy-subrc = 0` on an empty table, and how unescaped operands in classic Open SQL resolve (see
  `defect-patterns.md` → "Related predicate-level patterns").
- **Writing a second document for an object that is already documented under another area.** Search
  **every** `docs/<area>/` folder for the name first, and if a doc exists, extend it — see
  `object-families.md` → "Naming and placing a document". The give-away that this has already happened: two
  documents whose §4 sections describe the same code from different angles, neither linking to the other
  (the compliance script's H5 check catches identical §4 bodies across all area folders).
- **A `SE:BEGIN` enhancement that ends in `EXIT.` — the silent replacement.** A source-code plug-in at
  position `SE:BEGIN` runs *before* the enhanced method, routine or function module. Ending it with `EXIT.`
  leaves that object immediately, so **the body being enhanced never executes**. The enhancement is not an
  extension; it is a replacement wearing an extension's name, and nothing announces it: no activation error,
  nothing in the short text, and the enhanced object still reads as working code. The practical cost is on
  upgrade — a vendor correction to that method is transported in, activates cleanly, and is skipped at
  runtime. The give-aways are (a) the plug-in opens with a re-implementation of the vendor's own logic, often
  with locals suffixed `2`/`3` to dodge name clashes with the enclosing scope, and (b) the last live statement
  is a bare `EXIT.`. Grep for it directly — the header line of each implementation carries its position:

  ```bash
  # every SE:BEGIN plug-in whose body ends in EXIT (NUL-separated: file names may contain spaces)
  grep -rlZ 'SE:BEGIN' --include='*.enho.*.abap' . | while IFS= read -r -d '' f; do
    grep -qiE '^\s*exit\s*\.' "$f" && printf '%s\n' "$f"
  done
  ```

  Report it as a count, not an anecdote: *N of M `SE:BEGIN` implementations replace the body they enhance.*
  And note in §11 that the replaced bodies are vendor code **not serialized in the repository**, so the copies
  cannot be diffed against their originals — how far each has drifted is not answerable from source, which is
  itself part of the finding.
- **Attributing a customer-exit include from its name.** SAP derives the customer include name
  (`ZX<fg><type><nn>`) from the **function group** that hosts the exit function module, *not* from the
  enhancement. Two unrelated SMOD enhancements whose exits live in the same function group therefore share an
  include prefix, and nothing in the filename says which enhancement owns which include. Attribute each include
  from evidence inside it - the pasted interface comment naming its `IMPORTING`/`CHANGING` parameters is
  decisive, because each exit has a distinct signature - or from a checkpoint group / naming convention it
  shares with its siblings. This is the same trap as "the include number is not the exit number", one level up:
  **a shared prefix is not evidence of shared ownership.**
- **Treating a generated function group as skippable, or calling a routine live or dead from one piece of
  evidence.** See `sicf-transactions-maintenance.md` → "Maintenance objects": enumerate the group's members,
  and check both the event wiring and a `PERFORM` grep.
- **Iterating over abapGit filenames with shell word-splitting.** `for f in $(find ...)` silently drops every
  path containing whitespace, and abapGit pads some serialized filenames with spaces. The loop reports a clean
  result over a subset, so the count is wrong and nothing warns you. Use `find -print0` with `while read -d ''`,
  or do the walk in a language with real path handling. Any count produced by such a loop must be re-derived.
- **Writing §7 from the ABAP alone.** Three sources — the ABAP, framework-level authorization defaults, and
  any CDS `@AccessControl` annotation: `object-families.md` → "Composite object families" → *Consequence for
  section 7*. A finding that rests on the ABAP alone will overstate severity.
- **Trusting the inventory's family list.** Run the object-type census (`object-families.md`). A family the
  extractor never learned is invisible, and so is every fact it carries.
- **Trusting a count you have not re-derived.** Any claim of the form *"there are N of X"* should be measured
  from source and then re-measured a second, structurally different way before being written down. When a fresh
  check disagrees with a long-standing figure, suspect the fresh check first — a shallow directory walk or a
  regex that matches a wrapper tag instead of a leaf will both produce confident wrong answers.


## The numbered list

The short titles of these are in `SKILL.md` ("Failure modes"); this is the full text.

1. **Trusting filenames over XML content.** AbapGit serializes some objects under SAP-generated names. Always extract logical names from XML.
2. **"Add stub later" deferral.** Becomes a permanent gap. If methodology says a stub is warranted, produce it in the same pass.
3. **Aggregate-doc-instead-of-per-object.** Saves typing but loses navigability. One `.md` per substantive object — non-negotiable.
4. **Assuming colocation by package.** SICF in one package, OData impl in another, helper FUGR in a third. Follow references across boundaries.
5. **Documenting metadata, not behaviour.** Reading the `.iwsv.xml` and calling it done. The behaviour is in the `.clas.abap`. Read the source.
6. **Hiding defects.** Hard-coded GL accounts, dead DPC classes, debug `BREAK-POINT`s, German comments — these all go in Quirks. Sanitised docs help no one.
7. **One-way cross-references.** Linking the class doc to its OData service but not updating the OData service doc to link back. Always update both ends.
8. **Forgetting to refresh inventory.** Running a pass against stale `docs/_index/raw/*.tsv` misses objects added since the last pass.
9. **Skipping the End-User Story for back-end callbacks.** Even a webhook has a user — the human triggering the upstream system. Write the story.
9b. **Writing the End-User Story as a click-path.** *“The user opens the transaction, fills the selection screen, presses execute and sees an ALV”* is a dummy story: it describes operation, not value. It reads as complete, passes every structural check, and tells a business reader nothing about why the object exists or what it costs when it is wrong. §1 must answer **what the business gains**; the screen, the buttons and the columns belong in §2 and §4. Reviewers reject otherwise-compliant documents for exactly this — structure is not the problem.
10. **Treating "Inferences" as filler.** That section is where you mark which conclusions are read-from-code vs read-from-naming. Auditors rely on it to spot weak claims.
11. **Merged numbered sections.** `## 4-8. Details / DB / External / Auth / Customising` is a compliance failure. Each of the 11 required sections must be its own numbered header, even when the content is a single line saying `_Not applicable — <reason>_`. The compliance script rejects merges.
12. **Short-form output treated as a compliant doc.** A doc produced by a bulk generator or template fill in a short form (< 11 sections, the "compact" tier) is a structural gap, not a completed doc. Never mark a tree "closed", a batch "CLOSED", or coverage "complete" while compact-tier docs still exist in the output. Upgrade them through the 11-section template first.
13. **Trusting sub-agent completion claims without sample-check.** When a sub-agent reports `N docs written · Full v1 tier · CLOSED`, that claim is unverified until the parent opens 3 random docs from the output and confirms all 11 section headers are present. Enforce this via Phase 3.5.
14. **Header-shell drift.** Mid-run (especially in long parallel batches) an agent emits all 11 headers but with empty bodies, skeleton residue, generic off-topic filler, or the same §4 pasted into many docs. This passes a header-only check while containing zero documentation value. The compliance script's hollow detection (H1–H8) exists precisely for this; dispatch rules 7–10 prevent it at the source (small batches, per-object source paths, mid-batch self-gates).
15. **Wrong-grammar reads.** Starting in the wrong file per object flavor: documenting a parameter transaction by hunting for a program that doesn't exist; reading a generated DPC base class instead of the _EXT redefinitions; opening a RAP behavior-implementation global class, finding it empty, and concluding "no logic" (it's in the local lhc_*/lsc_* classes); ignoring dynpro PBO/PAI flow logic on dialog transactions. Select the grammar from `reading-grammars.md` BEFORE reading.
