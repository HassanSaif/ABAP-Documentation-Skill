#!/usr/bin/env python3
"""
abap-documentation Index Renderer -- turns `docs/_index/raw/*.tsv` into
`docs/_index/<page>.md` markdown tables, one page per inventory family.

For each family that hides its friendly name behind an SAP-generated identifier,
the rendered table shows BOTH columns -- never the on-disk name alone.

Host-family pages get a `Doc` column: a link to the document that accounts for
each object (its own doc, a `**Covers:**` line, or a linked host), `MISSING`
for an in-scope object nothing documents yet, and `-` for out-of-scope rows.
The pages are regenerated on every run -- never edit them by hand; re-run this
script after writing docs to refresh the `Doc` column.

Page notes are generic. Any figure in a note is computed from the TSVs of the
repository being rendered.

No third-party dependencies.

Usage:
    python render_indices.py [--repo-root .] [--index docs/_index/raw]
                             [--output docs/_index] [--docs docs]
                             [--namespace /ABC/ ...]
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abapdoc_common as common  # noqa: E402


# --- notes whose figures are computed from the repository's own data ----------

def _note_sxci(rows: list[dict], index_dir: Path) -> str:
    enho = common.read_tsv(index_dir / "enho.tsv")
    migrated = {common.norm_name(r.get("mig_badi_impl")) for r in enho} - {""}
    names = {common.norm_name(r.get("sxci_name")) for r in rows} - {""}
    twins = len(names & migrated)
    note = ("Classic BAdI implementations. **Read with `enhancements.md`:** a MIGRATED classic "
            "BAdI is serialized TWICE -- once here and once as an ENHO -- and the two names "
            "often differ. The two families are de-duplicated on the ENHO's `mig_badi_impl` "
            "column (shown there as *Migrated from (SXCI)*), never by name.")
    if names:
        note += (f" In this repository: {len(enho)} ENHO + {len(names)} SXCI - {twins} migrated "
                 f"twins = {len(enho) + len(names) - twins} distinct implementations; "
                 f"**{len(names) - twins} SXCI have no ENHO twin** and exist only in this index.")
    return note


def _note_tobj(rows: list[dict], index_dir: Path) -> str:
    kinds = {"S": "table maintenance", "V": "view maintenance", "C": "view cluster",
             "T": "individual transaction object"}
    counts: dict[str, int] = {}
    for r in rows:
        k = (r.get("objecttype") or "").strip() or "?"
        counts[k] = counts.get(k, 0) + 1
    nc = sum(1 for r in rows if (r.get("cclass") or "").strip() == "&NC&")
    suso = len(common.read_tsv(index_dir / "suso.tsv"))
    note = ("**These are NOT authorization objects.** abapGit's `TOBJ` is the SAP **table/view "
            "maintenance object** -- an `SE54` generated maintenance dialog registration, carrying "
            "`TDDAT`/`TVDIR` and the table authorization GROUP (`Auth group`, `TDDAT-CCLASS`). An "
            "authorization object serializes as **`SUSO`** (see `authorization_objects.md`"
            f"{', ' + str(suso) + ' in this repository' if suso else ''}). "
            "**`&NC&` means not classified: anyone with generic table-maintenance rights for the "
            "catch-all group can edit that table.** `Events` lists the wired maintenance events "
            "(`event:form routine`).")
    if rows:
        split = ", ".join(f"{n} `{k}` ({kinds.get(k, 'other')})" for k, n in sorted(counts.items()))
        note += f" In this repository: {len(rows)} objects -- {split}; {nc} with `&NC&`."
    return note


def _note_fm(rows: list[dict], index_dir: Path) -> str:
    funcs = sum(1 for r in rows if (r.get("kind") or "").startswith("FUNC"))
    rfc = sum(1 for r in rows if (r.get("is_rfc") or "").strip())
    note = ("One row per `<group>.fugr.<member>.abap` file -- function modules AND the group's "
            "includes, so read `Kind`: `FUNC` hand-written function module, `FUNC_GEN` generated "
            "maintenance module, `INCL_GEN` the group's own includes, `INCL_FOREIGN` an include of "
            "another (usually SAP) group. `RFC?` comes from `<REMOTE_CALL>` in the group's XML. "
            "RFC-enabled FMs are external-API touch points and make the parent group substantive.")
    if rows:
        note += f" In this repository: {funcs} function modules, {rfc} remote-enabled."
    return note


# (tsv-filename, output-md-filename, page title, columns to render [as TSV-key, display-header pairs], optional header note)
RENDER_CONFIG = [
    ("sicf.tsv", "sicf.md", "SICF / HTTP Service Nodes",
     [
         ("package", "Package"),
         ("icf_name", "ICF_NAME (on disk)"),
         ("icf_altnme", "Alias (`ICFALTNME`)"),
         ("handler", "Handler (first)"),
         ("handlers", "Full handler chain"),
         ("handler_count", "#"),
         ("url", "URL path"),
         ("file", "Source"),
     ],
     "HTTP service handlers active under `/sap/bc/...`. **Important — alias resolution:** "
     "Filenames use the `ICF_NAME`, which may be an SAP-generated identifier. The friendly name used "
     "in URLs is `ICFALTNME` inside the XML. Always check both columns when searching. "
     "**Handlers are a table, not a value:** a node may chain several handler classes in "
     "`ICFORDER` sequence, so read *Full handler chain*, not *Handler (first)*. "
     "**The handler class classifies the node:** an SAP Gateway OData handler "
     "(`/IWFND/CL_SODATA_HTTP_*`) means the node is a routing stub for the OData service "
     "of the same name and all analysis belongs in that service's doc; a customer-namespace "
     "handler means a bespoke inbound endpoint that needs its own drill-down; an empty "
     "handler table means a path-only node (index-only)."
    ),
    ("sush.tsv", "authorization_defaults.md", "Authorization Defaults (SU22/SU24)",
     [
         ("package", "Package"),
         ("guarded_name", "Guarded object"),
         ("guarded_type", "Type"),
         ("auth_objects", "Authorization object(s)"),
         ("okflag", "Checked?"),
         ("proposal", "Values proposed?"),
         ("sush_hash", "On-disk name"),
         ("file", "Source"),
     ],
     "**Which authorization object guards each externally-callable object.** This family answers "
     "the question section 7 of the doc template exists for, and it is the easiest family to miss: "
     "**the filename is an opaque hash** carrying no trace of what the object guards — the identity "
     "lives only in `<DISPLAY_NAME>` (`R3TR <TYPE> <NAME>`). Nothing here is a documentation gap; "
     "each entry is **index-only** and rides on the object it guards, whose §7 should cite it. "
     "Read two columns together: *Checked?* = `X` means the check really is performed at runtime, "
     "while *Values proposed?* = `No` means SU24 offers role maintenance **no default values** — the "
     "check is enforced but nobody is told how to populate it, which is the usual route to a blanket "
     "grant. **A 'no `AUTHORITY-CHECK` in the code' finding is incomplete until this table has been "
     "consulted.**"
    ),
    ("iwsv.tsv", "odata_services.md", "OData Service Definitions",
     [
         ("package", "Package"),
         ("tech_service_name", "Tech Name"),
         ("external_name", "External Name"),
         ("version", "Version"),
         ("dpc_class", "Data provider class"),
         ("file", "Source"),
     ],
     "Gateway OData service definitions (`*.iwsv.xml`). The `external_name` is the URL-facing name. "
     "The data provider class is the generated base; the behaviour is in its `_EXT` subclass."
    ),
    ("iwsg.tsv", "odata_service_groups.md", "OData Service Groups",
     [
         ("package", "Package"),
         ("bep_service_name", "Service Name"),
         ("bep_technical_name", "Tech Name"),
         ("service_version", "Version"),
         ("file", "Source"),
     ],
     "Gateway service-group registrations. High cardinality — many are SAP-standard auto-activations."
    ),
    ("iwmo.tsv", "odata_models.md", "OData Model Definitions",
     [
         ("package", "Package"),
         ("model_name", "Model Name"),
         ("external_name", "External Name"),
         ("version", "Version"),
         ("mpc_class", "Model provider class"),
         ("file", "Source"),
     ],
     None,
    ),
    ("iwom.tsv", "odata_model_assignments.md", "OData Model Assignments",
     [
         ("package", "Package"),
         ("model_identifier", "Model Identifier"),
         ("external_name", "External Name"),
         ("sap_system", "SAP System"),
         ("file", "Source"),
     ],
     "Note: `model_identifier` carries the `_0001_BE` versioning suffix while `external_name` is the clean logical name."
    ),
    ("iwvb.tsv", "odata_vocab_bindings.md", "OData Vocabulary Bindings",
     [
         ("package", "Package"),
         ("anno_tech_name", "Annotation Tech Name"),
         ("serv_tech_name", "Service Tech Name"),
         ("file", "Source"),
     ],
     "Note: `_VAN` suffix on `anno_tech_name` is internal; `serv_tech_name` is the consumer-facing service."
    ),
    ("sxci.tsv", "sxci.md", "Classic BAdI Implementations (SXCI)",
     [
         ("package", "Package"),
         ("sxci_name", "Impl Name"),
         ("exit_name", "BAdI Definition"),
         ("impl_class", "Impl Class"),
         ("inter_name", "Interface"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     _note_sxci
    ),
    ("enho.tsv", "enhancements.md", "Enhancement Implementations",
     [
         ("package", "Package"),
         ("enh_name", "Impl Name"),
         ("enh_type", "Type"),
         ("badi_def", "BAdI Def"),
         ("spot_name", "Spot"),
         ("hook_target", "Hook Target"),
         ("impl_class", "Impl Class"),
         ("mig_badi_impl", "Migrated from (SXCI)"),
         ("target_type", "Target type"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "BAdI / Hook / CLASENH implementations (`Type` is the enhancement tool). The hidden field is the "
     "**target** -- what the implementation extends: `BAdI Def` + `Spot` for a BAdI implementation, "
     "`Hook Target` (the enhanced program / function group / class) for a source-code plug-in."
    ),
    ("clas.tsv", "classes.md", "Classes",
     [
         ("package", "Package"),
         ("clsname", "Class Name"),
         ("superclass", "Superclass"),
         ("is_dpc_mpc", "DPC/MPC"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "DPC/MPC base classes are auto-generated by Gateway — they don't get per-class docs."
    ),
    ("intf.tsv", "interfaces.md", "Interfaces",
     [
         ("package", "Package"),
         ("intf_name", "Interface Name"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     None,
    ),
    ("fugr.tsv", "function_groups.md", "Function Groups",
     [
         ("package", "Package"),
         ("fugr_name", "FG Name"),
         ("descript", "Description"),
         ("fm_count", "FMs"),
         ("rfc_fms", "Remote-enabled FMs"),
         ("file", "Source"),
     ],
     "`FMs` and `Remote-enabled FMs` come from the group's XML (`<FUNCTIONS>` / `<REMOTE_CALL>`). "
     "A group with a remote-enabled FM is an external API surface.",
    ),
    ("fugr_fm.tsv", "function_modules.md", "Function Modules per FG",
     [
         ("package", "Package"),
         ("fugr_name", "FG Name"),
         ("fm_name", "FM Name"),
         ("kind", "Kind"),
         ("is_rfc", "RFC?"),
         ("file", "Source"),
     ],
     _note_fm
    ),
    ("prog.tsv", "programs.md", "Programs",
     [
         ("package", "Package"),
         ("progname", "Program Name"),
         ("subc", "Type"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "`subc`: 1=executable, I=include, M=module-pool, S=subroutine-pool."
    ),
    ("incl.tsv", "includes.md", "Include Programs",
     [
         ("package", "Package"),
         ("include_name", "Include Name"),
         ("descript", "Description"),
         ("included_by", "Included by"),
         ("file", "Source"),
     ],
     "Per methodology: includes are folded into using-program docs — no per-include drill-downs. "
     "*Included by* lists the objects of this export whose source has an `INCLUDE` statement for the "
     "include. An empty cell means nothing in the export includes it (a customer-exit include that an "
     "SAP program includes, a part of an object that was not exported, or dead code): such a **loose "
     "include** has no parent document and must be accounted for itself — see `validate.py`."
    ),
    ("census.tsv", "object_types.md", "Object Types in the Export",
     [
         ("objtype", "Type"),
         ("objects", "Objects"),
         ("files", "Files"),
         ("status", "Status"),
         ("treatment", "Treatment"),
     ],
     "Every abapGit object type present in the export, counted from the file names. `indexed` = the "
     "extractor writes an inventory for it; `satellite` = folded into the host document named; "
     "`host, not indexed` = needs a document of its own, but the validator cannot count it; "
     "`index-only` = no document of its own (rule 9); **`UNCLASSIFIED`** = nobody has decided yet — "
     "classify it in `docs/_methodology.md` before any count is trusted."
    ),
    ("ddls.tsv", "cds.md", "CDS DDL Views",
     [
         ("package", "Package"),
         ("view_name", "DDL source"),
         ("entity_name", "CDS entity"),
         ("label", "Label"),
         ("file", "Source"),
     ],
     "`DDL source` is the repository object (the file name); `CDS entity` is the name defined in the "
     "source, which ABAP code selects from. For a view entity they are the same; for a classic CDS view "
     "they may differ. A document may be filed under either name.",
    ),
    ("tabl.tsv", "tables.md", "Tables (transparent / pool / cluster)",
     [
         ("package", "Package"),
         ("tabname", "Table Name"),
         ("tabclass", "Class"),
         ("ddtext", "Description"),
         ("file", "Source"),
     ],
     None,
    ),
    ("doma.tsv", "domains.md", "Domains",
     [
         ("package", "Package"),
         ("domname", "Domain Name"),
         ("ddtext", "Description"),
         ("file", "Source"),
     ],
     "Minor DDIC — referenced from using-object docs; no per-object drill-downs."
    ),
    ("dtel.tsv", "data_elements.md", "Data Elements",
     [
         ("package", "Package"),
         ("rollname", "Data Element"),
         ("ddtext", "Description"),
         ("file", "Source"),
     ],
     "Minor DDIC — referenced from using-object docs."
    ),
    ("msag.tsv", "message_classes.md", "Message Classes",
     [
         ("package", "Package"),
         ("arbgb", "Message Class"),
         ("stext", "Description"),
         ("file", "Source"),
     ],
     None,
    ),
    ("shlp.tsv", "search_helps.md", "Search Helps",
     [
         ("package", "Package"),
         ("shlpname", "Search Help"),
         ("ddtext", "Description"),
         ("file", "Source"),
     ],
     None,
    ),
    ("tobj.tsv", "maintenance_objects.md", "Table / View Maintenance Objects (TOBJ)",
     [
         ("package", "Package"),
         ("object", "Maintenance Object"),
         ("objecttype", "Type"),
         ("ttext", "Description"),
         ("cclass", "Auth group"),
         ("func_group", "Function group"),
         ("events", "Events"),
         ("file", "Source"),
     ],
     _note_tobj
    ),
    ("tran.tsv", "tcodes.md", "Transaction Codes",
     [
         ("package", "Package"),
         ("tcode", "T-Code"),
         ("pgmna", "Target Program"),
         ("dypno", "Screen"),
         ("target_kind", "Kind"),
         ("target", "Real target"),
         ("ttext", "Description"),
         ("file", "Source"),
     ],
     "`Kind` / `Real target` are derived from `TSTC-PGMNA` and `TSTCP-PARAM`: a T-Code with no "
     "program is not a dead end. `maintenance-view` -> the view/table (see `maintenance_objects.md`); "
     "`view-cluster`; `query` -> `<user group>/<query>` (see `sap_queries.md`); `parameter` and "
     "`variant` -> another T-Code (thin doc pointing at it); `oo` -> `class=>method`.",
    ),
    ("sfpf.tsv", "adobe_forms.md", "Adobe Forms (layouts)",
     [
         ("package", "Package"),
         ("form_name", "Form"),
         ("interface", "Form Interface"),
         ("text", "Description"),
         ("file", "Source"),
     ],
     "**Sort by `Form Interface` before drilling.** The interface is the driver-to-layout contract: "
     "every form sharing one interface is fed by the same field set, and a change to the interface "
     "hits all of them. Forms and their interfaces routinely sit in different packages from the "
     "driver program that calls them, so never infer the driver from the package."
    ),
    ("sfpi.tsv", "adobe_form_interfaces.md", "Adobe Form Interfaces",
     [
         ("package", "Package"),
         ("interface_name", "Interface"),
         ("text", "Description"),
         ("file", "Source"),
     ],
     "Cross-reference against `adobe_forms.md` to find every layout bound to each interface."
    ),
    ("ssfo.tsv", "smart_forms.md", "Smart Forms",
     [
         ("package", "Package"),
         ("form_name", "Form"),
         ("interface", "Interface"),
         ("caption", "Caption"),
         ("file", "Source"),
     ],
     None,
    ),
    ("form.tsv", "sapscript_forms.md", "SAPscript Forms",
     [
         ("package", "Package"),
         ("form_name", "Form"),
         ("orig_lang", "Original Language"),
         ("text", "Description"),
         ("file", "Source"),
     ],
     "`Original Language` matters: a form whose original language is not the one you are reading "
     "may carry untranslated or mis-encoded text elements."
    ),
    ("pdts.tsv", "workflow_tasks.md", "Workflow Tasks (TS*)",
     [
         ("package", "Package"),
         ("task_id", "Task"),
         ("short_text", "Short Text"),
         ("impl_class", "Class"),
         ("impl_method", "Method"),
         ("background", "Bkgd"),
         ("rel_status", "Rel"),
         ("file", "Source"),
     ],
     "**`Class` / `Method` is the drill target and it is invisible from the filename**, which is the "
     "bare task number (`90000006.pdts.xml`). Workflow *tasks* (`TS*`, `.pdts`) are repository objects; "
     "workflow *templates* (`WS*`, `.pdws`) are configuration and are usually absent from the repo -- "
     "document those as config dependencies, never as pending docs. `Rel` = release status: a task that "
     "is not released cannot be started."
    ),
    ("sobj.tsv", "bor_object_types.md", "BOR Object Types",
     [
         ("package", "Package"),
         ("obj_type", "Object Type"),
         ("program", "Program"),
         ("kind", "Kind"),
         ("methods", "Meth"),
         ("attributes", "Attr"),
         ("events", "Evt"),
         ("interfaces", "Implemented Interfaces"),
         ("file", "Source"),
     ],
     "**A HOST family** -- each type gets a document (with its program on the `Covers:` line). "
     "BOR object types are the objects workflow tasks and events bind to; cross-reference against "
     "`workflow_tasks.md`. `Kind` decides the reading: a **subtype** inherits its supertype's code "
     "(read only the redefinitions); a **stand-alone** Z type has its own program -- check whether it "
     "is a verbatim copy of an SAP type (SAP note markers, German comments, no Z calls)."
    ),
    ("smtg.tsv", "email_templates.md", "E-mail Templates",
     [
         ("package", "Package"),
         ("template_id", "Template ID"),
         ("name", "Name"),
         ("cds_view", "Data source (CDS)"),
         ("parent_id", "Copied from"),
         ("file", "Source"),
     ],
     "**A HOST family.** The template ID can contain spaces and hyphens and is truncated in the "
     "filename -- use the `Template ID` column. Document templates by process in one catalogue "
     "document; check every link in the body for hard-coded system hosts."
    ),
    ("aqqu.tsv", "sap_queries.md", "SAP Queries (SQ01)",
     [
         ("package", "Package"),
         ("query", "Query"),
         ("user_group", "User group"),
         ("infoset", "InfoSet"),
         ("title", "Title"),
         ("file", "Source"),
     ],
     "**A HOST family.** Queries ARE serialized by abapGit (`AQQU`, with InfoSets `AQSG` and user "
     "groups `AQBG` as satellites). A transaction with `REPORTTYPE=AQ` in its `PARAM` launches one."
    ),
    ("wapa.tsv", "bsp_applications.md", "BSP / UI5 Applications",
     [
         ("package", "Package"),
         ("app_name", "BSP app"),
         ("app_id", "UI5 app id"),
         ("text", "Description"),
         ("page_count", "Files"),
         ("odata_services", "OData data sources"),
         ("file", "Source"),
     ],
     "**A HOST family.** The `OData data sources` column (from `manifest.json`) links each front end "
     "to its back-end service; document the app in, or next to, that service's document."
    ),
    ("dcls.tsv", "dcl_access_controls.md", "CDS Access Controls (DCL)",
     [
         ("package", "Package"),
         ("dcl_name", "DCL Role"),
         ("grants_on", "Grants On"),
         ("ddtext", "Description"),
         ("file", "Source"),
     ],
     "**This is the authorization layer for the CDS views** -- read it together with `cds.md`. "
     "A CDS view annotated `@AccessControl.authorizationCheck: #CHECK` needs a DCL role granting on it; "
     "one annotated `#NOT_REQUIRED` has explicitly opted out of any check. Compare the `Grants On` column "
     "against the `#CHECK` views: any `#CHECK` view absent from that column has **nothing enforcing it**. "
     "Note the source extension is `.dcls.asdcls`, **not** `.dcls.asddls` -- two transposed letters from "
     "the CDS view extension `.ddls.asddls`, and a documented cause of false 'no DCL exists' claims."
    ),
    ("bdef.tsv", "rap_behaviour_definitions.md", "RAP Behaviour Definitions",
     [
         ("package", "Package"),
         ("bdef_name", "BDEF"),
         ("for_entity", "For entity"),
         ("kind", "Kind"),
         ("operations", "Operations"),
         ("strict", "Strict"),
         ("impl_class", "Impl Class"),
         ("file", "Source"),
     ],
     "**The write surface of a RAP application.** `Operations` lists the standard operations the "
     "definition declares (`create` / `update` / `delete`, including the `use ...` form of a "
     "projection); actions, determinations and validations are in the source. `unmanaged` means "
     "custom ABAP writes the data. Satellites of their CDS entity / service -- no documents of their own."
    ),
    ("srvb.tsv", "rap_service_bindings.md", "RAP Service Bindings",
     [
         ("package", "Package"),
         ("srvb_name", "Binding"),
         ("bind_type", "Type"),
         ("bind_version", "Version"),
         ("service_name", "Service alias"),
         ("srvd_name", "Service definition"),
         ("published", "Published"),
         ("release_state", "Release"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "**Published OData endpoints that no SEGW artefact mentions** -- the OData surface of a "
     "repository is the union of this page and `odata_services.md`. `Service alias` is what the URL "
     "is built from; `Service definition` is the next hop when resolving what the binding exposes. "
     "One service definition with all its bindings is one application and one document."
    ),
    ("srvd.tsv", "rap_service_definitions.md", "RAP Service Definitions",
     [
         ("package", "Package"),
         ("srvd_name", "Service definition"),
         ("exposes", "Exposes"),
         ("file", "Source"),
     ],
     "Which CDS entities each service definition exposes. Satellite of its binding(s)."
    ),
    ("ddlx.tsv", "cds_metadata_extensions.md", "CDS Metadata Extensions",
     [
         ("package", "Package"),
         ("ddlx_name", "Extension"),
         ("annotates", "Annotates"),
         ("file", "Source"),
     ],
     "UI annotations layered onto a view: they decide which fields a UI shows. Satellite of the "
     "annotated view -- cite it in that view's document."
    ),
    ("suso.tsv", "authorization_objects.md", "Custom Authorization Objects (SUSO)",
     [
         ("package", "Package"),
         ("auth_object", "Authorization object"),
         ("auth_class", "Class"),
         ("fields", "Fields"),
         ("ttext", "Description"),
         ("file", "Source"),
     ],
     "The repository's own authorization vocabulary. It tells you which object a check *should* "
     "use; without it, 'no check in the code' cannot be told apart from 'the control exists and "
     "was not used'. Index-only -- cited from section 7 of the objects that check them."
    ),
    ("susc.tsv", "authorization_classes.md", "Authorization Object Classes (SUSC)",
     [
         ("package", "Package"),
         ("auth_class", "Class"),
         ("ttext", "Description"),
         ("file", "Source"),
     ],
     None,
    ),
    ("cmod.tsv", "cmod_projects.md", "Customer Enhancement Projects (CMOD)",
     [
         ("package", "Package"),
         ("cmod_name", "Project"),
         ("status", "Status"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "A CMOD project ACTIVATES SMOD enhancements (customer exits): an inactive project means its "
     "exit code never runs. A host family, documented under `enhancements/`."
    ),
    ("enhc.tsv", "enhancement_composites.md", "Enhancement Composites (ENHC)",
     [
         ("package", "Package"),
         ("enhc_name", "Composite"),
         ("child_count", "#"),
         ("children", "Members"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "A composite groups several enhancement implementations under one name and short text. Its "
     "members are one subject and normally belong in one document (declare them on `**Covers:**`)."
    ),
    ("wdcc.tsv", "launchpad_configurations.md", "Web Dynpro / Launchpad Configurations (WDCC)",
     [
         ("package", "Package"),
         ("config_id", "Config ID"),
         ("config_type", "Type"),
         ("wda_component", "Component"),
         ("descript", "Description"),
         ("file", "Source"),
     ],
     "Hash-named on disk. These carry launchpad page and tile configuration -- which transactions "
     "and apps users can actually launch. A satellite family: search it for the host's name and "
     "fold the answer into the host's sections 1 and 7."
    ),
    ("ttyp.tsv", "table_types.md", "Table Types",
     [
         ("package", "Package"),
         ("ttyp_name", "Table type"),
         ("rowtype", "Row type"),
         ("ddtext", "Description"),
         ("file", "Source"),
     ],
     "Minor DDIC -- referenced from using-object docs."
    ),
]

# Pages of HOST families get a Doc column: tsv -> (doc area, name column(s)).
HOST_PAGES = {
    "tran.tsv": ("tcodes", ("tcode",)),
    "prog.tsv": ("programs", ("progname",)),
    "clas.tsv": ("classes", ("clsname",)),
    "fugr.tsv": ("function_groups", ("fugr_name",)),
    "enho.tsv": ("enhancements", ("enh_name",)),
    "sxci.tsv": ("enhancements", ("sxci_name",)),
    "enhc.tsv": ("enhancements", ("enhc_name",)),
    "cmod.tsv": ("enhancements", ("cmod_name",)),
    "ddls.tsv": ("cds", ("view_name",)),
    "iwsv.tsv": ("odata", ("external_name", "tech_service_name")),
    "srvb.tsv": ("odata", ("srvb_name",)),
    "sicf.tsv": ("sicf", ("icf_altnme", "icf_name")),
    "sfpf.tsv": ("forms", ("form_name",)),
    "ssfo.tsv": ("forms", ("form_name",)),
    "form.tsv": ("forms", ("form_name",)),
    "aqqu.tsv": ("queries", ("query",)),
    "smtg.tsv": ("workflow", ("template_id",)),
    "wapa.tsv": ("bsp", ("app_name",)),
    "sobj.tsv": ("bor", ("obj_type",)),
}


def _cell(v: str) -> str:
    """A value safe inside a markdown table cell."""
    return v.replace("|", "\\|").replace("\r", " ").replace("\n", " ") if v else ""


def _md_link(target: Path, base: Path) -> str:
    try:
        rel = os.path.relpath(target, base).replace("\\", "/")
    except ValueError:
        # Windows: the index pages are written to another drive than the docs,
        # so no relative path exists. Link by file URI instead of failing.
        return Path(target).resolve().as_uri()
    return rel.replace(" ", "%20").replace("#", "%23")


def _doc_cell(tsv_name: str, row: dict, cov: dict | None, in_scope: dict, out_dir: Path) -> str:
    area, cols = HOST_PAGES[tsv_name]
    name = ""
    for c in cols:
        name = common.norm_name(row.get(c))
        if name:
            break
    if not name or cov is None:
        return ""
    hit = cov["how"].get((area, name))
    if hit:
        kind, path = hit
        label = {"doc": "doc", "covers": "via Covers"}.get(kind, kind)
        return f"[{label}]({_md_link(path, out_dir)})"
    if area == "programs" and (row.get("subc") or "").strip() == "I":
        return "include (in parent)"
    return "**MISSING**" if name in in_scope.get(area, ()) else "-"



def render(tsv_path: Path, out_path: Path, title: str, columns: list[tuple[str, str]], note,
           cov: dict | None = None, in_scope: dict | None = None) -> int:
    if not tsv_path.exists():
        return -1
    with tsv_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if callable(note):
        note = note(rows, tsv_path.parent)
    host = tsv_path.name in HOST_PAGES and cov is not None
    lines = [f"# {title}", ""]
    if note:
        lines += [f"> {note}", ""]
    lines.append(f"**Total:** {len(rows)} rows.")
    if host:
        lines.append("")
        lines.append("`Doc`: link = the document that accounts for the object; **MISSING** = in scope, "
                     "nothing documents it yet; `-` = out of scope. Regenerated on every run.")
    lines.append("")
    if rows:
        heads = [disp for _, disp in columns] + (["Doc"] if host else [])
        lines += ["| " + " | ".join(heads) + " |", "|" + "|".join(["---"] * len(heads)) + "|"]
        for r in rows:
            cells = []
            for key, _ in columns:
                v = _cell((r.get(key) or "").strip())
                # Wrap object-name-ish columns in backticks for readability
                if key in {"icf_name", "icf_altnme", "tech_service_name", "external_name",
                          "bep_service_name", "bep_technical_name", "model_name", "model_identifier",
                          "anno_tech_name", "serv_tech_name", "enh_name", "spot_name", "hook_target",
                          "impl_class", "clsname", "superclass", "intf_name", "fugr_name", "fm_name",
                          "progname", "include_name", "view_name", "entity_name", "tabname", "domname", "rollname",
                          "arbgb", "shlpname", "object", "tcode", "pgmna", "file", "badi_def",
                          "target", "dpc_class", "mpc_class", "cclass", "func_group", "url",
                          "bdef_name", "for_entity", "srvb_name", "srvd_name", "service_name",
                          "ddlx_name", "annotates", "auth_object", "auth_class", "cmod_name",
                          "enhc_name", "config_id", "ttyp_name", "rowtype"}:
                    v = f"`{v}`" if v else ""
                cells.append(v)
            if host:
                cells.append(_doc_cell(tsv_path.name, r, cov, in_scope or {}, out_path.parent))
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.append("*(no rows)*")
    # bytes, not write_text: on Windows text mode turns every \n into \r\n (CRLF indexes)
    out_path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return len(rows)


def main() -> int:
    common.safe_stdout()
    ap = argparse.ArgumentParser(description="abap-documentation index renderer.")
    ap.add_argument("--repo-root", default=".", help="Repo root.")
    ap.add_argument("--index", default="docs/_index/raw", help="TSV directory (relative to repo-root).")
    ap.add_argument("--output", default="docs/_index", help="Output directory for rendered markdown (relative to repo-root).")
    ap.add_argument("--docs", default="docs", help="Docs directory, for the Doc column (relative to repo-root).")
    ap.add_argument("--namespace", action="append", default=[], metavar="PREFIX",
                    help="Extra customer namespace, e.g. /ABC/ (repeatable). Z and Y are always in.")
    args = ap.parse_args()

    repo_root = Path(args.repo_root).resolve()
    index_dir = (repo_root / args.index).resolve()
    output_dir = (repo_root / args.output).resolve()

    if not index_dir.exists():
        print(f"ERROR: index dir not found: {index_dir}", file=sys.stderr)
        print("  Run extract.py first to generate the TSVs.", file=sys.stderr)
        return 2

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Rendering indexes from {index_dir} -> {output_dir}")

    docs_dir = (repo_root / args.docs).resolve()
    cov = None
    in_scope: dict = {}
    if docs_dir.is_dir():
        cfg = common.load_config(repo_root, docs_dir)
        ns = common.namespaces(cfg, args.namespace)
        cov = common.compute_coverage(index_dir, docs_dir, ns, cfg)
        inv = common.inventory(index_dir, ns, common.sicf_handler_namespaces(cfg))
        in_scope = {area: set(inv[area]["in_scope"]) for area, _ in common.DOC_AREAS}

    n_rendered = 0
    for tsv_name, out_name, title, cols, note in RENDER_CONFIG:
        n = render(index_dir / tsv_name, output_dir / out_name, title, cols, note, cov, in_scope)
        if n < 0:
            print(f"  - {out_name}: (no TSV)")
        else:
            print(f"  - {out_name}: {n} rows")
            n_rendered += 1
    print(f"\nDone. Rendered {n_rendered} index pages.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
