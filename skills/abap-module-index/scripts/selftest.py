#!/usr/bin/env python3
"""
selftest.py -- prove this copy of the skill still behaves, in about a minute.

Builds a small synthetic abapGit estate in a temporary folder, runs the documented
workflow against it, and asserts the behaviours this skill has to keep.
Needs no network and no real repository, writes nothing outside the temporary folder
(no __pycache__ either), and removes the folder when it is done.

    python selftest.py            run everything, print a pass/fail count
    python selftest.py --keep     keep the temporary estate and print its path
    python selftest.py -v         also print each assertion that passed

Run it after ANY edit to scripts/ or to defaults/sap-knowledge.json. It is not a
substitute for regress.py on real estates -- it cannot tell you a rule change moved
rows somewhere -- but a change that breaks one of these assertions is wrong everywhere.

Every name in the estate is made up. Each check carries a short id (M1..M27, R1..R3)
that groups the assertions about one behaviour.
"""

import sys

sys.dont_write_bytecode = True

import argparse      # noqa: E402
import csv           # noqa: E402
import json          # noqa: E402
import os            # noqa: E402
import pathlib       # noqa: E402
import re            # noqa: E402
import shutil        # noqa: E402
import subprocess    # noqa: E402
import tempfile      # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent
MODINDEX = HERE / "modindex.py"
sys.path.insert(0, str(HERE))

RESULTS = []          # (id, ok, text)
VERBOSE = False


def check(fid, ok, text, detail=""):
    RESULTS.append((fid, bool(ok), text))
    if not ok:
        print(f"  FAIL [{fid}] {text}" + (f"\n         {detail}" if detail else ""))
    elif VERBOSE:
        print(f"  ok   [{fid}] {text}")


# --- the synthetic estate ---------------------------------------------------------------
XML = '<?xml version="1.0" encoding="utf-8"?>\n<abapGit version="v1.0.0"><asx:abap>' \
      '<asx:values>{}</asx:values></asx:abap></abapGit>\n'
TAIL = "".join(f"DATA v{i} TYPE i.\n" for i in range(25))     # lifts a program over stub size


def build_estate(root):
    def w(rel, text, bom=False, enc="utf-8"):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode(enc))

    def devc(pkg, text):
        w(f"{pkg}/src/package.devc.xml", XML.format(f"<DEVC><CTEXT>{text}</CTEXT></DEVC>"),
          bom=True)

    def tran(pkg, tcode, pgmna="", text="", param="", fname=None):
        body = f"<TSTC><TCODE>{tcode}</TCODE>" \
            + (f"<PGMNA>{pgmna}</PGMNA>" if pgmna else "") + "</TSTC>" \
            + f"<TSTCT><TCODE>{tcode}</TCODE><TTEXT>{text}</TTEXT></TSTCT>"
        if param:
            body += f"<TSTCP><TCODE>{tcode}</TCODE><PARAM>{param}</PARAM></TSTCP>"
        w(f"{pkg}/src/{fname or tcode.lower()}.tran.xml", XML.format(body), bom=True)

    def prog(pkg, name, code, text="", fname=None, enc="utf-8"):
        f = fname or name.lower()
        w(f"{pkg}/src/{f}.prog.abap", code, enc=enc)
        w(f"{pkg}/src/{f}.prog.xml", XML.format(
            f"<PROGDIR><NAME>{name}</NAME><SUBC>1</SUBC></PROGDIR>"
            f"<TPOOL><item><ID>R</ID><ENTRY>{text}</ENTRY></item></TPOOL>"), bom=True)

    def clas(pkg, name, body="", text="", fname=None):
        f = fname or name.lower()
        low = name.lower()
        w(f"{pkg}/src/{f}.clas.abap",
          f"CLASS {low} DEFINITION PUBLIC.\n  PUBLIC SECTION.\n    CLASS-METHODS run.\n"
          f"ENDCLASS.\nCLASS {low} IMPLEMENTATION.\n  METHOD run.\n{body}  ENDMETHOD.\n"
          "ENDCLASS.\n")
        w(f"{pkg}/src/{f}.clas.xml", XML.format(
            f"<VSEOCLASS><CLSNAME>{name}</CLSNAME><DESCRIPT>{text}</DESCRIPT></VSEOCLASS>"),
          bom=True)

    # sales
    devc("ZT_SD", "Sales &amp; Distribution developments")
    tran("ZT_SD", "ZSD_ORDER", "ZSD_ORDER_REPORT", "Sales &amp; Distribution order list")
    prog("ZT_SD", "ZSD_ORDER_REPORT",
         "REPORT zsd_order_report.\n* SELECT * FROM bkpf.\n"
         "DATA lv = 'say \"hi\"'. SELECT * FROM vbak INTO TABLE @DATA(lt_a) UP TO 1 ROWS.\n"
         "SELECT * FROM vbap INTO TABLE @DATA(lt_b) UP TO 1 ROWS.\n"
         "zcl_sd_helper=>run( ).\nCALL FUNCTION 'Z_SD_GET_DATA'.\n", "Sales order list")
    clas("ZT_SD", "ZCL_SD_HELPER", "    SELECT SINGLE vbeln FROM vbrk INTO @DATA(lv).\n",
         "SD helper")
    w("ZT_SD/src/zsd_fg.fugr.xml", XML.format(
        "<AREAT>SD function group</AREAT><INCLUDES><SOBJ_NAME>LZSD_FGTOP</SOBJ_NAME>"
        "<SOBJ_NAME>SAPLZSD_FG</SOBJ_NAME></INCLUDES><FUNCTIONS><item>"
        "<FUNCNAME>Z_SD_GET_DATA</FUNCNAME></item></FUNCTIONS>"), bom=True)
    w("ZT_SD/src/zsd_fg.fugr.z_sd_get_data.abap",
      "FUNCTION z_sd_get_data.\n  SELECT SINGLE vbeln FROM likp INTO @DATA(lv).\n"
      "ENDFUNCTION.\n")
    w("ZT_SD/src/zsd_fg.fugr.lzsd_fgtop.abap", "FUNCTION-POOL zsd_fg.\n")
    w("ZT_SD/src/zsd_fg.fugr.saplzsd_fg.abap", "INCLUDE lzsd_fgtop.\n")
    tran("ZT_SD", "ZSDADR", "ZSD_ADDRESS_LIST", "Customer address list")
    prog("ZT_SD", "ZSD_ADDRESS_LIST",
         "REPORT zsd_address_list.\nSELECT * FROM vbpa INTO TABLE @DATA(lt) UP TO 1 ROWS.\n",
         "Customer address list")
    tran("ZT_SD", "ZSD_OO", "", "OO transaction", param="\\CLASS=ZCL_SD_APP\\METHOD=RUN")
    clas("ZT_SD", "ZCL_SD_APP", "    SELECT SINGLE vbeln FROM vbak INTO @DATA(lv).\n",
         "SD app")

    # purchasing
    devc("ZT_MM", "Purchasing developments")
    tran("ZT_MM", "ZMM_PO", "ZMM_PO_LIST", "Purchase order list")
    prog("ZT_MM", "ZMM_PO_LIST",
         "REPORT zmm_po_list.\nSELECT * FROM ekko INTO TABLE @DATA(lt1) UP TO 1 ROWS.\n"
         "SELECT * FROM ekpo INTO TABLE @DATA(lt2) UP TO 1 ROWS.\n", "Purchase order list")
    tran("ZT_MM", "ZMM_ITAB", "ZMM_ITAB_REPORT", "Purchasing worklist")
    prog("ZT_MM", "ZMM_ITAB_REPORT",
         "REPORT zmm_itab_report.\n"
         "DATA: vbak TYPE STANDARD TABLE OF vbak WITH DEFAULT KEY,\n      bkpf TYPE bkpf,\n"
         "      lt_bkpf TYPE STANDARD TABLE OF bkpf WITH DEFAULT KEY.\n"
         "SELECT * FROM ekko INTO TABLE @DATA(lt_ekko) UP TO 1 ROWS.\n"
         "DELETE vbak WHERE vbeln IS INITIAL.\nINSERT bkpf INTO TABLE lt_bkpf.\n"
         "MODIFY vbak FROM VALUE #( ) INDEX 1.\n", "Purchasing worklist")
    prog("ZT_MM", "ZMM_F4_VENDOR", "REPORT zmm_f4_vendor.\n" + TAIL, "Vendor search help")

    # finance
    devc("ZT_FI", "Finance developments")
    tran("ZT_FI", "ZFI_POST", "ZFI_POST_DOC", "Post document")
    prog("ZT_FI", "ZFI_POST_DOC",
         "REPORT zfi_post_doc.\nUPDATE bkpf SET bktxt = 'x' WHERE belnr = '1'.\n",
         "Post document", enc="cp1252")
    tran("ZT_FI", "ZFI_OLD", "ZFI_OLDSTYLE", "Old style update")
    prog("ZT_FI", "ZFI_OLDSTYLE",
         "REPORT zfi_oldstyle.\nTABLES: bseg.\nbseg-sgtxt = 'x'.\nMODIFY bseg.\n",
         "Old style update")
    tran("ZT_FI", "ZFI_SAME", "ZFI_SAME", "Same-name tcode")
    prog("ZT_FI", "ZFI_SAME",
         "REPORT zfi_same.\nSELECT * FROM bsis INTO TABLE @DATA(lt) UP TO 1 ROWS.\n"
         "\" Zahlung f\u00fcr\n", "Same-name program", enc="cp1252")

    # a package that says nothing about a module
    devc("ZT_MISC", "Miscellaneous")
    prog("ZT_MISC", "ZMSG_ONLY",
         "REPORT zmsg_only.\nCALL FUNCTION 'MESSAGE_TEXT_BUILD'.\n" + TAIL, "Utility")
    prog("ZT_MISC", "ZJOB_READ",
         "REPORT zjob_read.\nSELECT * FROM tbtco INTO TABLE @DATA(lt) UP TO 1 ROWS.\n"
         + TAIL, "Utility two")
    clas("ZT_MISC", "ZCL_MD5_HASH", TAIL, "Hash utility")
    prog("ZT_MISC", "ZWM_RFID_SCAN",
         "REPORT zwm_rfid_scan.\nSELECT * FROM lqua INTO TABLE @DATA(lt) UP TO 1 ROWS.\n"
         + TAIL, "RFID scan")
    prog("ZT_MISC", "ZXQ77_VARIANT", "REPORT zxq77_variant.\n" + TAIL, "Owner order")
    prog("ZT_MISC", "ZVA01_VARIANT", "REPORT zva01_variant.\n" + TAIL, "Wrapper one")
    prog("ZT_MISC", "ZME21N_COPY", "REPORT zme21n_copy.\n" + TAIL, "Wrapper two")
    prog("ZT_MISC", "ZXX_MAINT_VIEW", "REPORT zxx_maint_view.\n" + TAIL, "View upkeep")
    # references a table without selecting from it; calls a transaction by code
    prog("ZT_MISC", "ZTYPED_REF",
         "REPORT ztyped_ref.\nDATA ls_item TYPE vbap.\nDATA lt_head TYPE TABLE OF vbak.\n"
         + TAIL, "Typed reference")
    prog("ZT_MISC", "ZCALL_TX", "REPORT zcall_tx.\nCALL TRANSACTION 'FBV2'.\n" + TAIL,
         "Calls a transaction")
    tran("ZT_MISC", "ZPMX", "ZPM_ORDER_X", "Order x")
    prog("ZT_MISC", "ZPM_ORDER_X",
         "REPORT zpm_order_x.\nzcl_util_a=>run( ).\nzcl_util_b=>run( ).\n"
         "zcl_util_c=>run( ).\n" + TAIL, "Order x")
    for n in ("ZCL_UTIL_A", "ZCL_UTIL_B", "ZCL_UTIL_C"):
        clas("ZT_MISC", n, "", "util")
    prog("ZT_MISC", "ZLONE_CALLER", "REPORT zlone_caller.\nzcl_lone=>run( ).\n" + TAIL,
         "Lone caller")
    clas("ZT_MISC", "ZCL_LONE", TAIL, "Lone class")
    # a namespaced T-Code, program and class, the way abapGit writes them
    tran("ZT_MISC", "/ACME/ZORDER", "/ACME/ORDER_REP", "Namespaced tcode",
         fname="#acme#zorder")
    prog("ZT_MISC", "/ACME/ORDER_REP",
         "REPORT /acme/order_rep.\nSELECT * FROM vbak INTO TABLE @DATA(lt) UP TO 1 ROWS.\n"
         "/acme/cl_order=>run( ).\n" + TAIL, "Namespaced report", fname="#acme#order_rep")
    clas("ZT_MISC", "/ACME/CL_ORDER", TAIL, "Namespaced class", fname="#acme#cl_order")
    # object types the knowledge base does not list
    w("ZT_MISC/src/zi_order.bdef.asbdef", "managed implementation in class zbp unique;\n")
    w("ZT_MISC/src/zi_order.bdef.xml", "<abapGit/>\n")
    w("ZT_MISC/src/zbadi_def.sxsd.xml", "<abapGit><EXIT_NAME>ZBADI_DEF</EXIT_NAME></abapGit>\n")


# --- helpers ----------------------------------------------------------------------------
def modindex(cwd, *args, seed=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    if seed is not None:
        env["PYTHONHASHSEED"] = str(seed)
    p = subprocess.run([sys.executable, "-B", str(MODINDEX), *args], cwd=cwd, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def tsv(path, delim="\t"):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=delim))


def edit_config(root, fn):
    p = root / "module-index.config.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    fn(data)
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def gate(out, name):
    """Verdict of one gate line in validate output, or ''."""
    m = re.search(r"\[(PASS|WARN|FAIL)\s*\]\s+" + re.escape(name) + r"[^\n]*", out)
    return (m.group(1), m.group(0)) if m else ("", "")


def ticks(row, cfgmods):
    return {m for m in cfgmods if row.get(m) == "X"}


# --- the scenario -----------------------------------------------------------------------
def scenario(root):
    import openpyxl
    work = root / "utilities" / "module-index"
    mods = ["SD", "MM", "FI", "CO", "WM", "PP", "QM", "PM", "PS", "HR"]

    def matrix():
        return {r["root_object"]: r for r in tsv(work / "module_matrix.final.tsv")}

    # ---- detect / init ----
    rc, out = modindex(root, "--root", ".", "init")
    cfg0 = json.loads((root / "module-index.config.json").read_text(encoding="utf-8"))
    check("M4", rc == 0 and all(v is None for v in cfg0["packages"]["map"].values()),
          "init leaves every package at null (= not decided), never at []")
    check("M8", cfg0["naming"].get("custom_namespaces") == ["/ACME/"],
          "init proposes the namespace found in '#acme#' file names")
    alt = root / "alt" / "other.config.json"
    rc, out = modindex(root, "--root", ".", "--config", str(alt), "init")
    check("N12", rc == 0 and alt.exists() and "pass --config" in out,
          "init writes the config where --config says (it used to ignore the option)", out[-400:])
    rc2, out2 = modindex(root, "--root", ".", "--config", str(alt), "check")
    check("N12", rc2 == 0, "the config written through --config is read back by check", out2[-400:])
    shutil.rmtree(alt.parent, ignore_errors=True)

    # ---- step 3/4 of the workflow ----
    rc, out = modindex(root, "run", "--to", "packages")
    check("WF", rc == 0, "run --to packages succeeds", out[-400:])
    check("M4", out.count("NO MODULE MAPPING") == 4,
          "packages step flags all four undecided packages")
    rc, out = modindex(root, "discover", "--adopt")
    check("M17", "NOT COMPUTED YET" in out and "covers everything" not in out,
          "discover before the first full run says 'not computed', not 'none'")
    disc = (work / "appendix-module-index-discovery.md").read_text(encoding="utf-8")
    check("M17", "**Not computed yet.**" in disc, "discovery report says so too")
    check("M4", "`ZT_MISC`" in disc and "None — every package" not in disc,
          "discovery report lists the undecided package")
    hint = re.search(r"then: python modindex\.py (run --from \w+)", out)
    check("M16", bool(hint), "discover --adopt prints a restart hint")
    cfg1 = json.loads((root / "module-index.config.json").read_text(encoding="utf-8"))
    check("M4", cfg1["packages"]["map"].get("ZT_MISC") is None
          and cfg1["packages"]["map"].get("ZT_SD") == ["SD"],
          "adopt maps the clear packages and leaves the unclear one at null")
    check("M27", not list(root.glob("module-index.config.json.bak*")),
          "config backups go to the work folder, not the repository root")

    rc, out = modindex(root, *(hint.group(1).split() if hint else ["run"]))
    check("M16", "STALE INPUTS" not in out and rc in (0, 1),
          "the tool accepts the restart command it printed", out[-300:])
    run1 = out
    m = matrix()

    # ---- M3 reads and writes ----
    check("M3", ticks(m["ZMM_ITAB"], mods) == {"MM"} and "writes:" not in m["ZMM_ITAB"]["evidence"],
          "statements on an internal table / work area named after a table are not writes",
          m["ZMM_ITAB"]["evidence"])
    sig = {(r["object_name"], r["object_type"]): r for r in tsv(work / "object_signals.tsv")}
    check("M3", sig[("ZMM_ITAB_REPORT", "PROG")]["std_tables"] == "BKPF|EKKO|VBAK",
          "every referenced standard table is content evidence, selected from or not",
          sig[("ZMM_ITAB_REPORT", "PROG")]["std_tables"])
    check("R1", ticks(m["ZTYPED_REF"], mods) == {"SD"} and "tables:VBAK,VBAP" in m["ZTYPED_REF"]["evidence"],
          "a typed reference to a standard table still yields 'tables:' evidence",
          m["ZTYPED_REF"]["evidence"])
    check("R2", ticks(m["ZCALL_TX"], mods) == {"FI"} and "std-calls:FBV2" in m["ZCALL_TX"]["evidence"],
          "CALL TRANSACTION 'FBV2' still yields FI", m["ZCALL_TX"]["evidence"])
    check("M3", "writes:BKPF" in m["ZFI_POST"]["evidence"] and m["ZFI_POST"]["confidence"] == "HIGH",
          "UPDATE <table> SET is still an authoritative write")
    check("M3", "writes:BSEG" in m["ZFI_OLD"]["evidence"],
          "old-style TABLES x + MODIFY x still counts as a write", m["ZFI_OLD"]["evidence"])
    check("M27", sig[("ZSD_ORDER_REPORT", "PROG")]["std_tables"] == "VBAK|VBAP",
          "a double quote inside a literal does not cut the rest of the line")

    # ---- M5 / M13 / M22 false ticks, and the true wrappers ----
    check("M5", ticks(m["ZMM_F4_VENDOR"], mods) == {"MM"}, "F4 in a name does not tick FI")
    check("M5", not ticks(m["ZCL_MD5_HASH"], mods), "MD5 in a name does not tick PP")
    check("M5", ticks(m["ZWM_RFID_SCAN"], mods) == {"WM"}, "RFID in a name does not tick FI")
    check("M5", "SD" in ticks(m["ZVA01_VARIANT"], mods) and "std-wrapper" in m["ZVA01_VARIANT"]["evidence"],
          "a name wrapping VA01 still ticks SD", m["ZVA01_VARIANT"]["evidence"])
    check("M5", "MM" in ticks(m["ZME21N_COPY"], mods), "a name wrapping ME21N still ticks MM")
    check("M13", not ticks(m["ZMSG_ONLY"], mods),
          "CALL FUNCTION 'MESSAGE_TEXT_BUILD' alone ticks nothing", m["ZMSG_ONLY"]["evidence"])
    check("M22", not ticks(m["ZXX_MAINT_VIEW"], mods), "_MAINT_ in a name does not tick PM")

    # ---- M6 / M4 / M10 / M14 gates ----
    check("M6", gate(run1, "framework noise never used as evidence")[0] == "PASS",
          "a program named ZSD_ADDRESS_LIST does not trip the framework-noise gate")
    g = gate(run1, "packages without a module mapping cover < 5% of objects")
    check("M4", g[0] == "FAIL" and "not decided" in g[1],
          "an undecided package holding a third of the estate fails the gate", g[1])
    g = gate(run1, "every object file is of a type the index models")
    check("M10", g[0] == "WARN" and "BDEF" in g[1] and "SXSD" in g[1],
          "objects of an unlisted file type are named by a gate", g[1])
    unrec = {r["object_name"] for r in tsv(work / "unrecognised_objects.tsv")}
    check("M10", unrec == {"ZI_ORDER", "ZBADI_DEF"}, "and listed in unrecognised_objects.tsv")
    rc, out = modindex(root, "validate")
    check("M14", rc == 1 and "VALIDATION FAILED" in out, "`validate` exits 1 when a gate fails")

    # ---- M7 objects sheet ----
    cov = {r["object_name"]: r for r in tsv(work / "coverage_by_object.tsv")}
    bad = [n for n, r in m.items()
           if cov.get(n, {}).get("how") == "unit-root" and cov[n]["confidence"] != r["confidence"]]
    check("M7", not bad, "Objects sheet shows each unit root at the unit's own confidence",
          str(bad))
    check("M7", cov["ZSD_ORDER_REPORT"]["confidence"] == "MEDIUM"
          and cov["/ACME/ORDER_REP"]["confidence"] == m["/ACME/ZORDER"]["confidence"],
          "a member takes the unit's confidence, capped at MEDIUM")

    # ---- M8 / M9 / M11 linking ----
    check("M8", "/ACME/ZORDER" in m and not any(n.startswith("#") for n in m)
          and {"/ACME/ORDER_REP", "/ACME/CL_ORDER"} <= set(m["/ACME/ZORDER"]["members"].split("; ")),
          "a namespaced T-Code, its program and its class are one unit",
          m.get("/ACME/ZORDER", {}).get("members", "missing"))
    check("M8", gate(run1, "every namespace in the tree is classified")[0] == "PASS",
          "no namespace is left unclassified")
    check("M9", m["ZSD_OO"]["role"] == "T-Code" and "ZCL_SD_APP" in m["ZSD_OO"]["members"]
          and "ZCL_SD_APP" not in m, "an OO transaction folds in the class it starts",
          m["ZSD_OO"]["role"])
    dangling = (work / "dangling_refs.tsv").read_text(encoding="utf-8").split()[1:]
    check("M11", "Z_SD_GET_DATA" not in dangling,
          "a function module that is in the repository is not a dangling reference")
    mem = {r["member"]: r for r in tsv(work / "unit_members.tsv")}
    check("M11", mem.get("Z_SD_GET_DATA", {}).get("type") == "FUNC", "it is typed FUNC")

    # ---- M27 small things ----
    check("M27", m["ZSD_ORDER"]["description_primary"] == "Sales & Distribution order list",
          "XML entities are decoded in descriptions")
    check("M27", "referenced, but not from any entry point" in m["ZCL_LONE"]["role"]
          and m["ZCL_LONE"]["inbound_refs"] == "1",
          "a role does not say 'not called anywhere' beside inbound_refs = 1")

    # ---- M21 / M26 / M10 workbook ----
    wb = openpyxl.load_workbook(root / "utilities/module-index/appendix-module-index.xlsx")
    legend = " ".join(str(c.value) for row in wb["Legend"].iter_rows() for c in row if c.value)
    check("M21", all(k in legend for k in ("R10 ", "R9 ", "R17 ", "R0 ", "R7D ", "R18 ")),
          "the Legend explains every rule id the sheets can show")
    check("M10", "Not Indexed" in wb.sheetnames, "workbook has the 'Not Indexed' sheet")
    build = {str(r[0]): r[1] for r in wb["Build"].iter_rows(values_only=True)}
    import modlib
    check("M26", build.get("skill_version") == modlib.__version__ and build.get("build_id"),
          "workbook carries the build id and the skill version")
    stamps = json.loads((work / "_stamps.json").read_text(encoding="utf-8"))
    val_md = (work / "appendix-module-index-validation.md").read_text(encoding="utf-8")
    check("M26", stamps.get("_skill_version") == modlib.__version__
          and f"abap-module-index {modlib.__version__}" in val_md,
          "stamps file and validation report carry the skill version")
    check("M24", "NOT PERFORMED" in val_md and "NOT PERFORMED" in legend,
          "an index nobody reviewed says so in the report and in the workbook")

    # ---- second configuration: decisions taken ----
    def decide(d):
        d["packages"]["map"]["ZT_MISC"] = []
        d["modules"]["core"] = [x for x in mods if x != "PM"]
        d["modules"]["not_modules"] = {"PM": "selftest: PM declared out of scope"}
        d["knowledge"] = {"std_name_wrappers": [["^XQ77", ["MM", "SD"]]]}
        d.setdefault("naming", {})["infrastructure_objects"] = ["ZCL_UTIL_"]
    edit_config(root, decide)
    rc, out = modindex(root, "run", "--from", "packages")
    m = matrix()
    g = gate(out, "packages without a module mapping cover < 5% of objects")
    check("M4", g[0] == "PASS" and "0 packages" in g[1],
          "[] is a decision: the package no longer counts as unmapped", g[1])
    g = gate(out, "an empty package mapping is a recorded decision")
    check("M4", g[0] == "WARN" and "ZT_MISC" in g[1],
          "a package at [] that is still on the parked list is named until confirmed", g[1])
    g = gate(out, "a ruled-out module never silences a unit")
    check("M2", g[0] == "FAIL" and "ZPMX" in g[1],
          "ruled-out gate fails for a silenced unit even behind three other notes", g[1])
    check("M2", m["ZPMX"].get("ruled_out_named") == "PM" and "ruled out" in m["ZPMX"]["notes"],
          "the matrix records the ruled-out module in its own column and keeps the note")
    check("M15", m["ZXQ77_VARIANT"]["primary_module"] == "MM"
          and ticks(m["ZXQ77_VARIANT"], mods) == {"MM", "SD"},
          "the first module of a wrapper entry is the owner (primary_module)",
          m["ZXQ77_VARIANT"]["primary_module"])

    # ---- M12 EXCLUDE override ----
    ovr = work / "overrides" / "module-overrides.csv"
    head = "unit_id,root_object,module,action,reviewer,review_date,reason\n"
    ovr.write_text(head + ",ZMM_PO,,EXCLUDE,rev.one,2026-01-01,selftest\n", encoding="utf-8-sig")
    rc, out = modindex(root, "run", "--from", "overrides")
    g = gate(out, "roots + members + unattached == all objects")
    check("M12", g[0] == "PASS" and "excluded by reviewer override" in g[1],
          "an EXCLUDE override keeps the reconciliation closed", g[1])
    wb = openpyxl.load_workbook(root / "utilities/module-index/appendix-module-index.xlsx")
    un = [r for r in wb["Unattached"].iter_rows(values_only=True) if r and r[0] == "ZMM_PO"]
    check("M12", un and "excluded by reviewer override" in str(un[0][3])
          and "ZMM_PO" not in matrix(), "the excluded unit is listed with its reason")
    ovr.write_text(head, encoding="utf-8-sig")
    modindex(root, "run", "--from", "overrides")

    # ---- M1 the correction round-trip ----
    xlsx = root / "utilities/module-index/appendix-module-index.xlsx"
    delivered = root / "delivered.xlsx"
    shutil.copyfile(xlsx, delivered)
    wb = openpyxl.load_workbook(delivered)
    bid = {str(r[0]): r[1] for r in wb["Build"].iter_rows(values_only=True)}["build_id"]
    check("M1", (work / "baselines" / f"{bid}.tsv").exists(),
          "render keeps one baseline per build id")
    edit_config(root, lambda d: d["naming"].__setitem__(
        "families", [{"pattern": "^ZSD_", "modules": ["SD", "CO"], "label": "selftest"}]))
    modindex(root, "run", "--from", "attribute")
    check("M1", matrix()["ZSD_ORDER"].get("CO") == "X", "(setup) the rebuild moved ticks")
    rc, out = modindex(root, "overrides", "--ingest", str(delivered), "--reviewer", "rev.one")
    rows = [ln for ln in ovr.read_text(encoding="utf-8-sig").splitlines()[1:] if ln.strip()]
    check("M1", rc == 0 and "no tick changes" in out and not rows,
          "an unedited workbook ingested after a rebuild yields no corrections", out[-300:])
    ws = wb["Module Index"]
    hdr = [c.value for c in ws[1]]
    for r in ws.iter_rows(min_row=2):
        if r[hdr.index("root_object")].value == "ZSD_ORDER":
            r[hdr.index("MM")].value = "x"
    edited = root / "edited.xlsx"
    wb.save(edited)
    rc, out = modindex(root, "overrides", "--ingest", str(edited), "--reviewer", "rev.one")
    rows = [ln for ln in ovr.read_text(encoding="utf-8-sig").splitlines()[1:] if ln.strip()]
    check("M1", rc == 0 and len(rows) == 1 and ",ZSD_ORDER,MM,ADD,rev.one," in rows[0],
          "the reviewer's one real edit becomes exactly one override row", "\n".join(rows))
    hidden = work / "baselines" / f"{bid}.hidden"
    (work / "baselines" / f"{bid}.tsv").rename(hidden)
    rc, out = modindex(root, "overrides", "--ingest", str(delivered), "--reviewer", "rev.one")
    check("M1", rc != 0 and "REFUSING TO INGEST" in out,
          "ingest refuses when the workbook's own baseline is not available")
    hidden.rename(work / "baselines" / f"{bid}.tsv")
    del wb["Build"]
    nobuild = root / "nobuild.xlsx"
    wb.save(nobuild)
    rc, out = modindex(root, "overrides", "--ingest", str(nobuild), "--reviewer", "rev.one")
    check("M1", rc != 0 and "no build id" in out, "and refuses a workbook with no build id")
    ovr.write_text(head, encoding="utf-8-sig")

    # ---- M24 the manual review is recorded and survives a re-run ----
    modindex(root, "run", "--from", "overrides")
    sp = work / "spotcheck_sample.csv"
    rows = tsv(sp, ",")
    vcol = [c for c in rows[0] if c.startswith("reviewer_verdict")][0]
    for r in rows:
        r[vcol] = "CORRECT"
    with sp.open("w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)
    rc, out = modindex(root, "run", "--from", "render")
    res = json.loads((work / "spotcheck_result.json").read_text(encoding="utf-8"))
    kept = [r[vcol] for r in tsv(sp, ",")]
    check("M24", res["status"] == "PASSED" and kept and all(v == "CORRECT" for v in kept),
          "reviewer verdicts survive a re-run and the outcome is computed", res["summary"])
    val_md = (work / "appendix-module-index-validation.md").read_text(encoding="utf-8")
    md = (root / "utilities/module-index/appendix-module-index.md").read_text(encoding="utf-8")
    check("M24", "Outcome: PASSED" in val_md and "Manual spot-check:** PASSED" in md,
          "validation report and appendix both state the review outcome")

    # ---- M16 / M19 staleness ----
    edit_config(root, lambda d: d.__setitem__(
        "exclusions", [{"label": "t", "reason": "selftest", "names": ["ZXQ77_VARIANT"]}]))
    rc, out = modindex(root, "run", "--from", "units")
    check("M19", rc == 2 and "run --from graph" in out, "a changed exclusion makes graph stale")
    rc, out = modindex(root, "run", "--from", "graph")
    check("M16", "STALE INPUTS" not in out and rc in (0, 1),
          "the documented `run --from graph` after an exclusions change is accepted")
    edit_config(root, lambda d: d["naming"].__setitem__("custom_prefixes", ["X"]))
    rc, out = modindex(root, "run", "--from", "attribute")
    check("M19", rc == 2 and "STALE INPUTS" in out and "run --from scan" in out,
          "a changed naming.custom_prefixes makes the scan stale", out[-200:])
    edit_config(root, lambda d: d["naming"].pop("custom_prefixes"))
    modindex(root, "run")
    rc, out = modindex(root, "scan")
    rc, out = modindex(root, "run", "--from", "attribute")
    check("M19", rc == 2 and "STALE INPUTS" in out,
          "re-running `scan` alone makes a later mid-pipeline restart stale", out[-200:])

    # ---- M20 held-out source configured but missing ----
    edit_config(root, lambda d: d["validation"].__setitem__(
        "held_out", {"csv": "exports/missing.csv"}))
    rc, out = modindex(root, "run", "--from", "packages")
    g = gate(out, "package map agrees with a held-out source")
    check("M20", g[0] == "FAIL" and "CONFIGURED BUT UNUSABLE" in g[1] and "not found" in g[1],
          "a configured held-out file that is missing fails loudly", g[1])
    edit_config(root, lambda d: d["validation"].pop("held_out"))

    # ---- determinism ----
    snaps = []
    for seed in (1, 77):
        modindex(root, "run", seed=seed)
        snap = {}
        for f in sorted(work.glob("*")):
            if f.is_file() and f.suffix in (".tsv", ".csv", ".md", ".json") \
                    and f.name != "_stamps.json":
                snap[f.name] = f.read_bytes()
        snaps.append(snap)
    diff = [k for k in snaps[0] if snaps[0][k] != snaps[1].get(k)]
    check("M27", not diff and len(snaps[0]) > 20,
          "two runs under different hash seeds are byte-identical", str(diff))


def unit_checks():
    """Function-level behaviours that need no estate."""
    from modlib import config as C, layout as L, names as N, rules as R, scan as S, graph as G
    k = C.load_knowledge()
    cfg = C.Config(".", {"modules": {}, "naming": {"custom_namespaces": ["/ACME/"]}}, k)
    check("M18", L.package_of_folders("ZBASE", ("zfoo_sd", "zfoo_sd_orders"), "FULL") == "ZFOO_SD_ORDERS"
          and L.package_of_folders("ZBASE", ("zfoo_sd", "zfoo_sd_orders"), "PREFIX") == "ZFOO_SD_ORDERS",
          "nested sub-package folders resolve to the innermost package")
    check("M18", L.package_of_folders("ZBASE", ("sd", "orders"), "PREFIX") == "ZBASE_SD_ORDERS"
          and L.package_of_folders("ZABAP2XLSX", ("demos",), "PREFIX") == "ZABAP2XLSX_DEMOS",
          "PREFIX folders are still suffixes on the parent")
    check("M8", L.package_of_folders("", ("#acme#sales",), "PREFIX") == "/ACME/SALES",
          "a namespaced folder is a namespaced package")
    for name in ("ZMM_F4_VENDOR", "ZCL_F4_HELP", "ZCL_F4HELP", "ZCL_F1_HELP", "ZCL_MD5_HASH",
                 "ZCL_IP4_CHECK", "ZWM_RFID_SCAN", "ZSD_CO2_REPORT", "ZHR_PA1_UPLOAD",
                 "ZFI_CS1_TOOL", "ZSD_CO2E_REPORT"):
        check("M5", R.wrapper_hits(cfg, name) == [], f"no wrapper hit for {name}",
              str(R.wrapper_hits(cfg, name)))
    for name, mod in (("ZVA01_ZXYZ", "SD"), ("ZME21N_ZAB_CD", "MM"), ("ZF_07XX", "FI"),
                      ("YXXX_F110DSCHECK", "FI"), ("ZME2N_X", "MM"), ("ZFBL1N_LIST", "FI"),
                      ("ZKSB1_X", "CO"), ("ZIH09", "PM"), ("ZXX_BW_0FI_GL_4", "FI"),
                      ("ZXX_RFKORD2_FORM", "FI"), ("ZXX_RFFOUS_COPY", "FI")):
        hits = R.wrapper_hits(cfg, name)
        check("M5", bool(hits) and hits[0][0] == mod, f"wrapper {name} still resolves to {mod}",
              str(hits))
    check("M5", R.wrapper_hits(cfg, "RFDUZI00")[:1] == [("FI", "std-wrapper:RFDUZI00->RFDUZI00")]
          and R.wrapper_hits(cfg, "MD04")[0][0] == "PP",
          "standard names (an entry transaction, a report) are taken as they are")
    for fm in ("MESSAGE_TEXT_BUILD", "MESSAGES_INITIALIZE", "VALUE_REQUEST", "KEY_CHECK",
               "PUBLISH_X", "POPUP_TO_CONFIRM", "IP_ADDRESS_GET"):
        check("M13", R.std_call_module(cfg, fm) is None, f"utility call {fm} names no module")
    for fm, mod in (("ME21N", "MM"), ("VA01", "SD"), ("MIGO", "MM"), ("FBL3N", "FI"),
                    ("HR_READ_INFOTYPE", "HR"), ("BAPI_SALESORDER_CREATEFROMDAT2", "SD"),
                    ("ME_READ_HISTORY", "MM"), ("KSB1", "CO"), ("CKML_F_GET", "CO"),
                    ("FBV2", "FI"), ("MEPO", "MM"), ("IP41", "PM"), ("VFX3", "SD"),
                    ("MRM_PARKED_INVOICE_POST", "MM")):
        check("M13", R.std_call_module(cfg, fm) == mod, f"call {fm} still resolves to {mod}",
              str(R.std_call_module(cfg, fm)))
    check("M13", R.std_call_module(cfg, "MEPO_X", loose=True) == "MM"
          and R.std_call_module(cfg, "MEPO_X") is None,
          "an enhancement anchor keeps the loose prefix match")
    tech = C.Config(".", {"modules": {"buckets": {"X_T": {}}, "technical_bucket": "X_T"},
                          "naming": {"custom_namespaces": ["/ACME/"]}}, k)
    check("R3", R.std_anchor_hits(tech, "/IWWRK/ES_WF_X") == []
          and R.std_anchor_hits(tech, "/IWPGW/ES_TGW_X") == []
          and [m for m, _e in R.wrapper_hits(tech, "/IWPGW/ES_TGW_X")] == ["X_T"]
          and R.std_call_module(tech, "/IWBEP/CX_MGW_BUSI_EXCEPTION") is None,
          "a namespaced anchor is resolved by the wrapper table, not by the 'IW' call prefix",
          str(R.std_anchor_hits(tech, "/IWWRK/ES_WF_X")))
    check("M9", S.decode_tstcp("\\CLASS=ZCL_X\\METHOD=RUN") == [("TCODE_CLASS", "ZCL_X", "CLAS")]
          and S.decode_tstcp("/NOS_APPLICATION CLASS=ZCL_X;METHOD=RUN;") == [("TCODE_CLASS", "ZCL_X", "CLAS")]
          and S.decode_tstcp("\\PROGRAM=ZP\\CLASS=LCL_A\\METHOD=RUN") == [("TCODE_PGM", "ZP", "PROG")],
          "both OO-transaction spellings decode to the class (or the program of a local class)")
    check("M9", S.decode_tstcp("/*SM30 VIEWNAME= ZFOO;UPDATE=X;")[1] == ("PARAM_MAINTAINS", "ZFOO", "TABL"),
          "parameter transactions decode as before")
    check("M8", N.is_custom("/ACME/CL_ORDER") and not N.is_custom("/IWFND/CL_X")
          and N.is_custom("/OTHER/ZFOO") and N.ParsedName("f", "#acme#cl_x", "clas", "", "abap").object_name == "/ACME/CL_X",
          "custom-ness follows the configured namespaces")
    check("M8", S.STATIC_CALL_RX.findall("/acme/cl_order=>run( ).") == ["/acme/cl_order"]
          and G.is_self_ref("/ACME/FG", "/ACME/LFGTOP") and not G.is_self_ref("ZFOO", "LZFOO_BAR"),
          "namespaced static calls and function-group includes are recognised")
    check("M8", R.name_tokens(cfg, "/ACME/SD_ORDER")[:1] == [("SD", "name:/ACME/SD_*")],
          "name tokens are read in a namespaced name", str(R.name_tokens(cfg, "/ACME/SD_ORDER")))
    att = R.Attribution(cfg)
    att.add_many([("PM", "a"), ("MM", "a")], R.STRONG, "R9", owner_first=True)
    att.add("MM", R.STRONG, "R5", "b")
    check("M15", att.primary_module == "PM", "the listed owner outranks a stakeholder with more rules")
    check("M27", S.strip_comments("a = 'x \"y\"'. SELECT 1. \" note") == "a = 'x \"y\"'. SELECT 1. ",
          "comment stripping respects literals")
    check("M22", "MAINT" not in cfg.token_map and "MAINTENANCE" not in cfg.text_keywords.get("PM", []),
          "the shipped defaults do not read MAINT / MAINTENANCE as Plant Maintenance")
    check("M23", "X_TECH" not in cfg.std_tables and "@TECHNICAL" not in cfg.std_tables,
          "job/spool tables name no module when the site has no technical bucket")


def doc_checks():
    import modlib
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    front = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", skill, re.S)
    front = front.group(1) if front else ""
    fm = re.search(r'^\s+version:\s*"?([^"\s]+)"?\s*$', front, re.M)
    check("M26", bool(fm) and fm.group(1) == modlib.__version__,
          "SKILL.md metadata.version equals modlib.__version__")
    desc = re.search(r"^description:\s*(.*)$", front, re.M)
    check("M26", bool(desc) and len(desc.group(1)) <= 1024
          and "<" not in desc.group(1) and ">" not in desc.group(1),
          "frontmatter description is at most 1,024 characters and has no angle brackets "
          f"({len(desc.group(1)) if desc else '?'})")
    keys = {ln.split(":", 1)[0].strip() for ln in front.splitlines()
            if ln and not ln[0].isspace() and ":" in ln}
    allowed = {"name", "description", "license", "allowed-tools", "metadata", "compatibility"}
    check("M26", bool(keys) and keys <= allowed,
          "SKILL.md frontmatter uses only the keys a skill upload accepts",
          str(sorted(keys - allowed)))
    traps = (SKILL / "references" / "traps.md").read_text(encoding="utf-8")
    ids = set(re.findall(r"^(?:\*\*|### )(\d+[a-z]?)\. ", traps, re.M))
    want = {str(i) for i in range(1, 43)}
    check("M25", "## Index" in traps and want <= ids,
          "traps.md has an index and still holds traps 1-42", str(sorted(want - ids)))
    deliv = (SKILL / "references" / "deliverable.md").read_text(encoding="utf-8")
    check("M21", all(s in deliv for s in ("**Dashboard**", "**Objects**", "**Build**")),
          "deliverable.md lists the sheets the workbook really has")
    named = set(re.findall(r"\b((?:references|scripts|examples)/[\w./-]+\.(?:md|py|json))", skill))
    hits = sorted(p for p in named if not (SKILL / p).exists())
    check("M23", bool(named) and not hits, "every file SKILL.md points at exists", str(hits))
    check("M16", "run --from graph         # exclusions changed" in skill
          and "--from units         # exclusions" not in skill,
          "SKILL.md documents the restart point the tool accepts after an exclusions change")


def main():
    global VERBOSE
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    VERBOSE = args.verbose
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="modindex-selftest-"))
    try:
        root = tmp / "estate"
        build_estate(root)
        print(f"selftest: estate of {sum(1 for p in root.rglob('*') if p.is_file())} files")
        for name, fn in (("unit checks", unit_checks), ("pipeline scenario", lambda: scenario(root)),
                         ("document checks", doc_checks)):
            print(f"-- {name}")
            try:
                fn()
            except Exception as exc:                      # a crash is a failed check
                check("CRASH", False, f"{name} raised {type(exc).__name__}: {exc}")
                if VERBOSE:
                    import traceback
                    traceback.print_exc()
    finally:
        if args.keep:
            print(f"kept: {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _i, ok, _t in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\nselftest: {passed} passed, {failed} failed, {len(RESULTS)} checks")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
