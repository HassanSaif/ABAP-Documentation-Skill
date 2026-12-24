"""
stamps.py -- make staleness a gate failure instead of a human duty.

The pipeline deliberately caches: `scan` is the only step that reads the source tree,
so re-tuning rule tables and re-rendering is a matter of seconds. The price of that
design is a trap, and it is a nasty one because it fails QUIETLY: change
`packages.excluded`, re-run from `attribute` to save time, and the unit files are still
the ones built before the exclusion -- so third-party rows survive into a deliverable
that otherwise validates clean, caught only by the adversarial third-party check.

So every step records a fingerprint of the config sections it actually depends on. A
later step refuses to run on artefacts whose inputs have changed since, and names the
step to restart from. `--force` overrides, because sometimes you know better -- but you
have to say so.
"""

import hashlib
import json
import time

# Config sections each step's output depends on. Dotted paths into the site config;
# "knowledge" means the shipped SAP knowledge base (so updating the skill invalidates
# the right artefacts too).
DEPS = {
    "scan": ["paths.source_roots", "text.secondary_script", "knowledge.object_types",
             "knowledge.naming.custom_prefixes", "knowledge.std_tables",
             "knowledge.non_discriminating_tables",
             # read by the scanner too: a changed custom prefix or namespace changes
             # which names become edges at all
             "naming.custom_prefixes", "naming.custom_namespaces",
             "knowledge.naming.custom_namespaces", "knowledge.sap_namespaces",
             "knowledge.std_data_elements",
             "knowledge.non_discriminating_data_elements",
             "knowledge.external_comm_markers", "modules.technical_bucket"],
    "packages": ["paths.source_roots", "packages.providers", "packages.strip_prefixes",
                 "packages.root_package", "validation.held_out", "packages.map",
                 "packages.excluded"],
    # "exclusions" fingerprints the config entries, not a names_file's contents: after
    # regenerating a names_file, restart with `run --from graph`.
    "graph": ["knowledge.third_party", "third_party", "exclusions", "extra_edge_files"],
    "units": ["packages.excluded", "knowledge.third_party", "third_party", "exclusions",
              "knowledge.object_types", "knowledge.fold_edges", "tuning.max_hops",
              "tuning.stub_max_loc", "knowledge.entry_edges",
              "naming.custom_prefixes", "naming.custom_namespaces",
              "knowledge.naming.custom_prefixes", "knowledge.naming.custom_namespaces"],
    "attribute": ["modules", "packages.map", "packages.excluded", "naming",
                  "naming.infrastructure_objects",
                  "text.keywords", "tuning", "knowledge"],
    "residual": ["modules", "packages.map", "naming", "text.keywords", "tuning",
                 "knowledge", "exclusions"],
    "discover": ["modules", "naming", "packages.map"],
    "overrides": ["modules"],
    "render": ["modules", "paths.out_prefix", "validation.thresholds"],
    "validate": ["validation", "modules", "packages.map", "exclusions"],
}
ORDER = ["scan", "packages", "graph", "units", "attribute", "residual", "discover",
         "overrides", "render", "validate"]
STAMP_FILE = "_stamps.json"


def _dig(data, path):
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def fingerprint(cfg, step):
    payload = {}
    for path in DEPS.get(step, []):
        if path == "knowledge" or path.startswith("knowledge."):
            sub = path[len("knowledge."):] if path != "knowledge" else ""
            payload[path] = _dig(cfg.k, sub) if sub else cfg.k
        else:
            payload[path] = _dig(cfg.data, path)
    blob = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def _path(cfg):
    return cfg.work(STAMP_FILE)


def load(cfg):
    p = _path(cfg)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def record(cfg, step):
    from . import __version__
    data = load(cfg)
    # A run counter, so the ORDER steps ran in is on record: `at` has one-second
    # resolution and a whole pipeline fits inside one second on a small estate.
    seq = int(data.get("_seq", 0)) + 1
    data["_seq"] = seq
    data["_skill_version"] = __version__
    data[step] = {"fingerprint": fingerprint(cfg, step),
                  "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                  "seq": seq, "skill_version": __version__}
    _path(cfg).write_text(json.dumps(data, indent=2), encoding="utf-8")


def stale_before(cfg, step):
    """Earlier steps whose recorded inputs no longer match the current config."""
    data = load(cfg)
    out = []
    newest = 0
    for earlier in ORDER[:ORDER.index(step)]:
        rec = data.get(earlier)
        if rec is None:
            continue            # never run in this work dir -- a missing-file error
        seq = int(rec.get("seq", 0))
        if rec["fingerprint"] != fingerprint(cfg, earlier):
            out.append(earlier)
        elif seq < newest:
            # An EARLIER step has been re-run since this one last ran -- `scan` on its
            # own after the tree changed, then a restart further down. The config is
            # unchanged, so the fingerprints agree, and this step's files are still the
            # ones built from the old scan.
            out.append(earlier)
        newest = max(newest, seq)
    return out
