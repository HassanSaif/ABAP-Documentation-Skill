# Object families — where names hide, what belongs to what

> **Read this when:** classifying scope in Phase 1/2, before deciding whether an object gets its own
> document, when enumerating the files of a composite object (OData service, RAP application, BSP app,
> BOR type, query), and whenever a family in the object-type census is not one you recognise.
> Reference file of the `abap-documentation` skill. RAP specifics are in `rap-applications.md`; SICF,
> parameter transactions and maintenance objects are in `sicf-transactions-maintenance.md`.

Contents: Naming and placing a document · Executable ABAP outside `*.abap` · Hidden-name patterns ·
Host and satellite families · Host families without ABAP files · Classes are usually satellites ·
The direction problem · Object-type census · Composite object families

---

## Naming and placing a document — real names, one host, `**Covers:**`

**A family document must be filed under the name of a REAL object.** When one document covers several
related objects — numbered siblings, forked generations, a composite and its members — it still has to be
named after an object that exists in the inventory, never after the stem the family shares. A file named
for a stem that no object carries is reported by the validator as an **orphan**, and the gap it was written to
close stays open — unless it declares its members on a `**Covers:**` line (see below). Pick the member the family is reached through (the
one behind the primary transaction, or the composite object if one exists) and name the file that, with
every other member named in the header line so a search on any of them lands there. The orphan count is
what distinguishes a safe stem from an unsafe one, and it costs one validator run to check.

**One host object, one document — even when the object spans families.** A RAP service binding, its
service definition, its behaviour definition and its root CDS view are *one* host; so are a T-Code and the
program it exists to start. Put the document wherever the object's centre of gravity is, name the
alternatives in that doc's title or quick-facts line so a search from any direction finds it, and never
create a parallel file for the same object under a second area. Before creating any doc, search every area
folder for the name.

**The `**Covers:**` line.** A document that accounts for more than the object it is named after says so on a
line directly under its title / quick-facts block:

```markdown
**Covers:** ZXX_T1, ZXX_REPORT, `ZCL_XX_HELPER`, ZZ1_XX APPROVAL
```

- Names are separated by commas or semicolons; backticks are allowed; a name may contain spaces and hyphens
  (e-mail template IDs). Prose works too — `class `ZCL_XX_A` and its superclass `ZCL_XX_B``. List the
  document's own object first — it costs nothing and reads better.
- **Say the kind when it matters.** A kind word beside a name — in parentheses after it or as a word before
  it — limits the credit to that family: `` `ZXX_F` (form) `` accounts for the form only;
  `` `ZXX_F` (form and print program) `` for the form and the program of the same name;
  `` `ZXX_T` (T-Code, table, maintenance object, generated function group) `` for the T-Code and the group.
  A name written without a kind is credited in every family that has an object of that name — **except the
  document's own name**, which without a kind stays within the document's own area.
- **A shared name alone is never a credit.** `forms/ZXX_F.md` does not account for a program that happens
  to be called `ZXX_F` too; the validator lists such a gap with a hint. Either that program is documented
  elsewhere (usually by the T-Code that starts it), or this document covers it and must say so with the kind.
- `validate.py` credits the names on the line as documented, and `render_indices.py` links those objects to
  the covering document in the index pages (`via Covers`).
- A document whose own name is not an inventory object (a catalogue such as `workflow/EMAIL_TEMPLATES.md`) is
  **not** an orphan when its `**Covers:**` line names at least one real object. A document that describes a
  surface with no enumerable members can opt out with `<!-- family-doc: <reason> -->` in its first 30 lines.
- Two credits need no `**Covers:**` line: a program whose T-Code is documented (and the reverse), and a BOR
  object type whose program is documented (and the reverse) — **provided the crediting document names the
  linked object**, and is not a pointer document (a Thin / Stub doc without the 11 sections accounts for
  its own object only).
- A listed member is *credited*, not *described*: verify each one against the source before listing it.

---

## Executable ABAP lives outside `*.abap` files - every sweep must say which files it read

A defect sweep that globs `*.abap` silently skips real, running code. abapGit serializes several object
families as XML with the ABAP **inside** an element, where no source-file glob will ever see it:

| Family | File | Where the ABAP hides |
|---|---|---|
| Adobe form **interface** | `*.sfpi.xml` | `<FPCLINE>` elements - the interface's initialization/code section |
| Adobe form | `*.sfpf.xml` | code nodes in the form hierarchy (plus a `.xdp` layout, which is not ABAP) |
| Smart Form | `*.ssfo.xml` | program-line nodes |
| Enhancement implementations | `*.enho.<hash>.abap` | a real `.abap` file, but the **hash filename** means a glob on the object's name misses it |
| Dynpro flow logic | `*.prog.screen_NNNN.abap` | module calls and `FIELD`/`CHAIN` statements |
| Table maintenance events | `*.tobj.xml` `TVIMF` | names a form routine that lives in the generated FG |

The consequence is not theoretical: form interfaces routinely carry `BREAK-POINT` statements and hard-coded
`SY-UNAME` tests that run every time a document prints, and an `*.abap`-only scan reports zero of them.

**Rule: whenever you state a repository-wide count, state the file set it was measured over.** "187 occurrences"
is not a finding; "187 occurrences in `*.abap`, which excludes the form XML" is. If a later sweep widens the file
set, the earlier number is not wrong - it was scoped - but only if the scope was written down.

A practical sweep set for this kind of measurement:

```bash
# ABAP that a *.abap glob misses
find . -name "*.sfpi.xml" -o -name "*.ssfo.xml" -o -name "*.sfpf.xml"
# strip the XML wrapper before matching, or matches land on entity-escaped text
#   <FPCLINE>if sy-uname eq &apos;NAME&apos; .</FPCLINE>
```

Note the entity escaping: a literal inside XML-serialized ABAP is `&apos;NAME&apos;`, not `'NAME'`, so a grep
written for source files matches nothing even when pointed at the right file.

---

## Hidden-name patterns — extract these from inside the XML

Build a `disk-name → logical-name` map before classifying scope. The skill harness does this automatically; here's the field map it uses:

| Object family | File glob | On-disk source | Logical name field(s) inside XML | Notes |
|---|---|---|---|---|
| Transaction codes | `*.tran.xml` | `<TCODE>` | `<PGMNA>`, **`<PARAM>` (TSTCP)** | A T-Code with an empty `<PGMNA>` is **not** a dead end — the real target is encoded in `<PARAM>`. See `sicf-transactions-maintenance.md` → "Classifying a parameter transaction". `extract.py` classifies it into the `target_kind` / `target` columns of `tran.tsv`. |
| SICF nodes | `*.sicf.xml` | `<ICF_NAME>` (may be an SAP-generated identifier) | `<ICFALTNME>` | Alias is what URLs use via Gateway alias resolution. Decisions about "bespoke vs auto-activation" must use the alias, not the filename. |
| OData services (definition) | `*.iwsv.xml` | filename root | `<TECHNICAL_NAME>` / `<EXTERNAL_NAME>` / `<VERSION>` / `<CLASS_NAME>` (rows of table `/IWBEP/I_MGW_SRH`) | Filename usually matches; capture both. `CLASS_NAME` is the generated data provider class. |
| OData service groups | `*.iwsg.xml` | filename root | `BEP_SVC_TECHNICAL_NAME` / `BEP_SVC_SERVICE_NAME` — stored as **`<NAME>`/`<VALUE>` rows** of table `/IWFND/I_MED_SIN`, not as elements of their own; `<SERVICE_NAME>` in `/IWFND/I_MED_SRH` | High-cardinality (often hundreds); group by `BEP_SVC_SERVICE_NAME`. |
| OData model definitions | `*.iwmo.xml` | filename root | `<TECHNICAL_NAME>` / `<VERSION>` / `<CLASS_NAME>` (table `/IWBEP/I_MGW_OHD`) | `CLASS_NAME` is the generated model provider class. |
| OData model assignments | `*.iwom.xml` | filename root | `<MODEL_IDENTIFIER>` + `<EXTERNAL_NAME>` + `<SAP_SYSTEM>` | `EXTERNAL_NAME` strips `_0001_BE` suffix — use it as the friendly name. |
| OData vocabulary bindings | `*.iwvb.xml` | filename root | `<ANNO_TECH_NAME>` + `<SERV_TECH_NAME>` | `_VAN` suffix on annotation name is internal; the service name is what consumers reason about. |
| Enhancements | `*.enho.xml` | the filename (the XML carries no name field) | `<TOOL>` = `HOOK_IMPL` / `BADI_IMPL` / `CLASENH`. Hook: `<ORIGINAL_OBJECT>` (`ORG_MAIN_TYPE` / `ORG_MAIN_NAME` / `PROGRAMNAME`). BAdI: `<SPOT_NAME>`, `<BADI_NAME>`, `<IMPL_CLASS>`. Migrated classic BAdI: `<MIG_BADI_IMPL>` | The hidden field is the **target** — what the impl extends. Document both. |
| Classes | `*.clas.abap` + `*.clas.xml` | class name (matches filename) | `<CLSNAME>` — usually matches. The **superclass is not in the XML**: read `INHERITING FROM` in the source | DPC/MPC base classes (auto-gen by Gateway) skip per-object docs; they ride on their OData service doc. |
| Function groups | `*.fugr.xml` | FG name | `<FUNCTIONS>` rows: `<FUNCNAME>` + **`<REMOTE_CALL>`** (`R` = remote-enabled). The FM's source file does **not** carry the RFC flag, and the group's includes are serialized in the same `<grp>.fugr.<member>.abap` shape as its FMs — the `<FUNCNAME>` list tells them apart | RFC-enabled FMs are external-API touch points and bump the FG into "substantive". |
| Programs | `*.prog.abap` | program name | title = text-pool entry `ID = R` in `<TPOOL>` (there is no description field in `PROGDIR`; the first `<DESCRIPT>` in the file is a *screen's*); `<SUBC>` = program type | |
| CDS views | `*.ddls.asddls` | DDL source name (the repository object; `view_name` in `ddls.tsv`) | the entity name after `define view [entity]` (`entity_name`) and the `@EndUserText.label` annotation | For a view entity both names are the same; for a classic CDS view they may differ, and ABAP selects from the entity name. A doc may be filed under either. |
| **Authorization defaults (SU22/SU24)** | **`*.sush.xml`** | **an opaque 30-char hash** — the filename carries *no* hint of what it guards | **`<DISPLAY_NAME>`**, formatted `R3TR <TYPE> <NAME>` (e.g. `R3TR IWSV <service>`, `R3TR IWSG <group>`, or a bare FM name for type `RF`) | **The single most security-relevant family in a repo, and the easiest to miss.** Each object records which authorization objects guard an externally-callable object: `<USOBX>/<OBJECT>` names the auth object (`S_SERVICE`, `S_RFC`, `S_START`), `<OKFLAG>` = `X` means *checked*, and `<PR_TEXT>` = `No` (where the serializer writes it — not every release does) means **no default values are proposed to role maintenance** — the check is enforced but role builders get an empty proposal, which is where blanket grants come from. Found only by content search (rule 11). Many extractors omit this family entirely — verify it is in your inventory before trusting any "no authorization check" statement. |
| **E-mail templates** | `*.smtg.xml` | filename **truncated at the first space** | **`<HEADER><ID>`** — may contain **spaces and hyphens** (`ZZ1_PO APPROVAL`, `ZZ1_XX-YY_APPROVED_CONTRACT`); `<CDS_VIEW>` = placeholder data source; `<PARENT_ID>` = SAP template it was copied from | Key templates by `<ID>`, never by filename. A coverage tool that tokenises names on `[A-Z0-9_/]` cannot see these IDs — give declarations (`**Covers:**`) a parser that accepts inner spaces and hyphens. |
| **SAP queries** | `*.aqqu.xml` | **`<user group><spaces><query>`** | `AQGQCAT`: `<NUM>` = user group, `<QNUM>` = query, `<CLAS>` = InfoSet; title = `AQGTQ-TEXT` where `HEAD = X` | The **last** whitespace token of the stem is the query, the first the user group. InfoSets (`*.aqsg.xml`) and user groups (`*.aqbg.xml`) are its satellites. |
| **BSP / UI5 applications** | `*.wapa.xml` + one sibling per page, `<app>.wapa.<page>` | `<APPLNAME>` | `<APPLCLAS>` (`/UI5/CL_UI5_BSP_APPLICATION` = deployed UI5 app); **`<app>.wapa.manifest.json`**: `sap.app.id` and `dataSources[*].uri` — the OData service the app calls | The manifest is the only file that links a front end to its back-end service. Read it, then document the app in (or beside) that service's document. |
| **BOR object types** | `*.sobj.xml` (+ program `*.prog.xml`, `SUBC = S`) | object type | `TOJTB`: **`<PARENT>`** (supertype — empty means stand-alone), `<PROGNAME>`, `<KEY_CONVERTER>`; `SWOTDV-VERBTYPE` M/A/E/K = method/attribute/event/key | `PARENT` decides everything: a **subtype** inherits SAP's implementation and can be a delegation target; a **stand-alone** Z type has its own program, often a verbatim **copy** of SAP's (SAP note markers, German comments) that SAP corrections no longer reach. The program's name usually differs from the type (`ZBUSnnnn` → `ZZBUSnnnn`). |

**Filename forms that break naive parsing.** abapGit does not always write `<name>.<ext>`:

- Some families use **`<name><whitespace><version-or-hash>.<ext>`** — e.g. `myservice                     0001.iwsv.xml`,
  `mynode 13f9712dd22141245452904ed.sicf.xml`. Deriving the object name requires splitting the stem on whitespace
  and taking the first token; using the whole stem yields a key that matches nothing and makes a correct index look
  empty.
- Some families use a **pure hash** with the real name only inside the XML (`*.sush.xml`, above).
- Objects can be filed in **nested sub-package folders** — `<pkg>/src/<subpkg>/...`, not only `<pkg>/src/`. Walk
  recursively (`os.walk`, `find`), never a single-level listing, or objects vanish from counts with no error.

**Repeated tag names.** A tag can be used as *both* a row wrapper and a field inside that row — SICF's handler
table is the canonical case:

```xml
<ICFHANDLER_TABLE>
 <ICFHANDLER>                                   <!-- row wrapper -->
  <ICFORDER>01</ICFORDER>
  <ICFHANDLER>CL_SOME_HANDLER</ICFHANDLER>      <!-- the actual field -->
 </ICFHANDLER>
</ICFHANDLER_TABLE>
```

A non-greedy regex `<TAG>(.*?)</TAG>` matches wrapper-open to field-close and returns a block of XML. Parse the
tree, or match only the leaf form `<TAG>([^<>]+)</TAG>`. **Anything stored as a table must be read as a table** —
taking "the" value yields one entry and silently discards the rest.

**Two complementary cross-cutting checks:**

- **Cross-package splits:** A SICF node may be in package A while its OData impl is in package B. Never assume colocation. Grep references both upstream and downstream.
- **Dead code:** A registered object with an empty implementation (e.g. an empty DPC class behind an activated SICF node) is *not* "not yet documented" — it is dead code and must be documented as such (flagged in Quirks).

---

## Host and satellite families

A satellite family points at a host object and is documented *inside that host's* `.md`. Getting this wrong
produces two failures at once: a pile of meaningless one-line documents, and host documents missing the very
facts a reviewer needs.

| Satellite family | Points at (host) | Section of the host's doc it belongs in | Why it is load-bearing |
|---|---|---|---|
| Authorization defaults (`*.sush.xml`) | an OData service, a service group, an RFC-enabled FM | **§7 Authorization** | Declares the framework-level check (e.g. a service-start authorization object) that the ABAP never mentions. Also records whether **any default values are proposed** — a check with no proposal is enforced but gives role maintenance nothing, the usual route to a blanket grant |
| Launchpad / Web Dynpro configuration (`*.wdcc.xml`) | a **transaction code**, semantic object, catalog, tile | **§1 End-User Story** and **§7** | The real answer to *"how does a user reach this?"*. Where a tile exists, **catalog assignment may be the entire access-control surface** |
| CDS metadata extension (`*.ddlx.asddlxs`) | a CDS view | **§2 / §3** | Decides which fields a UI actually shows; a view's doc is incomplete without it |
| RAP behaviour definition (`*.bdef.asbdef`) | a CDS entity | **§4 / §5** | Declares the **write** surface — `create` / `update` / `delete`, managed vs unmanaged, and who owns the authorization |
| RAP service definition (`*.srvd`) | a service binding | **§3** | Which entities the binding exposes |
| OData plumbing (`*.iwsg`, `*.iwmo`, `*.iwom`, `*.iwvb`, `*.iwpr`) | an OData service | **§3** source-object table | Registration and model wiring; individually inert, collectively the proof the service is real |
| SICF node whose handler is a standard OData/Gateway class | the service of the same name | the **service's** doc | The node is routing only; it gets a stub (rule 10), not an analysis |
| Custom authorization objects / classes (`*.suso`, `*.susc`) | nothing directly — they are the *vocabulary* | **§7** | Tells you which object a check *should* use. Without this family you cannot tell whether "no check" means "no control exists" or "the control exists and was not used" |
| MIME objects, message/email templates | the app or process that renders them | **§6 / §8** | |
| Minor DDIC (`*.ttyp`, `*.dtel`, `*.doma`, `*.shlp`) | wherever used | §3 / §8 | Rule 9 — index-only |
| Generated table-maintenance function group (`TABLEFRAME_<tab>` / `TABLEPROC_<tab>`) + its `*.tobj.xml` | the table — and through it, the code that **reads** the table | §8 of the reader's doc (or the transaction's doc if one exists) | One paragraph: key and value fields, delivery class, client field, authorization class, wired events, transaction or `SM30` only. **Find readers with comments stripped** — a commented `SELECT` is not a reader. A table nothing reads gets a shared "unread configuration" doc, not one doc per table |

### Host families without ABAP files — count them, document them

Four families are hosts in their own right although none of them is a `*.abap` file. A status or coverage
model that counts only code families will miss them silently — they surface only in an object-type census or a
content inventory. Give each a status area and a document (a catalogue document per family is fine when the
members are configuration-like and similar):

| Family | What it is worth documenting | Typical home | Satellites to fold in |
|---|---|---|---|
| **E-mail templates** (`*.smtg.xml`) | Which process sends it (derive from `<PARENT_ID>` and the workflow / notification that names it), subject and body placeholders, the CDS data source, **every hyperlink** — hard-coded system hosts (a development system in a production template) are a recurring finding | one catalogue document per process family, e.g. `workflow/EMAIL_TEMPLATES.md`, templates declared on its `**Covers:**` line by full ID | — |
| **SAP queries** (`*.aqqu.xml`) | The InfoSet's tables and joins, selection fields, output fields, the transaction that launches it (`REPORTTYPE=AQ` in a `*.tran.xml` `<PARAM>`); no `AUTHORITY-CHECK` exists — §7 is the user-group assignment plus the InfoSet's authorization group | `queries/<QUERY>.md`, one per InfoSet family | InfoSet `*.aqsg.xml`, user group `*.aqbg.xml` |
| **BSP / UI5 applications** (`*.wapa.xml`) | The app id, the OData service(s) from `manifest.json`, the launchpad target mapping that reaches it (`*.wdcc.xml`) | the **back-end service's** document (the app is that service's UI) — or its own document when it is not UI5 | page files `<app>.wapa.*`, MIME (`*.smim.xml`), the SICF node `/sap/bc/bsp/sap/<app>/` |
| **BOR object types** (`*.sobj.xml`) | Subtype or stand-alone (`TOJTB-PARENT`); methods, attributes, events; the program; who uses it (workflow tasks `*.pdts.xml`, classes, event linkages); for a copy of an SAP type, say so and that SAP corrections no longer reach it | the document of the class or process that uses it, or `programs/<BOR program>.md` | the BOR program (`SUBC = S`), workflow tasks bound to it |

**Coverage-tool consequences.** Template IDs contain spaces and hyphens; query names are the *last* token of
the filename; a BOR type's program has a different name from the type. Normalise all three from file content
before matching them against documents.

### Classes are usually satellites of another host — place them before writing

Most open classes are **not** their own host. Classify every class before deciding where it is documented:

| The class is… | How to recognise it | Document it in |
|---|---|---|
| a **BAdI implementation** | implements `IF_EX_*` or a BAdI interface; bound by an `*.sxci.xml` or a `BADI_IMPL` in an `*.enho.xml` (content-search the class name) | the **enhancement's** document (or the BAdI host's) — declare both the class and the enhancement on its `**Covers:**` line. Two active implementations of one BAdI belong in one document |
| an **OData provider** | `*_DPC_EXT`, `*_MPC_EXT` (and generated `*_DPC` / `*_MPC`) | the **OData service's** document |
| a **REST resource or ICF handler** | inherits `CL_REST_RESOURCE` / `CL_REST_HTTP_HANDLER`, or implements `IF_HTTP_EXTENSION`; attached by a router's `attach( iv_template = … iv_handler_class = … )` | the **handler's or SICF node's** document — take the route from the `attach( )` call, never from the class name |
| a **workflow / event handler** for one process | called from one task or one program | that process's document |
| a provider in a **family** with an anchor document (e.g. a vendor-integration family `ZCL_XX_*`) | same superclass, same two methods | a family document named after one real member, all members on `**Covers:**` |
| a genuine **standalone** class | called from several unrelated hosts, or is itself an API | its own `docs/classes/<CLASS>.md` |

Before writing, check whether the host document already **walks** the class (search it for the class name): often it
does, and the class needs only a `**Covers:**` declaration and the retirement of stale "doc pending" markers — not a
new section.

### The direction problem — the reason satellites get missed

**A satellite names its host. The host contains no reference back.** Reading a transaction's metadata will
never reveal that a launchpad tile launches it; reading a service's ABAP will never reveal its authorization
defaults. So satellites cannot be found by drilling the host — they are found only by **searching the satellite
family for the host's name, and building a reverse index**.

Do this once per pass, not once per object:

1. Index every satellite family (they must be in the inventory — see Phase 1 in `SKILL.md`).
2. Build `host -> [satellites]` by scanning each satellite for host names.
3. When writing a host's doc, look its name up in that index and fold in what you find.

A satellite family that is absent from the inventory is invisible to this step, which is why a missing family
is far more damaging than a missing object: it removes a *fact type* from every document in the pass.

### Object-type census — run this before trusting any inventory

Extractors index the families they were taught. A repository can contain object types the extractor has never
heard of, and those types are then absent from every count, every coverage figure and every document — with no
error anywhere. `extract.py` therefore counts the object types from the file names and writes `census.tsv`
(page: `docs/_index/object_types.md`); its output names every type that is neither indexed nor in the table
below. **Read that census at the start of every pass.** The same count by hand, for a check:

```bash
# abapGit writes <object-name>.<objtype>.<rest> -- the type is the SECOND dotted segment,
# NOT the second-to-last (x.fugr.screen_0001.abap is a FUGR, not a "screen_0001").
find <repo> -path '*/src/*' -type f | sed 's|.*/||' | awk -F. 'NF>=3 && $2 ~ /^[a-z0-9_]{3,5}$/ {print $2}' \
  | sort | uniq -c | sort -rn
```

(For a flat export or another starting folder, change or drop the `-path '*/src/*'` filter.) Diff that list against the families your extractor globs for. Anything present on disk and absent from the
index is a blind spot — classify each one as **host**, **satellite** or **out of scope**, and say which. Watch
particularly for a **whole modern stack** hiding behind unindexed extensions: RAP (`bdef` / `srvb` / `srvd` /
`ddlx`) publishes OData endpoints that no SEGW artefact mentions, so a repo's true service surface is the union
of both families — counting only the classic one can understate it substantially, and the RAP half is the
transactional half.

**Types without an inventory of their own — where each belongs.** The census marks these as `satellite` or
`index-only`; the pass still has to put the facts into the host's document.

| Type | What it is | Where it is documented |
|---|---|---|
| `STVI`, `SCVI` | transaction variant, screen variant | the T-Code's document: which fields are preset, hidden or locked changes what the user can do |
| `DIAL` | dialog module | the document of its module pool |
| `IWPR` | service builder project | the OData service's document |
| `SRFC` | RFC service registration | the function group's document |
| `XSLT` | transformation | the document of the program or class that calls it; its own document when it carries mapping logic |
| `SSST`, `STYL` | Smart Style, SAPscript style | the document of the form that uses it |
| `CHDO` | change document object | the documents of the programs that write change documents with it |
| `NROB` | number range object | the documents of the programs that draw numbers from it (§8) |
| `ENQU` | lock object | the documents of the programs that lock with it |
| `VIEW` | DDIC view | index-only; named where it is read. A maintenance view rides on its maintenance object |
| `TYPE`, `PARA` | type group, SPA/GPA parameter | index-only |
| `AUTH` | authorization field | index-only; named in §7 of the objects that check it |
| `AVAS`, `APIS` | classification assignment, API release state | index-only; note a release contract on the object's own document |
| `IOBJ`, `AREA` | BW InfoObject, InfoArea | index-only — a family of their own only when BW modelling is in scope for the pass |

Two types are **hosts without an inventory**: `WDYN` (Web Dynpro component) and `IASP` (Internet service).
They carry code and need documents of their own, but the validator cannot count them — list their objects in
the coverage matrix by hand.

A type that is in neither list is `UNCLASSIFIED`. Decide — host, satellite, index-only or out of scope —
and write the decision into `docs/_methodology.md`; until then no count of the pass is complete.

---

## Composite object families — what "one object" actually contains

Document each of these as **one** `.md`. Enumerate members with rule 11 (content search), and list every member
in section 3 with its resolved path.

| Logical object | Typical members | Where the behaviour is | Where the *authorization* answer is |
|---|---|---|---|
| **SEGW OData service** | SICF node · `.iwsv` · `.iwsg` · `.iwmo` · `.iwom` · `.iwpr` · DPC + DPC_EXT + MPC + MPC_EXT classes · any CDS view read · **1 `.sush` per service and per service group** | `*_DPC_EXT` redefinitions only | the `.sush` objects — *not* the ABAP |
| **RFC-enabled FM** | the FM source in its FG · the FG · **a `.sush` (type `RF`) naming `S_RFC`** | the FM | the `.sush` |
| **Transaction** | `.tran.xml` · target program/screen · includes · **possibly a `.sush` naming `S_START`** | the program | `AUTHORITY-CHECK` in code **plus** the `.sush` |
| **CDS-published service** | `.ddls.asddls` carrying `@OData.publish: true` — generates a service with **no SEGW artefacts at all** | the CDS itself | `@AccessControl.authorizationCheck` |
| **RAP application** | `.srvb` (one or more — V2/V4, UI/API) · `.srvd` · projection CDS (`C_*`) · interface/root CDS (`I_*`/`R_*`) with composition children · projection **and** base `.bdef` · behaviour pool `ZBP_*` (local `lhc_*`/`lsc_*`) · `.ddlx` metadata extensions · `.dcls` access controls · abstract entities for action parameters · V4 service group `.g4ba` / V2 `.iwsg` · `.sush` | the local handler classes of the behaviour pool (unmanaged/actions), else the framework (managed) | `.dcls` roles on the views, `authorization master` in the BDEF, the `.sush` — see `rap-applications.md` |
| **BSP / UI5 application** | `<app>.wapa.xml` · every `<app>.wapa.<page>` file (`manifest.json`, `Component.js`, views, i18n) · SICF node `/sap/bc/bsp/sap/<app>/` · MIME (`*.smim.xml`) · launchpad target mapping (`*.wdcc.xml`) | the OData service named in `manifest.json` `dataSources` (plus any controller logic in the page files) | the service's `.sush` / `@AccessControl`, and the launchpad catalog |
| **BOR object type** | `<type>.sobj.xml` · its program (`SUBC = S`, often `Z<type>` or `ZR<type>`) · workflow tasks (`*.pdts.xml`) bound to it | the BOR program's `BEGIN_METHOD` blocks — or, for a subtype, the supertype's SAP code | whatever each method calls (BAPIs, `CALL TRANSACTION`); the BOR program itself rarely checks |
| **SAP query** | `<group> <query>.aqqu.xml` · InfoSet `*.aqsg.xml` · user group `*.aqbg.xml` · launching transaction (`REPORTTYPE=AQ`) | the InfoSet's joins and any InfoSet coding | user-group membership and the InfoSet authorization group — never an `AUTHORITY-CHECK` |

**Consequence for section 7.** "No `AUTHORITY-CHECK` in the code" is *not* the same as "no authorization". A
framework-level check declared in a `.sush` object, or a CDS `@AccessControl` annotation, is a real gate that the
ABAP never mentions. Check all three before writing section 7, and say which of the three you found. Conversely, a
`.sush` that declares a check with **no proposal** (`<PR_TEXT>No</PR_TEXT>`) is worth flagging: the check exists,
but role maintenance is given nothing, which is how blanket authorizations arise.

A SEGW OData service, for example, is typically **9–12 files across 6–8 families in 2–3 packages**: the SICF
node, `.iwsv`, `.iwsg`, `.iwmo`, `.iwom`, `.iwpr`, the DPC/DPC_EXT/MPC/MPC_EXT classes, any CDS view it reads,
and one `.sush` authorization-default object per registered service **and** per service group. Document all of
them as **one** `.md`, with the object set enumerated in section 3 and the enumeration method stated in
section 10.
