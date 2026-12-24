# RAP applications — layers, the unit of one document, the second door

> **Read this when:** the object-type census shows `bdef` / `srvb` / `srvd` / `ddlx` / `dcls` files, when
> drilling a RAP service binding or behaviour definition, or when a CDS view carries `@OData.publish`.
> Reference file of the `abap-documentation` skill. The reading order is grammar 3 in `reading-grammars.md`.

## RAP applications — one document per application

SAP layers a RAP application as follows (SAP Learning, *Building Transactional Apps with RAP — Concept and
Architecture*; SAP Help, *ABAP RESTful Application Programming Model*):

| Layer | Objects | What to read for |
|---|---|---|
| 1. Database | tables (incl. draft tables named in the BDEF) | §5 |
| 2. Data model | CDS **root view entity** + **composition children** (`composition of` / `association to parent`); plain interface views | §3.1, §4 |
| 3. Behaviour definition | base `.bdef`: `managed` / `unmanaged` / `with draft`, `authorization master`, CRUD, actions, determinations, validations, `implementation in class …` | §4 — the write surface |
| 4. Behaviour implementation | behaviour pool `ZBP_*`; **logic in the local `lhc_*` / `lsc_*` classes** of its local-types include | §4, §9 |
| 5. Projection | projection views (`as projection on`), **projection `.bdef`** (`use create`, `use action` — what the service may actually call), `.ddlx` metadata extensions (UI annotations) | §2 — what the user sees |
| 6. Service | `.srvd` (`expose X as Alias`), one or more `.srvb` (OData V2/V4 × UI/Web API), service group `.g4ba` (V4) / `.iwsg` (V2), `.sush` | §1, §3, §7 |

**The unit of one document is one service definition together with all its bindings** — a V2 and a V4 binding of
the same `.srvd` are one application; two `.srvd` are two applications, even when they sit on the same business
object. Rules:

1. **One application, one document — never several applications merged into one.** Name the file after a real
   object (the binding, or the root view), and put every member on `**Covers:**`: binding(s), service definition,
   every exposed projection and the interface view under it, both `.bdef`s, the behaviour pool, the `.ddlx`s.
2. **Enumerate from the service definition downwards, by content search**: its `expose` list → each projection's
   `as projection on` base → `composition of` / `association to parent` / `redirected to composition child` →
   the `.bdef` named after any of those entities → the class after `implementation in class` → the `.ddlx`
   files that `annotate` any of them → the `.srvb` files naming the `.srvd`. Do not stop at filename prefixes.
3. **A business object shared by several services** (one root with children, exposed by three `.srvd`) is
   *described* in the document of the service that exposes the most of it, and *named* (not re-described) in the
   others. Value-help and text views shared across apps: same rule.
4. **A `.bdef` reached by no `.srvd`** is a business object without a service — document it as such (it may be
   consumed by EML from ABAP; search for `MODIFY ENTITIES` / `READ ENTITIES` on its name).
5. **A table row is not coverage.** An application document that lists its entities only in a table leaves them
   uncredited by a mention-count coverage rule; declare them on `**Covers:**` — after verifying each row's
   projection→base pairing and its source tables against the `.ddls` files.
6. **Read the projection `.bdef`, not only the base one**: the base may define `create`/`update`/`delete` while
   the projection exposes only `use action …` — the service's real write surface is the projection's.
7. **`unmanaged` means custom ABAP writes the data** (in `lsc_*` `save`); `managed` means the framework writes the
   tables named by `persistent table` — defects then live in determinations/validations, not in a save routine.

**Beware the second door.** The same table may be exposed twice — once by a SEGW service and once by a CDS view
with `@OData.publish: true`, often in a different package, often with different columns, different filters and a
different authorization posture. Finding one does not mean you have found the exposure. Grep the underlying table
name across `*.ddls.asddls` before concluding.
