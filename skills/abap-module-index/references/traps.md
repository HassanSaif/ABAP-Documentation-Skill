# Traps

Every entry here is a defect that has shipped in a deliverable that looked fine. They
are all implemented correctly in `scripts/` — this file exists so you can recognise the
symptom if you extend the pipeline, port it, or are handed output from something else
that claims to do the same job.

They share one property: **they fail quietly**. Nothing crashes; the numbers are simply
wrong, and plausible.

Entries keep the number they were first given, so a reference to "trap 31" stays
valid; within each group they are in numerical order.

## Index

Find the symptom, read the trap.

**Parsing the tree**

| What you see | Trap |
|---|---|
| Objects appear under hash names, `0001`, or padded compound keys | 1, 2 |
| An XML tag returns a blob, or its leaf value is never seen | 3 |
| Decode errors or unreadable text on non-Latin short texts | 4 |
| LOC and file counts are doubled | 5 |
| An object called `PACKAGE` of type DEVC appears | 6 |
| CDS views, SICF nodes, OData services, forms or variants have no edges at all | 7 |
| Namespaced T-Code, program and class come out as unrelated rows; names start with `#` | 48 |
| Objects that are in the export are in no sheet (BDEF, DCL, BAdI definitions ...) | 49 |

**Building the graph**

| What you see | Trap |
|---|---|
| Edges from commented-out code | 8 |
| Hundreds of self-referencing include edges, or real edges eaten by a loose self-reference test | 9 |
| One relationship appears once per call site | 10 |
| Function groups look unreferenced; custom FM calls dangle or count as "never exported" | 11 |
| ALV callback names are treated as forms | 12 |
| Forms or FMs named through a variable have no inbound edge | 13 |
| Classes used by reference, inheritance or interface are reported unreferenced | 14 |
| T-Codes have no entry point (parameter, variant, SM30 transactions; whitespace in the parameter) | 15, 29e |
| Web services or RFC function groups are mislabelled or invisible | 15a, 15b |
| Custom tables are unreachable; a copy-pasted title decides the module | 15c, 24a |
| A CDS extension points at nothing | 32 |
| An Adobe form, its interface and its print program are separate units | 39, 41, 42 |

**Attribution**

| What you see | Trap |
|---|---|
| One module ticks on almost everything | 16, 18b, 21g |
| The function group of every maintained table is misclassified | 17 |
| An entity, plant or layer code is smeared across the estate; a person's name ticks a module | 18, 18a |
| Third-party classes fill sheet 1, or a customer object vanished as third-party | 19, 36 |
| One package swallows tens of thousands of objects in the package report | 20 |
| A sub-package has the wrong name or escapes its exclusion | 21 |
| Calls to a module's BAPIs over-attribute | 21a |
| `writes:<TABLE>` evidence on code that writes nothing | 21b, 44 |
| DDIC objects are "attributed via their consumer" and have none; inheritance leaves objects empty | 21c, 21d, 21e |
| Programs about orders are ticked purchasing | 21f |
| One name exists as several object types; a T-Code named like its program shows 0 LOC | 21h, 21i |
| A unit has no tick and NONE confidence after a module was ruled out | 30 |
| A namespaced standard name, a Fiori catalog title or an enhancement anchor is not resolved | 33, 34, 35 |
| `*_MAINT_*` objects tick Plant Maintenance | 37 |
| HIGH confidence is low because the packages carry no module meaning | 38 |
| A package nobody decided counts as mapped; `unmapped: 0` looks too good | 46 |
| `F4`, `MD5`, `RFID` in a name, or `MESSAGE_TEXT_BUILD` in the code, ticks a module | 47 |

**Reporting**

| What you see | Trap |
|---|---|
| The reconciliation overshoots by a constant | 22 |
| A number in the narrative disagrees with the workbook | 23, 29 |
| A metric passes but measures the wrong thing; silence is scored as disagreement | 24, 25a |
| The workbook someone opened is a stale copy | 25 |
| The first module in `modules.core` owns every two-sided unit | 25b, 30 (30b) |
| One utility object lends its tables to every caller | 25c |
| A transaction that belongs to one module and shows another's data gets the wrong owner | 25d |
| A keyword matched inside a longer word | 25e |
| Forms or objects report no short text, or only their least useful one | 25f, 25g |
| Deliberately excluded standard services show up as a coverage hole | 31 |
| "No entry point" rows are read as dead code | 40 |
| Corrections appear that no reviewer made | 43 |
| Nobody can tell whether the index was reviewed; verdicts disappear on a re-run | 50 |

**Engineering**

| What you see | Trap |
|---|---|
| A rerun is not byte-identical | 26 |
| An exception mid-read on a large unit | 27 |
| A config change did not take effect after a mid-pipeline restart | 28 |
| Two steps report different values for the same number | 29 |
| A rule change helps one estate and hurts another | 29b |
| A comparison against the last shipped workbook shows a huge jump | 29c |
| A regex in the config never matches and nothing complains | 29d |
| A gate passes or fails for a reason that has nothing to do with the estate | 45 |

## Parsing the tree

**1. Filenames containing spaces.** abapGit pads compound keys to a fixed width:

```
'extsys         a1b2c3d4e5f60718293a4b5c6.sicf.xml'
'zc_mm_foo_cds       0001.iwsv.xml'
```

Any parser that splits on whitespace (`ls | awk '{print $NF}'`, `.split()`) turns those
into object names like `a1b2c3d4e5f60718293a4b5c6` and `0001`. That is how SICF nodes
and OData services end up in an inventory under hash names — a couple of hundred files
in a typical estate. **Rule: object names cannot contain a dot, and abapGit always emits
`<name>.<type>[.<subtype>].<ext>`. The type is the second dot-token, unconditionally;
the name is the first, spaces included.**

**2. Opaque names.** For `sicf`, `iatu`, `iwsv`, `iwmo`, `iwvb`, `sush`, `tobj`, `xinx`,
`iarp` the on-disk name is a padded compound key or a generated hash. The human-readable
name has to come from the XML payload (`ICF_NAME`, `SERVICE_NAME`, `TEMPLATE_NAME`, …).

**3. Nested XML tags that share their leaf's name.** This one is vicious:

```xml
<ICFHANDLER_TABLE>
  <ICFHANDLER>                                       <!-- wrapper -->
    <ICF_NAME>EXTSYS</ICF_NAME>
    <ICFHANDLER>ZCL_EXT_REST_HANDLER</ICFHANDLER> <!-- leaf -->
  </ICFHANDLER>
```

A non-greedy `<ICFHANDLER>(.*?)</ICFHANDLER>` matches from the *wrapper's* open tag to
the *leaf's* close tag and captures an XML blob — and because `findall` does not
backtrack into a consumed match, the leaf is then never seen at all. The blob is truthy,
so it gets emitted as an edge target and as the OData-twin discriminator, both silently
wrong. **Fix: `<TAG>([^<]*)</TAG>`. A leaf value never contains `<`, so the wrapper
simply does not match and the leaf does.**

**4. Encoding.** A plain `open()` uses the platform default (cp1252 on Windows) and
raises on any file containing non-Latin text — hundreds of files in a localised estate.
Read bytes, try `utf-8-sig` then `utf-8`, fall back to `latin-1` with replacement.

**5. Mirrored sub-package folders.** Some teams extract a sub-package export *into* the
parent's `src/`, leaving a byte-identical copy of files already there. Counting both
doubles LOC and file counts. Dedupe by filename — and *report* the count, because a
silent duplicate is how double-counting starts.

**6. `package.devc.xml` is not an object.** Parsed naively it becomes an object called
`PACKAGE` of type `DEVC`, once per folder, and then appears in the reconciliation as an
object with no package.

### 48. A namespaced object is `#ns#name` on disk and `/NS/NAME` in code

A slash cannot be in a file name, so abapGit writes `/ACME/CL_ORDER` as
`#acme#cl_order.clas.abap`. Read literally, the object and every reference to it are
different names: a namespaced T-Code comes out as *parameterised -- no custom code*, its
program as a separate row with no entry point, and its class as *not called anywhere*.

**Fix:** the file name is turned back into the slash form, and whether a namespace is
custom code is a site decision (`naming.custom_namespaces`), proposed by `init`.

### 49. A file of an unlisted object type leaves without a trace

A file whose second dot-token is not in `object_types.known` is easily counted as
"unparsed" and nothing else. Behaviour definitions, access controls and classic BAdI
definitions are then in the export and in no sheet, while the reconciliation gate still
passes -- it closes on what was recognised.

**Fix:** such objects are listed (`unrecognised_objects.tsv`, the `Not Indexed` sheet),
counted in the appendix and named by a gate.

## Building the graph

**7. `.abap`-only extraction.** In a typical estate `.abap` files are a minority of the
tree, so an `.abap`-only sweep produces **zero** edges for CDS views, SICF nodes, OData
services, SmartForms, enhancements, screen variants and parameter transactions — whole
families then report no resolvable entry point. All of those facts live in XML,
`.asddls` and `.baseinfo` files.

**8. Commented-out code.** Strip full-line (`*`) and trailing (`"`) comments before
matching, or dead lines produce phantom `STATIC_CALL` edges.

**9. Self-loops.** A function group "including" its own `LZ<name>TOP` is not a
relationship, and such self-includes are usually the large majority of include-edges.
But the test must be **exact**: a loose prefix or substring test also eats real edges —
`ZC_..._0001 → ZC_..._0001_BE` (the OData frontend/backend twin) and any
`ZXX_FOO → ZXX_FOO_HELPER` call look like self-references to a substring check.

**10. One row per call site.** A class calling another on forty lines produces forty
rows, and a whole estate's call rows outnumber its distinct edges many times over. A
graph wants distinct edges; evidence wants the call sites. Keep both: dedupe to
`(source, type, target)` and carry `first_site` + `occurrences`.

**11. Function modules are not objects.** `CALL FUNCTION 'Z_FOO'` names an FM; the
object is its function group. Without the `FUNCNAME → AREA` alias from `fugr.xml`, every
custom FM call dangles and function groups look unreferenced.

The scan also lists every function module it finds (`function_modules.tsv`), so a called
FM that a function group in the tree defines is typed `FUNC` in the member list and is
never reported as a reference to code that was not exported.

**12. `FORM = '...'` also matches ALV callbacks.** `I_CALLBACK_PF_STATUS_SET` and friends
are subroutine names, not forms. Restrict the pattern to custom-namespace names, then
resolve against the form objects that actually exist — that is what stops a scan
"finding" forms called `ALV_PF_STATUS_SET` and `TOP_OF_PAGE`.

**13. Names routed through a variable.** The highest-yield edge pattern in a typical
estate, and keyword-anchored regexes miss all of it:

```abap
lv_formname = 'ZXX_WM_002_BINLAB'.   " then passed to SSF_FUNCTION_MODULE_NAME
CALL FUNCTION lv_fmname.             " assigned from a literal earlier
lo_router->attach( iv_handler_class = 'ZCL_XX_REST_RESOURCE' ).
```

Collect every custom-namespace string literal and resolve it against the set of objects
that exist. A literal naming no real object costs nothing. Without this, an audit will
report large numbers of call sites as "permanently unreachable dynamic calls" when many
are only *keyword* unreachable — the target is right there as a literal.

**14. OO references.** A `ZCL_FOO=>` regex alone misses a class used through a reference
variable, a superclass, or an implemented interface. A meaningful share of objects
reported "unreferenced" turn out to be reachable via `TYPE REF TO`, `TYPE`,
`INHERITING FROM` or `INTERFACES`. `INTERFACES` may list several names before the
period, so it needs a two-stage pass.

**15. Parameter transactions.** A parameter transaction has no `<PGMNA>` at all; its
target is encoded in `<TSTCP><PARAM>` as `/*SM30 VIEWNAME=X`, `/NFBZ1 BKPF-BLART=CA` or
`@@FB50 ZFB50`. Without decoding those three forms, a large share of an estate's T-Codes
appear to have no entry point.

**15a. `WEBI` is a Web Service Definition, not a Web Dynpro application.** abapGit's
`webi` type is a SOAP endpoint published over function modules (`LCL_OBJECT_WEBI`,
payload `VEPHEADER`/`VEPFUNCTION`/`VEPPARAMETER` with `<IS_EXPOSED>`). Web Dynpro is
`wdyn`/`wdya`. Mislabelling it hides a live external API surface and attributes each
service by its own name instead of by the function modules it exposes. The
`<FUNCTION>` entries are the attribution: a web service IS what it publishes.

**15b. RFC-enabled function modules cannot be found by grepping the ABAP.** The literal
`REMOTE-ENABLED` is a comment abapGit does not serialise, so a body grep reports zero
RFC-enabled FMs in an estate that has dozens. The authoritative marker is
`<REMOTE_CALL>R` inside each `<item>` block of the function group's `*.fugr.xml`.

**15c. Custom table usage is invisible to a call-graph extractor.** `TABLES: ZXX_WF_TAB1.`
and `SELECT ... FROM zxx_wf_tab1` create no call edge, no literal and no OO reference,
so the estate's own data model contributes nothing. It should contribute twice: the
table becomes reachable instead of sitting in Unattached, and its NAME carries the
estate's naming convention. See trap 24a for what that costs.

### 32. A CDS extension that never says what it extends

`extend view C_JOURNALENTRYITEMBROWSER with ZZ1_...` -- the base view is the extension's
defining fact, and it is not an edge unless it is scanned for (`.baseinfo` lists only the
base view's own sources). Without it every extension, including every key-user custom
field (`ZZ1_*`), has nothing pointing at its module. `CDS_EXTENDS` is scanned,
definitional and an anchor.

### 39. An Adobe form interface that points at nothing

`<TYPENAME>` of each SFPI parameter (`ZXX_HR_COMP_STR`, ...) has to be an edge. Without
it a form interface has no data evidence, and the structures it is typed with have no
consumer. `SFPI_PARAM` is a composition edge.

### 41. Code inside form-interface XML, and the short external PERFORM

**Symptom:** a subroutine library with no event blocks is listed as "Report (no entry
point)" although it is called by `PERFORM entry(zxx_hr_payslip_sub)` in the
initialization code of an Adobe form interface.

**Two gaps at once:** (1) `*.sfpi.xml` stores the interface's ABAP one line per
`<FPCLINE>`, entity-escaped, and a scan that reads only the `<TYPENAME>` parameters never
sees it; (2) a call-graph regex that knows `PERFORM f IN PROGRAM p` but not the short
form `PERFORM f(p)` misses the same call in `.abap` files.

**Fix:** `scan.py` unescapes and scans `FPCLINE` code for external PERFORMs (both forms),
`CALL FUNCTION`, `SUBMIT` and standard tables; `PERFORM_PAREN_RX` covers `.abap` as well.
The library is then folded into the units of the forms that call it.

### 42. A form and its interface as two unrelated units; a same-name driver hides the link

**Symptom:** Adobe form interfaces listed as their own units ("Adobe form interface"),
separate from the forms built on them and from the programs that print them.

**Why:** when the scan records the form's `<INTERFACE>` nowhere, no edge joins form and
interface. Worse, a driver program often has the form's own name (program `ZXX_HR_FORM`
prints form `ZXX_HR_FORM`). Objects are keyed by name, so the program -> form call is a
self-loop and dropped: nothing reaches the interface at all.

**Fix:** `scan.py` emits `FORM_INTERFACE` (SFPF -> SFPI) from `<INTERFACE>`, and it is a
fold edge. The same-name program's walk reaches the interface through the shared node.
Expect the unit count to drop, and every share computed over units to move with the
denominator. Related: a maintenance T-Code (`/*SM30 VIEWNAME=`) keeps its "table
maintenance" role when its table is folded in as a member -- otherwise it reads as an
ordinary T-Code with custom code.

## Attribution

**16. Non-discriminating tables.** Material, customer and company-code tables are read
by everything — `MARA`, `KNA1` and `T001` typically top the hit counts by a wide margin.
Leave them in the fingerprint and every unit ticks the same module.

**17. Framework noise.** `LSVIM*` (SM30 table maintenance) is typically the single
most-called standard target in an estate. Left in the call fingerprint, it misclassifies
the function group of every maintained table. There is a validation gate specifically for
this: framework names must never appear in the evidence of a ticked unit.

**18. Look-alike name segments.** Two-letter tokens in the module position are very often
legal entities, plants, brands or architectural layers — not modules. Confirm each from
the objects' own short texts and blacklist the ones that are not modules. This is the
most common cause of one module owning half the estate.

**18a. A person's name is not a module signal.** A family rule matching developer names
(`ZDEVNAME`, "Devname") and the word `TEST` can label an estate's general-purpose
external RFC API — function modules doing sales orders, deliveries, PGI, FI down
payments and HR absences — as "developer scratch code", while the extracted content
(`BAPI_SALESORDER_CREATEFROMDAT2`, many discriminating tables) sits right there and the
name rule simply wins. Match on what an object DOES, never on who wrote it.

**18b. `LFA1` is not an FI table.** Vendor *general* master data is read by purchasing,
by sales for freight vendors, and by every form that prints a vendor address. Measured
against held-out truth, dropping it from the FI table set leaves read accuracy
essentially unchanged while removing the sole reason many objects get called FI. `LFB1`
(vendor company-code data) is genuinely FI and stays. The same argument already applies
to `KNA1`.

**19. Third-party code.** Vendored open source (abap2xlsx — several hundred objects —
abapGit, mocking frameworks) is not custom business code. Left in, abap2xlsx alone puts
dozens of UNCLASSIFIED `ZCL_EXCEL*` classes on sheet 1.

**20. A stray `$TMP.zip`.** One local-objects export sitting in a package-export folder
can claim tens of thousands of objects and bury every real package in the report. Drop
claims for objects the scan never saw.

**21. Sub-package folder logic.** `src/demos/` under `ACME_ZABAP2XLSX.zip` is
`ZABAP2XLSX_DEMOS`, not a package called `DEMOS`. Getting it wrong is how a third-party
demo sub-package escapes its own exclusion rule.

**21a. Change-API calls look like strong content evidence. They are not.** It is
tempting to treat `CALL FUNCTION 'BAPI_SALESORDER_CREATEFROMDAT2'` as proof of SD
ownership. Measured against held-out truth it is no better than table reads, and the
misses show why. A production confirmation posts goods movements (MM) and accounting
documents (FI); an SD utility posts through FI; a CO reposting calls the FI poster.
Calling a module's change API means "I trigger that process", not "I belong to it". Only
direct table *writes* earn authoritative status.

**21b. Write patterns match internal tables.** `INSERT lt_items`, `MODIFY it_data` and
`DELETE lt_rows` are the overwhelming majority of INSERT/MODIFY/DELETE statements in any
ABAP program. Intersecting the matches with the known standard-table set is what makes
the rule usable at all — without it, it fires on everything ever written.

**The intersection is not the whole filter.** An internal table or work area can be
*named* after a standard table, and `DELETE vbak WHERE ...` on one would be reported as
`writes:VBAK` at AUTHORITATIVE. See trap 44.

**21c. A DDIC object has no edges, so it has no evidence — and the reason column lies
about it.** Data elements, domains, table types and authorisation objects contain no
ABAP, so an `.abap`-only extractor gives every one of them in-degree zero. They then land
in Unattached under "DDIC / config (attributed via its consumer)", which is true of a
data element used by an attributed table and **false when nothing references it at
all** — and that sentence can end up covering hundreds of objects that are neither
attributed nor referenced. The composition is right there in the XML — `<ROLLNAME>` per
field, `<DOMNAME>`, `<ROWTYPE>`, `<TABNAME>` in a view's `DD26V`, `<CHECKTABLE>` per
foreign key — it simply has to be read. Check the consumer count before believing a
reason string that claims a consumer.

**21d. Edge direction is not one thing.** A domain inherits from its **consumers** (the
data elements that use it). A table type inherits from its **children** (its row type),
because a table type *is* its row type. Get it backwards and table types and maintenance
objects stay unattributed forever — they have no consumers at all, since what they point
at is their own definition. Definitional edges also have to be tried first: "this object
is that object" outranks "something that uses this object is MM".

**21e. Inheriting from a single donor can never satisfy a majority test.** A breadth
narrowing that asks for `max(2, (contributors+1)//2)` votes demands, with one donor, two
votes that cannot exist — so an object whose one donor is itself multi-module (a
maintenance object over a five-module table) inherits *nothing* and is reported as an
unexplained gap. Guard majority tests with `contributors > 1`.

**21f. `ORDERS` is an English word.** It is also a real SAP IDoc message type, so
resolving message types out of short texts attributes programs about production orders,
payment orders and sales orders to purchasing — each with the evidence line
`idoc-message:ORDERS`, each wrong, and the rule the only support for the tick. Read
message types from CODE only, where the literal sits next to `MESTYP`. Segment names are
safe from text because `E1KNA1M` cannot be anything else; the SHAPE is what makes it
safe, not the source.

**21g. Master data and customizing are not module evidence; documents are.** The rule
that demoted MARA, KNA1 and LFA1 applies to every table, and it is easy to forget when
adding a batch. Adding the sales-org and transportation *customizing* tables (TVKO,
TVTW, TSPA, TTDS, TZONE, TVRO) as discriminating fixes one report and tips R7D over its
five-table threshold on many others, each gaining a spurious SD tick. The shipment
*document* tables (VTTK, VTTP, VFKP) are the opposite and stay. A table can sit in
`std_tables` under a module AND in `non_discriminating_tables`: that combination says
"reading it proves nothing, but a structure NAMED after it is that module", which is
exactly what the name rules need.

**21h. One object, several types.** A generated table-maintenance dialog is a table, a
function group and a T-Code under one name. Coverage is keyed by name, so reading only
the first signal row throws away the table's field types — the only evidence any of the
three has — and leaves all three unattributed. Merge the rows per name.

**21i. A T-Code named after its own program.** `TRAN ZFOO` with `<PGMNA>ZFOO</PGMNA>` and
`PROG ZFOO` are one node, because objects are keyed by name. The `TCODE_PGM` edge is then
a self-loop and is dropped (trap 9), so when the program reaches nothing custom the unit
has no members — which is exactly the test for a parameter transaction. Such T-Codes
ship as "T-Code (parameterised - no custom code)" over real custom reports, with correct
ticks beside the label, so nothing looks wrong. Decide it from the signal rows, which do
keep the types apart: the T-Code's own `<PGMNA>` equals its name **and** a PROG row of
that name exists. The shared name alone proves nothing — a generated maintenance dialog
(trap 21h) is a T-Code, a function group and a table under one name with an empty
`<PGMNA>`, and that one really is parameterised. The entry-program column still comes out
blank for these units, because the edge is gone: on a T-Code row a blank entry does not
mean "no program".

### 30. `modules.not_modules` is a sentence no gate reads

Ruling a module out is the one config decision that can *destroy* an answer rather than
redirect it, and its whole justification is free text a human typed once.

A config may say:

```json
"QM": "1 object touches a QM table; no quality-management process in scope"
```

while the estate actually holds several QM units — smart forms, an inspection-results
printout, a rejection report. Every one is identified correctly by the ladder and then
has its answer discarded, because a ruled-out module has no column to tick. They ship at
**zero ticks and NONE confidence**, which any reader takes to mean *the tool could not
work it out*. The truth is the opposite: the tool had an answer and the workbook had
nowhere to put it.

Worse, the same decision can silently reverse an explicit instruction. A custom copy of
`IH09` that should tick PM as owner and MM as stakeholder (see §2a in `method.md`) has
its PM tick computed, dropped for being out of scope, and ships as MM alone — the exact
verdict the owner had corrected.

**The gate.** `a ruled-out module never silences a unit` — FAIL when a unit ends with no
tick at all and its `ruled_out_named` column names a ruled-out module. The gate reads
that structured column, never the notes cell (trap 45).

Choosing that trigger needs care, because the obvious trigger is wrong. Ruled-out
modules are named *routinely and harmlessly* on units that have another module anyway —
which is precisely what such reasons claim ("the objects touching RESB/STKO/STPO are
bundle BOMs, ticked MM"). So a mention count cries wolf. A unit left at **zero** ticks is
the unambiguous signal: there the exclusion did not reclassify the object, it silenced
it.

Two smaller defects come from the same decision:

**30a.** Family rules *labelled* `"SAP sample form: quality inspection (QM not in
scope)"`. A rule's label describes the rule; scope is a separate decision, and baking it
in means the evidence column contradicts the tick beside it the moment the decision
changes. Never put a scope verdict in a rule name.

**30b.** `primary_module` must not break ties on config list order (trap 25b) — and the
residual pass must not either. A transaction variant that inherits MM + PM from its
transaction must not name **MM** primary merely because MM is typed first under
`modules.core`, contradicting the very unit it inherited from. A unit whose ticks came
from a donor must take the **donor's** primary where it also ticks it: the donor reached
that verdict with its full evidence, which is by definition more than the inheriting unit
has.

### 33. Namespaced standard names stripped before the wrapper table sees them

If `std_name_wrappers` is matched against `strip_namespace(name)`, `^/IWPGW/` can never
fire and `/IWPGW/BADI_TGW_TASK_DATA` stays on the research list after it has been
answered. The raw namespaced name is the first candidate.

The mirror image is on the call side: a `/IWBEP/CX_MGW_...` call read without its leading
slash is `IWBEP...`, which matches the PM call prefix `IW` -- and an HR leave-request
entity ticks Plant Maintenance. So the slash is kept, a namespaced name is never matched
against a two-letter call prefix, and `IWBEP/ IWFND/ IWCOR/` are in `std_call_ignore`.
**Not** `/IWPGW/` or `/IWWRK/`: they are legitimate enhancement anchors, resolved by
`std_name_wrappers`, and the framework-noise gate fails any unit whose evidence cites an
ignore-list entry.

### 34. R3 and the worklist disagree about the same anchor

An anchor has to be resolved the same way everywhere. If the research worklist and the
residual pass resolve it through `wrapper_hits OR std_anchor_hits` while unit
attribution's R3 fallback uses only `std_anchor_hits`, adding a standard exit name to the
wrappers removes it from the research list while the CMOD project hanging off it stays
UNCLASSIFIED. All three consult both tables.

### 35. Catalog IDs are titles written with underscores

Fiori launchpad catalogs and groups (WDCC) carry nothing but a title or an ID:
`ID:X-SAP-UI2-CATALOGPAGE:Z_Manage_Bank_Accounts`. A multi-word keyword never matches it
as written. R8 also tries multi-word keywords against the text with `_` read as a space.

### 36. `^ZEXCEL` is abap2xlsx -- except when it is not

The shipped third-party pattern also catches a customer object that merely starts the
same way -- `ZEXCEL_SHEET`, say, a table-maintenance T-Code -- on an estate with no
abap2xlsx at all. Site escape hatch: `third_party.keep_names`. Check what a third-party
pattern caught before trusting it.

### 37. "MAINTENANCE" and "MAINT" usually mean TABLE maintenance

Generated table-maintenance function groups are titled "Extended Table Maintenance
(Generated)" / "View Maintenance: Overview Screen X", and Z names use `_MAINT` for SM30
wrappers. A PM keyword `MAINTENANCE` or a token `MAINT -> PM` therefore ticks Plant
Maintenance on HR, FI or any other table-maintenance object, even on an estate with no PM
tables at all.

So neither is in the shipped defaults: the PM keywords are `PLANT MAINTENANCE`,
`MAINTENANCE ORDER`, `MAINTENANCE PLAN` and `MAINTENANCE NOTIFICATION`, and `MNT` /
`MAINT` are not in `token_map`. An estate that really names Plant Maintenance objects
`*_MAINT_*` adds the token under `knowledge.naming.token_map` in its own config. A
generated maintenance function group's module is its TABLE's, which is why pay-scale and
work-schedule data elements are in `std_data_elements`.

### 38. Confidence from what the code DOES, when packages mean nothing (`tuning.content_corroboration`)

HIGH needs an authoritative signal, and the usual one is R1 -- a package that means a
module. On an estate whose packages are mixed-purpose (one "customer development"
package, a general "ABAP dev" package) R1 never fires, and the HIGH share stays low
however good the other evidence is. There, confidence can come from the tables the code
references and writes instead.

R7C (opt-in, per estate) raises a module to AUTHORITATIVE when a rule that does NOT read
data (name, family, anchor, entry) named it AND the unit's own data confirms it: standard
tables it references or writes, standard APIs that write a module's tables
(`HR_INFOTYPE_OPERATION`, `BAPI_ACC_DOCUMENT_POST`), a CDS view's FROM/association
sources, and the standard data elements of the custom tables/structures it reads
(`USES_TABLE`, `SFPI_PARAM`, a table type followed once to its row). It adds no ticks. It
does NOT promote a lone read -- that stays the weak signal it is -- and it does not count
`CDS_EXTENDS`, which is usually where the name tick came from (one source agreeing with
itself).

Enable it only next to a content-vs-name agreement measured on that estate. The units
that stay below HIGH afterwards are mostly the ones that touch no standard data at all:
parameterised T-Codes, stubs, hooks, custom-table-only code.

### 44. A statement on an internal table named after a standard table is not a database write

`DATA vbak TYPE STANDARD TABLE OF vbak ... DELETE vbak WHERE ...` and `INSERT bkpf INTO
TABLE lt_bkpf` are statements on internal tables. Matched as writes, they tick SD and FI
at HIGH on a report that writes nothing, with the evidence `writes:VBAK`.

**Fix:** unambiguous Open SQL forms always count (`INSERT INTO t`, `INSERT t FROM`,
`UPDATE t`, `DELETE FROM t`); `MODIFY t`, `DELETE t` and `INSERT t.` count only when `t`
is not declared as data in the object or the includes compiled with it, or when a
`TABLES t` statement exists.

**What stays broad on purpose:** the `tables:` evidence. It lists every standard table
the code *references* -- including `DATA ls TYPE vbak` -- because it is a data-model
signal, not a claim about database reads, and R7, R7D, R7C and the agreement gate are all
measured with that meaning. Narrowing it to `SELECT`/`JOIN` takes corroboration, and
sometimes the only evidence, away from units whose code is plainly built around a
module's documents. Strictness belongs to the AUTHORITATIVE rule (writes), not to the
INFERRED one.

### 46. "Not decided" and "decided: none" sharing a value

If `init` writes every package it finds into `packages.map` as `[]`, and `[]` also means
"this package carries no module meaning", every test for an unmapped package is "key not
in map". A package nobody has looked at then shows `unmapped: 0`, is absent from the
discovery report, passes the gate, and is described in the workbook as a deliberate
generic package.

**Fix:** `null` is undecided, `[]` is the decision. Only a decision counts as mapped.

### 47. Short transaction patterns match ordinary name segments

A custom name is matched against the wrapper patterns segment by segment, and
`^F[-_]?\d`, `^MD\d`, `^IP\d`, `^CO\d`, `^RF..` are short. Unchecked, `ZMM_F4_VENDOR`
ticks FI (F4 is the search-help key), `ZCL_MD5_HASH` PP, `ZWM_RFID_SCAN` FI, and a program
whose only call is `MESSAGE_TEXT_BUILD` ticks MM through the call prefix `ME`.

**Fix:** a segment that starts like a transaction code must have the shape of one (two
digits, or a one-digit code shape); a two-letter call prefix needs a digit or a separator
next when the call target is function-module-shaped (has an underscore); a transaction-
or program-shaped target (`FBV2`) is matched by prefix. Standard names -- an entry
transaction, an anchor -- are exempt.

## Reporting

**22. Dangling references inflate the reconciliation.** Closures legitimately reach names
that do not exist in the tree — code referencing packages that were never exported.
Intersect member sets with the scanned universe before counting, or the identity
overshoots by exactly the dangling count.

**23. Hardcoded numbers in prose.** Zip counts, file counts and "N-of-N" figures typed
into a legend go stale the moment a package is added. Compute every figure in the legend
and narrative from the pipeline's own stats files.

**24. A metric that measures the wrong thing.** A multi-module "healthy band" guessed
before any data exists will mislead. As edge extraction improves, objects that stood as
their own single-tick rows are correctly folded into units, so the *denominator* shrinks
while the multi-module count actually *falls* — and the ratio rises. The ratio goes up on
**better** attribution. The real over-attribution test is the breadth distribution (how
many core modules a single unit ticks); the band survives only as a loose sanity bound.

**24a. A program's title and header comment are often copied from another program.**
Programs titled "Asset Master Data", whose header comments claim to be other programs,
can turn out to touch exactly one custom table — a workflow table — and be
workflow-status programs, with the description, the TRDIR application area and the
header comment all wrong together. Where a row rests only on a description it belongs at
LOW confidence, and the estate's own table names are the better evidence.

**25. A stale copy of the deliverable.** A hand-made copy in a second folder goes stale
without anyone noticing — wrong unit counts, a missing package — while the canonical copy
moves on. Mirror on every render, or keep exactly one copy.

**25a. Silence must count as silence.** A content/name cross-check that scores an empty
"content opinion" (a unit whose table evidence is a single hit on a single table) as a
*disagreement* instead of skipping it reports agreement far below the true figure. A
cross-check that counts no-opinion as conflict will always look broken, and will be
ignored — which costs you the check.

**25b. The first module in `modules.core` silently wins every tie.** If `primary_module`
breaks ties on `-all_modules.index(m)`, whichever module a consultant happened to type
first becomes the owner of every genuinely two-sided unit. The symptom is a leading
module whose *primary* share sits within a point of its *tick* share, which cannot be
true of real code. Break ties on how many distinct rules named the module instead:
order-independent, and two agreeing signals really are better evidence than one.

**25c. The infrastructure gate is an absolute number.** A fixed `fanin_gate` finds the
logging class in a large estate and misses a general-purpose RFC API with a few dozen
callers in a smaller one — which then lends its standard tables to every caller through
R7/R7D. Symptom: the module-share gate fails and the evidence lines on the excess ticks
all name the same member. `naming.infrastructure_objects` declares what the counter
missed.

**25d. A standard transaction can OWN one module and DISPLAY another's data.** `^IH\d`
→ PM is right about the owner and silently loses the subject. `IH09` is *Display
Material*: its program is `RIMARA20`, a report over MARA. It is genuinely a Plant
Maintenance transaction — that is why it offers branches to the maintenance order
(`AUFK`) and the notification (`MELD`) — and what it puts on the screen is the material
master, which MM maintains through `MM01/02/03`. Both facts matter, and a rule table
that allows one module per pattern can only keep one of them.

The failure mode is not a wrong tick, it is **no tick at all**: on an estate that rules
PM out of scope, a parameter transaction over `IH09` and its variants resolving to PM
only are all reported as "out of scope by decision" and carry no module. Naming both —
owner first — makes PM suppressed and MM ticked, and the objects survive either way.

Two habits follow. Resolve the **program**, not the T-Code: a transaction variant
carries `<GUI_PROG>`, and a standard program name embeds its table (`RIMARA20` → MARA,
`RIEQUI20` → EQUI) where four characters cannot. And when you add a T-Code family
pattern, check the members that do something different and list those exact codes ahead
of the family — the first match wins.

**25e. Text keywords must be anchored at a word START.** A plain substring test matches
the keyword `API` inside the German word *Papiere*, filing an SAP quality-management
sample form under external interfaces. Anchor the START only, never the end: keyword
lists hold word STEMS so they catch inflected forms — a German list holds `BESTELL` to
match `BESTELLUNG` and `BESTELLUNGEN`, and a trailing boundary would break every one.

**25f. A form's title is extracted and then thrown away.** `<TDTITLE>` is not obviously
a description, so it is easy to leave out of the tag map — and then every SAPscript form
in the estate reports "no short text" and falls into "nothing here", even when a title
such as **"Certificate of Origin EU"** or **"RFDUZI00 Interest Calculation"** names the
form's purpose or its own print program, and thereby its module. Two follow-ons: the
languages cannot be paired by zipping `<TDSPRAS>` with `<TDTITLE>` (the header block
carries a language key of its own, so the lists differ in length and zipping returns
another language's title for `E`) — find the first title *after* the matching key. And
among ASCII fallbacks the SHORTEST wins, because a keyword list is far likelier to hold
the English words than, say, the Norwegian ones.

**25g. Only the first short text reaches the rules.** Objects routinely carry several,
and the first is often the least useful: a SAP Query InfoSet is named after itself and
describes its data sources in the field-group texts ("Conditions (Header)", "Change
document header"). Collect them all — but read them from the LAST-resort rule only, or a
long text starts outweighing real signals.

### 31. Activated SAP-standard OData services are not custom code -- and excluding them must not look like a coverage hole

On an S/4 estate a large share of the objects can be Gateway hub registrations (IWSG +
IWOM) of **SAP-standard** services -- `ZFAP_MANAGE_PAYMENT_BLOCKS_SRV_0001` is
`FAP_MANAGE_PAYMENT_BLOCKS` activated under a Z technical name. Left in, they are rows of
configuration in an index of custom code.

Excluding them exposes a second defect when the per-object coverage pass does not know
about exclusions: excluded objects get no row, so every one of them reports as
**unaccounted** and the gate fails on a correct decision. Excluded-by-decision is
therefore an accounted state of its own on the Objects sheet (`how = excluded`, note =
the recorded reason), counted in `accounted_for` and kept out of the in-scope tick-rate
denominator. Site config: `exclusions: [{label, reason, pattern | names | names_file}]`
-- a reason is mandatory.

**Judge "standard" by CONTENT, never by name.** `IS_SAP_SERVICE=X` is missing on services
registered through `/IWFND/CL_MGW_ACTIVATION_API`, and `BEP_SVC_TECHNICAL_NAME` is
*always* a Z-copy made by the hub -- it proves nothing either way. The test that holds:
the external service name is outside the customer namespace AND the model uses only the
standard proxy data provider (`/IWFND/CL_MGW_RUNT_RCLNT_PRXY`), with no Z backend
model/service and no model-inheritance entry. Anything failing that stays in scope.
Exclude with the service its ICF node (`ICFALTNME` = the service, handler only
`/IWFND/CL_SODATA_HTTP_HANDLER`) and its SU24 default (SUSH `DISPLAY_NAME` =
`R3TR IWSG <service>`). Where a "standard" app IS customised, the change lives in a
separate object -- a CDS extension, a BAdI, a redefined DPC -- and that object keeps its
row.

### 40. "No entry point" is not "dead code" -- ask who calls it

**Symptom:** T-Codes labelled "parameterised - no custom code", and function groups and
classes labelled "(no entry point)", are read by the owner as dead code. Most of them are
not: SAP calls them through configuration that no abapGit export contains.

**What each one really is, and the evidence that says so (all from content, not names):**

| Looks like | Really | Evidence the scan records |
|---|---|---|
| class, no entry | BAdI implementation | implements `IF_BADI_INTERFACE` / `IF_EX_*`, or `CL_IM_*` with an SXCI/ENHO (`CLASS_INTF`) |
| class, no entry | HR infotype class | inherits `CL_HRPA_INFOTYPE_NNNN` (`CLASS_SUPER`) |
| class, no entry | workflow class | implements `IF_WORKFLOW` / `BI_OBJECT`, named in a PDTS task |
| class, no entry | RAP query provider | named by the custom entity's `@ObjectModel.query.implementedBy` (`CDS_QUERY_IMPL`, a fold edge) |
| function group, no entry | generated table-maintenance dialog | the TOBJ's `<AREA>` (`TMG_AREA`), or `TABLEFRAME_` / `TABLEPROC_` FMs |
| function group, no entry | BTE implementation | holds an FM ending `INTERFACE_nnnnnnnn` / `PROCESS_nnnnnnnn` (`FUGR_FUNCTION`) |
| function group, no entry | workflow agent rule | FM has `AC_CONTAINER` + `ACTOR_TAB` (`WF_AGENT_RULE`) |
| program, no entry | infotype subscreen / module pool | `ZPnnnn00` / `MPnnnn00`, text "Subscreen for Infotype" |
| program, no entry | F110 payment medium / OB78 correspondence / GGB0 exit pool | copy of `RFFO*` / `RFKORD*` / `RGGBS*` |
| parameterised T-Code | SM30 / SM34 maintenance, SAP Query, standard report | `VIEWNAME` / `VCLNAME` in the parameter, `AQ…==` program, non-custom `<PGMNA>` |

`units.framework_role` / `units.tcode_kind` assign these; the dashboard's **Who calls it**
section groups every unit by what starts it, and only "No caller found" is a candidate
for removal. Leftovers keep the phrase "no entry point" so the legend and validator still
count them.

**Trap inside the trap:** a function module named exactly like its function group
(`ZXX_HR_GET_VACATION`) loses its `FUGR_FUNCTION` edge as a self-reference, so
"no function modules" alone would call it empty. Emptiness is decided by size as well
(`tuning.stub_max_loc`, default 20 lines).

### 43. The correction baseline must be the workbook's own build, not "the latest build"

If `render` overwrites one baseline file on every run and `overrides --ingest` diffs a
returned workbook against it, tuning a rule while the workbook is out for review turns
every tick the rule moved into a correction signed by the reviewer when the workbook
comes back unedited -- fabricated `ADD` / `REMOVE` rows, which are then applied last on
every future build.

**Fix:** each render keeps `baselines/<build id>.tsv`, the workbook carries the id on its
`Build` sheet, and ingest diffs against that build or refuses.

### 50. A manual review that leaves no record

If `validate` rewrites `spotcheck_sample.csv` with empty verdict columns on every run and
nothing reads the verdicts back, a deliverable cannot say whether anyone reviewed it, and
a reviewer who re-runs the gates loses their work.

**Fix:** verdicts are carried across runs while a row's ticks are unchanged, the outcome
is computed against the acceptance levels, and the workbook, appendix and validation
report state it -- `NOT PERFORMED` included.

## Engineering

**26. Non-determinism from set iteration.** Python randomises string hashing per process,
so iterating a `set` into a `Counter` makes insertion order — and therefore tie-breaking
and evidence-clause order — differ between runs. `sorted()` before counting. Without it,
"a rerun is byte-identical" quietly stops being true, which is what a consultant's
diff-based review depends on.

**27. `csv.field_size_limit`.** The `members` and `evidence` columns exceed Python's
default field limit on large units, and the failure is an exception mid-read, not a
truncation. Raise it in every module that reads these files.

**28. Stale intermediates on a mid-pipeline restart.** The caching that makes rule tuning
take seconds also means changing an early-step input and restarting late silently builds
on out-of-date files: change `packages.excluded`, restart at `attribute`, and third-party
rows survive into an otherwise clean-validating workbook — caught only by the
adversarial third-party check. Hence the fingerprint stamps: each step records the
config sections it depended on, and a later step refuses to start on inputs that have
since changed.

**29. Two places computing the same number.** When the held-out agreement is computed
independently by the step that builds the package map and the step that validates it,
the two can disagree — because one resolves an object name to its first package and the
other to its last. A few object *names* legitimately belong to two packages under
different object types. Define the comparison once, import it in both places, and make
the rule explicit: a name agrees if **any** package it maps to matches **any** package
the held-out source reports.

**29b. A rule measured on one estate is not measured.** A rule change can look right on
the estate it was written for and smear another: R7D as "every module with 5+ tables"
when the accuracy was measured on the top module only; the customizing tables above;
R18 as a STRONG rule (a production-cost report becomes an MM owner on one field type).
Run `scripts/regress.py` over at least two estates before shipping a rule change —
defects of this kind are invisible from one estate.

**29c. The frozen deliverable is not a baseline.** Comparing a new run against the last
shipped workbook only works if the shipped workbook came from the same rule set. A
shipped CSV whose `rules_fired` column names fewer rules than the current ladder
predates those rules, and the apparent jump in multi-module attribution is almost
entirely their doing. Check which rules produced a baseline before drawing a conclusion
from it.

**29d. A regex holding a literal control character never matches, and nothing
complains.** This is the worst failure mode in the whole tool because it is completely
silent, and JSON hands it to you: the two-character escape for backspace is
backslash-b, so a word boundary written the obvious way in a config pattern decodes to
chr(8) while the file on disk looks perfectly innocent. It must be written with a
DOUBLED backslash. A shell heredoc does the same thing to Python source.

Patterns dead this way can go unnoticed for a whole project: custom-table detection from
`SELECT...FROM`, from `INSERT/MODIFY/UPDATE` and from `DELETE FROM`; outbound
`CALL FUNCTION ... DESTINATION`; and tokens inside family rules. Reviving them multiplies
the custom-table references found and surfaces outbound RFC calls previously reported as
zero.

Two consequences worth internalising. `check_no_control_chars` refuses to load such a
pattern — but scan the DECODED values, never the file bytes: a check that reads raw text
finds none of them, because on disk they are an innocuous backslash and a b. And when a
dead token comes back to life, expect the gates to move: revived tokens can turn out to
be far too broad and need narrowing, which nobody could know while they never fired.

**29e. Whitespace in a T-Code parameter string.** `/*SM30 VIEWNAME= ZFOO;` — one space
after the equals — parses as nothing, so the T-Code has no members, the table it
maintains is never linked, and the row carries no evidence at all, while its sibling
written without the space resolves fine. Allow optional whitespace around every `=` in
TSTCP decoding.

### 45. A gate that parses a display cell

A gate that finds its modules with a regex over the `notes` cell reads whatever the cell
happens to show: when the cell holds the first three notes and the ruled-out note is
appended last, a unit with three shared-infrastructure members passes *a ruled-out module
never silences a unit* at zero ticks. A substring test over the whole evidence text has
the opposite defect: a program named `ZSD_ADDRESS_LIST` fails the framework-noise gate
because `SD_ADDRESS` is on the call ignore list.

**Fix:** a gate reads a structured field (`ruled_out_named`) or the specific objects an
evidence clause cites as called -- never prose meant for a reader.
