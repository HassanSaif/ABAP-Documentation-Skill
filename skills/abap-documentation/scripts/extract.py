#!/usr/bin/env python3
"""
abapGit Inventory Extractor -- Phase 1 of the ABAP Documentation methodology.

Walks an abapGit-serialized repository, captures every object family, and
emits one TSV per family into `docs/_index/raw/`.

Every family that hides its friendly business name behind an SAP-generated
identifier in the filename has BOTH columns extracted:
    - the filename-derived "on-disk" name
    - the friendly logical name from inside the XML

Layouts handled (detected, no flag needed -- see abapdoc_common.find_source_roots):
    - single abapGit repo: `.abapgit.xml` + STARTING_FOLDER, or `src/` at the root
    - package-per-folder:  `<package>/src/...`
    - flat export:         object files directly in the root

No third-party dependencies.

Usage:
    python extract.py [--repo-root .] [--output docs/_index/raw]
                      [--starting-folder /src/] [--strict]

    --strict   exit 1 when any file could not be parsed (default: warn, exit 0)

Output (one TSV per family; new columns are only ever appended at the end):
    tran  prog  incl  clas  intf  fugr  fugr_fm  ddls  dcls         code and entry points
    enho  enhc  sxci  cmod                                         enhancement families
    sicf  iwsv  iwsg  iwmo  iwom  iwvb                             HTTP / SEGW OData
    bdef  srvb  srvd  ddlx                                         RAP
    sfpf  sfpi  ssfo  form                                         forms
    pdts  sobj  smtg  aqqu  wapa                                   workflow, BOR, e-mail templates, queries, BSP/UI5
    sush  suso  susc  tobj  wdcc                                   authorization defaults / objects, maintenance objects, launchpad
    tabl  doma  dtel  msag  shlp  ttyp                             DDIC (index-only)
    summary.tsv                                                    counts per family (+ parse_errors)
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import abapdoc_common as common  # noqa: E402


# ---------------------------------------------------------------------------
# XML helpers


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _findtext_any(root: ET.Element, *names: str) -> Optional[str]:
    """Return the text of the first element whose local-name matches any given name."""
    targets = {n.upper() for n in names}
    for el in root.iter():
        if _strip_ns(el.tag).upper() in targets:
            txt = (el.text or "").strip()
            if txt:
                return txt
    return None


def _findall_any(root: ET.Element, name: str) -> list[ET.Element]:
    target = name.upper()
    return [el for el in root.iter() if _strip_ns(el.tag).upper() == target]


PARSE_ERRORS: list[str] = []
_PARSE_CACHE: dict[str, Optional[ET.Element]] = {}


def _parse(path: Path) -> Optional[ET.Element]:
    """Parse one XML file. A file that cannot be parsed is reported once, counted
    in PARSE_ERRORS, and summarised at the end of the run -- a dropped file is a
    missing inventory row, so it must not pass silently."""
    key = str(path)
    if key in _PARSE_CACHE:
        return _PARSE_CACHE[key]
    root: Optional[ET.Element]
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        print(f"  ! parse error in {path}: {e}", file=sys.stderr)
        PARSE_ERRORS.append(key)
        root = None
    except OSError as e:
        print(f"  ! io error in {path}: {e}", file=sys.stderr)
        PARSE_ERRORS.append(key)
        root = None
    _PARSE_CACHE[key] = root
    return root


def _file_name(path: Path) -> str:
    """Object name from a file name: first dotted segment, first whitespace
    token (some families append a version or hash after spaces), `#ns#` -> `/NS/`."""
    first = path.name.split(".")[0].split()
    return common.norm_name(first[0] if first else "")


def _read_source(path: Path, limit: int = 0) -> str:
    try:
        txt = common.read_text(path)
    except OSError:
        return ""
    return txt[:limit] if limit else txt


def _children(root: ET.Element, wrapper: str) -> list[ET.Element]:
    """Row elements of a serialized table: elements named `wrapper` that have
    child elements but no child of the same name (i.e. rows, not the table)."""
    out = []
    w = wrapper.upper()
    for el in root.iter():
        if _strip_ns(el.tag).upper().endswith(w) and len(el):
            if not any(_strip_ns(c.tag).upper().endswith(w) for c in el):
                out.append(el)
    return out


def _child_text(el: ET.Element, name: str) -> str:
    n = name.upper()
    for c in el:
        if _strip_ns(c.tag).upper() == n:
            return (c.text or "").strip()
    return ""


# ---------------------------------------------------------------------------
# Per-family extractors


def _handlers(root: ET.Element) -> list[str]:
    """Every ICFHANDLER *field* (leaf) under a node, in document order.

    <ICFHANDLER> names both the row wrapper and the field inside it, so a naive
    search returns wrappers too. A wrapper has children; the field does not.
    """
    out = []
    for el in _findall_any(root, "ICFHANDLER"):
        if len(el) == 0 and (el.text or "").strip():
            out.append((el.text or "").strip())
    return out


def extract_sicf(path: Path) -> Optional[dict]:
    root = _parse(path)
    if root is None:
        return None
    return {
        "icf_name": _findtext_any(root, "ICF_NAME") or "",
        "icf_altnme": _findtext_any(root, "ICFALTNME") or "",
        "icf_docu": _findtext_any(root, "ICF_DOCU") or "",
        # A SICF node holds a handler TABLE, not one handler, and the serialized XML
        # reuses <ICFHANDLER> as BOTH the row wrapper and the field inside the row.
        # Taking "the" handler returns only the first and silently discards the rest;
        # handler chains (ICFORDER 02, 03...) then become invisible, which can hide a
        # handler class that fronts many nodes. Collect the leaf occurrences -- those
        # whose element has no children -- and keep the first separately so existing
        # consumers of the `handler` column keep working.
        "handler": (_handlers(root)[0] if _handlers(root) else ""),
        "handlers": ",".join(_handlers(root)),
        "handler_count": str(len(_handlers(root))),
        "url": _findtext_any(root, "URL") or "",
    }


def extract_bdef(path: Path) -> Optional[dict]:
    """RAP behaviour definition (*.bdef.asbdef) -- plain text, not XML.

    This is where a RAP application's WRITE surface is declared. `create`/`update`/
    `delete` here are the operations an OData V4 client may perform; `managed` vs
    `unmanaged` says who implements them; `authorization master` names the entity that
    owns the authorization decision. A repo can contain a whole modern transactional
    surface that no SEGW artefact mentions.
    """
    txt = _read_source(path)
    if not txt and not path.exists():
        return None
    live = "\n".join(l for l in txt.splitlines() if not l.strip().startswith("//"))
    m = re.search(r"define\s+behavior\s+for\s+([A-Za-z0-9_/]+)", live)
    impl = re.search(r"implementation\s+in\s+class\s+([A-Za-z0-9_/]+)", live)
    return {
        "bdef_name": _file_name(path),
        "for_entity": (m.group(1).upper() if m else ""),
        "impl_class": (impl.group(1).upper() if impl else ""),
        "kind": ("managed" if re.search(r"\bmanaged\b", live) else
                 "unmanaged" if re.search(r"\bunmanaged\b", live) else
                 "abstract" if re.search(r"\babstract\b", live) else ""),
        # An operation may carry attributes -- `create ( authorization : global );`,
        # `update ( features : instance );` -- may be `internal`, and in a projection
        # BDEF is written `use create;`. Matching only the bare `create;` form
        # reports an empty write surface for exactly the stricter definitions.
        "operations": ",".join(sorted({o for o in ("create", "update", "delete")
                                       if re.search(r"^\s*(?:internal\s+)?(?:use\s+)?%s\s*[;(]" % o,
                                                    live, re.M | re.I)})),
        "strict": "X" if re.search(r"\bstrict\b", live) else "",
    }


def _srvd_ref_name(root) -> str:
    """The service DEFINITION a RAP binding points at: <SRVD_REF><NAME>."""
    for el in root.iter():
        if el.tag.endswith("SRVD_REF"):
            for child in el.iter():
                if child.tag.endswith("NAME") and child.text and child.text.strip():
                    return child.text.strip()
    return ""


def extract_srvb(path: Path) -> Optional[dict]:
    """RAP service binding -- a PUBLISHED OData endpoint, independent of SEGW.

    BIND_TYPE/BIND_TYPE_VERSION distinguish OData V2 from V4 (and UI from Web API).
    These services never appear in *.iwsv.xml, so a repo's OData surface is the union
    of the two families, not the SEGW count alone.
    """
    root = _parse(path)
    if root is None:
        return None
    return {
        "srvb_name": _findtext_any(root, "NAME") or "",
        "descript": _findtext_any(root, "DESCRIPTION") or "",
        "bind_type": _findtext_any(root, "BIND_TYPE") or "",
        "bind_version": _findtext_any(root, "BIND_TYPE_VERSION") or "",
        "service_name": _findtext_any(root, "SERVICE_NAME") or "",
        # <SERVICE_NAME> is the OData service ALIAS (what the URL is built from).
        # <SRVD_REF><NAME> is the SERVICE DEFINITION -- the next hop when resolving a
        # binding's object closure. They coincide often enough to look identical in a
        # small sample and differ in a substantial minority; following the alias makes
        # the closure resolve to nothing, silently, for exactly those.
        "srvd_name": _srvd_ref_name(root),
        "published": _findtext_any(root, "PUBLISHED") or "",
        "release_state": _findtext_any(root, "RELEASE_STATE") or "",
    }


def extract_srvd(path: Path) -> Optional[dict]:
    """RAP service definition -- which CDS entities a binding exposes."""
    txt = _read_source(path)
    return {
        "srvd_name": _file_name(path),
        "exposes": ",".join(sorted(set(re.findall(r"expose\s+([A-Za-z0-9_/]+)", txt)))),
    }


def extract_ddlx(path: Path) -> Optional[dict]:
    """CDS metadata extension -- UI annotations layered onto a view.

    Behaviour-free but presentation-defining: it decides which fields a Fiori app
    shows. Worth indexing because a view's doc is incomplete without knowing one exists.
    """
    txt = _read_source(path)
    m = re.search(r"annotate\s+(?:view|entity)\s+([A-Za-z0-9_/]+)", txt)
    return {
        "ddlx_name": _file_name(path),
        "annotates": (m.group(1).upper() if m else ""),
    }


def extract_suso(path: Path) -> Optional[dict]:
    """CUSTOM AUTHORIZATION OBJECT.

    The estate's own authorization vocabulary. Without this family, a reviewer cannot
    tell whether "no AUTHORITY-CHECK" means no control exists or means the check simply
    was not written -- and cannot tell which custom objects a role designer has to work
    with. Pairs with *.sush.xml (which objects guard what) and *.susc.xml (the classes).
    """
    root = _parse(path)
    if root is None:
        return None
    fields = [(_findtext_any(el, "FIEL%d" % i) or "") for el in [root] for i in range(1, 11)]
    return {
        "auth_object": _findtext_any(root, "OBJCT") or "",
        "auth_class": _findtext_any(root, "OCLSS") or "",
        "ttext": _findtext_any(root, "TTEXT") or "",
        "fields": ",".join([f for f in fields if f]),
    }


def extract_susc(path: Path) -> Optional[dict]:
    """Authorization object CLASS -- the grouping the objects above belong to."""
    root = _parse(path)
    if root is None:
        return None
    return {
        "auth_class": _findtext_any(root, "OCLSS") or "",
        "ttext": _findtext_any(root, "CTEXT", "TTEXT") or "",
    }


def extract_cmod(path: Path) -> Optional[dict]:
    """Classic customer enhancement PROJECT (CMOD).

    A THIRD enhancement family beyond *.enho.xml and *.sxci.xml. A CMOD project
    activates SMOD enhancements (customer exits); an inventory that indexes only ENHO
    and SXCI reports zero coverage for code that is live.
    """
    root = _parse(path)
    if root is None:
        return None
    return {
        "cmod_name": _findtext_any(root, "NAME", "MODNAME") or "",
        "descript": _findtext_any(root, "MODTEXT", "TEXT") or "",
        "status": _findtext_any(root, "STATUS") or "",
    }


def extract_enhc(path: Path) -> Optional[dict]:
    """Enhancement COMPOSITE (ENHC).

    A FOURTH enhancement family, beyond *.enho.xml, *.sxci.xml and *.cmod.xml. A
    composite is a transportable object that groups several enhancement implementations
    under one name and one short text -- it is where the *intent* of a cluster is
    recorded, and frequently the only place the members are listed together.

    Two reasons it must be indexed:

    1. Coverage. The members appear in enho.tsv, but the composite that names them does
       not appear anywhere, so the object that states what the cluster is for is
       invisible to the inventory and to the gap count.
    2. Grouping. Members of one composite are one subject and normally belong in one
       document. Without the composite you discover the grouping only by noticing that
       several implementations share a short text -- or you do not notice it at all and
       write N unrelated documents.

    The child list is the composite's whole point, so it is flattened into a single
    comma-separated column rather than dropped.
    """
    root = _parse(path)
    if root is None:
        return None
    children = [e.text.strip() for e in root.iter()
                if e.tag.endswith("ENHNAME") and e.text and e.text.strip()]
    return {
        "enhc_name": _file_name(path),
        "descript": _findtext_any(root, "SHORTTEXT", "TEXT", "DESCRIPT") or "",
        "child_count": str(len(children)),
        "children": ",".join(children),
    }


def extract_wdcc(path: Path) -> Optional[dict]:
    """Web Dynpro component configuration.

    Hash-named on disk. In modern systems these carry FIORI LAUNCHPAD page and tile
    configuration -- i.e. which transactions and apps users can actually launch, and
    under which catalog. That makes them the reachability answer for many objects whose
    own metadata says nothing about who can start them.
    """
    root = _parse(path)
    if root is None:
        return None
    return {
        "config_id": _findtext_any(root, "CONFIG_ID") or "",
        "config_type": _findtext_any(root, "CONFIG_TYPE") or "",
        "wda_component": _findtext_any(root, "WDA_COMPONENT") or "",
        "descript": _findtext_any(root, "DESCRIPTION", "DESCR") or "",
    }


def extract_ttyp(path: Path) -> Optional[dict]:
    """Table type -- minor DDIC, index-only per rule 9. Indexed so it is not a blind spot."""
    root = _parse(path)
    if root is None:
        return None
    return {
        "ttyp_name": _findtext_any(root, "TYPENAME") or _file_name(path),
        "rowtype": _findtext_any(root, "ROWTYPE") or "",
        "ddtext": _findtext_any(root, "DDTEXT") or "",
    }


def extract_sush(path: Path) -> Optional[dict]:
    """SU22/SU24 authorization defaults.

    These objects answer "which authorization object guards this externally-callable
    object" -- the question section 7 of the template exists for -- and they are the
    easiest family in a repo to miss, because the FILENAME IS AN OPAQUE HASH that
    contains no trace of what the object guards. The friendly identity lives only in
    <DISPLAY_NAME>, formatted "R3TR <TYPE> <NAME>" (IWSV = OData service, IWSG =
    service group, G4BA = gateway business application) -- or, for RFC-enabled
    function modules, a bare module name with the type carried in <TYPE> as "RF".

    Fields that matter downstream:
      okflag  'X' on a USOBX row  -> the check IS performed at runtime
      pr_text 'No'                -> SU24 proposes NO default values, so role
                                     maintenance is handed an empty proposal. The
                                     check is enforced but nobody is told how to
                                     populate it, which is the usual route to a
                                     blanket grant. Worth flagging on its own.
    """
    root = _parse(path)
    if root is None:
        return None
    display = _findtext_any(root, "DISPLAY_NAME") or ""
    parts = display.split()
    if len(parts) >= 3 and parts[0].upper() == "R3TR":
        guarded_type, guarded_name = parts[1], parts[2]
    else:
        guarded_type = _findtext_any(root, "TYPE") or ""
        guarded_name = parts[0] if parts else ""
    objects, okflags, proposals = [], [], []
    for item in _findall_any(root, "item"):
        obj = _findtext_any(item, "OBJECT") or ""
        if not obj:
            continue
        objects.append(obj)
        okflags.append(_findtext_any(item, "OKFLAG") or "")
        proposals.append(_findtext_any(item, "PR_TEXT") or "")
    if not objects:
        # <USOBX> names both the table and each row in it. Take the rows only;
        # reading the wrapper as well counts the first row twice.
        for usobx in _children(root, "USOBX"):
            obj = _child_text(usobx, "OBJECT")
            if obj:
                objects.append(obj)
                okflags.append(_child_text(usobx, "OKFLAG"))
                proposals.append(_child_text(usobx, "PR_TEXT"))
    return {
        "sush_hash": _findtext_any(root, "NAME") or "",
        "display_name": display,
        "guarded_type": guarded_type,
        "guarded_name": guarded_name,
        "auth_objects": ",".join(sorted(set(objects))),
        "okflag": ",".join(okflags),
        "proposal": ",".join(proposals),
    }


def _row(root: ET.Element, table_suffix: str) -> Optional[ET.Element]:
    rows = _children(root, table_suffix)
    return rows[0] if rows else None


def extract_iwsv(path: Path) -> Optional[dict]:
    """SEGW service registration. abapGit writes the header as table
    /IWBEP/I_MGW_SRH with TECHNICAL_NAME / VERSION / EXTERNAL_NAME / CLASS_NAME
    (the data provider class). Older field names are kept as fallbacks."""
    root = _parse(path)
    if root is None:
        return None
    srh = _row(root, "I_MGW_SRH")
    get = (lambda n: _child_text(srh, n)) if srh is not None else (lambda n: "")
    return {
        "tech_service_name": get("TECHNICAL_NAME")
                             or _findtext_any(root, "TECH_SERVICE_NAME", "SERVICE_NAME") or "",
        "external_name": get("EXTERNAL_NAME") or _findtext_any(root, "EXTERNAL_NAME") or "",
        "version": get("VERSION")
                   or _findtext_any(root, "TECH_SERVICE_VERSION", "SERVICE_VERSION") or "",
        "dpc_class": get("CLASS_NAME"),
    }


def extract_iwsg(path: Path) -> Optional[dict]:
    """Service-group registration. The BEP_SVC_* values are NAME/VALUE rows of
    table /IWFND/I_MED_SIN, not elements of their own; the header row
    (/IWFND/I_MED_SRH) carries SERVICE_NAME / SERVICE_VERSION."""
    root = _parse(path)
    if root is None:
        return None
    pairs = {}
    for row in _children(root, "I_MED_SIN"):
        name = _child_text(row, "NAME").upper()
        if name and name not in pairs:
            pairs[name] = _child_text(row, "VALUE")
    srh = _row(root, "I_MED_SRH")
    get = (lambda n: _child_text(srh, n)) if srh is not None else (lambda n: "")
    return {
        "bep_service_name": pairs.get("BEP_SVC_SERVICE_NAME")
                            or _findtext_any(root, "BEP_SVC_SERVICE_NAME")
                            or get("SERVICE_NAME"),
        "bep_technical_name": pairs.get("BEP_SVC_TECHNICAL_NAME")
                              or _findtext_any(root, "BEP_SVC_TECHNICAL_NAME")
                              or get("OBJECT_NAME"),
        "service_version": get("SERVICE_VERSION") or _findtext_any(root, "SERVICE_VERSION") or "",
    }


def extract_iwmo(path: Path) -> Optional[dict]:
    """Model definition: table /IWBEP/I_MGW_OHD with TECHNICAL_NAME / VERSION /
    CLASS_NAME (the model provider class)."""
    root = _parse(path)
    if root is None:
        return None
    ohd = _row(root, "I_MGW_OHD")
    get = (lambda n: _child_text(ohd, n)) if ohd is not None else (lambda n: "")
    return {
        "model_name": get("TECHNICAL_NAME")
                      or _findtext_any(root, "MODEL_NAME", "TECH_MODEL_NAME") or "",
        "external_name": _findtext_any(root, "EXTERNAL_NAME") or "",
        "version": get("VERSION") or _findtext_any(root, "MODEL_VERSION") or "",
        "mpc_class": get("CLASS_NAME"),
    }


def extract_iwom(path: Path) -> Optional[dict]:
    root = _parse(path)
    if root is None:
        return None
    return {
        "model_identifier": _findtext_any(root, "MODEL_IDENTIFIER") or "",
        "external_name": _findtext_any(root, "EXTERNAL_NAME") or "",
        "sap_system": _findtext_any(root, "SAP_SYSTEM") or "",
    }


def extract_iwvb(path: Path) -> Optional[dict]:
    root = _parse(path)
    if root is None:
        return None
    return {
        "anno_tech_name": _findtext_any(root, "ANNO_TECH_NAME") or "",
        "serv_tech_name": _findtext_any(root, "SERV_TECH_NAME") or "",
    }


def extract_enho(path: Path) -> Optional[dict]:
    """Enhancement implementation.

    The fields abapGit writes depend on <TOOL>:
      HOOK_IMPL  <ORIGINAL_OBJECT> (ORG_OBJ_TYPE / ORG_OBJ_NAME / ORG_MAIN_TYPE /
                 ORG_MAIN_NAME / PROGRAMNAME) = what is enhanced; each
                 <ENH_HOOK_IMPL> may name a <SPOTNAME>
      BADI_IMPL  <SPOT_NAME>, and per implementation <BADI_NAME>, <IMPL_NAME>,
                 <IMPL_CLASS>
      CLASENH    <CLASS> = the enhanced class
    The implementation's own name is the file name. Older / alternative field
    names are kept as fallbacks so an unusual serializer version still fills
    the columns.
    """
    root = _parse(path)
    if root is None:
        return None
    return {
        "enh_name": _findtext_any(root, "ENHNAME", "ENH_NAME") or _file_name(path),
        "enh_type": _findtext_any(root, "TOOL", "ENHTYPE", "ENH_TYPE") or "",
        "badi_def": _findtext_any(root, "BADI_NAME", "BADI_DEF") or "",
        "spot_name": _findtext_any(root, "SPOT_NAME", "SPOTNAME", "ENHSPOT_NAME") or "",
        "hook_target": _findtext_any(root, "ORG_MAIN_NAME", "ORG_OBJ_NAME", "TGTNAME",
                                     "HOOK_TARGET", "CLASS") or "",
        "impl_class": _findtext_any(root, "IMPL_CLASS", "CLASS_NAME") or "",
        # Migrated classic BAdI: names the SXCI implementation this ENHO
        # supersedes. The two names often differ, so the enho/sxci union must be
        # de-duplicated on this column, never on the name.
        "mig_badi_impl": _findtext_any(root, "MIG_BADI_IMPL") or "",
        "target_type": _findtext_any(root, "ORG_MAIN_TYPE", "ORG_OBJ_TYPE") or "",
        "descript": _findtext_any(root, "SHORTTEXT") or "",
    }


def extract_sxci(path: Path) -> Optional[dict]:
    """Classic BAdI implementation (SXCI).

    A migrated classic BAdI is serialized TWICE: once here and once as an
    *.enho.xml carrying the same implementation name. validate.py unions the
    two families by name, so the duplicate collapses automatically and the
    total is the count of distinct implementations, not the sum of the files.

    SXCI-only rows -- real code with no ENHO twin -- are the reason this
    extractor exists: without it their docs are reported as orphans forever.
    """
    root = _parse(path)
    if root is None:
        return None
    return {
        "sxci_name": _findtext_any(root, "IMP_NAME") or _file_name(path),
        "exit_name": _findtext_any(root, "EXIT_NAME") or "",
        "impl_class": _findtext_any(root, "IMP_CLASS") or "",
        "inter_name": _findtext_any(root, "INTER_NAME") or "",
        "descript": _findtext_any(root, "TEXT") or "",
    }


_INHERIT_RE = re.compile(
    r"\bclass\s+[\w/]+\s+definition\b[^.]*?\binheriting\s+from\s+([\w/]+)",
    re.IGNORECASE | re.DOTALL)


GENERATED_MODEL_SUPERCLASSES = {"CL_NAT_ODATA_MODEL_ABS"}
GENERATED_DESCRIPTION_PREFIXES = ("generated by sadl",)


def extract_clas(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    clsname = _findtext_any(root, "CLSNAME") or _file_name(path_xml)
    # The class XML (VSEOCLASS) does not carry the superclass; it is only in the
    # source, `CLASS x DEFINITION ... INHERITING FROM y`.
    superclass = _findtext_any(root, "REFCLSNAME") or ""
    if not superclass:
        src = path_xml.with_name(path_xml.name[: -len(".xml")] + ".abap")
        if src.exists():
            m = _INHERIT_RE.search(_read_source(src, 20000))
            if m:
                superclass = m.group(1).upper()
    descript = _findtext_any(root, "DESCRIPT") or ""
    # Generated Gateway BASE classes only (*_DPC, *_MPC). The *_DPC_EXT /
    # *_MPC_EXT classes are the hand-written extension classes -- that is where
    # all custom Gateway logic lives -- so they must never be flagged as
    # generated: the flag puts a class out of documentation scope.
    is_dpc_mpc = bool(re.search(r"_(DPC|MPC)$", clsname))
    # Model classes the system generates for a published CDS view: nothing in
    # them is hand-written (one method that returns the generated query name).
    # Told by the superclass or the generator's description -- never by name.
    generated = ""
    if (superclass.upper() in GENERATED_MODEL_SUPERCLASSES
            or descript.strip().lower().startswith(GENERATED_DESCRIPTION_PREFIXES)):
        generated = "model"
    return {
        "clsname": clsname,
        "superclass": superclass,
        "descript": descript,
        "is_dpc_mpc": "X" if is_dpc_mpc else "",
        "generated": generated,
    }


def extract_intf(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "intf_name": _findtext_any(root, "CLSNAME") or _file_name(path_xml),
        "descript": _findtext_any(root, "DESCRIPT") or "",
    }


def fugr_functions(path_xml: Path) -> dict[str, str]:
    """{FUNCNAME: REMOTE_CALL} from a function group's XML.

    This is the authority for two questions: which members of the group are
    function modules (the group's includes are serialized under the same
    `<grp>.fugr.<member>.abap` file shape), and which of them are remote-enabled.
    The RFC flag is `<REMOTE_CALL>` on the function's row (`R` = remote-enabled);
    the function's source file does not carry it.
    """
    root = _parse(path_xml)
    out: dict[str, str] = {}
    if root is None:
        return out
    for el in root.iter():
        if _strip_ns(el.tag).upper() != "FUNCTIONS":
            continue
        for item in el:
            name = _child_text(item, "FUNCNAME").upper()
            if name:
                out[name] = _child_text(item, "REMOTE_CALL").upper()
    return out


def extract_fugr(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    funcs = fugr_functions(path_xml)
    rfc = sorted(n for n, flag in funcs.items() if flag)
    return {
        "fugr_name": _findtext_any(root, "AREA") or _file_name(path_xml),
        "descript": _findtext_any(root, "AREAT") or "",
        "fm_count": str(len(funcs)),
        "rfc_fms": ",".join(rfc),
    }


# Fallback only, for a group whose XML is missing: a comment in the source.
_RFC_RE = re.compile(r"^\s*\*.*REMOTE-ENABLED", re.IGNORECASE | re.MULTILINE)


def extract_fugr_fm(fm_abap: Path) -> Optional[dict]:
    """One `<grp>.fugr.<member>.abap` file. The member name is the LAST
    dot-component of the stem."""
    if not fm_abap.exists():
        return None
    head = _read_source(fm_abap, 4096)
    fm_name = fm_abap.stem.rsplit(".", 1)[-1] if "." in fm_abap.stem else fm_abap.stem
    return {
        "fm_name": common.norm_name(fm_name),
        "is_rfc": "X" if _RFC_RE.search(head) else "",
    }


def classify_fugr_member(fugr_name: str, member: str, funcs: Optional[dict] = None) -> str:
    """Is this *.fugr.<member>.abap a function module, or an include?

    abapGit serializes a function group's INCLUDES into the same file shape as
    its function modules, so a plain row count over fugr_fm.tsv over-states the
    number of function modules. When the group's XML is available its
    <FUNCNAME> list decides; the name rules below are the fallback.

      FUNC          a hand-written function module
      FUNC_GEN      a GENERATED table/view-maintenance function module
                    (TABLEPROC_/TABLEFRAME_/VIEWPROC_/VIEWFRAME_)
      INCL_GEN      one of the group's own includes -- SAPL<GRP>, L<GRP>TOP,
                    L<GRP>U01, L<GRP>F01 ... (F/O/I includes hold hand-written
                    routines; "GEN" refers to the generated name, not the content)
      INCL_FOREIGN  an include that belongs to a DIFFERENT (usually SAP
                    standard) function group, pulled in by an INCLUDE statement
                    and serialized here. These inflate any "lines of custom
                    code" figure.
    """
    g = (fugr_name or "").upper()
    m = (member or "").upper()
    gen = m.startswith(("TABLEFRAME_", "TABLEPROC_", "VIEWFRAME_", "VIEWPROC_"))
    if funcs:
        if m in funcs:
            return "FUNC_GEN" if gen else "FUNC"
        if m == "SAPL" + g or (g and m.startswith("L" + g)):
            return "INCL_GEN"
        return "INCL_FOREIGN"
    if m == "SAPL" + g or (g and m.startswith("L" + g)):
        return "INCL_GEN"
    if gen:
        return "FUNC_GEN"
    if m.startswith("SAPL") or m.startswith("L"):
        return "INCL_FOREIGN"
    return "FUNC"


def _program_title(root: ET.Element) -> str:
    """A program's title is text-pool entry ID = R (`<TPOOL><item><ID>R</ID>
    <ENTRY>...`). There is no description field in PROGDIR; the first <DESCRIPT>
    in a program file is a screen's description, not the program's."""
    for el in root.iter():
        if _strip_ns(el.tag).upper() == "TPOOL":
            for item in el:
                if _child_text(item, "ID").upper() == "R":
                    return _child_text(item, "ENTRY")
            break
    return ""


def extract_prog(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    progname = _findtext_any(root, "NAME", "PROGNAME") or _file_name(path_xml)
    return {
        "progname": progname,
        "descript": _program_title(root),
        "subc": _findtext_any(root, "SUBC") or "",  # 1=executable, I=include, M=module-pool, S=subroutine-pool
    }


def extract_ddls(path: Path) -> Optional[dict]:
    """DDL source: its name, the CDS entity it defines, and the label.

    `view_name` is the DDL source name -- the repository object (R3TR DDLS), i.e.
    the file name. `entity_name` is the name after `define view [entity]` in the
    source; for a classic CDS view the two may differ, and ABAP code selects from
    the entity name. Docs may be filed under either.
    """
    if not path.exists():
        return None
    head = _read_source(path, 8192)
    head = re.sub(r"(?m)^\s*(//|--).*$", "", head)          # drop comment lines
    # `DEFINE VIEW ENTITY <name>` is the modern syntax; `entity` must be in the
    # optional group or the keyword itself is captured as the view name. Also
    # handles `EXTEND VIEW [ENTITY] <name>` (an enhancement of another view).
    m = re.search(
        r"\b(?:define|extend)\s+(?:root\s+)?(?:abstract\s+)?"
        r"(?:view|hierarchy)\s+(?:entity\s+)?(\w+)",
        head, re.IGNORECASE)
    name = _file_name(path)
    entity = m.group(1).upper() if m and m.group(1).upper() != "ENTITY" else name
    label = ""
    m = re.search(r"@EndUserText\.label\s*:\s*'([^']+)'", head)
    if m:
        label = m.group(1)
    return {"view_name": name, "label": label, "entity_name": entity}


def extract_tabl(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "tabname": _findtext_any(root, "TABNAME") or _file_name(path_xml),
        "ddtext": _findtext_any(root, "DDTEXT") or "",
        "tabclass": _findtext_any(root, "TABCLASS") or "",  # TRANSP/POOL/CLUSTER
    }


def extract_doma(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "domname": _findtext_any(root, "DOMNAME") or _file_name(path_xml),
        "ddtext": _findtext_any(root, "DDTEXT") or "",
    }


def extract_dtel(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "rollname": _findtext_any(root, "ROLLNAME") or _file_name(path_xml),
        "ddtext": _findtext_any(root, "DDTEXT") or "",
    }


def extract_msag(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "arbgb": _findtext_any(root, "ARBGB") or _file_name(path_xml),
        "stext": _findtext_any(root, "STEXT", "DDTEXT") or "",
    }


def extract_shlp(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "shlpname": _findtext_any(root, "SHLPNAME") or _file_name(path_xml),
        "ddtext": _findtext_any(root, "DDTEXT") or "",
    }


def extract_tobj(path_xml: Path) -> Optional[dict]:
    """Table / view MAINTENANCE object (not an authorization object -- those
    serialize as SUSO).

    <OBJH> OBJECTNAME + OBJECTTYPE (S table, V view, C view cluster), <OBJT>
    DDTEXT, <TDDAT> CCLASS = the table authorization class (`&NC&` = not
    classified), <TVDIR> AREA = the maintenance function group, <TVIMF> = the
    wired maintenance events (EVENT + FORMNAME).
    """
    root = _parse(path_xml)
    if root is None:
        return None
    events = []
    for row in _children(root, "TVIMF"):
        ev, form = _child_text(row, "EVENT"), _child_text(row, "FORMNAME")
        if ev or form:
            events.append(f"{ev}:{form}")
    return {
        "object": _findtext_any(root, "OBJECTNAME", "OBJECT") or _file_name(path_xml),
        "ttext": _findtext_any(root, "DDTEXT", "TTEXT", "STEXT") or "",
        "objecttype": _findtext_any(root, "OBJECTTYPE") or "",
        "cclass": _findtext_any(root, "CCLASS") or "",
        "func_group": _findtext_any(root, "AREA") or "",
        "events": ",".join(events),
    }


_PARAM_KV_RE = re.compile(r"([A-Za-z0-9_\-/]+)\s*=\s*([^;\\]*)")


def classify_tran_param(pgmna: str, param: str) -> tuple[str, str]:
    """(target_kind, target) for a transaction, from TSTC-PGMNA and TSTCP-PARAM.

      program           PGMNA set, no PARAM          -> the program
      maintenance-view  /*SM30 VIEWNAME=<v>;...      -> the view / table
      view-cluster      /*SM34 VIEWCLUSTER=<vc>;     -> the cluster
      query             /*START_REPORT ...REPORTTYPE=AQ;...  -> <user group>/<query>
      report            /*START_REPORT ... (other)   -> the report
      parameter         /*<TCODE> field=value;... or /N<TCODE> ...  -> the target T-Code
      variant           @@<TCODE> <variant>          -> the target T-Code
      oo                \\CLASS=<class>\\METHOD=<m>   -> <class>=><method>
    """
    p = (param or "").strip()
    pg = (pgmna or "").strip()
    if not p:
        return ("program", pg.upper()) if pg else ("", "")
    kv = {k.upper(): v.strip().split()[0].upper() if v.strip() else ""
          for k, v in _PARAM_KV_RE.findall(p)}
    up = p.upper()
    cls = kv.get("CLASS") or kv.get("CLASSNAME")
    if cls and ("METHOD" in kv or up.startswith("\\")):
        return "oo", cls + ("=>" + kv["METHOD"] if kv.get("METHOD") else "")
    if up.startswith("@@"):
        return "variant", up[2:].split()[0] if up[2:].split() else ""
    if up.startswith(("/*", "/N")):
        target = up[2:].split()[0] if up[2:].split() else ""
        if target in ("SM30", "SM31"):
            return "maintenance-view", kv.get("VIEWNAME", "")
        if target == "SM34":
            return "view-cluster", kv.get("VIEWCLUSTER", "")
        if target == "START_REPORT":
            rtype = kv.get("D_SREPOVARI-REPORTTYPE", "")
            if rtype == "AQ":
                group = kv.get("D_SREPOVARI-REPORT", "")
                query = kv.get("D_SREPOVARI-EXTDREPORT", "")
                return "query", "/".join(x for x in (group, query) if x)
            return "report", kv.get("D_SREPOVARI-REPORT", "")
        return "parameter", target
    return ("program", pg.upper()) if pg else ("other", "")


def extract_tran(path_xml: Path) -> Optional[dict]:
    root = _parse(path_xml)
    if root is None:
        return None
    pgmna = _findtext_any(root, "PGMNA", "PROGRAM") or ""
    param = _findtext_any(root, "PARAM") or ""
    kind, target = classify_tran_param(pgmna, param)
    return {
        "tcode": _findtext_any(root, "TCODE") or _file_name(path_xml),
        "ttext": _findtext_any(root, "TTEXT") or "",
        "pgmna": pgmna,
        "dypno": _findtext_any(root, "DYPNO") or "",
        # A transaction with an empty PGMNA is not a dead end: its real target is
        # in TSTCP-PARAM. Without these columns every maintenance, query, variant
        # and parameter transaction shows an empty target in the index.
        "param": param,
        "target_kind": kind,
        "target": target,
    }


def extract_sfpf(path_xml: Path) -> Optional[dict]:
    """Adobe Form (layout). The INTERFACE field is the driver-to-layout contract."""
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "form_name": _file_name(path_xml),
        "interface": _findtext_any(root, "INTERFACE") or "",
        "text": _findtext_any(root, "TEXT") or "",
    }


def extract_sfpi(path_xml: Path) -> Optional[dict]:
    """Adobe Form interface -- the contract shared by every form that binds it."""
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "interface_name": _file_name(path_xml),
        "text": _findtext_any(root, "TEXT") or "",
    }


def extract_ssfo(path_xml: Path) -> Optional[dict]:
    """Smart Form."""
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "form_name": _findtext_any(root, "FORMNAME") or _file_name(path_xml),
        "interface": _findtext_any(root, "INTERFACE") or "",
        "caption": _findtext_any(root, "CAPTION") or "",
    }


def extract_form(path_xml: Path) -> Optional[dict]:
    """SAPscript form."""
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "form_name": _findtext_any(root, "TDFORM") or _file_name(path_xml),
        "orig_lang": _findtext_any(root, "TDOSPRAS") or "",
        "text": _findtext_any(root, "TDTEXT") or "",
    }


def extract_pdts(path_xml: Path) -> Optional[dict]:
    """Workflow task (TS*). CLSNAM/CLSMET name the ABAP the task actually runs --
    that is the drill target, and it is invisible from the filename, which is
    the bare task number."""
    root = _parse(path_xml)
    if root is None:
        return None
    otype = _findtext_any(root, "OTYPE") or "TS"
    objid = _findtext_any(root, "OBJID") or path_xml.name.split(".")[0]
    return {
        "task_id": f"{otype}{objid}",
        "short_text": _findtext_any(root, "SHORT_TEXT") or "",
        "impl_class": _findtext_any(root, "CLSNAM") or "",
        "impl_method": _findtext_any(root, "CLSMET") or "",
        "meth_type": _findtext_any(root, "METHTYPE") or "",
        "background": _findtext_any(root, "BACKGROUND") or "",
        "rel_status": _findtext_any(root, "TSKRELSTAT") or "",
    }


_DCL_GRANT_RE = re.compile(r"\bgrant\s+select\s+on\s+([A-Za-z0-9_/]+)", re.IGNORECASE)


def extract_dcls(path_xml: Path) -> Optional[dict]:
    """CDS access control (DCL).

    Two traps this extractor exists to remove:
      1. The source extension is `.dcls.asdcls`, NOT `.dcls.asddls` -- two
         transposed letters from the CDS *view* extension `.ddls.asddls`.
         Searching for the view extension returns a false zero, i.e. a
         wrong "no DCL exists anywhere" claim.
      2. The XML carries only the name and label. The fact that matters --
         which view the role actually grants on -- lives in the .asdcls source,
         so read the sibling file for it.
    """
    root = _parse(path_xml)
    if root is None:
        return None
    src = path_xml.parent / (path_xml.name[: -len(".dcls.xml")] + ".dcls.asdcls")
    grants = ""
    if src.exists():
        try:
            text = common.read_text(src)
            grants = ";".join(sorted({m.group(1).upper() for m in _DCL_GRANT_RE.finditer(text)}))
        except OSError:
            grants = ""
    return {
        "dcl_name": _findtext_any(root, "DCLNAME") or _file_name(path_xml),
        "grants_on": grants,
        "ddtext": _findtext_any(root, "DDTEXT") or "",
    }


def extract_sobj(path_xml: Path) -> Optional[dict]:
    """BOR object type -- a HOST family (it has its own program and behaviour).

    The file repeats OBJTYPE once per element, so take the first. `TOJTB-PARENT`
    is the decisive field: set = a SUBTYPE that inherits its supertype's
    implementation (and can be a delegation target); empty on a Z type = a
    stand-alone type, often a full COPY of an SAP type whose program is then
    frozen SAP code. `SWOTDV-VERBTYPE` counts the elements: M method,
    A attribute, E event, K key field.
    """
    root = _parse(path_xml)
    if root is None:
        return None
    ifaces = sorted({(el.text or "").strip() for el in root.iter()
                     if _strip_ns(el.tag).upper() == "INTERFACE" and (el.text or "").strip()})
    kinds = {"M": 0, "A": 0, "E": 0, "K": 0}
    for el in root.iter():
        if _strip_ns(el.tag).upper() == "VERBTYPE":
            k = (el.text or "").strip().upper()
            if k in kinds:
                kinds[k] += 1
    parent = ""
    for el in root.iter():
        if _strip_ns(el.tag).upper() == "TOJTB":
            for ch in el:
                if _strip_ns(ch.tag).upper() == "PARENT" and (ch.text or "").strip():
                    parent = ch.text.strip()
    return {
        "obj_type": _findtext_any(root, "OBJTYPE", "NAME") or _file_name(path_xml),
        "program": _findtext_any(root, "PROGNAME") or "",
        "parent": parent,
        "kind": ("subtype of " + parent) if parent else "stand-alone (no supertype)",
        "methods": str(kinds["M"]),
        "attributes": str(kinds["A"]),
        "events": str(kinds["E"]),
        "text": _findtext_any(root, "NTEXT", "STEXT") or "",
        "interfaces": ";".join(ifaces),
        "interface_count": str(len(ifaces)),
    }


def extract_smtg(path_xml: Path) -> Optional[dict]:
    """E-mail template (S/4HANA "Maintain Email Templates") -- a HOST family.

    The template ID lives in <HEADER><ID> and may contain SPACES and HYPHENS
    (`ZZ1_XX APPROVAL`); the filename keeps only the part before the first
    space, so never key a template by its filename. <CDS_VIEW> is the data
    source the placeholders are read from; <PARENT_ID> is the SAP template it
    was copied from -- the process it belongs to.
    """
    root = _parse(path_xml)
    if root is None:
        return None
    return {
        "template_id": _findtext_any(root, "ID") or _file_name(path_xml),
        "cds_view": _findtext_any(root, "CDS_VIEW") or "",
        "parent_id": _findtext_any(root, "PARENT_ID", "ORIGINAL_ID") or "",
        "name": _findtext_any(root, "NAME") or "",
    }


def extract_aqqu(path_xml: Path) -> Optional[dict]:
    """SAP Query (SQ01) -- a HOST family, serialized by abapGit (AQQU).

    Filename form is `<user group><spaces><query>.aqqu.xml`; inside,
    AQGQCAT-NUM = user group, -QNUM = query, -CLAS = InfoSet (`*.aqsg.xml`,
    the data source, a satellite). The title is the AQGTQ text with HEAD = X.
    A transaction whose PARAM reads `REPORTTYPE=AQ` launches one of these.
    """
    root = _parse(path_xml)
    if root is None:
        return None
    title = ""
    for el in root.iter():
        if _strip_ns(el.tag).upper() == "AQGTQ":
            f = {_strip_ns(c.tag).upper(): (c.text or "").strip() for c in el}
            if f.get("HEAD") == "X" and f.get("TEXT"):
                title = f["TEXT"]
                break
    parts = path_xml.name[:-len(".aqqu.xml")].split()
    return {
        "query": _findtext_any(root, "QNUM") or (parts[-1].upper() if parts else ""),
        "user_group": _findtext_any(root, "NUM") or (parts[0].upper() if parts else ""),
        "infoset": _findtext_any(root, "CLAS") or "",
        "title": title,
    }


def extract_wapa(path_xml: Path) -> Optional[dict]:
    """BSP application -- a HOST family; today almost always a deployed UI5 /
    Fiori app (`APPLCLAS = /UI5/CL_UI5_BSP_APPLICATION`).

    Every page is a sibling file `<app>.wapa.<page>`; the one that matters is
    `<app>.wapa.manifest.json`, whose `sap.app.id` is the app id and whose
    `dataSources[*].uri` names the OData service(s) the app calls -- the link
    from the front end to its back-end host. Reachability is the launchpad
    (`*.wdcc.xml` target mappings), not this file.
    """
    root = _parse(path_xml)
    if root is None:
        return None
    pages = [(_strip_ns(el.tag), (el.text or "").strip()) for el in root.iter()
             if _strip_ns(el.tag).upper() == "PAGEKEY"]
    app = _findtext_any(root, "APPLNAME") or _file_name(path_xml)
    app_id, services = "", []
    man = path_xml.with_name(path_xml.name.split(".")[0] + ".wapa.manifest.json")
    if man.exists():
        try:
            import json
            j = json.loads(common.read_text(man))
            app_id = ((j.get("sap.app") or {}).get("id") or "")
            for ds in ((j.get("sap.app") or {}).get("dataSources") or {}).values():
                uri = (ds or {}).get("uri") or ""
                if uri and (ds or {}).get("type", "OData") == "OData":
                    services.append(uri)
        except (OSError, ValueError, AttributeError):
            pass
    return {
        "app_name": app,
        "app_class": _findtext_any(root, "APPLCLAS") or "",
        "text": _findtext_any(root, "TEXT") or "",
        "page_count": str(len(pages)),
        "app_id": app_id,
        "odata_services": ";".join(sorted(set(services))),
    }


# ---------------------------------------------------------------------------
# Family configuration


# (glob, extractor, output_filename, columns)
FAMILIES = [
    ("*.sicf.xml", extract_sicf, "sicf.tsv",
     ["package", "icf_name", "icf_altnme", "handler", "handlers", "handler_count",
      "icf_docu", "file", "url"]),
    ("*.iwsv.xml", extract_iwsv, "iwsv.tsv",
     ["package", "tech_service_name", "external_name", "version", "file", "dpc_class"]),
    ("*.iwsg.xml", extract_iwsg, "iwsg.tsv",
     ["package", "bep_service_name", "bep_technical_name", "service_version", "file"]),
    ("*.iwmo.xml", extract_iwmo, "iwmo.tsv",
     ["package", "model_name", "external_name", "version", "file", "mpc_class"]),
    ("*.iwom.xml", extract_iwom, "iwom.tsv",
     ["package", "model_identifier", "external_name", "sap_system", "file"]),
    ("*.iwvb.xml", extract_iwvb, "iwvb.tsv",
     ["package", "anno_tech_name", "serv_tech_name", "file"]),
    ("*.enho.xml", extract_enho, "enho.tsv",
     ["package", "enh_name", "enh_type", "badi_def", "spot_name", "hook_target", "impl_class", "mig_badi_impl", "file",
      "target_type", "descript"]),
    ("*.enhc.xml", extract_enhc, "enhc.tsv",
     ["package", "enhc_name", "descript", "child_count", "children", "file"]),
    ("*.sxci.xml", extract_sxci, "sxci.tsv",
     ["package", "sxci_name", "exit_name", "impl_class", "inter_name", "descript", "file"]),
    ("*.clas.xml", extract_clas, "clas.tsv",
     ["package", "clsname", "superclass", "is_dpc_mpc", "descript", "file", "generated"]),
    ("*.intf.xml", extract_intf, "intf.tsv",
     ["package", "intf_name", "descript", "file"]),
    ("*.fugr.xml", extract_fugr, "fugr.tsv",
     ["package", "fugr_name", "descript", "file", "fm_count", "rfc_fms"]),
    ("*.prog.xml", extract_prog, "prog.tsv",
     ["package", "progname", "subc", "descript", "file"]),
    ("*.ddls.asddls", extract_ddls, "ddls.tsv",
     ["package", "view_name", "label", "file", "entity_name"]),
    ("*.tabl.xml", extract_tabl, "tabl.tsv",
     ["package", "tabname", "tabclass", "ddtext", "file"]),
    ("*.doma.xml", extract_doma, "doma.tsv",
     ["package", "domname", "ddtext", "file"]),
    ("*.dtel.xml", extract_dtel, "dtel.tsv",
     ["package", "rollname", "ddtext", "file"]),
    ("*.msag.xml", extract_msag, "msag.tsv",
     ["package", "arbgb", "stext", "file"]),
    ("*.shlp.xml", extract_shlp, "shlp.tsv",
     ["package", "shlpname", "ddtext", "file"]),
    ("*.tobj.xml", extract_tobj, "tobj.tsv",
     ["package", "object", "ttext", "file", "objecttype", "cclass", "func_group", "events"]),
    ("*.tran.xml", extract_tran, "tran.tsv",
     ["package", "tcode", "pgmna", "dypno", "ttext", "file", "param", "target_kind", "target"]),
    # --- print / output families -------------------------------------------
    ("*.sfpf.xml", extract_sfpf, "sfpf.tsv",
     ["package", "form_name", "interface", "text", "file"]),
    ("*.sfpi.xml", extract_sfpi, "sfpi.tsv",
     ["package", "interface_name", "text", "file"]),
    ("*.ssfo.xml", extract_ssfo, "ssfo.tsv",
     ["package", "form_name", "interface", "caption", "file"]),
    ("*.form.xml", extract_form, "form.tsv",
     ["package", "form_name", "orig_lang", "text", "file"]),
    # --- workflow ----------------------------------------------------------
    ("*.pdts.xml", extract_pdts, "pdts.tsv",
     ["package", "task_id", "short_text", "impl_class", "impl_method",
      "meth_type", "background", "rel_status", "file"]),
    ("*.sobj.xml", extract_sobj, "sobj.tsv",
     ["package", "obj_type", "program", "kind", "methods", "attributes", "events",
      "interface_count", "interfaces", "text", "file"]),
    # --- host families without ABAP files of their own ------------------------
    ("*.smtg.xml", extract_smtg, "smtg.tsv",
     ["package", "template_id", "name", "cds_view", "parent_id", "file"]),
    ("*.aqqu.xml", extract_aqqu, "aqqu.tsv",
     ["package", "query", "user_group", "infoset", "title", "file"]),
    ("*.wapa.xml", extract_wapa, "wapa.tsv",
     ["package", "app_name", "app_id", "app_class", "text", "page_count", "odata_services", "file"]),
    # --- CDS authorization -------------------------------------------------
    ("*.dcls.xml", extract_dcls, "dcls.tsv",
     ["package", "dcl_name", "grants_on", "ddtext", "file"]),
    # Authorization defaults. Hash-named on disk -- see extract_sush.
    ("*.sush.xml", extract_sush, "sush.tsv",
     ["package", "sush_hash", "display_name", "guarded_type", "guarded_name",
      "auth_objects", "okflag", "proposal", "file"]),
    # --- RAP: a transactional OData surface that no SEGW artefact mentions ---
    ("*.bdef.asbdef", extract_bdef, "bdef.tsv",
     ["package", "bdef_name", "for_entity", "impl_class", "kind", "operations", "strict", "file"]),
    ("*.srvb.xml", extract_srvb, "srvb.tsv",
     ["package", "srvb_name", "descript", "bind_type", "bind_version", "service_name",
      "srvd_name", "published", "release_state", "file"]),
    ("*.srvd.srvdsrv", extract_srvd, "srvd.tsv",
     ["package", "srvd_name", "exposes", "file"]),
    ("*.ddlx.asddlxs", extract_ddlx, "ddlx.tsv",
     ["package", "ddlx_name", "annotates", "file"]),
    # --- the estate's own authorization vocabulary ---
    ("*.suso.xml", extract_suso, "suso.tsv",
     ["package", "auth_object", "auth_class", "ttext", "fields", "file"]),
    ("*.susc.xml", extract_susc, "susc.tsv",
     ["package", "auth_class", "ttext", "file"]),
    # --- a third enhancement family, beyond ENHO and SXCI ---
    ("*.cmod.xml", extract_cmod, "cmod.tsv",
     ["package", "cmod_name", "descript", "status", "file"]),
    # --- launchpad / tile configuration: who can actually start things ---
    ("*.wdcc.xml", extract_wdcc, "wdcc.tsv",
     ["package", "config_id", "config_type", "wda_component", "descript", "file"]),
    # --- minor DDIC, index-only per rule 9, indexed so it is not a blind spot ---
    ("*.ttyp.xml", extract_ttyp, "ttyp.tsv",
     ["package", "ttyp_name", "rowtype", "ddtext", "file"]),
]


# ---------------------------------------------------------------------------
# Repo walk


class Repo:
    """The source roots of a repository and one cached listing of their files."""

    def __init__(self, repo_root: Path, starting_folder: Optional[str] = None):
        self.root = repo_root
        self.roots, self.layout = common.find_source_roots(repo_root, starting_folder)
        self._files: list[tuple[str, Path]] = []
        for label, src in self.roots:
            flat = src.resolve() == repo_root.resolve()
            for p in common.list_source_files(src, is_repo_root=flat):
                self._files.append((label, p))

    def match(self, suffix: str) -> list[tuple[str, Path]]:
        """(package, path) for every file whose name ends with `suffix` (case-insensitive)."""
        s = suffix.lower()
        return [(pkg, p) for pkg, p in self._files if p.name.lower().endswith(s)]

    def rel(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root)).replace("\\", "/")
        except ValueError:
            return str(path).replace("\\", "/")


def find_packages(repo_root: Path) -> list[Path]:
    """Kept for callers of the old API: the folder above each source root."""
    roots, _ = common.find_source_roots(Path(repo_root))
    return sorted({src.parent if src.name.lower() == "src" else src for _, src in roots})


_FUGR_MEMBER_RE = re.compile(r"^(.+?)\.fugr\.([^.]+)\.abap$", re.IGNORECASE)


def collect_fugr_fms(repo: Repo, output_dir: Path) -> int:
    """One row per `<grp>.fugr.<member>.abap`. Kind and RFC flag come from the
    group's own XML (`<grp>.fugr.xml`, same folder) when it is present."""
    rows = []
    func_cache: dict[str, dict] = {}
    for pkg, fm_abap in repo.match(".abap"):
        m = _FUGR_MEMBER_RE.match(fm_abap.name)
        if not m:
            continue
        rec = extract_fugr_fm(fm_abap)
        if rec is None:
            continue
        fugr_name = common.norm_name(m.group(1))
        xml = fm_abap.with_name(m.group(1) + ".fugr.xml")
        key = str(xml)
        if key not in func_cache:
            func_cache[key] = fugr_functions(xml) if xml.exists() else {}
        funcs = func_cache[key]
        is_rfc = rec["is_rfc"]
        if funcs:
            is_rfc = "X" if funcs.get(rec["fm_name"]) else ""
        rows.append({
            "package": pkg,
            "fugr_name": fugr_name,
            "fm_name": rec["fm_name"],
            "kind": classify_fugr_member(fugr_name, rec["fm_name"], funcs or None),
            "is_rfc": is_rfc,
            "file": repo.rel(fm_abap),
        })
    cols = ["package", "fugr_name", "fm_name", "kind", "is_rfc", "file"]
    _write_tsv(output_dir / "fugr_fm.tsv", cols, rows)
    return len(rows)


# INCLUDE <name> [IF FOUND]. -- not INCLUDE STRUCTURE / INCLUDE TYPE (a data
# declaration), not a comment line (`*` in column 1 never matches `^\s*INCLUDE`).
_INCLUDE_STMT_RE = re.compile(
    r"^[ \t]*INCLUDE[ \t]+(?!STRUCTURE\b|TYPE\b)([A-Za-z0-9_/<>]+)[ \t]*(?:IF[ \t]+FOUND[ \t]*)?\.",
    re.IGNORECASE | re.MULTILINE)
_INCLUDE_CHAIN_RE = re.compile(r"^[ \t]*INCLUDE[ \t]*:([^.]+)\.", re.IGNORECASE | re.MULTILINE)


def include_usage(repo: Repo) -> dict[str, list[str]]:
    """{INCLUDE NAME: [objects whose source has an INCLUDE statement for it]}.

    Read from every `.abap` file in the export. The includer is named by its
    object: the program, or the function group for a file inside one.
    """
    usage: dict[str, list[str]] = {}
    for _pkg, src in repo.match(".abap"):
        text = _read_source(src)
        if "include" not in text.lower():
            continue
        owner = _file_name(src)
        found = [m.group(1) for m in _INCLUDE_STMT_RE.finditer(text)]
        for m in _INCLUDE_CHAIN_RE.finditer(text):          # INCLUDE: a, b.
            found += [part.split()[0] for part in m.group(1).split(",") if part.split()]
        for raw in found:
            name = common.norm_name(raw.strip("<>"))
            if name and name != owner:
                users = usage.setdefault(name, [])
                if owner not in users:
                    users.append(owner)
    return usage


def collect_includes(repo: Repo, output_dir: Path) -> int:
    """Include programs -- .prog.xml with SUBC='I'.

    `included_by` names the objects of this export that INCLUDE it. Empty means
    no INCLUDE statement for it exists in the export: a customer-exit include
    that SAP's own program includes, a part of an object that was not exported,
    or dead code. Such an include is folded into no parent document.
    """
    usage = include_usage(repo)
    rows = []
    for pkg, prog_xml in repo.match(".prog.xml"):
        root = _parse(prog_xml)
        if root is None:
            continue
        if (_findtext_any(root, "SUBC") or "") != "I":
            continue
        rows.append({
            "package": pkg,
            "include_name": _findtext_any(root, "NAME", "PROGNAME") or _file_name(prog_xml),
            "descript": _program_title(root),
            "file": repo.rel(prog_xml),
        })
    for r in rows:
        r["included_by"] = ", ".join(sorted(usage.get(common.norm_name(r["include_name"]), [])))
    cols = ["package", "include_name", "descript", "file", "included_by"]
    _write_tsv(output_dir / "incl.tsv", cols, rows)
    return len(rows)


def _write_tsv(out_path: Path, columns: list[str], rows: list[dict]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, delimiter="\t", lineterminator="\n")
        w.writeheader()
        for r in sorted(rows, key=lambda x: tuple(str(x.get(c, "")) for c in columns)):
            w.writerow({c: re.sub(r"[\t\r\n]+", " ", str(r.get(c, ""))) for c in columns})


def collect_family(repo: Repo, output_dir: Path, glob: str, extractor, out_name: str, columns: list[str]) -> int:
    rows = []
    for pkg, path in repo.match(glob.lstrip("*")):
        rec = extractor(path)
        if rec is None:
            continue
        rec["package"] = pkg
        rec["file"] = repo.rel(path)
        rows.append(rec)
    _write_tsv(output_dir / out_name, columns, rows)
    return len(rows)


# ---------------------------------------------------------------------------
# Main


def main() -> int:
    common.safe_stdout()
    ap = argparse.ArgumentParser(description="abapGit inventory extractor for the abap-documentation skill.")
    ap.add_argument("--repo-root", default=".", help="Repo root (any of the three abapGit layouts).")
    ap.add_argument("--output", default="docs/_index/raw", help="Output directory for TSVs (relative to repo-root).")
    ap.add_argument("--starting-folder", default=None,
                    help="Source folder inside the repo, e.g. /src/. Default: read from "
                         ".abapgit.xml or docs/_abapdoc.json, else detected.")
    ap.add_argument("--strict", action="store_true",
                    help="Exit 1 when any file could not be parsed.")
    args = ap.parse_args()

    repo_root = Path(args.repo_root).resolve()
    if not repo_root.is_dir():
        print(f"ERROR: repo root not found: {repo_root}", file=sys.stderr)
        return 2
    cfg = common.load_config(repo_root)
    repo = Repo(repo_root, args.starting_folder or cfg.get("starting_folder"))
    if not repo.roots:
        print(f"ERROR: no abapGit objects found under {repo_root}.\n"
              "  Looked for: .abapgit.xml / src/ at the root, <package>/src/ folders, "
              "or object files (name.type.xml) directly in the root.\n"
              "  If the sources are in another folder, pass --starting-folder.", file=sys.stderr)
        return 2
    output_dir = (repo_root / args.output).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Layout: {repo.layout}")
    print(f"Found {len(repo.roots)} packages: {', '.join(label for label, _ in repo.roots)}")

    summary_rows = []

    for glob, extractor, out_name, cols in FAMILIES:
        n = collect_family(repo, output_dir, glob, extractor, out_name, cols)
        print(f"  {out_name}: {n} rows")
        summary_rows.append({"family": out_name.replace(".tsv", ""), "count": n})

    n_fm = collect_fugr_fms(repo, output_dir)
    print(f"  fugr_fm.tsv: {n_fm} rows")
    summary_rows.append({"family": "fugr_fm", "count": n_fm})

    n_inc = collect_includes(repo, output_dir)
    print(f"  incl.tsv: {n_inc} rows")
    summary_rows.append({"family": "incl", "count": n_inc})

    n_types, unclassified, bare_hosts = collect_census(repo, output_dir)
    print(f"  census.tsv: {n_types} object types")

    errors = sorted(set(PARSE_ERRORS))
    summary_rows.append({"family": "parse_errors", "count": len(errors)})
    _write_tsv(output_dir / "summary.tsv", ["family", "count"], summary_rows)
    print(f"\nDone. Output: {output_dir}")

    # Hidden-alias quick report
    print("\nHidden-alias check (objects whose on-disk name != logical name):")
    _report_hidden(output_dir / "sicf.tsv", "icf_name", "icf_altnme", "SICF")
    _report_hidden(output_dir / "sush.tsv", "sush_hash", "guarded_name", "SUSH")
    _report_hidden(output_dir / "iwom.tsv", "model_identifier", "external_name", "IWOM")
    _report_hidden(output_dir / "iwvb.tsv", "anno_tech_name", "serv_tech_name", "IWVB")

    if unclassified:
        print(f"\nObject-type census: {len(unclassified)} type(s) in this export have no inventory "
              f"and no known treatment: {', '.join(t.upper() for t in unclassified)}.\n"
              "  Classify each (host, satellite, index-only or out of scope) in "
              "docs/_methodology.md before the pass starts.")
    else:
        print("\nObject-type census: every type in this export is indexed or has a known treatment "
              "(census.tsv).")
    if bare_hosts:
        print(f"  {len(bare_hosts)} type(s) are hosts with code of their own, but have no inventory: "
              f"{', '.join(t.upper() for t in bare_hosts)}.\n"
              "  The validator cannot count them: list their objects in the coverage matrix by hand.")

    if errors:
        print(f"\nWARNING: {len(errors)} file(s) could not be parsed and are MISSING from the "
              "inventory:", file=sys.stderr)
        for e in errors[:20]:
            print(f"    {e}", file=sys.stderr)
        if len(errors) > 20:
            print(f"    ... and {len(errors) - 20} more", file=sys.stderr)
        if args.strict:
            return 1
    return 0


# abapGit object types the extractor writes no inventory for, and where each
# belongs. Types that are neither indexed nor listed here are UNCLASSIFIED: the
# pass must decide what they are before any count is trusted.
TYPE_TREATMENT = {
    # folded into a host document
    "stvi": ("satellite", "transaction variant: the T-Code's document (fields preset, hidden or locked)"),
    "scvi": ("satellite", "screen variant: the T-Code's document, with its transaction variant"),
    "dial": ("satellite", "dialog module: the document of its module pool"),
    "iwpr": ("satellite", "service builder project: the OData service's document"),
    "srfc": ("satellite", "RFC service registration: the function group's document"),
    "xslt": ("satellite", "transformation: the document of the program or class that calls it; "
                          "a document of its own when it carries mapping logic"),
    "ssst": ("satellite", "Smart Style: the document of the form that uses it"),
    "styl": ("satellite", "SAPscript style: the document of the form that uses it"),
    "chdo": ("satellite", "change document object: the documents of the programs that write it"),
    "nrob": ("satellite", "number range object: the documents of the programs that draw numbers"),
    "enqu": ("satellite", "lock object: the documents of the programs that lock with it"),
    "smim": ("satellite", "MIME object: the BSP / UI5 application's document"),
    "aqsg": ("satellite", "InfoSet: the query's document"),
    "aqbg": ("satellite", "query user group: the query's document"),
    "iwsg": ("satellite", "service group: the OData service's document"),
    "iwmo": ("satellite", "service model: the OData service's document"),
    "iwom": ("satellite", "model assignment: the OData service's document"),
    "iwvb": ("satellite", "vocabulary binding: the OData service's document"),
    "g4ba": ("satellite", "V4 service group: the RAP application's document"),
    "g4bs": ("satellite", "V4 service group assignment: the RAP application's document"),
    "enhs": ("satellite", "enhancement spot: the documents of its implementations"),
    "pdws": ("satellite", "workflow template: the document of the process it runs"),
    "vcls": ("satellite", "view cluster: the maintenance object's document"),
    "sots": ("satellite", "OTR texts: the document of the object that owns them"),
    "sprx": ("satellite", "proxy object: the document of the interface it belongs to"),
    # index-only (rule 9)
    "view": ("index-only", "DDIC view: named where it is read; a maintenance view rides on its maintenance object"),
    "type": ("index-only", "type group"),
    "para": ("index-only", "SPA/GPA parameter"),
    "auth": ("index-only", "authorization field: named in section 7 of the objects that check it"),
    "avas": ("index-only", "classification assignment (release-state metadata)"),
    "apis": ("index-only", "API release state: note the release contract on the object's own document"),
    "iobj": ("index-only", "BW InfoObject: a family of its own only when BW modelling is in scope"),
    "area": ("index-only", "BW InfoArea: a family of its own only when BW modelling is in scope"),
    "devc": ("index-only", "package"),
    "nspc": ("index-only", "namespace"),
    "shi3": ("index-only", "area menu"),
    "sqsc": ("index-only", "database procedure proxy"),
    "drul": ("index-only", "dependency rule"),
    "sktd": ("index-only", "knowledge transfer document"),
    "doct": ("index-only", "documentation text"),
    "docv": ("index-only", "documentation text"),
    "acid": ("index-only", "checkpoint group: named where the code uses it"),
    "scp1": ("index-only", "BC set (customizing profile)"),
    "sucu": ("index-only", "authorization defaults, customer data: section 7 of the object they belong to"),
    "oa2p": ("index-only", "OAuth 2.0 client profile: named in the document of the program that uses it"),
    "splo": ("index-only", "spool output format"),
    "xinx": ("index-only", "extension index"),
    "iext": ("index-only", "IDoc extension: named in the documents of the programs that fill it"),
    "shma": ("satellite", "shared objects area: the document of its root class"),
    "w3mi": ("satellite", "web repository object: the document of the program that reads it"),
    "w3ht": ("satellite", "web repository object: the document of the program that reads it"),
    "wdya": ("satellite", "Web Dynpro application: the document of its component"),
    "iatu": ("satellite", "Internet service template: the document of its Internet service"),
    "iarp": ("satellite", "Internet service resource: the document of its Internet service"),
    # hosts with code of their own that this extractor writes no inventory for
    "wdyn": ("host, not indexed", "Web Dynpro component: a document of its own; list the components by hand"),
    "iasp": ("host, not indexed", "Internet service: a document of its own; list the services by hand"),
}


def collect_census(repo: Repo, output_dir: Path) -> tuple[int, list[str], list[str]]:
    """Every object type present in the export, counted from the file names.

    abapGit writes `<object>.<type>.<rest>`: the type is the SECOND dotted
    segment. A type the extractor has no family for is absent from every other
    TSV, so the census is the only place it shows. Returns (types, unclassified,
    host types without an inventory).
    """
    indexed = {g.split(".")[1].lower() for g, _e, _o, _c in FAMILIES} | {"fugr"}
    files: dict[str, int] = {}
    objects: dict[str, set] = {}
    for _pkg, p in repo._files:
        parts = p.name.lower().split(".")
        if len(parts) < 3 or not re.fullmatch(r"[a-z0-9]{4}", parts[1]):
            continue
        files[parts[1]] = files.get(parts[1], 0) + 1
        objects.setdefault(parts[1], set()).add(parts[0])
    rows, unclassified, bare_hosts = [], [], []
    for t in sorted(files, key=lambda k: (-len(objects[k]), k)):
        if t in indexed:
            status, treatment = "indexed", "inventory TSV written"
        elif t in TYPE_TREATMENT:
            status, treatment = TYPE_TREATMENT[t]
            if status.startswith("host"):
                bare_hosts.append(t)
        else:
            status, treatment = "UNCLASSIFIED", "decide: host, satellite, index-only or out of scope"
            unclassified.append(t)
        rows.append({"objtype": t.upper(), "objects": len(objects[t]), "files": files[t],
                     "status": status, "treatment": treatment})
    _write_tsv(output_dir / "census.tsv", ["objtype", "objects", "files", "status", "treatment"], rows)
    return len(rows), unclassified, bare_hosts


def _report_hidden(tsv: Path, disk_col: str, alias_col: str, label: str) -> None:
    if not tsv.exists():
        return
    hidden = []
    with tsv.open(encoding="utf-8") as f:
        r = csv.DictReader(f, delimiter="\t")
        for row in r:
            disk = (row.get(disk_col) or "").strip()
            alias = (row.get(alias_col) or "").strip()
            if disk and alias and disk != alias:
                hidden.append((disk, alias, row.get("file", "")))
    if not hidden:
        print(f"  {label}: 0 hidden aliases.")
        return
    print(f"  {label}: {len(hidden)} hidden aliases:")
    for disk, alias, file in hidden[:20]:
        print(f"    {disk:<35} -> {alias}  ({file})")
    if len(hidden) > 20:
        print(f"    ... and {len(hidden) - 20} more.")


if __name__ == "__main__":
    sys.exit(main())
