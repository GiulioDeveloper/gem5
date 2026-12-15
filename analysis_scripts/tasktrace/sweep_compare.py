# LICENSE-PLACEHOLDER: GARFIELD-LICENSE-TBD
"""Checkpoint-by-checkpoint comparison of sweeps (the first is the baseline).

Usage:
    python3 analysis_scripts/tasktrace/sweep_compare.py A B [C ...] [-o OUT]
        [--pdf] [--with-infra] [--drop-unequal] [--labels TEXT TEXT ...]
        [--label-a TEXT] [--label-b TEXT]

A, B, ... (two to 26) are sweep directories as
run_scripts/tasktrace/sweep.sh lays them out (or anything sweep_summary.py
accepts). Each sweep's per-run values come from <dir>/summary/
sweep.view.json when it exists, else they are computed as sweep_summary.py
does. Runs are paired by suite and checkpoint name; checkpoints missing
from any sweep are listed and left out. The sweeps should differ only in
the configuration under test: settings that differ in sweep.conf other
than the extra flags are reported, and so are checkpoints whose windows
differ by more than 0.1% in length. --drop-unequal leaves those
checkpoints out of every view and aggregate (a run stopped short, at a
time limit for example, then does not compare a different stretch of
execution).

Agentic windows leave out the replay infra by default: their values are
those over every slice but the replay infra's and the idle task's
(sweep_summary.NO_INFRA), in compare.csv, compare_geomean.csv, the
violins and the page (which has a switch to bring the infra back).
--with-infra makes the whole window the default instead, as before. SPEC
has no infra and always shows the whole window. compare.csv also gives,
per sweep, the share of the window's instructions the values are over
(kept_share).

Writes <out>/compare.csv (each metric's value per sweep, and its change
against the first for the others), compare.view.json and compare.html.
The page leads with the aggregate over checkpoints, per suite: every
metric in one table, the top-down breakdown as one stacked bar per
sweep, and the cache hierarchy (AMAT by level, or where demand accesses
are served from, per side; window_view.cache_values); then, collapsed,
one metric (or a breakdown) checkpoint by checkpoint against the
baseline, and the violins of every metric. The
legend picks which sweeps every view shows, and the SPEC runs can be
hidden.

Aggregates, also in compare_geomean.csv: geometric means for speedups
only. IPC: the geometric mean of the first sweep's window values, and for
every other sweep the geometric mean of its per-checkpoint ratio to the
first (the speedup); checkpoints where either value is zero have no ratio
and are left out (counted). Every other metric: the arithmetic mean of the
first sweep's values, and for every other sweep the ratio of its mean to
the first's over the checkpoints both have a value for (zeros included).
The page shows that as a relative change for rates and counts, and as a
difference for shares (percentage points) and for metrics whose parts add
up (top-down, cache hierarchy, branches). A mean over fewer than half the
checkpoints is left empty.

When the summaries have slice categories (sweep_summary.py), every view
can be restricted to one category's slices of the agentic runs, the page
shows each category's share of time per sweep, and compare_slices.csv and
compare_geomean_slices.csv hold the per-category values and aggregates (a
category's over the checkpoints where it ran in the baseline). When they
have edge settings (stats blocks dropped at each end of every thread run),
every view and aggregate is also available at each setting, around
every switch or around isolated ones only, and
compare_geomean_edges.csv holds the aggregates at all of them.

Per process (agentic, when every sweep has a sweep_processes.csv next to
its sweep.view.json): a process is a slice category and a process name
(proc_name), an invocation one tgid in one checkpoint, its slices pooled.
Per sweep and edge setting, a process's value of each metric is the mean
over its invocations with at least PROC_MIN_INSTS instructions (the
geometric mean for SPEEDUP metrics); each sweep averages its own
invocations, unpaired. The page has a collapsed table of one metric per
process, sortable by any column; compare_processes.csv has every metric.
--pdf also
writes violins.pdf/.png (the values) and violins_change.pdf/.png (the
ratios). The output directory defaults to <B>/compare-<name of A> for two
sweeps and <A>/compare-multi for more. Labels default to each sweep's extra
flags (`baseline` when it has none).
"""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sweep_summary as ss  # noqa: E402

TEMPLATE = Path(__file__).with_name("compare_view.html")
PLACEHOLDER = "__COMPARE_DATA__"


def read_conf(d):
    """sweep.conf as {key: value}; empty when there is none."""
    conf = {}
    f = d / "sweep.conf"
    if not f.exists():
        return conf
    for line in f.read_text().splitlines():
        # "SETTLE=1 WARM=..." or "<key> <value>" (e.g. "extra <flags>")
        if "=" in line.split(" ", 1)[0]:
            for part in line.split():
                k, _, v = part.partition("=")
                conf[k] = v
        else:
            k, _, v = line.partition(" ")
            conf[k] = v
    return conf


def procs_csv(d):
    """The sweep's sweep_processes.csv (sweep_summary.py), next to its
    sweep.view.json; None when it has none."""
    for f in (d / "sweep_processes.csv", d / "summary" / "sweep_processes.csv"):
        if f.exists():
            return f
    return None


# Per-process view: a process is its slice category and its name; an
# invocation is one tgid in one checkpoint, its slices already pooled
# (sweep_summary.proc_rows). Invocations with fewer instructions than
# PROC_MIN_INSTS (at the edge setting) are counted but not averaged: their
# event counts are mostly shared out from the stats blocks of others.
PROC_MIN_INSTS = ss.MIN_CAT_INSTS


def proc_name(tgid, name):
    """The name a process is grouped under: kernel workers (kworker/0:1H,
    kworker/u2:0, ...) are one process, and tgid 0 is the idle task."""
    if tgid == 0:
        return "idle"
    return "kworker" if name.startswith("kworker/") else name


def num(s):
    return float(s) if s not in ("", None) else None


def proc_values(invs, keys):
    """One process's value of every metric over its invocations (dicts of
    metric values with "insts"): the plain mean over the invocations with
    at least PROC_MIN_INSTS instructions that have a value; SPEEDUP metrics
    (IPC) the geometric mean of the positive ones."""
    big = [p for p in invs if p["insts"] >= PROC_MIN_INSTS]
    out = []
    for k in keys:
        if k in SPEEDUP:
            xs = [p[k] for p in big if (p.get(k) or 0) > 0]
            out.append(ss.r4(math.exp(sum(map(math.log, xs)) / len(xs)))
                       if xs else None)
        else:
            out.append(ss.r4(mean([p[k] for p in big
                                   if p.get(k) is not None])))
    return out


def procs_view(dirs, rows, defs):
    """Per process (category, name) and edge setting, per sweep: the
    invocations (all, and the averaged ones with at least PROC_MIN_INSTS
    instructions), the checkpoints it ran in, its instructions and their
    share of the agentic windows' instructions, and every metric averaged
    over its invocations (proc_values). Over the agentic checkpoints every
    sweep has. None unless every sweep has a sweep_processes.csv."""
    files = [procs_csv(d) for d in dirs]
    if not all(files):
        return None
    names = {r["name"] for r in rows if r["suite"] == "agentic"}
    total = [sum(r["insts"][i] for r in rows if r["suite"] == "agentic")
             for i in range(len(dirs))]
    keys = [m["key"] for m in defs]
    # (category, name) -> edge key -> per sweep: [invocation dicts]
    inv = {}
    for i, f in enumerate(files):
        with open(f, newline="") as fh:
            for p in csv.DictReader(fh):
                if p.get("suite", "agentic") != "agentic" \
                        or p["name"] not in names:
                    continue
                tgid = int(p["tgid"])
                key = (p["category"], proc_name(tgid, p["process"]))
                e = p.get("edge_blocks") or "0"
                v = {k: num(p.get(k)) for k in keys}
                v.update(insts=float(p["insts"]), ckpt=p["name"])
                inv.setdefault(key, {}).setdefault(
                    e, [[] for _ in dirs])[i].append(v)
    out = []
    for (cat, name), by_edge in sorted(inv.items()):
        ent = {"cat": cat, "name": name, "e": {}}
        for e, per in by_edge.items():
            ins = [sum(p["insts"] for p in ps) for ps in per]
            ent["e"][e] = {
                "inv": [len(ps) for ps in per],
                "n": [sum(p["insts"] >= PROC_MIN_INSTS for p in ps)
                      for ps in per],
                "ck": [len({p["ckpt"] for p in ps}) for ps in per],
                "insts": [int(x) for x in ins],
                "share": [ss.r4(x / t) if t else None
                          for x, t in zip(ins, total)],
                # v[metric index][sweep], in the order of defs
                "v": [list(x) for x in zip(*(proc_values(ps, keys)
                                             for ps in per))]}
        out.append(ent)
    return {"min_insts": PROC_MIN_INSTS, "speedup": sorted(SPEEDUP),
            "rows": out}


def write_procs(procs, defs, labels, out):
    """compare_processes.csv: one row per process, edge setting and
    sweep: invocations, checkpoints, instructions and every metric."""
    with open(out / "compare_processes.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["edge_blocks", "category", "process", "sweep",
                    "invocations", "averaged", "checkpoints", "insts",
                    "insts_share"] + [m["key"] for m in defs])
        for p in procs["rows"]:
            for e, x in p["e"].items():
                for i, lab in enumerate(labels):
                    w.writerow([e, p["cat"], p["name"], lab, x["inv"][i],
                                x["n"][i], x["ck"][i], x["insts"][i],
                                x["share"][i]]
                               + [v[i] for v in x["v"]])


def load(d):
    """(rows, metric definitions) of one sweep. d is a sweep directory or
    a summary directory written by sweep_summary.py -o (with
    sweep.view.json in it)."""
    view = d / "sweep.view.json"
    if not view.exists():
        view = d / "summary" / "sweep.view.json"
    if view.exists():
        model = json.loads(view.read_text())
        return model["runs"], model["metrics"]
    print(f"{d}: no summary/sweep.view.json, computing it", file=sys.stderr)
    return ss.collect([d])


def change(a, b):
    if a is None or b is None:
        return None, None
    rel = (b - a) / abs(a) if a else None
    return ss.r4(b - a), ss.r4(rel)


MAX_SWEEPS = 26  # sweeps are lettered A to Z; colours cycle past the 16
# categorical slots of compare_view.html
# Value tables per category (the slice categories and NO_INFRA); time
# shares exist for the slice categories only.
CATS = list(ss.CAT_KEYS)
SHARE_CATS = [c for c, _, _ in ss.CATEGORIES]


def geomean(xs, n):
    """Geometric mean of xs, out of n checkpoints; none when fewer than
    half of them have a value (e.g. switch rates, zero in most SPEC
    windows)."""
    if not xs or 2 * len(xs) < n:
        return None
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def mean(xs):
    return sum(xs) / len(xs) if xs else None


# Metrics whose change is a speedup, aggregated with geometric means (of the
# baseline's values and of the per-checkpoint ratios). Every other metric
# is aggregated with arithmetic means.
SPEEDUP = {"ipc"}


def geomeans(rows, defs, n, suites=ss.SUITES, get=lambda r: r):
    """Per suite and metric, the aggregate over checkpoints (`agg`):
    "geomean": the geometric mean of the first sweep's window values, and
    for each other sweep the geometric mean of its per-checkpoint ratio to
    the first. Checkpoints where either value is zero or missing have no
    ratio and are left out of that sweep's mean (counted in `excluded`); the
    baseline mean uses the checkpoints with a positive value. A mean over
    fewer than half the checkpoints is left empty.
    Only for SPEEDUP metrics (IPC): geometric means are for speedups only.
    "mean" (every other metric): the arithmetic mean of the first sweep's
    values, and for each other sweep the ratio of its mean to the first's
    over the checkpoints where both have a value, zeros included; empty
    when fewer than half the checkpoints have one.
    get(row) gives the {metric: values per sweep} to use (a slice
    category's)."""
    out = {}
    for suite in suites:
        rs = [get(r) for r in rows if r["suite"] == suite]
        per = {}
        for m in defs:
            k = m["key"]
            ratios, excluded = [], []
            if k not in SPEEDUP:
                have = [r[k][0] for r in rs if r[k][0] is not None]
                base = mean(have) if 2 * len(have) >= len(rs) else None
                for i in range(1, n):
                    both = [r[k] for r in rs
                            if r[k][0] is not None and r[k][i] is not None]
                    a, b = (mean([v[0] for v in both]),
                            mean([v[i] for v in both]))
                    ok = a and 2 * len(both) >= len(rs)
                    ratios.append(ss.r4(b / a) if ok else None)
                    excluded.append(len(rs) - len(both))
                per[k] = {"agg": "mean", "base": ss.r4(base), "n": len(rs),
                          "ratio": ratios, "excluded": excluded}
                continue
            base = [r[k][0] for r in rs if (r[k][0] or 0) > 0]
            for i in range(1, n):
                xs = [r[k][i] / r[k][0] for r in rs
                      if (r[k][0] or 0) > 0 and (r[k][i] or 0) > 0]
                ratios.append(ss.r4(geomean(xs, len(rs))))
                excluded.append(len(rs) - len(xs))
            per[k] = {"agg": "geomean", "base": ss.r4(geomean(base, len(rs))),
                      "n": len(rs), "ratio": ratios, "excluded": excluded}
        out[suite] = per
    return out


def default_view(r, with_infra):
    """The values a checkpoint shows by default: an agentic run's over
    NO_INFRA unless with_infra, else the whole window."""
    if with_infra or r["suite"] != "agentic" or "cat" not in r:
        return r
    v = r["cat"][ss.NO_INFRA]
    return {"suite": r["suite"], "name": r["name"], "insts": r["insts"],
            **{k: x for k, x in v.items()}}


def compare(dirs, labels, out, pdf, with_infra=False, drop_unequal=False):
    """Compare two or more sweeps against the first (see the docstring)."""
    confs = [read_conf(d) for d in dirs]
    labels = [lab or c.get("extra") or "baseline"
              for lab, c in zip(labels, confs)]
    notes = []
    for k in ("SETTLE", "WARM", "IVL", "SPEC_DET", "AGENTIC_DET"):
        vals = [c.get(k) for c in confs]
        if len(set(vals)) > 1:
            notes.append(f"{k} differs: " + ", ".join(
                f"{lab} {v}" for lab, v in zip(labels, vals)))

    loaded = [load(d) for d in dirs]
    # Every metric of any sweep, so a metric one configuration lacks (no
    # L1I with a perfect L1I, no L2 with a perfect L2) still has its row,
    # with no value for that sweep. Order: sweep_summary's, so each group
    # stays together.
    # A key sweep_summary no longer knows (an older summary) goes right
    # after the key before it in its own sweep.
    order = list(ss.KEYS) + [k for k, *_ in ss.SWITCHES] \
        + [k for k, *_ in ss.SCHED]
    defs, pos = {}, {}
    for _, ds in loaded:
        prev = -1.0
        for m in ds:
            k = m["key"]
            if k in order:
                prev = order.index(k)
            defs.setdefault(k, m)
            pos.setdefault(k, order.index(k) if k in order else prev + 0.5)
    defs = sorted(defs.values(), key=lambda m: pos[m["key"]])
    keys_kept = [m["key"] for m in defs] + ["kept", "kept_insts"]
    keys_cat = [m["key"] for m in defs] + ["kept_insts"]
    by = [{(r["suite"], r["name"]): r for r in rows} for rows, _ in loaded]
    common = set.intersection(*(set(b) for b in by))
    for lab, b in zip(labels, by):
        if set(b) - common:
            notes.append(f"only partly shared, left out ({lab}): "
                         + ", ".join(n for _, n in sorted(set(b) - common)))

    rows, dropped = [], []
    for key in sorted(common):
        rs = [b[key] for b in by]
        row = {"suite": key[0], "name": key[1],
               "insts": [r["insts"] for r in rs],
               "blocks": [r["blocks"] for r in rs],
               "kept_insts": [r.get("kept_insts", r["insts"]) for r in rs]}
        if any(abs(r["insts"] - rs[0]["insts"]) > 1e-3 * rs[0]["insts"]
               for r in rs):
            notes.append(f"{key[1]}: windows of "
                         + ", ".join(str(r["insts"]) for r in rs)
                         + " instructions")
            if drop_unequal:
                dropped.append(key[1])
                continue
        for m in defs:
            row[m["key"]] = [r.get(m["key"]) for r in rs]
        if all(ss.NO_INFRA in r.get("cat", {}) for r in rs):
            row["cat"] = {c: {x: [r["cat"][c].get(x) for r in rs]
                              for x in keys_cat} for c in CATS}
            row["share"] = {c: {q: [r["share"][c][q] for r in rs]
                                for q in ("time", "insts")}
                            for c in SHARE_CATS}
        if all(set(ss.EDGE_KEYS) <= set(r.get("edge", {})) for r in rs):
            row["edge"] = {}
            for k in ss.EDGE_KEYS:
                es = [r["edge"][k] for r in rs]
                e = {x: [v.get(x) for v in es] for x in keys_kept}
                if all(ss.NO_INFRA in v.get("cat", {}) for v in es):
                    e["cat"] = {c: {x: [v["cat"][c].get(x) for v in es]
                                    for x in keys_kept} for c in CATS}
                row["edge"][k] = e
        rows.append(row)
    if dropped:
        notes.append("unequal windows, left out (--drop-unequal): "
                     + ", ".join(dropped))
    if not rows:
        raise SystemExit("no checkpoint is in every sweep")
    sliced = [r for r in rows if "cat" in r]
    agentic = [r for r in rows if r["suite"] == "agentic"]
    if len(sliced) < len(agentic):
        notes.append("slice categories (or the no-infra values) missing in "
                     "some agentic runs, which show the whole window: rerun "
                     "sweep_summary.py on every sweep")
    if any("edge" not in r for r in rows if r["suite"] == "agentic"):
        notes.append("edge settings missing in some runs: rerun "
                     "sweep_summary.py on every sweep")
    # The default values of each checkpoint (default_view), for the CSVs
    # and the violins.
    flat_rows = [default_view(r, with_infra) for r in rows]

    out.mkdir(parents=True, exist_ok=True)
    cols = ["suite", "name"] + [f"kept_share:{lab}" for lab in labels]
    for m in defs:
        cols += [f"{m['key']}:{lab}" for lab in labels]
        cols += [f"{m['key']}:{lab}:rel" for lab in labels[1:]]
    with open(out / "compare.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in flat_rows:
            flat = {"suite": r["suite"], "name": r["name"]}
            for lab, k, n in zip(labels, r.get("kept_insts", r["insts"]),
                                 r["insts"]):
                flat[f"kept_share:{lab}"] = ss.r4(k / n) if n else None
            for m in defs:
                vals = r[m["key"]]
                for lab, v in zip(labels, vals):
                    flat[f"{m['key']}:{lab}"] = v
                for lab, v in zip(labels[1:], vals[1:]):
                    flat[f"{m['key']}:{lab}:rel"] = change(vals[0], v)[1]
            w.writerow(flat)
    gm = geomeans(rows, defs, len(labels))
    gm_default = geomeans(flat_rows, defs, len(labels))
    with open(out / "compare_geomean.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["suite", "metric", "aggregate", "n", labels[0]]
                   + [f"{lab}:ratio" for lab in labels[1:]]
                   + [f"{lab}:excluded" for lab in labels[1:]])
        for suite in ss.SUITES:
            for m in defs:
                g = gm_default[suite][m["key"]]
                w.writerow([suite, m["key"], g["agg"], g["n"], g["base"]]
                           + g["ratio"] + g["excluded"])
    gm_cat = category_geomeans(sliced, defs, len(labels), lambda r: r)
    if sliced:
        write_slices(sliced, defs, labels, gm_cat, out)
    # The same at every edge setting (sweep_summary.EDGES).
    gm_edge = {}
    if all("edge" in r for r in rows):
        for k in ss.EDGE_KEYS:
            get = lambda r, k=k: r["edge"][k]  # noqa: E731
            gm_edge[k] = {"all": geomeans(rows, defs, len(labels), get=get),
                          "cat": category_geomeans(
                              [r for r in sliced if "cat" in get(r)], defs,
                              len(labels), get)}
        write_edges(gm, gm_cat, gm_edge, defs, labels, out)
    procs = procs_view(dirs, rows, defs) if agentic else None
    if procs:
        write_procs(procs, defs, labels, out)
    elif agentic:
        notes.append("no per-process view: some sweep has no "
                     "sweep_processes.csv")
    model = {"version": 7,
             "name": " · ".join(str(d) for d in dirs),
             "sweeps": [{"dir": str(d), "label": lab}
                        for d, lab in zip(dirs, labels)],
             "notes": notes, "metrics": defs,
             "categories": ss.category_defs(sliced), "runs": rows,
             "geomean": gm, "geomean_cat": gm_cat,
             "edges": list(ss.EDGES) if gm_edge else [],
             "with_infra": with_infra,
             "geomean_edge": gm_edge, "topdown": ss.topdown_tree(defs),
             "cache": ss.cache_view(defs), "procs": procs,
             "speedup": sorted(SPEEDUP)}
    write_page(model, out)
    if pdf:
        write_pdfs(flat_rows, defs, labels, out)
    for n in notes:
        print("note:", n, file=sys.stderr)
    counts = {s: sum(r["suite"] == s for r in rows) for s in ss.SUITES}
    print(f"{out}/compare.html: {len(rows)} checkpoints "
          f"({counts['spec']} spec, {counts['agentic']} agentic) in "
          f"{len(dirs)} sweeps against {labels[0]}"
          + (", infra included" if with_infra else
             ", agentic without the replay infra")
          + (", violins*.pdf/.png" if pdf else ""))


def category_geomeans(rows, defs, n, get):
    """Per slice category, geomeans() of the agentic rows' category values
    (get(row)["cat"]), over the checkpoints where the category ran in the
    baseline (it has an IPC there): an absent category is not a zero."""
    return {c: geomeans([r for r in rows
                         if get(r)["cat"][c]["ipc"][0] is not None],
                        defs, n, ("agentic",),
                        lambda r, c=c: get(r)["cat"][c])["agentic"]
            for c in CATS} if rows else {}


def write_edges(gm, gm_cat, gm_edge, defs, labels, out):
    """compare_geomean_edges.csv: the geometric means at every edge
    setting ("<k>", or "<k>i" around isolated switches only), 0 (the
    whole window) included, per suite and per slice category (and
    sweep_summary.NO_INFRA); category "all" is the whole window, infra
    included."""
    with open(out / "compare_geomean_edges.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["edge_blocks", "suite", "category", "metric",
                    "aggregate", "n", labels[0]]
                   + [f"{lab}:ratio" for lab in labels[1:]]
                   + [f"{lab}:excluded" for lab in labels[1:]])
        for k, (a, c) in [("0", (gm, gm_cat))] + [
                (k, (v["all"], v["cat"])) for k, v in gm_edge.items()]:
            parts = [(su, "all", a[su]) for su in ss.SUITES]
            parts += [("agentic", cat, c[cat]) for cat in c]
            for su, cat, g in parts:
                for m in defs:
                    x = g[m["key"]]
                    w.writerow([k, su, cat, m["key"], x["agg"], x["n"],
                                x["base"]]
                               + x["ratio"] + x["excluded"])


def write_slices(rows, defs, labels, gm_cat, out):
    """compare_slices.csv (per agentic checkpoint and slice category:
    time and instruction shares and every metric, per sweep) and
    compare_geomean_slices.csv (the aggregates per category)."""
    with open(out / "compare_slices.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["suite", "name", "category"]
                   + [f"{q}_share:{lab}" for q in ("time", "insts")
                      for lab in labels]
                   + [f"{m['key']}:{lab}" for m in defs for lab in labels])
        for r in rows:
            for c in CATS:
                sh = r["share"].get(c, {})
                w.writerow([r["suite"], r["name"], c]
                           + sh.get("time", [None] * len(labels))
                           + sh.get("insts", [None] * len(labels))
                           + [v for m in defs for v in r["cat"][c][m["key"]]])
    with open(out / "compare_geomean_slices.csv", "w",
              newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "metric", "aggregate", "n", labels[0]]
                   + [f"{lab}:ratio" for lab in labels[1:]]
                   + [f"{lab}:excluded" for lab in labels[1:]])
        for c in CATS:
            for m in defs:
                g = gm_cat[c][m["key"]]
                w.writerow([c, m["key"], g["agg"], g["n"], g["base"]]
                           + g["ratio"] + g["excluded"])


def write_pdfs(rows, defs, labels, out):
    """Grouped violins (suite x sweep) of the values and of the change."""
    # top-down parts below Level 1 are in the CSVs and the page only
    defs = [d for d in defs if d.get("level", 1) == 1]
    import math

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # Same categorical order as compare_view.html (light mode).
    colors = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4",
              "#008300", "#6250d6", "#e34948", "#0e8fa3", "#9c4fb3",
              "#8c6d3f", "#7f9a1f", "#5d6b78", "#c4366f", "#3f5bb5",
              "#d98a5b"]
    for fsuffix, title, first in (
            ("", "Window value per checkpoint", 0),
            ("_change", f"Ratio to {labels[0]} (×)", 1)):
        n = len(defs)
        cols = 4
        nrows = math.ceil(n / cols)
        fig, axes = plt.subplots(nrows, cols, figsize=(cols * 4.2,
                                                       nrows * 3.0))
        for ax, dfn in zip(axes.flat, defs):
            k = dfn["key"]
            scale = 1 if first or not dfn["unit"].startswith("%") else 100
            pos, ticks, tlabels = 0, [], []
            for si, suite in enumerate(ss.SUITES):
                for i in range(first, len(labels)):
                    col = colors[i % len(colors)]
                    xs = []
                    for r in rows:
                        if r["suite"] != suite:
                            continue
                        a, v = r[k][0], r[k][i]
                        if first:
                            v = v / a if a and v is not None else None
                        if v is not None:
                            xs.append(v * scale)
                    if len(xs) > 1:
                        parts = ax.violinplot([xs], positions=[pos],
                                              showmedians=True, widths=0.8)
                        parts["bodies"][0].set_facecolor(col)
                        parts["bodies"][0].set_alpha(0.35)
                        for c in ("cmedians", "cmins", "cmaxes", "cbars"):
                            parts[c].set_color("#4a535c")
                            parts[c].set_linewidth(0.8)
                    ax.scatter([pos + 0.12 * math.sin(j * 2.399)
                                for j in range(len(xs))], xs, s=5,
                               color=col, zorder=3)
                    ticks.append(pos)
                    tlabels.append(chr(ord("A") + i))
                    pos += 1
                if si == 0:
                    ax.axvline(pos - 0.5, color="#dfe3e7", linewidth=0.8)
            ax.set_xticks(ticks)
            ax.set_xticklabels(tlabels, fontsize=7)
            ax.set_xlabel("SPEC  |  agentic", fontsize=7)
            if first:
                ax.axhline(1, color="#85909a", linewidth=0.6)
            ax.set_title(f"{dfn['label']} ({'×' if first else dfn['unit']})",
                         fontsize=9)
            ax.tick_params(axis="y", labelsize=8)
            ax.grid(axis="y", color="#e9ecef", linewidth=0.6)
            ax.set_axisbelow(True)
        for ax in list(axes.flat)[n:]:
            ax.axis("off")
        key = "   ".join(f"{chr(ord('A') + i)} {lab}"
                         for i, lab in enumerate(labels))
        fig.suptitle(f"{title}: SPEC (left) | agentic (right)\n{key}",
                     fontsize=10)
        fig.tight_layout(rect=(0, 0, 1, 0.97))
        for ext in ("pdf", "png"):
            fig.savefig(out / f"violins{fsuffix}.{ext}", dpi=150)
        plt.close(fig)


def write_page(model, out):
    """<out>/compare.view.json and <out>/compare.html from the template."""
    blob = json.dumps(model, separators=(",", ":"))
    (out / "compare.view.json").write_text(blob)
    page = TEMPLATE.read_text().replace(PLACEHOLDER,
                                        blob.replace("</", "<\\/"))
    page = ('<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, '
            'initial-scale=1">\n' + page + "\n</html>\n")
    (out / "compare.html").write_text(page)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("a", type=Path, help="baseline sweep")
    ap.add_argument("b", type=Path, nargs="+",
                    help="sweep(s) compared with it")
    ap.add_argument("-o", "--out", type=Path,
                    help="output directory (default <B>/compare-<A name>, "
                    "or <A>/compare-multi for three or more sweeps)")
    ap.add_argument("--labels", nargs="+",
                    help="names of all sweeps, in order")
    ap.add_argument("--label-a", help="name of A (default: its extra flags)")
    ap.add_argument("--label-b", help="name of B, with two sweeps")
    ap.add_argument("--pdf", action="store_true",
                    help="also write the violins as .pdf/.png "
                    "(needs matplotlib)")
    ap.add_argument("--with-infra", action="store_true",
                    help="agentic defaults: the whole window, replay infra "
                    "included (default: without it)")
    ap.add_argument("--drop-unequal", action="store_true",
                    help="leave out checkpoints whose windows differ by "
                    "more than 0.1%% between sweeps")
    args = ap.parse_args()
    dirs = [args.a] + args.b
    if len(dirs) > MAX_SWEEPS:
        raise SystemExit(f"at most {MAX_SWEEPS} sweeps")
    labels = args.labels or [None] * len(dirs)
    if len(labels) != len(dirs):
        raise SystemExit("--labels needs one name per sweep")
    labels[0] = args.label_a or labels[0]
    if args.label_b:
        if len(dirs) != 2:
            raise SystemExit("--label-b is for two sweeps; use --labels")
        labels[1] = args.label_b
    out = args.out or (args.b[0] / f"compare-{args.a.resolve().name}"
                       if len(dirs) == 2 else args.a / "compare-multi")
    compare(dirs, labels, out, args.pdf, args.with_infra, args.drop_unequal)


if __name__ == "__main__":
    main()
