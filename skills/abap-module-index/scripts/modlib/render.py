"""
render.py -- the deliverable.

  <prefix>.xlsx   the master workbook: index, members, evidence, unattached, open
                  decisions, legend, coverage
  <prefix>.csv    sheet 1 as utf-8-sig, so Excel opens non-Latin text correctly
  <prefix>.md     the narrative appendix

Also writes module_matrix.baseline.tsv -- the immutable snapshot that the override
ingest diffs a returned workbook against.

Discipline that matters more than it looks: NOTHING in the legend or the narrative is
written as a literal number. Every count is computed here from the pipeline's own
stats files. A report that hardcodes "N export zips / N files / N-of-N" goes stale the
moment a package is added -- in a document whose entire value is that a consultant can
trust it.
"""

import collections
import csv
import datetime
import hashlib
import json
import shutil

from . import __version__

csv.field_size_limit(10_000_000)


def _read_tsv(path):
    with path.open(encoding="utf-8", newline="") as fh:
        r = csv.DictReader(fh, delimiter="\t")
        return list(r), list(r.fieldnames)


def _stats(cfg):
    p = cfg.work("package_map_stats.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _discovery(cfg):
    p = cfg.work("discovery.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _universe(cfg):
    """Every object that exists in the tree -- the set the coverage identity closes on.

    Unit closures also reach names that are NOT here (code calling packages that were
    never exported), so member lists are wider than this set and must be intersected
    with it before counting, or the identity overshoots by exactly the dangling count.
    """
    p = cfg.work("object_signals.tsv")
    if not p.exists():
        return set()
    with p.open(encoding="utf-8", newline="") as fh:
        return {r["object_name"] for r in csv.DictReader(fh, delimiter="\t")}


def _pkg_signal(cfg, st):
    """(objects in packages that imply a module, an explanatory note).

    A package every object shares -- a default customer package, a generic team
    package -- is a package with no module signal. It still gives the object a home,
    but rule R1 cannot fire from it, and the deliverable has to say so rather than let
    a reader assume the strongest rule was available everywhere.
    """
    pkgs = st.get("packages") or {}
    signal = sum(n for p, n in pkgs.items() if cfg.package_modules.get(p))
    silent = sorted((p for p, n in pkgs.items()
                     if p in cfg.package_modules and not cfg.package_modules[p]),
                    key=lambda p: -pkgs[p])
    note = ("every mapped package implies at least one module" if not silent else
            "no module signal from " + ", ".join(silent[:3])
            + " -- these are generic/default packages, so rule R1 (home "
              "package) cannot fire for their objects")
    return signal, note


def _dangling(cfg):
    p = cfg.work("dangling_refs.tsv")
    if not p.exists():
        return 0
    return max(0, sum(1 for _ in p.open(encoding="utf-8")) - 1)


def build_id_of(path):
    """Id of one build, derived from the matrix it renders.

    The same matrix always gets the same id, so re-rendering unchanged results does
    not multiply baselines and the deliverable stays reproducible. The workbook carries
    it on its 'Build' sheet; `overrides --ingest` uses it to find the snapshot that
    workbook was rendered from."""
    return "B" + hashlib.sha1(path.read_bytes()).hexdigest()[:12].upper()


TSTCP_EDGES = ("TCODE_CLASS",
               "PARAM_REPORT", "PARAM_CALLS_TCODE", "PARAM_MAINTAINS", "PARAM_VARIANT",
               "PARAM_VARIANT_OF", "VARIANT_OF_PROG", "VARIANT_OF_TCODE", "CALL_TCODE")


def _tcode_facts(cfg, rows):
    """T-Code resolution, and where the module token actually lives (rule R2)."""
    from . import rules as R
    trans = [r for r in rows if r.get("root_type") == "TRAN"]
    names = {r["root_object"] for r in trans}
    with_prog = [r for r in trans if (r.get("entry_program") or "").strip()]

    by_type = collections.defaultdict(set)
    p = cfg.work("edges.csv")
    if p.exists():
        with p.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("source_object") in names:
                    by_type[row.get("edge_type")].add(row["source_object"])
    direct = by_type.get("TCODE_PGM", set())
    param = set().union(*(by_type.get(t, set()) for t in TSTCP_EDGES))
    return {
        "total": len(trans),
        "resolved": len(direct | param),
        "unresolved": len(names - (direct | param)),
        "pgmna": len(direct),
        "tstcp": len(param - direct),
        "token_in_program": sum(1 for r in with_prog
                                if R.name_tokens(cfg,
                                                 (r.get("entry_program") or "").strip())),
        "token_in_tcode": sum(1 for r in trans
                              if R.name_tokens(cfg, r["root_object"])),
        "parameterised": sum(1 for r in rows
                             if "parameterised" in (r.get("role") or "")),
    }


def run(cfg, verbose=True):
    src = cfg.work("module_matrix.final.tsv")
    if not src.exists():
        src = cfg.work("module_matrix.tsv")
        print(f"NOTE: no overrides applied yet, rendering {src.name}")
    rows, cols = _read_tsv(src)
    members, _ = _read_tsv(cfg.work("unit_members.tsv"))
    attribution, _ = _read_tsv(cfg.work("module_attribution.tsv"))
    unattached, _ = _read_tsv(cfg.work("unattached.tsv"))
    coverage, _ = _read_tsv(cfg.work("coverage_by_object.tsv")) \
        if cfg.work("coverage_by_object.tsv").exists() else ([], [])
    proposals, _ = _read_tsv(cfg.work("proposals.tsv")) \
        if cfg.work("proposals.tsv").exists() else ([], [])

    from . import overrides as OV
    from . import validate as VAL

    # One snapshot per build, kept. `module_matrix.baseline.tsv` (the latest) stays
    # for anything that still reads it, but ingest does not diff against "latest":
    # a workbook is compared with the build it came from.
    build_id = build_id_of(src)
    shutil.copyfile(src, cfg.work("module_matrix.baseline.tsv"))
    shutil.copyfile(src, OV.baseline_dir(cfg) / f"{build_id}.tsv")
    cfg.work("build.json").write_text(
        json.dumps({"build_id": build_id, "skill_version": __version__,
                    "units": len(rows)}, indent=2), encoding="utf-8")

    # Units a reviewer excluded by override: off sheet 1, listed as excluded by
    # decision, and marked on the Objects sheet -- never simply gone.
    excluded_units = OV.load_excluded(cfg)
    excl_by_root = {}
    for e in excluded_units:
        why = ("excluded by reviewer override"
               + (f" ({e.get('reviewer') or 'unknown'}"
                  + (f", {e['review_date']}" if e.get("review_date") else "") + ")")
               + (f": {e['reason']}" if e.get("reason") else ""))
        excl_by_root[e["root_object"]] = why
        unattached.append({"object_name": e["root_object"],
                           "object_type": e.get("root_type", ""),
                           "package": e.get("package", ""), "reason": why})
    excl_ids = {e.get("unit_id", "") for e in excluded_units}
    for c in coverage:
        if c.get("object_name") in excl_by_root:
            c["how"], c["note"] = "excluded", excl_by_root[c["object_name"]]
            c["modules"] = c["confidence"] = ""
        elif excl_ids and set((c.get("unit_ids") or "").split(";")) <= excl_ids \
                and (c.get("how") or "") == "unit-member":
            c["note"] = ((c.get("note") or "") + "; " if c.get("note") else "") \
                + "its unit was excluded by reviewer override"

    unrecognised, _ = _read_tsv(cfg.work("unrecognised_objects.tsv")) \
        if cfg.work("unrecognised_objects.tsv").exists() else ([], [])
    spot = VAL.spot_outcome_for(cfg, rows)
    extra = {"build_id": build_id, "unrecognised": unrecognised, "spot": spot}

    csv_path = cfg.out(".csv")
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(cols)
        for row in rows:
            w.writerow([row.get(c, "") for c in cols])

    xlsx = write_xlsx(cfg, rows, cols, members, attribution, unattached, proposals,
                      coverage, extra)
    md = write_md(cfg, rows, unattached, members, extra)
    mirror(cfg, [xlsx, csv_path, md])
    if verbose:
        print(f"wrote {cfg.rel(csv_path)}")
        print(f"build {build_id}  (baseline kept as baselines/{build_id}.tsv)")
    return {"units": len(rows), "xlsx": str(xlsx), "build_id": build_id}


def mirror(cfg, paths):
    for target in cfg.mirrors:
        target.mkdir(parents=True, exist_ok=True)
        for src in paths:
            dst = target / src.name
            if dst.resolve() == src.resolve():
                continue
            shutil.copyfile(src, dst)
        print(f"mirrored the deliverable to {cfg.rel(target)}")


# --- workbook -------------------------------------------------------------------------
def write_xlsx(cfg, rows, cols, members, attribution, unattached, proposals,
               coverage=(), extra=None):
    extra = extra or {}
    build_id = extra.get("build_id", "")
    try:
        import openpyxl
    except ImportError as exc:
        raise SystemExit("the workbook needs openpyxl: pip install openpyxl. The csv "
                         "and md are not written either; re-run `run --from render` "
                         "once it is installed.") from exc
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    bold = Font(bold=True)
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    hdr_font = Font(bold=True, color="FFFFFF")
    tick_fill = PatternFill("solid", fgColor="D9E2F3")
    core_fill = PatternFill("solid", fgColor="2E5496")
    bucket_fill = PatternFill("solid", fgColor="7F7F7F")
    center = Alignment(horizontal="center")

    ws = wb.active
    ws.title = "Module Index"
    ws.append([cfg.short_headers.get(c, c) for c in cols])
    for row in rows:
        ws.append([row.get(c, "") for c in cols])
    for j, c in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=j)
        cell.font = hdr_font
        cell.fill = core_fill if c in cfg.core else (
            bucket_fill if c in cfg.buckets else hdr_fill)
        cell.alignment = center
    widths = {"unit_id": 8, "root_object": 38, "root_type": 10, "role": 34,
              "description_primary": 40, "description_secondary": 34, "package": 20,
              "entry_program": 32, "member_count": 8, "member_types": 22,
              "loc_total": 9, "inbound_refs": 12, "module_count": 7,
              "primary_module": 12, "confidence": 11, "rules_fired": 16,
              "evidence": 70, "proposed_modules": 18, "notes": 34,
              "override_applied": 16, "members": 70, "CROSS": 7, "UNCLASSIFIED": 8}
    for j, c in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(j)].width = widths.get(
            c, 5 if c in cfg.all_modules else 14)
    tick_idx = [j for j, c in enumerate(cols, start=1) if c in cfg.all_modules]
    for i in range(2, len(rows) + 2):
        for j in tick_idx:
            cell = ws.cell(row=i, column=j)
            cell.alignment = center
            if cell.value == "X":
                cell.fill = tick_fill
                cell.font = bold
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(rows) + 1}"

    _sheet(wb, "Unit Members", members, hdr_fill, hdr_font,
           {"unit_id": 8, "root_object": 38, "member": 44, "type": 8, "hop": 6,
            "parent": 40, "edge_type": 20})
    _sheet(wb, "Evidence", attribution, hdr_fill, hdr_font,
           {"unit_id": 8, "root_object": 38, "module": 12, "authority": 15,
            "rules_for_this_module": 22, "rules_for_the_unit": 22, "evidence": 90})
    _sheet(wb, "Unattached", unattached, hdr_fill, hdr_font,
           {"object_name": 44, "object_type": 12, "package": 20, "reason": 52})
    # Sheet 1 answers "which of these units is mine". This sheet answers the other
    # question, the one an owner asks: "is every object in my estate accounted for" --
    # one row per scanned object, how it reached a module, and on what evidence. An
    # object that reached none says so here, with the reason, instead of sitting in
    # Unattached under a line that claims it was covered via a consumer it does not
    # have.
    if coverage:
        _sheet(wb, "Objects", coverage, hdr_fill, hdr_font,
               {"object_name": 40, "object_type": 10, "package": 16, "text": 44,
                "how": 15, "modules": 26, "confidence": 11, "rules_fired": 16,
                "evidence": 74, "unit_ids": 14, "consumers": 11, "note": 52})
    if proposals:
        _sheet(wb, "Open Decisions", proposals, hdr_fill, hdr_font,
               {"unit_id": 8, "root_object": 38, "role": 30, "proposed_module": 16,
                "authority": 15, "rule": 8, "evidence": 80})

    # Objects whose file type the knowledge base does not model: not in the index, so
    # they are listed here rather than left to be discovered missing.
    if extra.get("unrecognised"):
        _sheet(wb, "Not Indexed", extra["unrecognised"], hdr_fill, hdr_font,
               {"object_name": 44, "object_type": 12, "files": 8, "example_path": 70})

    write_dashboard(cfg, wb, rows, coverage)

    ws = wb.create_sheet("Legend")
    for line in legend_lines(cfg, rows, unattached, proposals, extra):
        ws.append(line)
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 100
    for cell in ws["A"]:
        cell.font = bold
        cell.alignment = Alignment(vertical="top")
    for cell in ws["B"]:
        cell.alignment = Alignment(vertical="top", wrap_text=True)

    ws = wb.create_sheet("Coverage")
    for line in coverage_lines(cfg, rows, unattached, members, extra):
        ws.append(line)
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 62
    for cell in ws["A"]:
        cell.font = bold

    # The build this workbook was rendered from. `overrides --ingest` reads it to find
    # the matching baseline; without it a returned workbook cannot be ingested safely.
    ws = wb.create_sheet("Build")
    for line in (["build_id", build_id], ["skill_version", __version__],
                 ["units", len(rows)],
                 ["note", "Identifies the snapshot this workbook was rendered from. "
                          "The correction round-trip needs it to tell your edits from "
                          "later rule changes -- please leave this sheet as it is."]):
        ws.append(line)
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 100
    wb.properties.keywords = f"modindex-build:{build_id}"

    out = cfg.out(".xlsx")
    try:
        wb.save(out)
    except PermissionError as exc:
        # Excel holds an exclusive lock on an open workbook, and a synced drive
        # (a cloud-sync client) holds one briefly mid-upload. Either way the raw
        # traceback points at zipfile and reads like a bug in the tool.
        raise SystemExit(
            f"cannot write {cfg.rel(out)}: {exc.strerror}. "
            f"The workbook is open in Excel, or the drive is mid-sync. Close it and "
            f"re-run `run --from render` -- nothing before this step needs redoing."
        ) from exc
    print(f"wrote {cfg.rel(out)}  ({len(rows)} units, {len(members)} member rows, "
          f"{len(attribution)} evidence rows, {len(unattached)} unattached, "
          f"{len(proposals)} open decisions)")
    return out


# --- dashboard ------------------------------------------------------------------------
# Every figure is computed from the same rows the other sheets show -- never typed in --
# so the dashboard cannot drift from the workbook it sits in. Charts follow one rule set:
# a magnitude is a single-series bar in one hue (no legend: one series), sorted top-down
# with its value at the bar end; a two-way count is a matrix with a one-hue sequential
# scale. Each chart sits beside the table it is drawn from, which is its table view.
_INK, _INK2, _RULE = "191919", "666666", "D9D9D9"
_SERIES = "257DE0"                          # categorical slot 1 (validated default)
_SEQ_LO, _SEQ_HI = "FFFFFF", "2370CD"       # sequential blue: surface -> step 500
_HOW_LABELS = {
    "unit-root": "Root of a unit (own row)",
    "unit-member": "Folded into a unit",
    "own-evidence": "Own evidence",
    "via-consumer": "Inherited from its consumer",
    "via-definition": "Inherited from its definition",
    "via-reference": "Inherited by reference",
    "via-children": "Inherited from its children",
    "ruled-out": "Only answer is a ruled-out module",
    "excluded": "Excluded by recorded decision",
    "GAP": "UNACCOUNTED",
}


def _caller_of(role):
    """Group a unit role by what starts it. Order matters: specific before general."""
    r = role.lower()
    if "table maintenance" in r:
        return "Table maintenance (SM30)"
    if "sap query" in r:
        return "SAP Query"
    if "background job" in r:
        return "Background jobs"
    if "test / stub" in r or "empty function group" in r:
        return "Tests, stubs and empty shells"
    if "no entry point" in r:
        return "No caller found in this export (SE38 / job / unused)"
    if "correspondence" in r:
        return "Output forms (print programs, output control)"
    if any(k in r for k in ("badi", "enhancement", "smod", "bte ", "bte implementation",
                            "infotype", "workflow", "search-help exit", "exit",
                            "payment medium")):
        return "SAP framework (BAdI, BTE, exits, infotype, workflow, F110)"
    if any(k in r for k in ("cds", "rap ", "rap query", "odata", "icf", "rest",
                            "sicf", "bsp", "service")):
        return "Fiori / OData / CDS / ICF integration"
    if "adobe" in r or "form" in r or "smart" in r:
        return "Output forms (print programs, output control)"
    if "t-code" in r or "dialog module" in r or "transaction" in r:
        return "Users, via a T-Code"
    return "Other"


def write_dashboard(cfg, wb, rows, coverage):
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.formatting.rule import ColorScaleRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    ws = wb.create_sheet("Dashboard", 0)
    wb.active = 0
    ws.sheet_view.showGridLines = False
    for col, w in {"A": 2, "B": 56, "C": 14, "D": 14, "E": 14, "F": 12, "G": 12,
                   "H": 3}.items():
        ws.column_dimensions[col].width = w
    for col in "IJKLMNOPQR":
        ws.column_dimensions[col].width = 11

    ink, ink2 = Font(color=_INK), Font(color=_INK2, size=9)
    head = Font(color=_INK, bold=True)
    rule = Border(bottom=Side(style="thin", color=_RULE))
    right = Alignment(horizontal="right")
    label = lambda m: cfg.short_headers.get(m, m)  # noqa: E731

    n = len(rows) or 1
    st = {}
    p = cfg.work("residual.json")
    if p.exists():
        st = json.loads(p.read_text(encoding="utf-8"))
    ticked = sum(1 for r in rows if r.get("module_count") not in ("", "0"))
    conf = collections.Counter(r.get("confidence") or "NONE" for r in rows)
    multi = sum(1 for r in rows if int(r.get("module_count") or 0) >= 2)

    # --- title and stat tiles ------------------------------------------------------
    ws["B2"] = f"Module Index - {cfg.project}"
    ws["B2"].font = Font(color=_INK, bold=True, size=16)
    ws["B3"] = (f"Generated {datetime.date.today().isoformat()} from the build's own "
                "outputs. Units = entry points with their nesting folded in.")
    ws["B3"].font = ink2
    tiles = [
        (len(rows), "units (rows)", "0"),
        (st.get("objects", len(rows)), "objects scanned", "#,##0"),
        (st.get("in_scope", ""), "objects in scope", "#,##0"),
        (st.get("excluded", 0), "excluded by decision", "#,##0"),
        (ticked / n, "units with a module tick", "0.0%"),
        (conf.get("HIGH", 0) / n, "units at HIGH confidence", "0.0%"),
        (multi / n, "multi-module units", "0.0%"),
    ]
    for i, (val, text, fmt) in enumerate(tiles):
        col = 9 + i                                   # I..O
        c = ws.cell(row=2, column=col, value=val)
        c.font = Font(color=_INK, bold=True, size=18)
        c.number_format = fmt
        c.alignment = Alignment(horizontal="center")
        t = ws.cell(row=3, column=col, value=text)
        t.font = ink2
        t.alignment = Alignment(horizontal="center", wrap_text=True)
    ws.row_dimensions[2].height = 30
    ws.row_dimensions[3].height = 26

    # --- helpers -------------------------------------------------------------------
    def table(r0, title, header, body, fmts=None, note=None):
        ws.cell(row=r0, column=2, value=title).font = Font(color=_INK, bold=True,
                                                            size=12)
        if note:
            ws.cell(row=r0 + 1, column=2, value=note).font = ink2
        hr = r0 + 2
        for j, h in enumerate(header):
            c = ws.cell(row=hr, column=2 + j, value=h)
            c.font, c.border = head, rule
            if j:
                c.alignment = right
        for i, vals in enumerate(body, start=1):
            for j, v in enumerate(vals):
                c = ws.cell(row=hr + i, column=2 + j, value=v)
                c.font = ink
                if j:
                    c.alignment = right
                if fmts and j < len(fmts) and fmts[j]:
                    c.number_format = fmts[j]
        return hr, hr + len(body)                      # header row, last data row

    def bars(hr, last, title, anchor_row, val_col=3, height_rows=None):
        if last <= hr:
            return
        ch = BarChart()
        ch.type = "bar"                                # horizontal: long labels read
        ch.style = 2
        ch.title = None
        ch.legend = None                               # one series -> no legend
        ch.gapWidth = 60
        ch.add_data(Reference(ws, min_col=val_col, min_row=hr, max_row=last),
                    titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=2, min_row=hr + 1, max_row=last))
        s = ch.series[0]
        s.graphicalProperties.solidFill = _SERIES
        s.graphicalProperties.line.noFill = True
        # The value alone, at the bar end: Excel's default label repeats series and
        # category names and a legend key, which turns every bar into a sentence.
        ch.dataLabels = DataLabelList()
        ch.dataLabels.showVal = True
        for attr in ("showSerName", "showCatName", "showLegendKey", "showPercent",
                     "showLeaderLines"):
            setattr(ch.dataLabels, attr, False)
        ch.dataLabels.position = "outEnd"
        ch.x_axis.scaling.orientation = "maxMin"       # keep the table's top-down order
        ch.x_axis.delete = False
        ch.y_axis.delete = True                        # values are labelled on the bars
        ch.y_axis.majorGridlines = None
        vals = [ws.cell(row=i, column=val_col).value or 0 for i in range(hr + 1,
                                                                         last + 1)]
        top = max(vals) if vals else 0
        if top:
            ch.y_axis.scaling.min = 0
            ch.y_axis.scaling.max = top * 1.18         # headroom for the end label
        k = last - hr
        ch.height = max(4.0, 0.62 * k + 1.6)
        ch.width = 15.5
        ws.add_chart(ch, f"I{anchor_row}")
        return ch.height

    def after(r0, last, chart_cm=0.0):
        # Next section starts below BOTH the table and the chart beside it. Rows are
        # 15pt = 0.53 cm; the chart is anchored at r0.
        chart_rows = int(chart_cm / 0.53) + 1 if chart_cm else 0
        return max(last, r0 + chart_rows) + 3

    r = 6

    # --- 1. units per module ---------------------------------------------------------
    per_mod = []
    for m in cfg.all_modules:
        t = sum(1 for x in rows if x.get(m) == "X")
        pr = sum(1 for x in rows if x.get("primary_module") == m)
        if t or m in cfg.core:
            per_mod.append((label(m), t, pr, t / n))
    per_mod.sort(key=lambda x: -x[1])
    hr, last = table(r, "Units per module",
                     ["Module", "Units ticked", "Primary owner", "Share of units"],
                     per_mod, [None, "0", "0", "0.0%"],
                     "A tick = the module has a stake; a unit may tick more than one. "
                     "Primary owner = single best guess.")
    r = after(r, last, bars(hr, last, "Units ticked", r))

    # --- 2. confidence ---------------------------------------------------------------
    order = ["HIGH", "MEDIUM", "LOW", "NONE"]
    body = [(k, conf.get(k, 0), conf.get(k, 0) / n) for k in order if conf.get(k)]
    hr, last = table(r, "Confidence of the attribution",
                     ["Confidence", "Units", "Share"], body, [None, "0", "0.0%"],
                     "HIGH = an authoritative signal (incl. a rule confirmed by the data "
                     "the code reads/writes); MEDIUM = naming/anchor; LOW = weak only.")
    r = after(r, last, bars(hr, last, "Units", r))

    # --- 3. module x confidence matrix -----------------------------------------------
    mods = [m for m in cfg.all_modules
            if any(x.get("primary_module") == m for x in rows)]
    body = []
    for m in mods:
        sub = [x for x in rows if x.get("primary_module") == m]
        cc = collections.Counter(x.get("confidence") or "NONE" for x in sub)
        body.append([label(m)] + [cc.get(k, 0) for k in order] + [len(sub)])
    hr, last = table(r, "Primary module x confidence",
                     ["Primary module"] + order + ["Total"], body,
                     [None] + ["0"] * 5,
                     "Where each module's rows are solid and where they need review.")
    if last > hr:
        ws.conditional_formatting.add(
            f"C{hr + 1}:F{last}",
            ColorScaleRule(start_type="num", start_value=0, start_color=_SEQ_LO,
                           end_type="max", end_color=_SEQ_HI))
    r = last + 3

    # --- 3b. who calls it ------------------------------------------------------------
    # A role says what a unit IS; this says what STARTS it -- the question behind
    # "is this dead code?". Code SAP calls through configuration (a BAdI, a BTE, the
    # infotype framework, workflow, SM30) is live even though nothing in the repository
    # calls it; only the last group has no known caller.
    callers = collections.Counter(_caller_of(x.get("role") or "") for x in rows)
    body = [(k, v, v / n) for k, v in callers.most_common()]
    hr, last = table(r, "Who calls it (what starts each unit)",
                     ["Caller", "Units", "Share"], body, [None, "0", "0.0%"],
                     "SAP-framework code is live even though no program calls it; "
                     "only 'No caller found' has no known caller.")
    r = after(r, last, bars(hr, last, "Units", r))

    # --- 4. units per role -----------------------------------------------------------
    # Every role, no "Other" bucket: the small roles (a search-help exit, a workflow
    # rule, an empty shell) are exactly the ones a reader is looking for.
    roles = collections.Counter(x.get("role") or "?" for x in rows).most_common()
    hr, last = table(r, "Units per role (entry-point kind)", ["Role", "Units"],
                     roles, [None, "0"])
    r = after(r, last, bars(hr, last, "Units", r))

    # --- 5. how every object is accounted for ----------------------------------------
    if coverage:
        hows = collections.Counter(c.get("how") or "GAP" for c in coverage)
        tot = sum(hows.values()) or 1
        body = [(_HOW_LABELS.get(h, h), k, k / tot) for h, k in hows.most_common()]
        hr, last = table(r, "How every scanned object is accounted for",
                         ["How", "Objects", "Share"], body, [None, "#,##0", "0.0%"],
                         "One row per object on the 'Objects' sheet. UNACCOUNTED must "
                         "be zero.")
        r = after(r, last, bars(hr, last, "Objects", r))

        # --- 6. in-scope objects by type ---------------------------------------------
        types = collections.Counter()
        types_t = collections.Counter()
        for c in coverage:
            if (c.get("how") or "") == "excluded":
                continue
            types[c.get("object_type")] += 1
            if c.get("modules"):
                types_t[c.get("object_type")] += 1
        body = [(t, k, types_t[t] / k if k else 0) for t, k in types.most_common(15)]
        hr, last = table(r, "In-scope objects by type (top 15)",
                         ["Object type", "Objects", "With a tick"], body,
                         [None, "#,##0", "0.0%"])
        r = last + 3

        # --- 7. objects per module (object level) -------------------------------------
        om = collections.Counter()
        for c in coverage:
            for m in (c.get("modules") or "").split(";"):
                if m:
                    om[m] += 1
        body = sorted(((label(m), k) for m, k in om.items()), key=lambda x: -x[1])
        hr, last = table(r, "Objects per module (every object, not just roots)",
                         ["Module", "Objects"], body, [None, "#,##0"])
        r = after(r, last, bars(hr, last, "Objects", r))

        # --- 8. exclusions ------------------------------------------------------------
        ex = collections.Counter(c.get("note") or "" for c in coverage
                                 if (c.get("how") or "") == "excluded")
        if ex:
            # Reasons are sentences: the text spans B:F, the count sits in G.
            ws.cell(row=r, column=2, value="Excluded by decision").font = Font(
                color=_INK, bold=True, size=12)
            hr = r + 2
            for col, h in ((2, "Reason"), (7, "Objects")):
                c = ws.cell(row=hr, column=col, value=h)
                c.font, c.border = head, rule
            ws.cell(row=hr, column=7).alignment = right
            for i, (k, v) in enumerate(ex.most_common(), start=hr + 1):
                c = ws.cell(row=i, column=2, value=k.replace("excluded: ", ""))
                c.font = ink
                c.alignment = Alignment(wrap_text=True, vertical="top")
                ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=6)
                c = ws.cell(row=i, column=7, value=v)
                c.font, c.number_format = ink, "#,##0"
                c.alignment = Alignment(horizontal="right", vertical="top")
                ws.row_dimensions[i].height = max(15, 15 * (len(k) // 80 + 1))
            r = hr + len(ex) + 3
    return ws


def _sheet(wb, title, rows, hdr_fill, hdr_font, widths):
    from openpyxl.utils import get_column_letter
    ws = wb.create_sheet(title)
    if not rows:
        ws.append(["(none)"])
        return ws
    cols = list(rows[0].keys())
    ws.append(cols)
    for row in rows:
        ws.append([row.get(c, "") for c in cols])
    for j, c in enumerate(cols, start=1):
        ws.cell(row=1, column=j).fill = hdr_fill
        ws.cell(row=1, column=j).font = hdr_font
        ws.column_dimensions[get_column_letter(j)].width = widths.get(c, 18)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(rows) + 1}"
    return ws


def _scan_stats(cfg):
    p = cfg.work("scan_stats.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _held_note(st, held):
    """One phrase on the state of the held-out validation of rule R1."""
    if held:
        return (f"Validated against a held-out source: {held.get('agree')}/"
                f"{held.get('total')} = {held.get('rate', 0):.0f}% agreement.")
    if st.get("held_out_problem"):
        return ("NOT validated in this run -- a held-out source is configured but "
                f"unusable ({st['held_out_problem']}).")
    return ("NOT independently validated in this run -- no held-out source was "
            "configured.")


def legend_lines(cfg, rows, unattached, proposals, extra=None):
    extra = extra or {}
    spot = extra.get("spot") or {}
    scan = _scan_stats(cfg)
    st = _stats(cfg)
    tc = _tcode_facts(cfg, rows)
    held = st.get("held_out") or {}
    dead = sum(1 for r in rows if "no entry point" in (r.get("role") or "")
               and (r.get("inbound_refs") or "0") in ("", "0"))
    n_pkgs = st.get("package_count", "?")
    L = [["Module Index - how to read it", ""],
         ["Build", f"{extra.get('build_id', '')}  (abap-module-index {__version__})"],
         ["Manual review", spot.get("summary", "NOT PERFORMED")],
         ["", ""],
         ["A tick means", "this module HAS A STAKE in this unit -- not that it owns "
          "it. An object can legitimately be ticked in two modules (e.g. a class that "
          "splits a billing document also drives the accounting posting). Both teams "
          "need to see it."],
         ["A row is a UNIT", "an entry point plus its entire nesting: T-Code -> "
          "program -> includes -> function modules -> classes -> forms. Nested "
          "children get NO row of their own; they are folded in, listed in the "
          "`members` column and itemised on the 'Unit Members' sheet."],
         ["Filter your module", "use the AutoFilter on your own column and select 'X'. "
          "`primary_module` is the single best-guess owner, for pivot tables."],
         ["", ""],
         ["Roles ending '(no entry point)'", "real code that no T-Code, service, "
          "enhancement or other entry point reaches. Use `inbound_refs` to tell two "
          "very different situations apart:"],
         ["   inbound_refs = 0", "nothing in the repository references it -- a "
          f"dead-code candidate worth reviewing. {dead} units."],
         ["   inbound_refs > 0", "it IS used, but only by other code that itself has "
          "no entry point: mutually-referencing class pairs, or OData MPC/DPC classes "
          "whose service registration points at a standard proxy, so the entry point "
          "exists in SAP but cannot be linked from source. NOT dead code."],
         ["", ""],
         ["Confidence", ""],
         ["HIGH", "at least one AUTHORITATIVE signal: home package (R1), resolved "
          "entry program (R2), the standard SAP object being enhanced (R3/R4), a "
          "direct write to a module's standard tables (R10), a resolved standard "
          "entry transaction (R9), or a naming rule confirmed by the code's own data "
          "(R7C, only where switched on)."],
         ["MEDIUM", "best signal is STRONG: a naming convention or family, a name "
          "SAP itself chose (R12-R15), deep content evidence (R7D), or inheritance "
          "from a single consumer (R17)."],
         ["LOW", "best signal is inferred from standard tables/calls in the closure, "
          "from field types, or from a description keyword."],
         ["", ""],
         ["Rules (see `rules_fired` and `evidence`)", ""],
         ["R1  home package", "AUTHORITATIVE. Home package of the object, from "
          f"{n_pkgs} packages. " + _held_note(st, held)],
         ["R2  resolved entry program", "AUTHORITATIVE. Always the program behind the "
          f"T-Code, never the T-Code name -- a module token appears in "
          f"{tc['token_in_program']}/{tc['resolved']} resolved programs but only "
          f"{tc['token_in_tcode']}/{tc['total']} T-Code names."],
         ["R3  enhancement anchor", "AUTHORITATIVE for a known BAdI spot or exit "
          "(ACC_DOCUMENT -> FI, ME_PROCESS_PO_CUST -> MM); STRONG when the enhanced "
          "standard program or function group is resolved by its name."],
         ["R4  classic exit include", "AUTHORITATIVE. ZX<fgrp>U01 SMOD exit includes "
          "self-classify from their exit function group."],
         ["R10 table writes", "AUTHORITATIVE. The unit writes a module's standard "
          "tables with Open SQL (evidence `writes:<TABLE>`). Rare, and a governance "
          "finding in itself. A statement on an internal table or work area that is "
          "merely named after a table is not counted."],
         ["R5  name tokens", "STRONG. This estate's naming convention, read at the "
          f"configured segment positions {cfg.module_segments}. Tokens that look like "
          "modules but are entity, plant or layer codes are blacklisted."],
         ["R6  special families", "STRONG. Whole prefixes that belong to one area "
          "regardless of member naming."],
         ["R9  standard-name wrapper", "A custom name or entry that wraps a standard "
          "transaction or program (a variant of VA01, a T-Code into ME21N). "
          "AUTHORITATIVE when the standard name is the resolved entry, STRONG when "
          "it is read from the custom name."],
         ["R11 external interface", "STRONG, to the integration bucket where one is "
          "configured: RFC-enabled function group, web/ICF/OData endpoint, outbound "
          "HTTP, RFC or native SQL."],
         ["R12-R15 names SAP chose", "STRONG. R12 customer HR infotype objects "
          "(P9nnn, PA9nnn, MP9nnn00); R13 append/extension of a standard structure; "
          "R14 IDoc segment or message type; R15 include of a cloned standard "
          "function group."],
         ["R7D deep content", "STRONG. Five or more distinct tables of one module "
          "referenced by the unit, with an agreeing standard call."],
         ["R7  closure fingerprint", "INFERRED. Discriminating standard tables the "
          "unit's code REFERENCES (`tables:` -- selected from, joined, or used to "
          "type its data; a reference, not proof of a database read), and standard "
          "calls, anywhere in the unit. "
          "Near-universal tables (material, customer, company code) are excluded as "
          "carrying no signal, and table-maintenance framework calls are on an "
          "ignore list."],
         ["R7C corroboration", "Raises a module already named by a naming rule to "
          "AUTHORITATIVE when the unit's own data access confirms it. Off unless "
          "the site switched it on."],
         ["R18 field types", "INFERRED. The standard data elements a unit's own "
          "structures are typed with."],
         ["R8 / R8s tie-breakers", "WEAK / INFERRED. Program application area, a "
          "standard object named in the description, description keywords. Only "
          "fire when nothing else did."],
         ["On the Objects sheet only", ""],
         ["R0  from its unit", "the object is the root or a folded member of the "
          "unit(s) in `unit_ids` and carries that unit's ticks. A root shows the "
          "unit's own confidence; a member shows it capped at MEDIUM."],
         ["R16 nothing here", "INFERRED. A stub, a formatting asset or an "
          "unreferenced dictionary object -- recorded as such, to the technical "
          "bucket where one is configured."],
         ["R17 inherited", "from what uses the object or what defines it. STRONG "
          "when a single source or all sources agree, otherwise INFERRED."],
         ["", ""]]

    if cfg.buckets:
        L.append(["Cross-cutting columns", ""])
        for b in cfg.buckets:
            L.append([cfg.short_headers.get(b, b),
                      cfg.bucket_meta.get(b, {}).get("description", "")])
        L.append(["", ""])

    L += [["Open decisions", ""],
          ["Proposed modules",
           (f"{len({p['proposed_module'] for p in proposals})} module(s) were named by "
            f"the rules but have no column here, across "
            f"{len(proposals)} units -- see the 'Open Decisions' sheet and the "
            "discovery report. The vocabulary is open: nothing was dropped, it is "
            "waiting for a decision."
            if proposals else "None. Every module the rules named has a column.")],
          ["", ""],
          ["Known limits - please read", ""],
          [f"{_dangling(cfg)} references point at objects that are not here",
           "Code calls custom objects absent from this export. Listed in "
           "dangling_refs.tsv. Supplying the missing package shrinks this list."],
          ["Forms are linked to a program only where code names them",
           "Form selection is mostly config-driven (output determination / NAST "
           "customizing tables), which a source export does not contain. A form is "
           "tied to a program only where its name appears as a literal in that "
           "program; otherwise it is attributed by package and name."],
          [f"{scan.get('unrecognised_objects', 0)} objects are of a type this index "
           "does not model",
           "Their files are in the export but the knowledge base lists no such "
           "object type, so they have no row and are in none of the counts. They "
           "are listed on the 'Not Indexed' sheet."
           if scan.get("unrecognised_objects") else
           "Every object file in the export is of a type the index models."],
          ["Dynamic calls are invisible",
           "Call sites with a variable target (CALL FUNCTION <var>, SUBMIT (<var>), "
           "PERFORM (<var>), CALL TRANSACTION <var>) can never be resolved from static "
           "source. That is the hard ceiling on closure completeness."],
          [f"{tc['parameterised']} T-Codes have no custom code behind them",
           "They are parameterised or variant entries into standard SAP. Labelled as "
           "such rather than left looking like missing data."],
          [f"{tc['unresolved']} T-Codes resolve to no target at all",
           "Neither <PGMNA> nor the <TSTCP> parameter string names a program this pass "
           "can follow. They carry a row and their package attribution, but no "
           "closure."],
          ["", ""],
          ["Corrections", "Edit the tick cells and send the workbook back. Run "
           "`modindex.py overrides --ingest <file>.xlsx --reviewer <name>`. "
           "Corrections are stored outside the build and re-applied on every future "
           "rebuild, so they are never overwritten."]]
    return L


def coverage_lines(cfg, rows, unattached, members, extra=None):
    extra = extra or {}
    spot = extra.get("spot") or {}
    scan = _scan_stats(cfg)
    n = len(rows) or 1
    st = _stats(cfg)
    tc = _tcode_facts(cfg, rows)
    held = st.get("held_out") or {}
    disc = _discovery(cfg)
    ticked = sum(1 for r in rows if r.get("module_count") not in ("", "0"))
    multi = sum(1 for r in rows if int(r.get("module_count") or 0) >= 2)
    conf = collections.Counter(r.get("confidence") for r in rows)
    universe = _universe(cfg)
    folded = len(({m["member"] for m in members} & universe)
                 - {r["root_object"] for r in rows})
    total = len(rows) + folded + len(unattached)
    reconciles = (not universe) or total == len(universe)
    excl_reasons = collections.Counter(
        u.get("reason", "") for u in unattached
        if u.get("reason", "").startswith(("excluded", "third-party")))
    n_excl = sum(excl_reasons.values())
    band = cfg.thresholds["multi_module_band"]
    L = [["Coverage and validation", "value", "note"],
         ["units (rows on Module Index)", len(rows),
          "one per entry point, nesting folded in"],
         ["units with >= 1 module tick", f"{ticked} ({100 * ticked / n:.1f}%)",
          f"target >= {cfg.thresholds['min_ticked_pct']}%"],
         ["UNCLASSIFIED", f"{len(rows) - ticked} "
          f"({100 * (len(rows) - ticked) / n:.1f}%)",
          f"target <= {cfg.thresholds['max_unclassified_pct']}%"],
         ["multi-module units", f"{multi} ({100 * multi / n:.1f}%)",
          f"target band {band[0]:.0f}-{band[1]:.0f}%; below it the multi-tick model is "
          "not working, above it the attribution is smearing across modules"],
         ["confidence HIGH", f"{conf['HIGH']} ({100 * conf['HIGH'] / n:.1f}%)",
          f"target >= {cfg.thresholds['min_high_confidence_pct']}%"],
         ["objects folded into units as members", folded,
          "nested children of a root; itemised on the Unit Members sheet"],
         ["objects attributed via consumer (Unattached)",
          len(unattached) - n_excl,
          "mostly DDIC; attributed through the unit that uses them -- see the Objects "
          "sheet for how each one reached a module"],
         ["objects excluded by decision (Unattached)", n_excl,
          "; ".join(f"{n} {why}" for why, n in excl_reasons.most_common())
          or "none -- every scanned object is in scope"],
         ["all objects accounted for",
          f"{len(rows)} + {folded} + {len(unattached)} = {total}",
          f"roots + folded members + unattached, against {len(universe)} objects in "
          f"the source tree"
          + ("" if reconciles else " -- MISMATCH, do not ship this workbook")],
         ["", "", ""],
         ["package map vs held-out source",
          (f"{held.get('agree')} / {held.get('total')} = {held.get('rate', 0):.0f}%"
           if held else "not validated"),
          ("independent validation of rule R1" if held
           else f"held-out source configured but unusable: {st['held_out_problem']}"
           if st.get("held_out_problem")
           else "no held-out source configured -- rule R1 is unvalidated")],
         ["objects with a home package",
          f"{st.get('objects_mapped_in_universe', '?')} / "
          f"{st.get('objects_in_universe', '?')}",
          f"from {st.get('package_count', '?')} packages via "
          f"{', '.join(p.get('type', '?') for p in st.get('providers', []))}"],
         # Having a package and having a package that MEANS something are different
         # facts, and the gap between them is exactly how far rule R1 can reach.
         ["objects whose package implies a module",
          f"{_pkg_signal(cfg, st)[0]} / {st.get('objects_mapped', '?')}",
          _pkg_signal(cfg, st)[1]],
         ["packages with no module mapping",
          len(st.get("packages_without_module_mapping") or {}),
          "each one is attribution done the hard way -- see the discovery report"
          + (f"; {len(st.get('packages_undecided') or [])} still undecided (null)"
             if st.get("packages_undecided") else "")],
         ["objects NOT indexed (file type not modelled)",
          scan.get("unrecognised_objects", 0),
          ", ".join(f"{t} {c}" for t, c in
                    (scan.get("unrecognised_by_type") or {}).items())
          or "every object file is of a known type"],
         ["manual spot-check", spot.get("status", "NOT PERFORMED"),
          spot.get("summary", "no reviewer verdict recorded")],
         ["build", extra.get("build_id", ""), f"abap-module-index {__version__}"],
         ["T-Codes resolved to an entry point", f"{tc['resolved']} / {tc['total']}",
          f"{tc['pgmna']} via <PGMNA> + {tc['tstcp']} via <TSTCP> parameter decoding"],
         ["proposed modules (no column yet)",
          len(disc.get("proposed_modules") or []),
          "open vocabulary: evidence found for areas this config does not name"],
         ["", "", ""],
         ["units per module", "", ""]]
    for mod in cfg.all_modules:
        c = sum(1 for r in rows if r.get(mod) == "X")
        share = 100 * c / n
        L.append([f"   {mod}", f"{c} ({share:.1f}%)",
                  f"no module may exceed {cfg.thresholds['max_module_share_pct']:.0f}% "
                  "of rows" if share > cfg.thresholds["max_module_share_pct"] - 5
                  else ""])
    L += [["", "", ""], ["units per role", "", ""]]
    for role, c in collections.Counter(r.get("role") for r in rows).most_common():
        L.append([f"   {role}", c, ""])
    return L


def write_md(cfg, rows, unattached, members, extra=None):
    extra = extra or {}
    spot = extra.get("spot") or {}
    scan = _scan_stats(cfg)
    n = len(rows) or 1
    st = _stats(cfg)
    tc = _tcode_facts(cfg, rows)
    held = st.get("held_out") or {}
    disc = _discovery(cfg)
    universe = _universe(cfg)
    folded = len(({m["member"] for m in members} & universe)
                 - {r["root_object"] for r in rows})
    excl_reasons = collections.Counter(
        u.get("reason", "") for u in unattached
        if u.get("reason", "").startswith(("excluded", "third-party")))
    n_excl = sum(excl_reasons.values())
    ticked = sum(1 for r in rows if r.get("module_count") not in ("", "0"))
    multi = sum(1 for r in rows if int(r.get("module_count") or 0) >= 2)
    band = cfg.thresholds["multi_module_band"]

    L = [f"# Appendix — Module Index (for the functional consultants)", "",
         f"One row per **entry-point unit**: {len(rows)} units covering the whole "
         "custom estate. A unit is an entry point plus its entire nesting (T-Code → "
         "program → includes → function modules → classes → forms); nested children "
         "are folded into the root rather than listed separately.", "",
         "A tick means **this module has a stake in this unit**, not that it owns it — "
         "so a class that splits a billing document is ticked in both modules that "
         "care, and both teams see it.", "",
         f"Machine-readable: `{cfg.out_prefix}.csv`. Master workbook with the member, "
         f"evidence, unattached, objects, open-decision, legend and coverage sheets: "
         f"`{cfg.out_prefix}.xlsx`.", "",
         f"Build `{extra.get('build_id', '')}`, produced by abap-module-index "
         f"{__version__}.", "",
         "## Units per module", "", "| Module | Units | Share |", "|---|---:|---:|"]
    for mod in cfg.all_modules:
        c = sum(1 for r in rows if r.get(mod) == "X")
        L.append(f"| {mod} | {c} | {100 * c / n:.1f}% |")

    L += ["", "## Units per role", "", "| Role | Units |", "|---|---:|"]
    for role, c in collections.Counter(r.get("role") for r in rows).most_common():
        L.append(f"| {role} | {c} |")

    L += ["", "## Coverage", "",
          f"- Units with at least one module tick: **{ticked} of {len(rows)} "
          f"({100 * ticked / n:.1f}%)**",
          f"- Multi-module units: **{multi} ({100 * multi / n:.1f}%)** — the intended "
          f"band is {band[0]:.0f}–{band[1]:.0f}%; below that the multi-tick model is "
          "not working, above it the attribution is smearing across modules",
          f"- Objects attributed through their consumer rather than given their own "
          f"row: **{len(unattached) - n_excl}** (mostly DDIC).",
          *([f"- Objects excluded by a recorded decision (no row, accounted for on the "
             f"Objects sheet): **{n_excl}** — "
             + "; ".join(f"{c} {why}" for why, c in excl_reasons.most_common()) + "."]
            if n_excl else []),
          f"- The three populations close on the whole estate: **{len(rows)} roots + "
          f"{folded} folded members + {len(unattached)} unattached = "
          f"{len(rows) + folded + len(unattached)}**, against {len(universe)} objects "
          "in the source tree — nothing is silently dropped.", "",
          "## Validation", ""]
    if held:
        L.append(f"- **Rule R1 (home package) against a held-out set:** the package map "
                 f"was checked against an independent SAP-side export — "
                 f"**{held.get('agree')} of {held.get('total')} objects agree "
                 f"({held.get('rate', 0):.0f}%)**.")
    elif st.get("held_out_problem"):
        L.append("- **Rule R1 is not independently validated in this run.** A "
                 "held-out source is configured but could not be used: "
                 f"{st['held_out_problem']}.")
    else:
        L.append("- **Rule R1 is not independently validated in this run.** No "
                 "held-out source (an ATC export, cloud-readiness check or custom-code "
                 "register carrying a `package` column) was configured. The package "
                 "map is internally consistent, but nothing outside this pipeline "
                 "confirms it.")
    sig_n, sig_note = _pkg_signal(cfg, st)
    L += [f"- **Package coverage:** {st.get('objects_mapped_in_universe', '?')} of "
          f"{st.get('objects_in_universe', '?')} scanned objects have a home package, "
          f"across {st.get('package_count', '?')} packages. "
          f"{sig_n} of them sit in a package that implies a module — {sig_note}.",
          f"- **T-Code resolution:** {tc['resolved']} of {tc['total']}, combining "
          f"`<PGMNA>` ({tc['pgmna']}) with `<TSTCP>` parameter decoding "
          f"({tc['tstcp']}) — the latter resolves transactions that would otherwise "
          "have no entry point at all."]

    L.append(f"- **Manual spot-check:** {spot.get('summary', 'NOT PERFORMED')}.")
    proposed = disc.get("proposed_modules") or []
    unmapped = disc.get("unmapped_packages") or []
    if proposed or unmapped:
        L += ["", "## Open decisions", "",
              "The module vocabulary is open: a rule that names an area this "
              "configuration does not list produces a **proposal**, never a silent "
              "drop."]
        if proposed:
            L += ["", "| Proposed module | Units | Strongest signal |",
                  "|---|---:|---|"]
            for p in proposed:
                L.append(f"| {p['module']} | {p['units']} | {p['strongest']} |")
        if unmapped:
            L.append("")
            L.append(f"{len(unmapped)} package(s) carry objects but have no module "
                     "mapping, so rule R1 cannot fire for them.")
        L += ["", f"Full evidence and the config snippets that close each item: "
              f"`{cfg.out_prefix}-discovery.md`."]

    limits = [
        f"**{_dangling(cfg)} code references point at objects that are not in the "
        "export.** Listed in `dangling_refs.tsv`. Each one is a package that was never "
        "exported, not a broken reference.",
        "**Forms cannot be tied to their calling programs.** Selection is config-"
        "driven via output determination, which a source export does not include. "
        "Forms are attributed by package and name instead.",
        "**Dynamic calls are unreachable by static analysis** — a call site whose "
        "target is a variable cannot be resolved without runtime data. This bounds "
        "closure completeness.",
        f"**{tc['parameterised']} T-Codes have no custom code behind them** — they are "
        "parameterised or variant entries into standard SAP. They are labelled as such "
        "rather than left looking like missing data.",
        f"**{tc['unresolved']} T-Codes resolve to no target at all** — neither "
        "`<PGMNA>` nor the `<TSTCP>` parameter string names a program this pass can "
        "follow. They carry a row and their package attribution, but no closure.",
    ]
    if scan.get("unrecognised_objects"):
        limits.append(
            f"**{scan['unrecognised_objects']} objects are of a type this index does "
            "not model** ("
            + ", ".join(f"{t} {c}" for t, c in
                        (scan.get("unrecognised_by_type") or {}).items())
            + "). They have no row and are in none of the counts above; they are "
            "listed on the workbook's 'Not Indexed' sheet.")
    L += ["", "## Limits, stated plainly", ""]
    L += [f"{i}. {t}" for i, t in enumerate(limits, start=1)]
    L += ["", "## Sending corrections back", "",
          "Edit the tick cells in the workbook and return it. Then:", "",
          "```",
          "python modindex.py overrides --ingest <returned>.xlsx --reviewer <name>",
          "```", "",
          "Each changed tick becomes a row in `overrides/module-overrides.csv`, which "
          "the build never writes and always applies last. Corrections therefore "
          "survive every future regeneration.", ""]
    out = cfg.out(".md")
    out.write_text("\n".join(L), encoding="utf-8")
    print(f"wrote {cfg.rel(out)}")
    return out
