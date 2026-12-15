# LICENSE-PLACEHOLDER: GARFIELD-LICENSE-TBD
"""Context-switch study of one or more detailed-window sweeps: the page
switch.html, with the headroom from leaving out the stats blocks around
context switches or the kernel-heavy blocks.

Usage:
    python3 analysis_scripts/tasktrace/switch_study.py A [B ...] [-o OUT]
        [--labels A,B,...] [--max-blocks K] [-j N] [--force]

Each path is a sweep directory, laid out as run_scripts/tasktrace/sweep.sh
or cluster_scripts/ write them, or a run directory; only agentic runs (with
a task trace) are read. Runs are paired across sweeps by name.

Headroom around switches. A block holding a context switch (any kind, as
the task trace records it) is a switch block. At (before b, after a,
switch block s), a run leaves out the b blocks before every switch block,
the a blocks after it and, when s is set, the switch block itself; every
metric is recomputed over the blocks kept, and set against the same run
with nothing left out. (k - 1, k - 1, s) is sweep_summary.py's edge
setting k. Kernel-heavy blocks: at threshold x (0 to 100% in 5% steps) a
run leaves out every block whose kernel-mode share of the committed
instructions is above x.

Measured slices (SETS): the whole window (core cycles, infra included),
every slice but the replay infra's and the idle task's (the default), one
slice category of sweep_summary.CATEGORIES, or one program of the tools
category (its process name). Slices are measured as sweep_summary.py does:
cycles are their simulated time over the clock period, and the events of a
kept block are shared out across its slices by instruction overlap. A set
with under MIN_INSTS instructions kept has no value.

Frames: a frame is a switch block (block 0) and the k blocks before and
after it. In every frame each block's metric is divided by the frame's
block-0 value; the ratios are averaged over the run's frames (geometric
mean for IPC). Per switch kind (all, thread, process, kernel thread), for
every frame (at k = K, offsets cut to the chosen k on the page) and per k
for the unique frames, which hold no other switch block. A block counts
for a measured set only with at least FRAME_SHARE of its instructions in
it.

The per-run results are cached in <sweep>/summary/switch_study.json (one
entry per run, recomputed with --force or a different --max-blocks). The
page holds, per run, sweep, set and metric, the absolute value at every
setting; it normalises each run to its own full value and aggregates over
the shown checkpoints (geometric mean for IPC, arithmetic otherwise).
Writes <out>/switch.html and <out>/switch.data/, one script per sweep and
measured set with that set's values, number lists packed (pack()); the
page loads the ones it shows, so keep the two together. OUT defaults to
<first sweep>/switch.
"""

import argparse
import array
import base64
import bisect
import json
import math
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_views as pv  # noqa: E402
import sweep_summary as ss  # noqa: E402
import trace_analysis as ta  # noqa: E402
import window_view as wv  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent / "switch_view.html"
PLACEHOLDER = "__SWITCH_DATA__"
CACHE = "switch_study.json"
VERSION = 4

# Metrics shown, in order (keys of window_view.METRICS); those missing from
# a build are left out.
# The cache hierarchy (window_view.cache_keys) without the parts of the
# blocked cycles (MSHR, targets, write buffer).
KEYS = (("ipc", "user_share", "td_retiring", "td_badspec", "td_frontend",
         "td_backend", "l1i_mpki", "itlb_mpki", "icache_stall", "br_mpki",
         "btb_mispred_pki", "l1d_mpki", "l2_mpki", "dtlb_mpki", "l1i_lat",
         "l1d_lat")
        + tuple(k for k in wv.cache_keys()
                if not k.startswith("blk_") or k.count("_") == 1))
SPEEDUP = {"ipc"}
MAX_K = 8               # blocks before and after, 0..K
KSTEPS = 20             # kernel threshold in 100 / KSTEPS % steps
MIN_INSTS = ss.MIN_CAT_INSTS
USER = wv.CORE + "commitStats0.numUserInsts"
# Frames: a block counts for a measured set only when at least this share
# of its instructions is the set's.
FRAME_SHARE = 0.25
KINDS = (("all", None), ("thread", "switch_thread"),
         ("process", "switch_process"), ("kernel", "switch_kernel"))
ALL, NO_INFRA = "all", ss.NO_INFRA
DEFS = {m[0]: m for m in wv.METRICS}


def set_defs(progs):
    """The measured-slice choices: (key, label, description)."""
    out = [(NO_INFRA, "Without replay infra",
            "every slice but the replay infra's and the idle task's"),
           (ALL, "Whole window",
            "every block whole, core cycles; infra and idle included")]
    out += [(c, lab, desc) for c, lab, desc in ss.CATEGORIES]
    out += [("prog:" + p, p, f"the {p} processes of the tools category")
            for p in sorted(progs)]
    return out


class Acc:
    """Per measured-slice set, sums of [stats..., insts, ticks, cycles]
    per switch group and per kernel bucket."""

    def __init__(self, n, k):
        self.n, self.k = n + 3, k
        self.sw = [0.0] * self.n                      # switch blocks
        self.g = [[[0.0] * self.n for _ in range(k + 1)]
                  for _ in range(k + 1)]              # [da-1][db-1]
        self.kern = [[0.0] * self.n for _ in range(KSTEPS + 1)]

    def add(self, grp, kb, vec, f, insts, ticks, cycles):
        tail = (insts, ticks, cycles)
        tgt = self.sw if grp is None else self.g[grp[0] - 1][grp[1] - 1]
        for t in (tgt, self.kern[kb]):
            for i, v in enumerate(vec):
                if v:
                    t[i] += v * f
            for j, v in enumerate(tail):
                t[-3 + j] += v


def r3(x):
    """x to 3 significant digits (frame ratios: curves near 1)."""
    return float(f"{x:.3g}")


def vadd(a, b, sign=1.0):
    return [x + sign * y for x, y in zip(a, b)]


def frames(pb, blocks, anchors, kinds, iso, keys, nidx, whole, period, k):
    """Frame time series of one measured set: per switch kind (KINDS),
    {"n": frames, "c": {metric: [mean ratio at offsets -k..k]}} over every
    frame k blocks either side of a switch block (frames nearer the window
    ends are left out), and "u": per k = 1..K the same over the unique
    frames (no other switch block within k blocks), offsets -k..k. A ratio
    is a block's value over the same frame's switch-block value; the mean
    over frames is geometric for SPEEDUP metrics, else arithmetic. A block
    counts only with at least FRAME_SHARE of its instructions in the
    set; a frame whose switch block has no value (or zero) has no ratio."""
    nb = len(blocks)
    val = {x: [None] * nb for x in keys}
    for i, t in pb.items():
        if t[-3] < FRAME_SHARE * blocks[i]["insts"]:
            continue
        bb = {"insts": t[-3], "ticks": t[-2],
              "cycles": t[-1] if whole else t[-2] / period}
        for x in keys:
            try:
                y = DEFS[x][5][1](
                    lambda n: t[nidx[n]] if n in nidx else 0.0, bb)
                if math.isfinite(y):
                    val[x][i] = y
            except ZeroDivisionError:
                pass

    def series(sel, kk):
        out = {}
        for x in keys:
            geo, v = x in SPEEDUP, val[x]
            row = []
            for j in range(-kk, kk + 1):
                acc_, n = 0.0, 0
                for i in sel:
                    a, b = v[i], v[i + j]
                    if a is None or b is None or a == 0:
                        continue
                    if geo:
                        if a <= 0 or b <= 0:
                            continue
                        acc_ += math.log(b / a)
                    else:
                        acc_ += b / a
                    n += 1
                row.append(None if not n else r3(
                    math.exp(acc_ / n) if geo else acc_ / n))
            out[x] = row
        return out

    res = {}
    for kind, flag in KINDS:
        sel = [i for i in anchors if flag is None or flag in kinds[i]]
        full = [i for i in sel if i - k >= 0 and i + k < nb]
        if not full:
            continue
        r = {"n": len(full), "c": series(full, k), "u": []}
        for kk in range(1, k + 1):
            u = [i for i in sel if iso[i] >= kk and i - kk >= 0
                 and i + kk < nb]
            r["u"].append({"n": len(u), "c": series(u, kk)} if u else None)
        res[kind] = r
    return res


def run_study(args):
    """{name, insts, switches, sets: {key: {insts, grid, cov, kern, kcov}}}
    of one run (see the module docstring), or None."""
    d, k = args
    d = Path(d)
    trace = d / "tasktrace.jsonl"
    if not trace.exists():
        return None
    blocks, metrics, _ = wv.block_metrics(d, [])
    if not blocks:
        return None
    have = {m["key"] for m in metrics}
    keys = [x for x in KEYS if x in have]
    names = sorted(set().union(*(b["stats"] for b in blocks)))
    idx = {n: i for i, n in enumerate(names)}
    vecs = [[b["stats"].get(n, 0.0) for n in names] for b in blocks]
    period = pv.clock_period(d)
    events = ta.load_events(trace)
    tree = ta.Tree(events)
    lo, hi = blocks[0]["s"], blocks[-1]["e"]
    sw = [e for e in events if e["event"] == "switch"]
    inside = [e for e in sw if lo <= e["insts"] < hi]
    before = [e for e in sw if e["insts"] <= lo]
    if not before:
        return None
    starts = [b["s"] for b in blocks]
    nb = len(blocks)
    # Switch group of each block: None for a switch block, else (da, db),
    # the distance in blocks from the last switch block before it and to
    # the next one after it, capped at k + 1.
    hit = [False] * nb
    for e in inside:
        hit[bisect.bisect_right(starts, e["insts"]) - 1] = True
    da, last = [k + 1] * nb, None
    for i in range(nb):
        if hit[i]:
            last = i
        elif last is not None:
            da[i] = min(k + 1, i - last)
    db, nxt = [k + 1] * nb, None
    for i in range(nb - 1, -1, -1):
        if hit[i]:
            nxt = i
        elif nxt is not None:
            db[i] = min(k + 1, nxt - i)
    grp = [None if hit[i] else (da[i], db[i]) for i in range(nb)]
    # Kernel bucket: the lowest threshold step that keeps the block.
    kb = []
    for b, v in zip(blocks, vecs):
        user = v[idx[USER]] if USER in idx else b["insts"]
        ks = max(0.0, 1 - user / b["insts"])
        kb.append(min(KSTEPS, max(0, math.ceil(ks * KSTEPS - 1e-9))))

    oc = {t for t, ns in tree.names.items() if ns[-1] == "opencode"}
    accs, set_insts = {}, {}
    # Frames need each block's metrics per set: the stats the formulas read
    # (found by evaluating each once), plus insts, ticks and cycles.
    used = set()

    def rec(n):
        used.add(n)
        return 1.0
    for x in keys:
        try:
            DEFS[x][5][1](rec, {"insts": 1e6, "cycles": 1e6, "ticks": 1e6})
        except ZeroDivisionError:
            pass
    need = [idx[n] for n in sorted(used) if n in idx]
    nidx = {names[j]: q for q, j in enumerate(need)}
    per_block = {}

    def pb_add(key, i, vec, f, insts, ticks, cycles):
        t = per_block.setdefault(key, {}).get(i)
        if t is None:
            t = per_block[key][i] = [0.0] * (len(need) + 3)
        for q, j in enumerate(need):
            t[q] += vec[j] * f
        t[-3] += insts
        t[-2] += ticks
        t[-1] += cycles

    def acc(key):
        if key not in accs:
            accs[key] = Acc(len(names), k)
        return accs[key]

    def piece_sets(task):
        c = ss.category(task, tree, oc)
        out = [c]
        if c != "infra" and task["tgid"] != 0:
            out.append(NO_INFRA)
        if c == "tools":
            out.append("prog:" + task["process"])
        return out

    for i, b in enumerate(blocks):
        acc(ALL).add(grp[i], kb[i], vecs[i], 1.0, b["insts"], b["ticks"],
                     b["cycles"])
        pb_add(ALL, i, vecs[i], 1.0, b["insts"], b["ticks"], b["cycles"])
    # Slices: cut at every switch, a slice to the task switched in; each
    # block shared out across the slices it overlaps.
    cuts = ([(lo, blocks[0]["t0"], before[-1]["next"])]
            + [(e["insts"], e["tick"], e["next"]) for e in inside if e["insts"] > lo]
            + [(hi, blocks[-1]["t0"] + blocks[-1]["ticks"], None)])
    cut_at = [c[0] for c in cuts]
    for i, b in enumerate(blocks):
        j = bisect.bisect_right(cut_at, b["s"]) - 1
        b_t1 = b["t0"] + b["ticks"]
        while j + 1 < len(cuts) and cuts[j][0] < b["e"]:
            (s, ts, task), (e, te, _) = cuts[j], cuts[j + 1]
            ov = min(e, b["e"]) - max(s, b["s"])
            if ov > 0:
                tov = (b["ticks"] if s <= b["s"] and e >= b["e"]
                       else max(0, min(te, b_t1) - max(ts, b["t0"])))
                for key in piece_sets(task):
                    acc(key).add(grp[i], kb[i], vecs[i], ov / b["insts"], ov,
                                 tov, tov / period)
                    pb_add(key, i, vecs[i], ov / b["insts"], ov, tov,
                           tov / period)
                    set_insts[key] = set_insts.get(key, 0) + ov
            j += 1
    set_insts[ALL] = hi - lo

    def values(v, whole):
        insts, ticks = v[-3], v[-2]
        if insts < MIN_INSTS:
            return {x: None for x in keys}
        cyc = v[-1] if whole else ticks / period
        bb = {"insts": insts, "ticks": ticks, "cycles": cyc}
        out = {}
        for x in keys:
            try:
                y = DEFS[x][5][1](lambda n: v[idx[n]] if n in idx else 0.0,
                                  bb)
                out[x] = ss.r4(y) if math.isfinite(y) else None
            except ZeroDivisionError:
                out[x] = None
        return out

    res = {}
    for key, a in accs.items():
        if set_insts.get(key, 0) < MIN_INSTS:
            continue
        whole = key == ALL
        n = a.n
        # 2-D prefix sums over the groups: P[x][y] = sum of da <= x + 1,
        # db <= y + 1.
        P = [[[0.0] * n for _ in range(k + 1)] for _ in range(k + 1)]
        for x in range(k + 1):
            row = [0.0] * n
            for y in range(k + 1):
                row = vadd(row, a.g[x][y])
                P[x][y] = vadd(P[x - 1][y], row) if x else row
        total = vadd(P[k][k], a.sw)
        full = total[-3]
        grid = {x: [] for x in keys}
        cov = []
        for s in (0, 1):
            for bef in range(k + 1):
                for aft in range(k + 1):
                    # dropped: da <= aft or db <= bef (plus the switch
                    # blocks with s)
                    drop = [0.0] * n
                    if aft:
                        drop = vadd(drop, P[aft - 1][k])
                    if bef:
                        drop = vadd(drop, P[k][bef - 1])
                    if aft and bef:
                        drop = vadd(drop, P[aft - 1][bef - 1], -1.0)
                    if s:
                        drop = vadd(drop, a.sw)
                    kept = vadd(total, drop, -1.0)
                    for x, val in values(kept, whole).items():
                        grid[x].append(val)
                    cov.append(ss.r4(kept[-3] / full) if full else None)
        kern = {x: [] for x in keys}
        kcov = []
        run = [0.0] * n
        for t in range(KSTEPS + 1):
            run = vadd(run, a.kern[t])
            for x, val in values(run, whole).items():
                kern[x].append(val)
            kcov.append(ss.r4(run[-3] / full) if full else None)
        res[key] = {"insts": int(full), "grid": grid, "cov": cov,
                    "kern": kern, "kcov": kcov}
    # Kinds of the switches in each switch block, and each switch block's
    # isolation: the blocks between it and the nearest other switch block
    # (a frame of k is unique when that is at least k).
    kinds = [set() for _ in range(nb)]
    for e in inside:
        kinds[bisect.bisect_right(starts, e["insts"]) - 1].update(
            ta.event_kinds(e, tree))
    anchors = [i for i in range(nb) if hit[i]]
    iso = {}
    for q, i in enumerate(anchors):
        p_ = i - anchors[q - 1] - 1 if q else nb
        n_ = anchors[q + 1] - i - 1 if q + 1 < len(anchors) else nb
        iso[i] = min(p_, n_)
    for key in res:
        res[key]["frames"] = frames(
            per_block.get(key, {}), blocks, anchors, kinds, iso, keys, nidx,
            key == ALL, period, k)
    m = re.match(r"\d{8}-\d{6}-(.+?)(-o3window.*)?$", d.name)
    return {"name": m.group(1) if m else d.name, "insts": hi - lo,
            "switches": len(inside), "switch_blocks": sum(hit), "blocks": nb,
            "k": k,
            "sets": res}


def study_sweep(path, k, jobs, force):
    """{run name: result} of a sweep, from its cache when it is current."""
    runs = [(n, d) for su, n, d in ss.run_dirs([path]) if su == "agentic"]
    # a sweep caches in its summary directory; a single run does not
    cache = None if (path / "intervals.csv").exists() else \
        path / "summary" / CACHE
    old = {}
    if cache and cache.exists() and not force:
        c = json.loads(cache.read_text())
        if c.get("version") == VERSION and c.get("k") == k:
            old = c["runs"]
    todo = [(n, d) for n, d in runs if n not in old]
    if todo:
        print(f"{path}: {len(todo)} runs to read", file=sys.stderr)
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            for (n, _), r in zip(todo, ex.map(run_study,
                                              [(str(d), k) for _, d in todo])):
                if r:
                    old[n] = r
    out = {n: old[n] for n, _ in runs if n in old}
    if cache and todo:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"version": VERSION, "k": k,
                                     "runs": out}, separators=(",", ":")))
    return out


# Page packing: every list of numbers (and None) becomes "~" + base64 of
# little-endian 16-bit codes: 0 None, 1 zero, else
# round(ln(v) * PACK_SCALE) + 32768 clamped to 2..65535, i.e. 0.05%
# relative precision from about 1e-7 to 1e7. Negative values are stored as
# zero: the only ones are top-down shares of single blocks a hair below 0
# (bad speculation down to -3e-5, in frame ratios).
# switch_view.html unpacks them on load.
PACK_SCALE = 2000


def pack(x):
    if isinstance(x, dict):
        return {k: pack(v) for k, v in x.items()}
    if isinstance(x, list):
        if x and all(v is None or isinstance(v, (int, float))
                     and not isinstance(v, bool) for v in x):
            codes = array.array("H", (
                0 if v is None or not math.isfinite(v) else 1 if v <= 0 else
                min(65535, max(2, round(math.log(v) * PACK_SCALE) + 32768))
                for v in x))
            if sys.byteorder != "little":
                codes.byteswap()
            return "~" + base64.b64encode(codes.tobytes()).decode()
        return [pack(v) for v in x]
    return x


DATA_DIR = "switch.data"


def write_page(model, per, out, inline=False):
    """<out>/switch.html (the model, without the per-set values) and
    <out>/switch.data/<sweep>-<set>.js, one per sweep and measured set:
    SWDATA(sweep, set key, {run: values}), packed. The page loads the
    files of the shown sweeps and the chosen set when it needs them. With
    inline, no folder: the values go into the page as JSON blocks
    (id swd-<sweep>-<set>) that it decodes when it needs them."""
    data = out / DATA_DIR
    if not inline:
        data.mkdir(parents=True, exist_ok=True)
        for f in data.glob("*.js"):
            f.unlink()
    blocks = []
    files = []
    for i, runs in enumerate(per):
        files.append({})
        for j, st in enumerate(model["sets"]):
            key = st["key"]
            vals = {n: r["sets"][key] for n, r in runs.items()
                    if key in r["sets"]}
            if not vals:
                continue
            blob = json.dumps(pack(vals), separators=(",", ":"))
            if inline:
                blocks.append(f'<script type="application/json" '
                              f'id="swd-{i}-{j}">'
                              + blob.replace("</", "<\\/") + "</script>")
                files[i][key] = f"#swd-{i}-{j}"
                continue
            name = f"{i}-{j}.js"
            (data / name).write_text(
                f"SWDATA({i},{json.dumps(key)},{blob});\n")
            files[i][key] = f"{DATA_DIR}/{name}"
    model = dict(model, files=files)
    blob = json.dumps(model, separators=(",", ":"))
    page = TEMPLATE.read_text().replace(PLACEHOLDER,
                                        blob.replace("</", "<\\/"))
    if inline:
        # before the page's script, so they are parsed when it runs
        anchor = '<script id="data"'
        page = page.replace(anchor, "\n".join(blocks) + "\n" + anchor, 1)
    page = ('<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, '
            'initial-scale=1">\n' + page + "\n</html>\n")
    (out / "switch.html").write_text(page)
    old = out / "switch.view.json"
    if old.exists():
        old.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("sweeps", nargs="+", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--labels", help="comma-separated sweep labels")
    ap.add_argument("--max-blocks", type=int, default=MAX_K,
                    help=f"largest before/after block count (default {MAX_K})")
    ap.add_argument("-j", "--jobs", type=int, default=8)
    ap.add_argument("--force", action="store_true",
                    help="recompute every run, ignoring the caches")
    ap.add_argument("--inline", action="store_true",
                    help="one self-contained switch.html, no switch.data/ "
                    "(large: limit it with --sets)")
    ap.add_argument("--sets", help="comma-separated measured sets to "
                    "include (keys: noinfra, all, harness, tools, git, "
                    "infra, other, prog:<name>); default every set")
    a = ap.parse_args()
    labels = a.labels.split(",") if a.labels else [p.name for p in a.sweeps]
    if len(labels) != len(a.sweeps):
        sys.exit("--labels: one label per sweep")
    per = [study_sweep(p, a.max_blocks, a.jobs, a.force) for p in a.sweeps]
    if a.sets:
        want = set(a.sets.split(","))
        per = [{n: dict(r, sets={k: v for k, v in r["sets"].items()
                                 if k in want})
                for n, r in runs.items()} for runs in per]
    names = sorted(set().union(*per), key=str)
    progs = {s[5:] for r in per for x in r.values() for s in x["sets"]
             if s.startswith("prog:")}
    have_sets = {s for r in per for x in r.values() for s in x["sets"]}
    keys = [x for x in KEYS if any(x in st["grid"] for r in per
                                   for v in r.values()
                                   for st in v["sets"].values())]
    model = {
        "version": VERSION, "k": a.max_blocks, "ksteps": KSTEPS,
        "name": " · ".join(str(p) for p in a.sweeps),
        "sweeps": [{"dir": str(p), "label": lab}
                   for p, lab in zip(a.sweeps, labels)],
        "metrics": [{"key": x, "group": DEFS[x][1], "label": DEFS[x][2],
                     "unit": DEFS[x][3], "desc": DEFS[x][4]} for x in keys],
        "speedup": sorted(SPEEDUP),
        "sets": [{"key": s, "label": lab, "desc": desc}
                 for s, lab, desc in set_defs(progs) if s in have_sets],
        # per run and sweep, what the header needs and the sets it has;
        # the values come from the data files
        "runs": [{"name": n, "s": [
            {**{x: r[n][x] for x in ("insts", "switches", "switch_blocks",
                                     "blocks") if x in r[n]},
             "have": sorted(r[n]["sets"])} if n in r else None
            for r in per]} for n in names],
    }
    out = a.out or a.sweeps[0] / "switch"
    out.mkdir(parents=True, exist_ok=True)
    write_page(model, per, out, a.inline)
    print(f"{out}/switch.html: {len(names)} checkpoints, "
          f"{len(a.sweeps)} sweeps", file=sys.stderr)


if __name__ == "__main__":
    main()
