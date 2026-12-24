# SICF nodes, parameter transactions, maintenance objects

> **Read this when:** deciding what a SICF node is and whether it needs a full document; documenting a
> T-Code whose `<PGMNA>` is empty (`target_kind` other than `program` in `tran.tsv`); documenting a table
> maintained through SM30 / a generated maintenance function group, or judging whether a routine in such a
> group is live. Reference file of the `abap-documentation` skill.

## Classifying a SICF node from its handler — do this before deciding scope

A SICF node is a host with a full document only when it is **bespoke**; a node that merely fronts an OData
service gets a routing stub (rule 10) pointing at the service's document. The handler class is what tells you
which, deterministically. Read the **handler table** (note the repeated-tag trap in `object-families.md` — a node can
chain several handlers, in `ICFORDER` sequence; `sicf.tsv` lists the whole chain in `handlers`):

| Handler class pattern | What the node is | Doc treatment |
|---|---|---|
| `/IWFND/CL_SODATA_HTTP_*` | An SAP Gateway OData endpoint | **Stub** (rule 10) pointing at the OData service doc. Pair node → service via `ICFALTNME` / `ICF_NAME` / the last URL segment, matched against `.iwsv` object names. All the analysis belongs in the service doc |
| Customer-namespace class | A **bespoke HTTP endpoint** | Full v1 doc. This is custom inbound attack surface — drill the handler class |
| Partner-namespace class | Add-on endpoint | Stub. Note that the source is usually not in the repo, so behaviour is undeterminable — say so rather than guessing. The validator counts such a node only when the namespace is in scope or named with `--sicf-handler-namespace` (`scripts.md`) |
| SAP-standard non-Gateway (e.g. generic form/RFC bridges, XI/PI handlers) | A standard service | Stub, but **flag it**: generic bridges that let a request name the object to execute are a materially different exposure from a purpose-built handler. State what you could not determine |
| *(none — empty handler table)* | A path node only | index-only |

In a typical repo the large majority of SICF nodes are Gateway OData endpoints. Classifying them first collapses
the apparent SICF backlog to the handful of genuinely bespoke nodes, and — more importantly — **converts every
one of the rest into a link between two families that would otherwise be documented as if unrelated**.

---

## Classifying a parameter transaction — a T-Code with no program is not a dead end

A transaction whose `<PGMNA>` is empty still does something. The target is in `TSTCP-PARAM`, serialized as
`<PARAM>` inside `*.tran.xml`. Parse it before concluding anything; the forms below mean different object
types, and only one of them is genuinely thin. (`extract.py` does this parse: `tran.tsv` columns `param`,
`target_kind` — `program`, `maintenance-view`, `view-cluster`, `query`, `report`, `parameter`, `variant`, `oo` —
and `target`.)

| `<PARAM>` form | What the transaction really is | Where the content is |
|---|---|---|
| `/*SM30 VIEWNAME=<v>;UPDATE=X;` or `;SHOW=X;` | **Table/view maintenance.** The host is the T-Code; the substance is the view, its table, the **maintenance object**, and any TMG event code | the `*.tabl.xml` / `*.view.xml`, the `*.tobj.xml`, and the generated maintenance function group |
| `/*SM34 VIEWCLUSTER=<vc>;` | View-cluster maintenance — several views edited together | the cluster definition plus every member view |
| `/*START_REPORT D_SREPOVARI-REPORTTYPE=AQ;...` | **An SAP Query (InfoSet query) launcher**, not a program at all | `EXTDREPORT` = query name, `REPORT` = user group. **abapGit does serialize queries** when they are transported in a package: look for `<group> <query>.aqqu.xml` (query), `*.aqsg.xml` (InfoSet) and `*.aqbg.xml` (user group) and document the query (see `object-families.md` → "Host families without ABAP files"). Only when no `*.aqqu.xml` exists is the query outside the repository — then record its name and say so rather than inventing behaviour |
| `/*<TCODE> <dynprofield>=<value>;` | A parameter transaction onto another transaction | the target T-Code's doc; this one is **thin** and points at it |
| `@@<TCODE> <variant>` | A variant transaction: the target T-Code started with a transaction variant | the target T-Code's doc; **thin**, listing what the variant pre-fills or hides |
| `\CLASS=<class>\METHOD=<method>` | An OO transaction — no program; starts the class method | the class's doc (grammar 1e). *This form is taken from SAP's transaction maintenance and was not confirmed against a real export — read the `param` column if a T-Code looks object-oriented* |

Two traps worth stating:

- **`SHOW=X` is not an access control.** It only sets the *default* mode of that one transaction. A user holding
  the underlying table-maintenance authorization reaches the same table in change mode through the generic
  maintenance transaction. Never write "display only" in §7 on the strength of `SHOW=X` — write what the
  authorization objects actually permit.
- **The view name in `<PARAM>` is frequently not the transaction's name**, and is occasionally in lower case.
  Resolve it from the parameter string, never from the T-Code.

---

## Maintenance objects (`*.tobj.xml`) — liveness and authorization evidence for maintained tables

For any table reached through generated maintenance, the maintenance object is the **authoritative** record of
two facts that cannot be read off the code:

| Field | What it tells you | Section |
|---|---|---|
| `TDDAT-CCLASS` — `cclass` column of `tobj.tsv` | The **table authorization class**. `&NC&` means *non-classified*: the table is not protected by a named authorization group, so generic table-maintenance authorization for the catch-all group reaches it | **§7** |
| `TVIMF` (`EVENT` + `FORMNAME`) — `events` column of `tobj.tsv` | Exactly which form routines the maintenance dialog calls, and at which event (`01` before save, `05` new entry, `21` per-record before save, and so on) | **§4** |

**The liveness rule — check both directions before you call a form routine live or dead:**

1. A form routine in a maintenance function group is **not live** merely because it exists. If no `TVIMF` entry
   names it, the maintenance dialog never calls it.
2. A form routine is **not dead** merely because `TVIMF` does not name it. Grep for `PERFORM <form>` across the
   whole function group first — see the next point.

Getting this wrong in either direction produces a confidently-stated wrong answer: an unwired routine reported as
a live defect, or live code dismissed as generated scaffolding. Both are single-grep mistakes.

**Generated maintenance function groups are frequently reused as a home for hand-written function modules.**
Rule 9 lets you skip auto-generated DPC/MPC classes; it does **not** extend to maintenance function groups.
Enumerate the members of one before skipping it — the generated members follow a fixed naming shape
(`L<name>T00/F00/I00`, `SAPL<name>`, `TABLEPROC_*`, `TABLEFRAME_*`), and **anything else in the group is
hand-written business logic that no index will point you to.** That is a standing hiding place for substantive
code: it is reached by RFC or by a BAdI, never by the maintenance dialog, and it inherits none of the
maintenance transaction's apparent triviality.
