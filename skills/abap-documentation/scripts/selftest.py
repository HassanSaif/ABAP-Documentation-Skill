#!/usr/bin/env python3
"""
Self-test for the abap-documentation scripts.

Builds a small synthetic abapGit repository in a temporary folder -- in all
three layouts -- runs every script against it and asserts the behaviour the
scripts promise. Needs no network and no third-party package, and leaves
nothing behind (the temp folder is removed; no .pyc is written).

Run it after ANY edit to a script in this folder:

    python selftest.py            # prints one line per check and a pass/fail count
    python selftest.py -v         # also prints the output of failing commands

Exit code 0 = every check passed, 1 = at least one failed.
"""
from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
VERBOSE = "-v" in sys.argv[1:]
RESULTS: list[tuple[bool, str]] = []
BOM = "\ufeff"


# ---------------------------------------------------------------------------
# helpers

def run(script: str, *args, cwd=None):
    """Run a sibling script the way an agent does: output PIPED, default encoding."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    p = subprocess.run([sys.executable, "-B", str(HERE / script), *map(str, args)],
                       capture_output=True, cwd=cwd, env=env)
    out = p.stdout.decode("utf-8", errors="replace") + p.stderr.decode("utf-8", errors="replace")
    return p.returncode, out


def check(label: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((bool(ok), label))
    print(("PASS  " if ok else "FAIL  ") + label)
    if not ok and detail and VERBOSE:
        print("      " + detail.strip().replace("\n", "\n      ")[-3000:])


def w(path: Path, text: str, enc: str = "utf-8", bom: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=enc, newline="\n") as f:
        f.write((BOM if bom else "") + text)


def x(body: str) -> str:
    """An abapGit XML file (written with a BOM, as abapGit does)."""
    return ('<?xml version="1.0" encoding="utf-8"?>\n<abapGit version="v1.0.0">\n'
            ' <asx:abap xmlns:asx="http://www.sap.com/abapxml" version="1.0">\n  <asx:values>\n'
            + body + '\n  </asx:values>\n </asx:abap>\n</abapGit>\n')


def tsv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def header(path: Path) -> list[str]:
    with path.open(encoding="utf-8") as f:
        return f.readline().rstrip("\n").split("\t")


def row(rows: list[dict], col: str, val: str) -> dict:
    return next((r for r in rows if r.get(col) == val), {})


# ---------------------------------------------------------------------------
# the synthetic repository (all names are invented)

def build_sources(src: Path) -> None:
    """Write the object files into `src` (the folder that holds the objects)."""
    w(src / "package.devc.xml", x("<DEVC><CTEXT>Self-test package</CTEXT></DEVC>"), bom=True)
    # programs: report, include, module pool with a screen, Y namespace, registered namespace
    w(src / "zxx_report.prog.abap", "REPORT zxx_report.\nINCLUDE zxx_incl.\n")
    w(src / "zxx_report.prog.xml", x(
        "<PROGDIR><NAME>ZXX_REPORT</NAME><SUBC>1</SUBC></PROGDIR>"
        "<TPOOL><item><ID>R</ID><ENTRY>Title of the report</ENTRY><LENGTH>19</LENGTH></item></TPOOL>"), bom=True)
    w(src / "zxx_incl.prog.xml", x("<PROGDIR><NAME>ZXX_INCL</NAME><SUBC>I</SUBC></PROGDIR>"), bom=True)
    w(src / "zxx_dialog.prog.xml", x(
        "<PROGDIR><NAME>ZXX_DIALOG</NAME><SUBC>M</SUBC></PROGDIR>"
        "<DYNPROS><item><HEADER><PROGRAM>ZXX_DIALOG</PROGRAM><SCREEN>0100</SCREEN>"
        "<DESCRIPT>Screen text, not the title</DESCRIPT></HEADER></item></DYNPROS>"
        "<TPOOL><item><ID>R</ID><ENTRY>Title of the dialog</ENTRY></item></TPOOL>"), bom=True)
    w(src / "yxx_report.prog.xml", x("<PROGDIR><NAME>YXX_REPORT</NAME><SUBC>1</SUBC></PROGDIR>"), bom=True)
    w(src / "#abc#report.prog.xml", x("<PROGDIR><NAME>/ABC/REPORT</NAME><SUBC>1</SUBC></PROGDIR>"), bom=True)
    # a print program with the SAME NAME as the Smart Form it prints
    w(src / "zxx_form.prog.xml", x("<PROGDIR><NAME>ZXX_FORM</NAME><SUBC>1</SUBC></PROGDIR>"), bom=True)
    # transactions: report, maintenance view, query, variant, parameter, OO
    def tran(code, tstc="", param=None):
        body = f"<TSTC><TCODE>{code}</TCODE>{tstc}</TSTC><TSTCT><SPRSL>E</SPRSL><TTEXT>Text {code}</TTEXT></TSTCT>"
        if param is not None:
            body += f"<TSTCP><TCODE>{code}</TCODE><PARAM>{param}</PARAM></TSTCP>"
        w(src / f"{code.lower()}.tran.xml", x(body), bom=True)
    tran("ZXX_T1", "<PGMNA>ZXX_REPORT</PGMNA><DYPNO>1000</DYPNO>")
    tran("ZXX_T2", "", "/*SM30 VIEWNAME=ZXX_TAB;UPDATE=X;")
    tran("ZXX_T3", "", "/*START_REPORT D_SREPOVARI-REPORTTYPE=AQ;D_SREPOVARI-REPORT=ZXXGRP G;D_SREPOVARI-EXTDREPORT=ZXXQUERY;")
    tran("ZXX_T4", "", "@@ZXX_T1 ZVARIANT")
    tran("ZXX_T5", "", "/*ZXX_T1 P_FIELD=A;")
    tran("ZXX_T6", "", "\\CLASS=ZCL_XX_APP\\METHOD=RUN")
    # classes: plain, subclass, generated base + its extension
    w(src / "zcl_xx_app.clas.abap",
      "CLASS zcl_xx_app DEFINITION PUBLIC\n  INHERITING FROM zcl_xx_base\n  CREATE PUBLIC.\nENDCLASS.\n")
    for cls in ("ZCL_XX_APP", "ZCL_XX_BASE", "ZCL_XX_SRV_DPC", "ZCL_XX_SRV_DPC_EXT", "ZCL_IM_XX_BADI"):
        w(src / f"{cls.lower()}.clas.xml",
          x(f"<VSEOCLASS><CLSNAME>{cls}</CLSNAME><LANGU>E</LANGU><DESCRIPT>{cls} text</DESCRIPT></VSEOCLASS>"), bom=True)
    # function group: one remote-enabled FM (flag is in the XML only), one local, two includes
    w(src / "zxx_fg.fugr.xml", x(
        "<AREAT>Self-test group</AREAT><INCLUDES><SOBJ_NAME>LZXX_FGTOP</SOBJ_NAME><SOBJ_NAME>SAPLZXX_FG</SOBJ_NAME></INCLUDES>"
        "<FUNCTIONS><item><FUNCNAME>Z_XX_REMOTE</FUNCNAME><REMOTE_CALL>R</REMOTE_CALL><SHORT_TEXT>r</SHORT_TEXT></item>"
        "<item><FUNCNAME>Z_XX_LOCAL</FUNCNAME><SHORT_TEXT>l</SHORT_TEXT></item></FUNCTIONS>"), bom=True)
    w(src / "zxx_fg.fugr.z_xx_remote.abap", 'FUNCTION z_xx_remote.\n*"*"Local Interface:\nENDFUNCTION.\n')
    w(src / "zxx_fg.fugr.z_xx_local.abap", 'FUNCTION z_xx_local.\nENDFUNCTION.\n')
    w(src / "zxx_fg.fugr.saplzxx_fg.abap", "INCLUDE lzxx_fgtop.\n")
    w(src / "zxx_fg.fugr.lzxx_fgtop.abap", "FUNCTION-POOL zxx_fg.\n")
    # CDS (DDL source name differs from the view name) + RAP behaviour definition
    w(src / "zxx_ddl_source.ddls.asddls",
      "@EndUserText.label: 'Self-test view'\ndefine view entity ZXX_I_VIEW as select from zxx_tab { key id }\n")
    w(src / "zxx_i_view.bdef.asbdef",
      "managed implementation in class zbp_xx_i_view unique;\nstrict ( 2 );\n"
      "define behavior for ZXX_I_VIEW\n{\n  create ( authorization : global );\n"
      "  update ( features : instance );\n  delete;\n}\n")
    # enhancements: source-code plug-in, BAdI implementation, classic BAdI
    w(src / "zxx_hook.enho.xml", x(
        "<TOOL>HOOK_IMPL</TOOL><SHORTTEXT>Hook text</SHORTTEXT><ORIGINAL_OBJECT><PGMID>R3TR</PGMID>"
        "<ORG_OBJ_TYPE>FUGR</ORG_OBJ_TYPE><ORG_OBJ_NAME>XSTD</ORG_OBJ_NAME><ORG_MAIN_TYPE>FUGR</ORG_MAIN_TYPE>"
        "<ORG_MAIN_NAME>XSTD</ORG_MAIN_NAME><PROGRAMNAME>SAPLXSTD</PROGRAMNAME></ORIGINAL_OBJECT>"), bom=True)
    w(src / "zxx_badi.enho.xml", x(
        "<TOOL>BADI_IMPL</TOOL><SHORTTEXT>BAdI text</SHORTTEXT><SPOT_NAME>ES_XSTD</SPOT_NAME><IMPL>"
        "<ENH_BADI_IMPL_DATA><SPOT_NAME>ES_XSTD</SPOT_NAME><BADI_NAME>BADI_XSTD</BADI_NAME>"
        "<IMPL_NAME>ZXX_BADI_I</IMPL_NAME><IMPL_CLASS>ZCL_IM_XX_BADI</IMPL_CLASS></ENH_BADI_IMPL_DATA></IMPL>"), bom=True)
    w(src / "zxx_classic.sxci.xml", x(
        "<SXCI><IMPLEMENTATION_DATA><IMP_NAME>ZXX_CLASSIC</IMP_NAME><TEXT>classic</TEXT>"
        "<IMP_CLASS>ZCL_IM_XX_BADI</IMP_CLASS><EXIT_NAME>XSTD_EXIT</EXIT_NAME></IMPLEMENTATION_DATA></SXCI>"), bom=True)
    # SEGW service (real table shape), SICF node with a custom handler (padded file name)
    w(src / "zxx_srv 0001.iwsv.xml", x(
        "<_-IWBEP_-I_MGW_SRH><_-IWBEP_-I_MGW_SRH><TECHNICAL_NAME>ZXX_SRV</TECHNICAL_NAME><VERSION>0001</VERSION>"
        "<EXTERNAL_NAME>ZXX_SRV</EXTERNAL_NAME><CLASS_NAME>ZCL_XX_SRV_DPC_EXT</CLASS_NAME>"
        "</_-IWBEP_-I_MGW_SRH></_-IWBEP_-I_MGW_SRH>"), bom=True)
    w(src / "zxx_node 0123456789abcdef012345678.sicf.xml", x(
        "<URL>/sap/bc/zxx_node/</URL><ICFSERVICE><ICF_NAME>ZXX_NODE</ICF_NAME></ICFSERVICE>"
        "<ICFHANDLER_TABLE><ICFHANDLER><ICFORDER>01</ICFORDER><ICFHANDLER>ZCL_XX_APP</ICFHANDLER>"
        "</ICFHANDLER></ICFHANDLER_TABLE>"), bom=True)
    # a node published on a handler class of a partner namespace, and a class of that namespace
    w(src / "pnode 0123456789abcdef012345679.sicf.xml", x(
        "<URL>/sap/bc/pnode/</URL><ICFSERVICE><ICF_NAME>PNODE</ICF_NAME></ICFSERVICE>"
        "<ICFHANDLER_TABLE><ICFHANDLER><ICFORDER>01</ICFORDER><ICFHANDLER>/XYZ/CL_HTTP_HANDLER</ICFHANDLER>"
        "</ICFHANDLER></ICFHANDLER_TABLE>"), bom=True)
    w(src / "#xyz#cl_helper.clas.abap", "CLASS /xyz/cl_helper DEFINITION PUBLIC.\nENDCLASS.\n"
                                         "CLASS /xyz/cl_helper IMPLEMENTATION.\nENDCLASS.\n")
    w(src / "#xyz#cl_helper.clas.xml", x("<VSEOCLASS><CLSNAME>/XYZ/CL_HELPER</CLSNAME>"
                                         "<DESCRIPT>partner helper</DESCRIPT></VSEOCLASS>"), bom=True)
    # maintenance object, Smart Form, SAP query, e-mail template (ID with a space), BOR type
    w(src / "zxx_tabs.tobj.xml", x(
        "<OBJH><OBJECTNAME>ZXX_TAB</OBJECTNAME><OBJECTTYPE>S</OBJECTTYPE></OBJH><OBJT><DDTEXT>Maintain</DDTEXT></OBJT>"
        "<TOBJ><TDDAT><CCLASS>&amp;NC&amp;</CCLASS></TDDAT><TVDIR><AREA>ZXX_FG</AREA></TVDIR>"
        "<TVIMF><TVIMF><EVENT>01</EVENT><FORMNAME>BEFORE_SAVE</FORMNAME></TVIMF></TVIMF></TOBJ>"), bom=True)
    w(src / "zxx_form.ssfo.xml", '<?xml version="1.0" encoding="utf-8"?>\n<abapGit version="v1.0.0">'
      "<SMARTFORM><HEADER><FORMNAME>ZXX_FORM</FORMNAME></HEADER></SMARTFORM></abapGit>\n", bom=True)
    w(src / "zxx_form_if.sfpi.xml", x("<VERSION>1</VERSION><TYPE>D</TYPE>"), bom=True)   # Adobe form interface
    w(src / "zxxgrp       zxxquery.aqqu.xml", x(
        "<AQGQCAT><AQGQCAT><NUM>ZXXGRP</NUM><QNUM>ZXXQUERY</QNUM><CLAS>ZXXINFOSET</CLAS></AQGQCAT></AQGQCAT>"), bom=True)
    w(src / "zz1_xx.smtg.xml", x(
        "<SMTG><HEADER><ID>ZZ1_XX APPROVAL</ID><CDS_VIEW>ZXX_I_VIEW</CDS_VIEW></HEADER></SMTG>"), bom=True)
    w(src / "zxx_bor.sobj.xml", x(
        "<TOJTB><NAME>ZXX_BOR</NAME><PROGNAME>ZXX_DIALOG</PROGNAME></TOJTB>"), bom=True)


DOC_BODY = """# {kind} `{name}` — synthetic object for the self-test

> **Quick facts** · Module: MM · Type: {kind} · Package: `ZXX` · Source: `src/{name}`
{extra}
---

## 1. End-User Story

The goods-receipt process depends on {name}: without it the warehouse cannot post receipts in bulk
and month-end accruals are late. A warehouse supervisor runs it daily and gets a posted-documents list.

---

## 2. Functional View *(for MM consultants)*

Inventory management; wraps the standard goods-movement interface for {name}. Inputs are purchase
order items, outputs are material documents.

---

## 3. Technical Overview

| Field | Value |
|---|---|
| Object name | `{name}` |
| Package | `ZXX` |

---

## 4. Detailed Technical Spec

- `{name}` lines 10-42: reads the selection, then SELECT on the item table for {name}.
- lines 44-80: PERFORM post_{lname} once per document group; errors are collected.

---

## 5. Database operations

| Table | Operation | When | Notes |
|---|---|---|---|
| `EKPO` | SELECT | per group in {name} | open-quantity check |

---

## 6. External calls

_Not applicable — {name} calls no function module, RFC or HTTP endpoint outside its own code._

---

## 7. Authorization

`AUTHORITY-CHECK OBJECT 'M_MSEG_WMB'` per plant in {name}; rows without authorization are dropped.

---

## 8. Customising / Configuration dependencies

_Not applicable — {name} reads no configuration table and no parameter ID at runtime._

---

## 9. Quirks / observations *(developer punch-list)*

- Movement type is a literal in {name} at line 31, so reversals need a code change.

---

## 10. Cross-references

- **Upstream callers:** none found for {name} (content search over the repository).

---

## 11. Inferences & assumptions

| Inference | Basis |
|---|---|
| {name} is used by branch warehouses | naming of the selection texts; not verifiable from code |

---

*Doc version: v1 (Full deep drill) — 2026-01-31*
"""


def full_doc(name: str, kind: str = "Program", extra: str = "") -> str:
    return DOC_BODY.format(name=name, kind=kind, lname=name.lower(), extra=("\n" + extra + "\n") if extra else "")


def write_complete_docs(docs: Path) -> None:
    """A correctly documented repository: every in-scope object is accounted for."""
    # the program ZXX_REPORT rides on its T-Code's doc -- which names it
    w(docs / "tcodes/ZXX_T1.md", full_doc("ZXX_T1", "T-Code", "Starts the report `ZXX_REPORT`."))
    for t in ("ZXX_T2", "ZXX_T3", "ZXX_T5"):
        w(docs / f"tcodes/{t}.md", full_doc(t, "T-Code"))
    w(docs / "tcodes/ZXX_T4.md",
      "# T-Code `ZXX_T4` — variant of ZXX_T1\n\nStarts ZXX_T1 with variant ZVARIANT. See [ZXX_T1](ZXX_T1.md).\n\n"
      "*Doc version: v1 (Thin — pointer to ZXX_T1) — 2026-01-31*\n")
    w(docs / "tcodes/ZXX_T6.md", full_doc("ZXX_T6", "T-Code"))
    # the BOR type ZXX_BOR rides on its program's doc -- which names it
    w(docs / "programs/ZXX_DIALOG.md", full_doc("ZXX_DIALOG", "Program", "Implements BOR object type `ZXX_BOR`."))
    w(docs / "programs/YXX_REPORT.md", full_doc("YXX_REPORT"))
    w(docs / "classes/ZCL_XX_APP.md",
      full_doc("ZCL_XX_APP", "Class", "> **Covers:** class `ZCL_XX_APP` and its superclass `ZCL_XX_BASE`"))
    w(docs / "function_groups/ZXX_FG.md", full_doc("ZXX_FG", "Function group"))
    w(docs / "enhancements/ZXX_BADI.md",
      full_doc("ZXX_BADI", "Enhancement", "**Covers:** ZXX_BADI, `ZCL_IM_XX_BADI`, ZXX_CLASSIC"))
    w(docs / "enhancements/ZXX_HOOK.md", full_doc("ZXX_HOOK", "Enhancement"))
    w(docs / "cds/ZXX_I_VIEW.md", full_doc("ZXX_I_VIEW", "CDS view"))
    w(docs / "odata/ZXX_SRV.md", full_doc("ZXX_SRV", "OData service", "**Covers:** ZXX_SRV, ZCL_XX_SRV_DPC_EXT"))
    w(docs / "sicf/ZXX_NODE.md", full_doc("ZXX_NODE", "SICF node"))
    w(docs / "forms/ZXX_FORM.md",
      full_doc("ZXX_FORM", "Smart Form", "**Covers:** `ZXX_FORM` (form and print program)"))
    w(docs / "queries/ZXXQUERY.md", full_doc("ZXXQUERY", "SAP query"))
    # a form interface needs no doc of its own, but one written for it is not an orphan
    w(docs / "forms/ZXX_FORM_IF.md", full_doc("ZXX_FORM_IF", "Adobe form interface"))
    w(docs / "workflow/EMAIL_TEMPLATES.md",
      "# E-mail templates — catalogue\n\n**Tier:** Catalogue\n\n**Covers:** ZZ1_XX APPROVAL\n\n"
      "| Template | Process |\n|---|---|\n| `ZZ1_XX APPROVAL` | approval notification |\n")


# ---------------------------------------------------------------------------
# the checks

ORIGINAL_COLUMNS = {   # the column order that existing index consumers rely on
    "tran.tsv": ["package", "tcode", "pgmna", "dypno", "ttext", "file"],
    "prog.tsv": ["package", "progname", "subc", "descript", "file"],
    "fugr.tsv": ["package", "fugr_name", "descript", "file"],
    "fugr_fm.tsv": ["package", "fugr_name", "fm_name", "kind", "is_rfc", "file"],
    "tobj.tsv": ["package", "object", "ttext", "file"],
    "sicf.tsv": ["package", "icf_name", "icf_altnme", "handler", "handlers", "handler_count", "icf_docu", "file"],
    "enho.tsv": ["package", "enh_name", "enh_type", "badi_def", "spot_name", "hook_target", "impl_class",
                 "mig_badi_impl", "file"],
    "iwsv.tsv": ["package", "tech_service_name", "external_name", "version", "file"],
    "clas.tsv": ["package", "clsname", "superclass", "is_dpc_mpc", "descript", "file"],
    "incl.tsv": ["package", "include_name", "descript", "file"],
    "ddls.tsv": ["package", "view_name", "label", "file"],
}


def test_layouts(tmp: Path) -> Path:
    """The three abapGit layouts give the same inventory. Returns the package-per-folder repo."""
    per_folder = tmp / "per_folder"; build_sources(per_folder / "ZXX" / "src")
    single = tmp / "single"; build_sources(single / "src")
    flat = tmp / "flat"; build_sources(flat)
    custom = tmp / "custom_start"; build_sources(custom / "abap")
    w(custom / ".abapgit.xml", '<?xml version="1.0" encoding="utf-8"?>\n<asx:abap xmlns:asx="http://www.sap.com/abapxml">'
      "<asx:values><DATA><STARTING_FOLDER>/abap/</STARTING_FOLDER></DATA></asx:values></asx:abap>\n")
    counts = {}
    for repo in (per_folder, single, flat, custom):
        rc, out = run("extract.py", "--repo-root", repo)
        s = {r["family"]: r["count"] for r in tsv(repo / "docs/_index/raw/summary.tsv")} if rc == 0 else {}
        counts[repo.name] = (rc, s.get("prog"), s.get("tran"), s.get("clas"), s.get("fugr_fm"))
        check(f"layout '{repo.name}': extract.py exits 0 and finds the objects",
              rc == 0 and s.get("prog") == "6" and s.get("tran") == "6", out)
    check("all layouts give identical counts", len(set(counts.values())) == 1, str(counts))
    empty = tmp / "empty"; empty.mkdir()
    rc, out = run("extract.py", "--repo-root", empty)
    check("a folder with no objects is still an error (exit 2), not an empty inventory", rc == 2, out)
    return per_folder


def test_extract(repo: Path) -> None:
    raw = repo / "docs/_index/raw"
    fm = tsv(raw / "fugr_fm.tsv")
    check("remote-enabled FM is flagged from <REMOTE_CALL> in the group XML",
          row(fm, "fm_name", "Z_XX_REMOTE").get("is_rfc") == "X"
          and row(fm, "fm_name", "Z_XX_LOCAL").get("is_rfc") == ""
          and row(tsv(raw / "fugr.tsv"), "fugr_name", "ZXX_FG").get("rfc_fms") == "Z_XX_REMOTE")
    check("includes of the group are not counted as function modules",
          row(fm, "fm_name", "SAPLZXX_FG").get("kind") == "INCL_GEN"
          and row(fm, "fm_name", "Z_XX_LOCAL").get("kind") == "FUNC")
    tr = {r["tcode"]: (r["target_kind"], r["target"]) for r in tsv(raw / "tran.tsv")}
    check("transaction targets come from PGMNA and TSTCP-PARAM", tr == {
        "ZXX_T1": ("program", "ZXX_REPORT"), "ZXX_T2": ("maintenance-view", "ZXX_TAB"),
        "ZXX_T3": ("query", "ZXXGRP/ZXXQUERY"), "ZXX_T4": ("variant", "ZXX_T1"),
        "ZXX_T5": ("parameter", "ZXX_T1"), "ZXX_T6": ("oo", "ZCL_XX_APP=>RUN")}, str(tr))
    pr = {r["progname"]: r["descript"] for r in tsv(raw / "prog.tsv")}
    check("program description is the text-pool title, never a screen description",
          pr.get("ZXX_REPORT") == "Title of the report" and pr.get("ZXX_DIALOG") == "Title of the dialog", str(pr))
    to = row(tsv(raw / "tobj.tsv"), "object", "ZXX_TAB")
    check("maintenance object: description, auth group, function group, events",
          (to.get("ttext"), to.get("cclass"), to.get("func_group"), to.get("events"))
          == ("Maintain", "&NC&", "ZXX_FG", "01:BEFORE_SAVE"), str(to))
    check("BDEF operations with attributes are recognised",
          row(tsv(raw / "bdef.tsv"), "bdef_name", "ZXX_I_VIEW").get("operations") == "create,delete,update")
    en = {r["enh_name"]: r for r in tsv(raw / "enho.tsv")}
    check("enhancement fields use the names abapGit writes (TOOL, BADI_NAME, ORG_MAIN_NAME)",
          en.get("ZXX_HOOK", {}).get("enh_type") == "HOOK_IMPL" and en["ZXX_HOOK"].get("hook_target") == "XSTD"
          and en.get("ZXX_BADI", {}).get("badi_def") == "BADI_XSTD"
          and en["ZXX_BADI"].get("impl_class") == "ZCL_IM_XX_BADI", str(en))
    check("class superclass is read from the source (it is not in the class XML)",
          row(tsv(raw / "clas.tsv"), "clsname", "ZCL_XX_APP").get("superclass") == "ZCL_XX_BASE")
    sv = row(tsv(raw / "iwsv.tsv"), "external_name", "ZXX_SRV")
    check("SEGW service: technical name, version and provider class are filled",
          (sv.get("tech_service_name"), sv.get("version"), sv.get("dpc_class"))
          == ("ZXX_SRV", "0001", "ZCL_XX_SRV_DPC_EXT"), str(sv))
    dd = tsv(raw / "ddls.tsv")
    check("CDS: view_name stays the DDL source name, entity_name is read from the source",
          [(r["view_name"], r["entity_name"]) for r in dd] == [("ZXX_DDL_SOURCE", "ZXX_I_VIEW")], str(dd))
    bad = [n for n, cols in ORIGINAL_COLUMNS.items() if header(raw / n)[:len(cols)] != cols]
    check("compatibility: existing TSV columns keep their names and order (new ones appended)", not bad, str(bad))


def test_render(repo: Path, tmp: Path) -> None:
    rc, out = run("render_indices.py", "--repo-root", repo)
    idx = repo / "docs/_index"
    pages = {p.name: p.read_text(encoding="utf-8") for p in idx.glob("*.md")}
    n_tsv = len([p for p in (idx / "raw").glob("*.tsv") if p.name != "summary.tsv"])
    check("render_indices.py writes one page per inventory TSV", rc == 0 and len(pages) == n_tsv,
          f"{len(pages)} pages for {n_tsv} TSVs\n{out}")
    known = set()
    for p in (idx / "raw").glob("*.tsv"):
        known |= set(re.findall(r"[A-Z0-9_/]{4,}", p.read_text(encoding="utf-8").upper()))
    foreign = set()
    for name, text in pages.items():
        for line in text.splitlines():
            if line.startswith(">"):
                foreign |= {t for t in re.findall(r"\b[ZY][A-Z0-9]*_[A-Z0-9_]{2,}\b", line) if t not in known}
    check("page notes name no object that is not in the repository being rendered", not foreign, str(foreign))
    mo = pages.get("maintenance_objects.md", "")
    check("figures in notes are computed from this repository's data",
          "In this repository: 1 objects" in mo and "1 with `&NC&`" in mo
          and "0 ENHO" not in pages.get("sxci.md", "x") and "2 ENHO + 1 SXCI" in pages.get("sxci.md", ""), mo[:400])
    check("maintenance-object page shows description and authorization group",
          "| `ZXX_TAB` | S | Maintain | `&NC&` |" in mo, mo[-300:])


def test_validate(repo: Path, tmp: Path) -> None:
    docs = repo / "docs"
    write_complete_docs(docs)
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("--strict PASSES on a correctly documented repository", rc == 0 and "SUMMARY: 0 gaps" in out, out)
    (docs / "forms/ZXX_FORM_IF.md").rename(docs / "forms/ZXX_FORM_IF.off")
    rc_if, out_if = run("validate.py", "--repo-root", repo, "--strict")
    (docs / "forms/ZXX_FORM_IF.off").rename(docs / "forms/ZXX_FORM_IF.md")
    check("a form interface is a known object: its doc is no orphan, and it is no gap without one",
          rc == 0 and rc_if == 0, out_if)
    check("includes are informational, not gaps",
          "includes: 1 (folded into their parent program" in out and "ZXX_INCL" not in out, out)
    check("a CDS view documented under its entity name accounts for the DDL source",
          "ZXX_DDL_SOURCE" not in out, out)
    check("a program is covered by its T-Code's doc; classes and a spaced template ID by **Covers:**",
          "via Covers" in out and "via linked host" in out, out)
    check("Y is a customer namespace in every family (YXX_REPORT is in scope and documented)",
          "Custom namespaces: Z, Y" in out and "YXX_REPORT" not in out, out)
    check("a registered namespace is out of scope until it is declared -- and is shown as left out by name",
          "- /ABC/REPORT" not in out and "out of scope by name (1): /ABC/REPORT" in out, out)
    rc2, out2 = run("validate.py", "--repo-root", repo, "--strict", "--namespace", "/ABC/")
    check("--namespace /ABC/ brings the namespace into scope (and the gap fails --strict)",
          rc2 == 1 and "/ABC/REPORT" in out2, out2)
    w(docs / "_abapdoc.json", '{"namespaces": ["/ABC/"]}\n')
    rc3, out3 = run("validate.py", "--repo-root", repo, "--strict")
    check("docs/_abapdoc.json does the same without a flag", rc3 == 1 and "/ABC/REPORT" in out3, out3)
    w(docs / "programs/#ABC#REPORT.md", full_doc("/ABC/REPORT"))
    rc4, out4 = run("validate.py", "--repo-root", repo, "--strict")
    check("a namespaced object is documented as #NS#NAME.md", rc4 == 0, out4)
    (docs / "_abapdoc.json").unlink(); (docs / "programs/#ABC#REPORT.md").unlink()
    rc5, out5 = run("validate.py", "--repo-root", repo, "--strict", "--namespace", "C:/Program Files/Git/ABC/")
    check("--namespace /ABC/ also works from Git Bash on Windows (the path it turns the argument into is undone)",
          rc5 == 1 and "Custom namespaces: Z, Y, /ABC/" in out5 and "/ABC/REPORT" in out5, out5)

    # SICF nodes on partner handler classes: --sicf-handler-namespace
    check("a SICF node on a partner-namespace handler is out of scope by default", "- PNODE" not in out, out)
    for spelling in ("XYZ", "/XYZ/", "xyz", "C:/Program Files/Git/XYZ/"):
        rc6, out6 = run("validate.py", "--repo-root", repo, "--strict", "--sicf-handler-namespace", spelling)
        check(f"--sicf-handler-namespace {spelling} brings that node into scope (and the gap fails --strict)",
              rc6 == 1 and "SICF handler namespaces: /XYZ/" in out6 and "- PNODE" in out6, out6)
    check("--sicf-handler-namespace widens the SICF handler test only: other objects of the namespace stay out",
          "- /XYZ/CL_HELPER" not in out6 and "gaps: 1" in out6 and out6.count("gaps: 1") == 1, out6)
    rc7, out7 = run("validate.py", "--repo-root", repo, "--strict",
                    "--sicf-handler-namespace", "XYZ", "--sicf-handler-namespace", "QQQ")
    check("--sicf-handler-namespace is repeatable", rc7 == 1 and "/XYZ/, /QQQ/" in out7 and "- PNODE" in out7, out7)
    w(docs / "sicf/PNODE.md", full_doc("PNODE", "SICF node"))
    rc8, out8 = run("validate.py", "--repo-root", repo, "--strict", "--sicf-handler-namespace", "XYZ")
    rc9, out9 = run("validate.py", "--repo-root", repo, "--strict")
    check("that node's doc closes the gap, and is no orphan when the option is left out",
          rc8 == 0 and rc9 == 0, out8 + out9)
    w(docs / "_abapdoc.json", '{"sicf_handler_namespaces": ["XYZ"]}\n')
    (docs / "sicf/PNODE.md").unlink()
    rc10, out10 = run("validate.py", "--repo-root", repo, "--strict")
    run("render_indices.py", "--repo-root", repo)
    sicf_page = (docs / "_index/sicf.md").read_text(encoding="utf-8")
    check("docs/_abapdoc.json \"sicf_handler_namespaces\" does the same for validate.py and the index pages",
          rc10 == 1 and "- PNODE" in out10 and "MISSING" in sicf_page, out10)
    (docs / "_abapdoc.json").unlink()
    rc11, out11 = run("validate.py", "--repo-root", repo, "--strict", "--namespace", "/XYZ/")
    check("--namespace puts the whole namespace in scope: the node and the namespace's own objects",
          rc11 == 1 and "- PNODE" in out11 and "/XYZ/CL_HELPER" in out11, out11)

    # the shared SAP-standard lookup table lives beside the generated index pages
    lookup = "| Name | Type | What it does | Source | Date |\n|---|---|---|---|---|\n"
    w(docs / "_index/sap_standard.md", lookup)

    rc, out = run("render_indices.py", "--repo-root", repo)
    tc = (docs / "_index/tcodes.md").read_text(encoding="utf-8")
    pg = (docs / "_index/programs.md").read_text(encoding="utf-8")
    check("index pages link each host object to its document (Doc column)",
          "[doc](../tcodes/ZXX_T1.md)" in tc and "(../tcodes/ZXX_T1.md)" in pg and "include (in parent)" in pg, pg)
    rc_v, out_v = run("validate.py", "--repo-root", repo, "--strict")
    check("docs/_index/sap_standard.md is left alone by render_indices.py and is no issue for validate.py",
          (docs / "_index/sap_standard.md").read_text(encoding="utf-8") == lookup and rc_v == 0, out_v)

    def with_doc(rel, text):
        """Run validate --strict with one doc temporarily replaced."""
        keep = (docs / rel).read_text(encoding="utf-8")
        w(docs / rel, text)
        result = run("validate.py", "--repo-root", repo, "--strict")
        w(docs / rel, keep)
        return result

    rc, out = with_doc("forms/ZXX_FORM.md", full_doc("ZXX_FORM", "Smart Form", "**Covers:** `ZXX_FORM`"))
    check("a shared name alone is not a credit: the form's doc does not account for the same-named program",
          rc == 1 and "gaps: 1" in out and "doc of the SAME NAME in another" in out, out)
    rc, out = with_doc("forms/ZXX_FORM.md", full_doc("ZXX_FORM", "Smart Form", "**Covers:** `ZXX_FORM` (form)"))
    check("a kind on the Covers line limits the credit: '(form)' does not cover the program", rc == 1, out)
    rc, out = with_doc("tcodes/ZXX_T1.md", full_doc("ZXX_T1", "T-Code"))
    check("a T-Code doc that never names its program does not account for the program",
          rc == 1 and "- ZXX_REPORT" in out, out)
    rc, out = with_doc("tcodes/ZXX_T1.md", "# T-Code `ZXX_T1`\n\nStarts `ZXX_REPORT`. See the program.\n\n"
                                            "*Doc version: v1 (Stub — nothing drilled yet) — 2026-01-31*\n")
    check("a pointer doc (Stub, no sections) accounts for its own object only, not the linked program",
          rc == 1 and "- ZXX_REPORT" in out and "- ZXX_T1" not in out, out)

    rc, out = with_doc("function_groups/ZXX_FG.md", "# Function group `ZXX_FG`\n\n" + "Some text about it.\n\n" * 20)
    named = re.search(r"reviewer per (.+reviewer_agent_prompt\.md)", out)
    check("validate.py names the reviewer prompt by its path in the installed skill",
          rc == 1 and named is not None and Path(named.group(1).strip()) == SKILL / "reviewer_agent_prompt.md"
          and (SKILL / "reviewer_agent_prompt.md").exists(), out)

    # a real gap must still fail
    for victim, area in (("function_groups/ZXX_FG.md", "function group"), ("forms/ZXX_FORM.md", "Smart Form"),
                         ("queries/ZXXQUERY.md", "SAP query"), ("workflow/EMAIL_TEMPLATES.md", "e-mail template")):
        keep = (docs / victim).read_text(encoding="utf-8")
        (docs / victim).unlink()
        rc, out = run("validate.py", "--repo-root", repo, "--strict")
        check(f"--strict FAILS when a {area} has no document", rc == 1 and "gaps: 1" in out, out)
        w(docs / victim, keep)
    # orphan
    w(docs / "classes/ZCL_XX_NO_SUCH.md", full_doc("ZCL_XX_NO_SUCH", "Class"))
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("an orphan doc (no such object) fails --strict", rc == 1 and "ZCL_XX_NO_SUCH" in out, out)
    (docs / "classes/ZCL_XX_NO_SUCH.md").unlink()

    # encodings, non-Latin output, links
    w(docs / "programs/YXX_REPORT.md", full_doc("YXX_REPORT"), enc="utf-16")
    w(docs / "cds/ZXX_I_VIEW.md", full_doc("ZXX_I_VIEW", "CDS view").replace("month-end", "month\u2013end"), enc="cp1252")
    w(docs / "My Notes.md", "# notes\n")
    w(docs / "sicf/ZXX_NODE.md", full_doc("ZXX_NODE", "SICF node",
      "See [notes](../My%20Notes.md) and `[not a link](../nothing.md)`.\n\n```\n[also not](../nothing2.md)\n```"))
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("UTF-16 and cp1252 docs are read (no crash, still compliant)",
          rc == 0 and "Traceback" not in out, out)
    check("%20 links resolve; links inside code are not checked", "All relative links resolve" in out, out)
    w(docs / "sicf/ZXX_NODE.md", full_doc("ZXX_NODE", "SICF node", "See [x](../\u0645\u0644\u0641.md)."))
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("a broken link with a non-Latin target is reported, not a crash (output piped)",
          rc == 1 and "Traceback" not in out and "1 broken links" in out, out)
    w(docs / "sicf/ZXX_NODE.md", full_doc("ZXX_NODE", "SICF node"))


def test_compliance(repo: Path, tmp: Path) -> None:
    docs = repo / "docs"
    C = "check_template_compliance.py"
    rc, out = run(C, "--repo-root", repo, "--strict")
    check("gate passes on the correctly documented repository", rc == 0, out)

    def cut_sections(text):       # remove sections 5-8
        return re.sub(r"## 5\. Database operations.*?(?=## 9\. )", "", text, flags=re.S)

    # tier words in prose are not a tier
    partial = cut_sections(full_doc("ZXX_HOOK", "Enhancement")).replace(
        "The goods-receipt process", "Delta loads: Thinking about Stub data, Skip nothing. The goods-receipt process")
    keep = (docs / "enhancements/ZXX_HOOK.md").read_text(encoding="utf-8")
    w(docs / "enhancements/ZXX_HOOK.md", partial)
    rc, out = run(C, "--repo-root", repo, "--strict")
    check("a doc missing sections is 'partial' even with Delta/Thin/Stub/Skip in its prose",
          rc == 1 and "ZXX_HOOK.md" in out and "missing sections: 5,6,7,8" in out, out)
    # --paths
    other = tmp / "elsewhere"; other.mkdir(exist_ok=True)
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", "docs/enhancements/ZXX_HOOK.md", cwd=other)
    check("--paths relative to the repo root works from another directory (and fails the bad doc)",
          rc == 1 and "Docs audited: 1" in out, out)
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", "docs/enhancements/NO_SUCH.md")
    check("--paths naming a missing file is an error (exit 2)", rc == 2 and "path not found" in out, out)
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", "docs/_index/tcodes.md")
    check("--paths naming a file outside the audited areas is an error (exit 2)", rc == 2, out)
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", "docs")
    n_docs = len([p for a in docs.iterdir() if a.is_dir() and not a.name.startswith("_") for p in a.glob("*.md")])
    check("--paths with a folder recurses into the area folders",
          rc == 1 and f"Docs audited: {n_docs}" in out and n_docs > 10, out)
    w(docs / "enhancements/ZXX_HOOK.md", keep)
    nodocs = tmp / "nodocs"; (nodocs / "docs" / "tcodes").mkdir(parents=True)
    rc, out = run(C, "--repo-root", nodocs, "--strict")
    check("a --strict gate that audited zero docs is an error (exit 2), not a pass", rc == 2, out)

    # explicit tier markers are honoured, in the footer or as a tier line
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", "docs/tcodes/ZXX_T4.md", "docs/workflow/EMAIL_TEMPLATES.md")
    check("footer '(Thin ...)' and a '**Tier:**' line mark an intentional short doc",
          rc == 0 and re.search(r"TOTAL\s+0\s+0\s+0\s+2\s+0", out) is not None, out)

    def variant(name, fn):
        path = docs / f"classes/{name}.md"
        w(path, fn(full_doc(name, "Class")))
        rc, out = run(C, "--repo-root", repo, "--strict", "--paths", path)
        path.unlink()
        return rc, out
    hdrs = re.findall(r"^## \d+\. .*$", full_doc("ZCL_XX_NA"), flags=re.M)
    rc, out = variant("ZCL_XX_NA", lambda t: "# Class `ZCL_XX_NA`\n\n" + "".join(f"{h}\n\n_Not applicable_\n\n---\n\n" for h in hdrs))
    check("a doc whose sections all say 'Not applicable' is not compliant", rc == 1 and "H7" in out, out)
    rc, out = variant("ZCL_XX_NB", lambda t: t.replace(
        "_Not applicable — ZCL_XX_NB calls no function module, RFC or HTTP endpoint outside its own code._", "_Not applicable_"))
    check("'Not applicable' without a reason is rejected", rc == 1 and "without a reason" in out, out)
    path = docs / "classes/ZCL_XX_SHORT.md"; w(path, "# ZCL_XX_SHORT\n\nto be written\n")
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", path); path.unlink()
    check("a very short doc without a tier marker fails --strict", rc == 1 and "ZCL_XX_SHORT.md" in out, out)
    # the two real shapes that must NOT be flagged
    NA6 = "_Not applicable — {n} calls no function module, RFC or HTTP endpoint outside its own code._"
    AUTH = "`AUTHORITY-CHECK OBJECT 'M_MSEG_WMB'` per plant in {n}; rows without authorization are dropped."
    rc, out = variant("ZCL_XX_N1", lambda t: t.replace(AUTH.format(n="ZCL_XX_N1"),
        "- **`.sush` defaults:** none (content search). **CDS:** not applicable.\n"
        "- **In code:** one check on `S_TCODE`, nothing else."))
    check("'not applicable' inside a bullet of a section with other content is just content", rc == 0, out)

    def cp1252_variant(name, fn, raw_patch=None):
        path = docs / f"classes/{name}.md"
        data = fn(full_doc(name, "Class")).encode("cp1252")
        if raw_patch:
            data = raw_patch(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        rc, out = run(C, "--repo-root", repo, "--strict", "--paths", path)
        path.unlink()
        return rc, out

    reasoned = lambda t, n: t.replace(AUTH.format(n=n),
        "_Not applicable at form level — a form has no authorization of its own._ Access is decided by the print "
        "transaction.").replace(NA6.format(n=n), "_Not applicable — no code._")
    rc, out = cp1252_variant("ZCL_XX_N2", lambda t: reasoned(t, "ZCL_XX_N2"))
    check("a reasoned 'Not applicable at form level <dash> ...' passes, dash saved as cp1252 byte 0x97",
          rc == 0, out)
    rc, out = cp1252_variant("ZCL_XX_N3", lambda t: reasoned(t, "ZCL_XX_N3").replace("month-end", "month‰end"),
                             raw_patch=lambda b: b.replace("‰".encode("cp1252"), "é".encode("utf-8")))
    check("a file mixing UTF-8 text with stray cp1252 bytes is read correctly", rc == 0, out)
    rc, out = variant("ZCL_XX_N4", lambda t: t.replace(NA6.format(n="ZCL_XX_N4"), "_Not applicable for this object._"))
    check("'Not applicable' followed only by filler words is still a bare statement", rc == 1 and "without a reason" in out, out)

    # a declared tier does not switch the content checks off when the 11 sections are there
    thin11 = lambda t: t.replace("(Full deep drill)", "(thin parameter transaction, all 11 sections)")
    rc, out = variant("ZCL_XX_T1", thin11)
    check("a doc that declares a tier but has all 11 sections is checked and counted as compliant",
          rc == 0 and re.search(r"TOTAL\s+1\s+0\s+0\s+0\s+0", out) is not None, out)
    rc, out = variant("ZCL_XX_T2", lambda t: thin11(t).replace(NA6.format(n="ZCL_XX_T2"), "_Not applicable_"))
    check("... and still fails when a section is hollow", rc == 1 and "without a reason" in out, out)

    # a line range in parentheses is a line reference (H4)
    rc, out = variant("ZCL_XX_LR", lambda t: re.sub(r"(?s)(## 4\. Detailed Technical Spec\n).*?(\n---\n\n## 5\.)",
        r"\1\nLine numbers refer to the class source.\n- **Open items (120–164):** one row per document for zcl_xx_lr, "
        r"posting date in the range.\n- **Totals (170–188):** summed per company code.\n\2", t))
    check("section 4 citing line ranges as '(120–164)' has substance", rc == 0, out)
    rc, out = variant("ZCL_XX_TB", lambda t: t.replace("| `EKPO` | SELECT |", "| TBDLS | SELECT |").replace(
        "Inventory management;", "The manifest title is `{{appTitle}}`; inventory management;"))
    check("table TBDLS and a quoted {{placeholder}} are not template residue", rc == 0, out)
    rc, out = variant("ZCL_XX_TD", lambda t: t.replace("Inventory management;", "TODO describe. Inventory management;"))
    check("an unquoted TODO still is", rc == 1 and "H2" in out, out)
    w(docs / "odata/ZXX_SRV.md", (docs / "cds/ZXX_I_VIEW.md").read_text(encoding="cp1252").replace(
        "# CDS view `ZXX_I_VIEW`", "# OData `ZXX_SRV` ZXX_SRV wraps ZXX_I_VIEW"))
    rc, out = run(C, "--repo-root", repo, "--strict")
    check("the same section 4 in two different area folders is caught (H5)",
          rc == 1 and "H5" in out and "cds/ZXX_I_VIEW.md" in out, out)
    w(docs / "odata/ZXX_SRV.md", full_doc("ZXX_SRV", "OData service", "**Covers:** ZXX_SRV, ZCL_XX_SRV_DPC_EXT"))
    # section order
    def reorder(t):
        parts = re.split(r"(?m)^(?=## \d{1,2}\. )", t)
        return parts[0] + "".join(reversed(parts[1:]))
    rc, out = variant("ZCL_XX_ORD", reorder)
    check("sections out of order are reported (H8)", rc == 1 and "H8" in out, out)
    # the shipped example must itself pass
    ex = (SKILL / "example_doc.md").read_text(encoding="utf-8")
    ex = ex.split("\n---\n", 1)[1].lstrip("\n")
    m = re.search(r"`(Z[A-Z0-9_]+)`", ex)
    path = docs / f"tcodes/{m.group(1)}.md"; w(path, ex)
    rc, out = run(C, "--repo-root", repo, "--strict", "--paths", path); path.unlink()
    check("the shipped example_doc.md passes the gate", rc == 0, out)
    rc, out = run(C, "--repo-root", repo)
    check("without --strict the script reports and exits 0", rc == 0, out)


def test_misc(repo: Path, tmp: Path) -> None:
    broken = tmp / "broken"; shutil.copytree(repo / "ZXX", broken / "ZXX")
    w(broken / "ZXX/src/zxx_bad.prog.xml", '<?xml version="1.0"?><abapGit><broken>')
    rc, out = run("extract.py", "--repo-root", broken)
    s = {r["family"]: r["count"] for r in tsv(broken / "docs/_index/raw/summary.tsv")}
    check("an unparsable file is reported in the output and in summary.tsv",
          rc == 0 and "could not be parsed" in out and s.get("parse_errors") == "1", out)
    rc, out = run("extract.py", "--repo-root", broken, "--strict")
    check("extract.py --strict exits 1 on a parse error", rc == 1, out)
    # old command lines still work
    for script, args in (("extract.py", ["--repo-root", repo, "--output", "docs/_index/raw"]),
                         ("render_indices.py", ["--repo-root", repo, "--index", "docs/_index/raw", "--output", "docs/_index"]),
                         ("validate.py", ["--repo-root", repo, "--index", "docs/_index/raw", "--docs", "docs", "--skip-compliance"]),
                         ("check_template_compliance.py", ["--repo-root", repo, "--json", "--no-content"])):
        rc, out = run(script, *args)
        check(f"compatibility: {script} accepts its previous flags", rc == 0 and "Traceback" not in out, out)
    if shutil.which("pandoc"):
        rc, out = run("render_docx.py", "--repo-root", repo, "--docs", "docs/tcodes", "--out", "docs_docx")
        made = list((repo / "docs_docx").rglob("*.docx"))
        check("render_docx.py renders markdown to DOCX", rc == 0 and len(made) >= 6, out)
    else:
        rc, out = run("render_docx.py", "--repo-root", repo)
        check("render_docx.py without pandoc stops with a clear message (exit 2)", rc == 2 and "pandoc" in out, out)
    # the skill's own text
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    refs = set(re.findall(r"`((?:references|scripts)/[\w./-]+\.(?:md|py))`", skill))
    refs |= {m for m in re.findall(r"`([\w-]+\.md)`", skill) if (SKILL / m).exists() or m in
             ("reading-grammars.md", "module-vocab.md", "example_doc.md", "reviewer_agent_prompt.md")}
    missing = sorted(r for r in refs if not (SKILL / r).exists())
    check("every reference and script file SKILL.md names exists", refs and not missing, str(missing))
    areas = re.findall(r'^\s+\("(\w+)",\s+"', (HERE / "abapdoc_common.py").read_text(encoding="utf-8").split("LEGACY_AREAS")[0], flags=re.M)
    not_in_skill = [a for a in areas if f"`{a}/`" not in skill]
    check("every doc area the scripts use is listed in SKILL.md", areas and not not_in_skill, str(not_in_skill))
    hard = re.search(r"<!-- hard-rules:start.*?<!-- hard-rules:end -->", skill, re.S)
    sibling = SKILL.parent / "abap-document-object" / "SKILL.md"
    same = True
    if hard and sibling.exists():
        other = re.search(r"<!-- hard-rules:start.*?<!-- hard-rules:end -->", sibling.read_text(encoding="utf-8"), re.S)
        same = other is not None and other.group(0) == hard.group(0)
    check("SKILL.md carries the Drill-down hard rules block (identical in abap-document-object when it is installed)",
          hard is not None and same)


def test_names_includes_pending(tmp: Path) -> None:
    """Loose includes, customer name ranges without Z/Y, generated model classes, names that end
    in an underscore, type codes on a Covers line, stale pending notes, the object-type census."""
    repo = tmp / "notes"
    src = repo / "ZNT" / "src"
    docs = repo / "docs"
    w(src / "package.devc.xml", x("<DEVC><CTEXT>Second self-test package</CTEXT></DEVC>"), bom=True)

    def prog(name, subc, source=None):
        w(src / f"{name.lower()}.prog.xml", x(f"<PROGDIR><NAME>{name}</NAME><SUBC>{subc}</SUBC></PROGDIR>"), bom=True)
        if source is not None:
            w(src / f"{name.lower()}.prog.abap", source)

    # a host with a chained INCLUDE, an INCLUDE with a trailing comment, a commented-out INCLUDE
    # and an INCLUDE STRUCTURE (a data declaration, not an include program)
    prog("ZNT_MAIN", "1",
         "REPORT znt_main.\nINCLUDE: znt_top,\n         znt_f01.\nINCLUDE znt_sel. \" selection screen\n"
         "* INCLUDE znt_dead.\nDATA BEGIN OF s.\n  INCLUDE STRUCTURE znt_struc.\nDATA END OF s.\n")
    prog("ZNT_TOP", "I"); prog("ZNT_SEL", "I"); prog("ZNT_F02", "I"); prog("ZNT_DEAD", "I")
    prog("ZNT_STRUC", "I"); prog("ZNT_ORPHAN_A", "I"); prog("ZNT_ORPHAN_B", "I")
    prog("ZNT_F01", "I", "INCLUDE znt_f02.\n")           # nested: reached through its parent
    prog("ZXNTU01", "I", "INCLUDE zxntu02.\n")           # an exit include: nothing here includes it ...
    prog("ZXNTU02", "I")                                 # ... so what it includes is not reached either
    # customer name ranges that do not begin with Z or Y, and one SAP-looking name
    prog("SAPMZNT", "M"); prog("MP900100", "M", "PROGRAM mp900100.\nINCLUDE mp900120.\n")
    prog("MP900120", "I"); prog("RSNT_STD", "1")
    # classes: two generated model classes (told by description / by superclass), one hand-written
    def clas(name, descript, source=None):
        w(src / f"{name.lower()}.clas.xml",
          x(f"<VSEOCLASS><CLSNAME>{name}</CLSNAME><LANGU>E</LANGU><DESCRIPT>{descript}</DESCRIPT></VSEOCLASS>"), bom=True)
        if source:
            w(src / f"{name.lower()}.clas.abap", source)
    clas("ZCL_NT_VIEW_A", "Generated by SADL Generation Toolkit")
    clas("ZCL_NT_VIEW_B", "Model", "CLASS zcl_nt_view_b DEFINITION PUBLIC\n  INHERITING FROM cl_nat_odata_model_abs\n  FINAL.\nENDCLASS.\n")
    clas("ZCL_NT_REAL", "Hand-written")
    # Adobe forms: a name that ends in an underscore, and one named like the program
    w(src / "znt_frm_.sfpf.xml", x("<TEXT>Form A</TEXT>"), bom=True)
    w(src / "znt_main.sfpf.xml", x("<TEXT>Form B</TEXT>"), bom=True)
    # an object type with a known treatment and one nobody has classified
    w(src / "znt_var.stvi.xml", x("<X>1</X>"), bom=True)
    w(src / "znt_thing.qqqq.xml", x("<X>1</X>"), bom=True)

    rc, out = run("extract.py", "--repo-root", repo)
    raw = repo / "docs/_index/raw"
    inc = {r["include_name"]: r.get("included_by") for r in tsv(raw / "incl.tsv")} if rc == 0 else {}
    check("incl.tsv says who includes an include: chained statement, trailing comment, nested",
          inc.get("ZNT_TOP") == "ZNT_MAIN" and inc.get("ZNT_F01") == "ZNT_MAIN" and inc.get("ZNT_SEL") == "ZNT_MAIN"
          and inc.get("ZNT_F02") == "ZNT_F01", f"{out}\n{inc}")
    check("a commented-out INCLUDE and an INCLUDE STRUCTURE are not include statements",
          inc.get("ZNT_DEAD") == "" and inc.get("ZNT_STRUC") == "", str(inc))
    cl = {r["clsname"]: r.get("generated") for r in tsv(raw / "clas.tsv")} if rc == 0 else {}
    check("generated model classes are flagged by description or superclass, a hand-written class is not",
          cl.get("ZCL_NT_VIEW_A") == "model" and cl.get("ZCL_NT_VIEW_B") == "model" and cl.get("ZCL_NT_REAL") == "", str(cl))
    cen = {r["objtype"]: r["status"] for r in tsv(raw / "census.tsv")} if rc == 0 else {}
    check("the census lists every object type: indexed, known treatment, unclassified",
          cen.get("PROG") == "indexed" and cen.get("STVI") == "satellite" and cen.get("QQQQ") == "UNCLASSIFIED"
          and "no known treatment: QQQQ" in out, f"{cen}\n{out}")

    pending = ("`ZCL_NT_REAL` (document pending) and `SAPMZNT` (document pending).\n\n"
               "| Object | Kind | Note |\n|---|---|---|\n| `ZCL_NT_REAL` | class | helper, doc pending |\n")
    w(docs / "programs/ZNT_MAIN.md", full_doc(
        "ZNT_MAIN", "Program",
        "**Covers:** PROG `ZNT_MAIN`, SFPF ZNT_MAIN, form `ZNT_FRM_`\n\nInclude `ZNT_ORPHAN_A` is unused. " + pending))
    w(docs / "classes/ZCL_NT_REAL.md", full_doc("ZCL_NT_REAL", "Class"))
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("module pools in the customer ranges SAPMZ* and MP9* are in scope although they do not begin with Z or Y",
          rc == 1 and "- SAPMZNT" in out and "- MP900100" in out, out)
    check("a program left out because of its name is listed, never dropped silently",
          "out of scope by name (1): RSNT_STD" in out and "- RSNT_STD" not in out, out)
    rc_p, out_p = run("validate.py", "--repo-root", repo, "--strict", "--namespace", "RS")
    check("--namespace takes a plain name prefix too", "- RSNT_STD" in out_p and "out of scope by name" not in out_p, out_p)
    check("generated model classes are out of scope like DPC/MPC base classes",
          "ZCL_NT_VIEW_A" not in out and "ZCL_NT_VIEW_B" not in out, out)
    check("a name that ends in an underscore is read whole from the Covers line", "ZNT_FRM_" not in out, out)
    check("an abapGit type code on the Covers line is a kind word (SFPF ZX credits the form, not only the program)",
          "[sfpf.tsv" in out and "- ZNT_MAIN" not in out, out)
    check("loose includes are counted: reached through a chain = not loose, mention in a document = accounted for",
          "loose includes: 6 " in out and "1 named in a document, 5 named nowhere" in out
          and all(f"- {n}" in out for n in ("ZNT_DEAD", "ZNT_STRUC", "ZNT_ORPHAN_B", "ZXNTU01", "ZXNTU02"))
          and all(f"- {n}" not in out for n in ("ZNT_TOP", "ZNT_F01", "ZNT_F02", "ZNT_SEL", "MP900120", "ZNT_ORPHAN_A")), out)
    check("a pending note is stale once its object has a document; a note for an undocumented object is not",
          "  STALE (1)" in out and "ZCL_NT_REAL" in out.split("PENDING NOTES")[1]
          and "SAPMZNT" not in out.split("PENDING NOTES")[1].split("SUMMARY")[0], out)

    check("a pending note in free wording is matched by position: listed as probable, not counted",
          "PROBABLY STALE (1)" in out and "1 stale pending notes" in out, out)

    w(docs / "programs/ZNT_MAIN.md", full_doc(
        "ZNT_MAIN", "Program", "**Covers:** PROG `ZNT_MAIN`, SFPF ZNT_MAIN, form `ZNT_FRM_`\n\nInclude `ZNT_ORPHAN_A` is unused."))
    w(docs / "programs/SAPMZNT.md", full_doc(
        "SAPMZNT", "Program", "**Covers:** `SAPMZNT`, includes `ZXNTU01`, `ZXNTU02`, `ZNT_DEAD`, `ZNT_ORPHAN_B`, `ZNT_STRUC`"))
    w(docs / "programs/MP900100.md", full_doc("MP900100", "Program"))
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("with every host, loose include and note settled the repository passes --strict",
          rc == 0 and "0 gaps" in out and "0 stale pending notes" in out and "5 via Covers, 1 named in a document, 0 named nowhere" in out, out)
    old = raw / "incl.tsv"
    rows = tsv(old)
    with old.open("w", encoding="utf-8", newline="") as f:
        f.write("package\tinclude_name\tdescript\tfile\n")
        for r in rows:
            f.write("\t".join((r["package"], r["include_name"], r["descript"], r["file"])) + "\n")
    rc, out = run("validate.py", "--repo-root", repo, "--strict")
    check("an inventory from an older extract.py is not judged on loose includes (it says: not measured)",
          rc == 0 and "loose includes: not measured" in out, out)


def main() -> int:
    had_cache = (HERE / "__pycache__").exists()
    tmp = Path(tempfile.mkdtemp(prefix="abapdoc_selftest_"))
    try:
        repo = test_layouts(tmp)
        test_extract(repo)
        test_render(repo, tmp)
        test_validate(repo, tmp)
        test_compliance(repo, tmp)
        test_misc(repo, tmp)
        test_names_includes_pending(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check("nothing left behind (temp folder removed, no __pycache__ created)",
          not tmp.exists() and (had_cache or not (HERE / "__pycache__").exists()))
    passed = sum(1 for ok, _ in RESULTS if ok)
    failed = [label for ok, label in RESULTS if not ok]
    print(f"\n{passed} passed, {len(failed)} failed, {len(RESULTS)} checks")
    for label in failed:
        print(f"  FAILED: {label}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
