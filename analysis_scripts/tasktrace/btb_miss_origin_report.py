#!/usr/bin/env python3
"""Interactive page (report.html) for a btb_miss_origin.py output.

The same kind of page as switch_footprint_report.py (its style and chart
code are reused, so the two look alike): one self-contained HTML file, no
network, for the matched BTB misses in the stats window of each group and of
all groups but the replay driver, user and kernel code together or apart:

  - BTB misses by where the branch was taken before, by the miss's position
    in its slice, after switch-in and before switch-out: taken in this
    slice, 1, 2, 3-4, ... 65+ of the thread's slices ago, only by other
    threads, executed but never taken, never executed; per 1,000
    instructions at that position, counts or shares;
  - the same split by branch type;
  - a switch from the misses to all committed taken branches, classed the
    same way, on those charts;
  - at switch-in, the distinct taken branches the thread took in its last
    1, 2, 4, ... 64 slices (mean per switch-in, with the BTB's size) and
    the share of the misses whose branch it last took in them;
  - a table under every chart.

usage: btb_miss_origin_report.py OUT [--run RUN]
       btb_miss_origin_report.py --suite RUN [RUN ...] -o PAGE.html
  OUT      a btb_miss_origin output directory (RUN defaults to its parent)
  --suite  one page over several runs: a task selector with every task and
           all of them pooled (every miss counts once)
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import btb_miss_origin as bmo  # noqa: E402
import switch_footprint_report as sfr  # noqa: E402

# Origin classes, bottom of the stack first.
ORIGINS = ("same", "age1", "age2", "age3-4", "age5-8", "age9-16",
           "age17-32", "age33-64", "age65+", "other", "exec", "never")
NPOS = 16      # position in slice: <1K, 1-2K, ..., 8-16M, 16M+
NSD = 26       # stack distance: 0, 1, 2-3, ..., 2^23-2^24, more
NEV = 36       # cycles since eviction, log2 buckets
NREC = 7       # last 1, 2, 4, ... 64 slices (btb_miss_origin.cc)
# taken.tsv row kinds: position after switch-in ("s"), before switch-out
# ("e"), branch type ("t"), stack distance ("d"); -> aggregate key, buckets.
KINDS = {"s": ("tpos", NPOS), "e": ("tout", NPOS), "t": ("ttype", 8),
         "d": ("tsd", NSD)}
RELS = ("same thread", "same process", "opencode", "opencode git", "tools",
        "other", "kernel", "driver")
TYPES = ("DirectCond", "DirectUncond", "CallDirect", "CallIndirect",
         "IndirectUncond", "IndirectCond", "Return")


def origin(m):
    if m["seen"] == "none":
        return "never"
    if m["seen"] == "executed":
        return "exec"
    a = int(m["self_age"])
    if a < 0:
        return "other"
    if a == 0:
        return "same"
    return ORIGINS[1 + min((a - 1).bit_length(), 7)]


def pos_bucket(off):
    return 0 if off < 1024 else min(off.bit_length() - 10, NPOS - 1)


def pos_insts(length):
    """Instructions of a slice of this length at each position bucket."""
    v = [0] * NPOS
    for b in range(NPOS):
        lo = 0 if b == 0 else 1024 << (b - 1)
        hi = 1024 << b if b < NPOS - 1 else float("inf")
        v[b] = max(0, min(length, hi) - lo)
    return v


def zero(n):
    return [0] * n


def add(a, b):
    """Add the list b into a, element by element."""
    for i, v in enumerate(b):
        a[i] += v
    return a


def slice_sums(slices):
    """What the page needs from a set of slices, in a form that adds up:
    instructions per position, taken branches per class, and per user (u)
    and kernel (k) code the switch-in record sizes and the switch-out tail
    sizes, summed with their count."""
    agg = {"n": 0, "insts": zero(NPOS), "taken": {},
           "rec": {c: zero(NREC) for c in "uk"},
           "tail": {c: zero(NPOS) for c in "uk"}, "recs": []}
    for c in "uk":
        agg["taken"][c] = {name: [zero(n) for _ in ORIGINS]
                           for name, n in KINDS.values()}
    for s in slices:
        agg["n"] += 1
        for b, n in enumerate(pos_insts(s["len"])):
            agg["insts"][b] += n
        for code, kind, b, counts in s.get("taken", ()):
            arr = agg["taken"][code][KINDS[kind][0]]
            for o, n in enumerate(counts):
                arr[o][b] += n
        r = {}
        for c in "uk":
            v = [int(x) for x in s["rec_" + c].split(",")]
            r[c] = v
            add(agg["rec"][c], v)
            add(agg["tail"][c], [int(x) for x in s["tail_" + c].split(",")])
        # Each switch-in's total, for the median.
        agg["recs"].append([a + b for a, b in zip(r["u"], r["k"])])
    return agg


def merge(aggs):
    out = None
    for a in aggs:
        if out is None:
            out = json.loads(json.dumps(a))
            continue
        out["n"] += a["n"]
        add(out["insts"], a["insts"])
        for c in "uk":
            for name in out["taken"][c]:
                for o in range(len(ORIGINS)):
                    add(out["taken"][c][name][o], a["taken"][c][name][o])
            add(out["rec"][c], a["rec"][c])
            add(out["tail"][c], a["tail"][c])
        out["recs"] += a["recs"]
    return out


def median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else 0


def entry(key, label, misses, agg):
    """Page data of one set of misses and the slices they come from."""
    if not misses:
        return None
    insts = agg["insts"]
    n_sl = max(agg["n"], 1)
    sides = {}
    for side in ("all", "u", "k"):
        ms = [m for m in misses
              if side == "all" or m["kernel"] == ("1" if side == "k" else "0")]
        pos = {o: zero(NPOS) for o in ORIGINS}
        out = {o: zero(NPOS) for o in ORIGINS}
        outd = {o: zero(NPOS) for o in ORIGINS}
        typ = {o: zero(len(TYPES) + 1) for o in ORIGINS}
        sd = {o: zero(NSD) for o in ORIGINS}
        ago = {o: zero(NEV) for o in ORIGINS}
        ev = {r: [0, 0] for r in RELS}
        evt = {r: zero(NEV) for r in ("self", "process", "others")}
        n = {"misses": len(ms), "taken": 0, "evicted": 0, "cold": 0,
             "early": 0, "fit": 0, "wrong": 0}
        for m in ms:
            o = origin(m)
            pos[o][pos_bucket(int(m["off"]))] += 1
            out[o][pos_bucket(m["to_end"])] += 1
            d = int(m.get("out_dist", -1))
            if d >= 0:
                outd[o][pos_bucket(d)] += 1
            t = m["type"]
            typ[o][TYPES.index(t) if t in TYPES else len(TYPES)] += 1
            d = int(m["sdist"])
            if d >= 0:
                sd[o][min(d.bit_length(), NSD - 1)] += 1
            a = int(m["ago"])
            if a >= 0:
                ago[o][min(a.bit_length(), NEV - 1)] += 1
                n["taken"] += m["seen"] == "taken"
                n["fit"] += d < bmo.BTB_ENTRIES and m["seen"] == "taken"
            n["early"] += int(m["off"]) < bmo.EARLY
            n["cold"] += m["btb"] == "cold"
            if m["btb"] == "evicted" and m["evictor_group"] in ev:
                n["evicted"] += 1
                wrong = m["evictor_committed"] == "0"
                n["wrong"] += wrong
                ev[m["evictor_group"]][wrong] += 1
                c = int(m["evict_cycles"])
                who = "self" if m["evictor_group"] == "same thread" else \
                    "process" if m["evictor_group"] == "same process" \
                    else "others"
                evt[who][min(max(c, 0).bit_length(), NEV - 1)] += 1
        codes = "uk" if side == "all" else side
        tk = {}
        for name, nb in KINDS.values():
            tk[name] = {o: [sum(agg["taken"][c][name][i][b] for c in codes)
                            for b in range(nb)]
                        for i, o in enumerate(ORIGINS)}
        rec = [sum(agg["rec"][c][i] for c in codes) / n_sl
               for i in range(NREC)]
        tail = [sum(agg["tail"][c][i] for c in codes) / n_sl
                for i in range(NPOS)]
        sides[side] = {"n": n, "pos": pos, "out": out, "outd": outd,
                       "type": typ, "sd": sd, "ago": ago, "ev": ev,
                       "evt": evt, "rec": rec, "tail": tail, **tk}
    rec_med = [median([r[i] for r in agg["recs"]]) for i in range(NREC)]
    return {"key": key, "label": label, "slices": agg["n"],
            "insts": insts, "rec_med": rec_med, "sides": sides}


def group_sums(slices):
    """slice_sums of each group's slices."""
    return {g: slice_sums([s for s in slices if s["group"] == g])
            for g in bmo.GROUPS}


def group_entries(misses, sums):
    """Entries for all but the driver, then each group present."""
    sets = [("all", "All but the replay driver",
             [m for m in misses if m["group"] != "driver"],
             merge(sums[g] for g in bmo.GROUPS if g != "driver"))]
    sets += [(g, bmo.GROUP_LABELS[g],
              [m for m in misses if m["group"] == g], sums[g])
             for g in bmo.GROUPS if g != "driver"]
    return [e for e in (entry(*x) for x in sets if x[2]) if e]


def window(run, out):
    """The run's matched misses in the stats window, and slice_sums of its
    slices there by group."""
    slices, misses = bmo.load(run, out)
    taken = out / "taken.tsv"
    if not taken.exists():
        sys.exit(f"{taken} missing: rerun btb_miss_origin.py on {run}")
    with open(taken) as f:
        next(f)
        for line in f:
            c = line.split("\t")
            s = slices[int(c[0])]
            if s["in_window"]:
                s.setdefault("taken", []).append(
                    (c[1], c[2], int(c[3]), [int(x) for x in c[4:]]))
    rows = []
    for m in misses:
        if m["line"] == "-1":
            continue
        s = slices[int(m["slice"])]
        if s["in_window"]:
            rows.append(dict(m, group=s["group"],
                             to_end=s["len"] - 1 - int(m["off"]),
                             evictor_group=bmo.evictor_relation(m, slices)))
    return rows, group_sums([s for s in slices.values() if s["in_window"]])


def page_data(runs):
    per = [(run.name,) + window(run, out) for run, out in runs]
    tasks = []
    if len(per) > 1:
        tasks.append({"key": "all", "label": f"All {len(per)} tasks, "
                      "misses pooled", "groups": group_entries(
                          [m for _, ms, _ in per for m in ms],
                          {g: merge(ss[g] for _, _, ss in per)
                           for g in bmo.GROUPS})})
    for name, ms, ss in per:
        tasks.append({"key": name, "label": name,
                      "groups": group_entries(ms, ss)})
    first = runs[0][0]
    return {"title": first.name if len(runs) == 1
            else f"{len(runs)} agentic tasks",
            "sweep": first.parent.parent.name, "btb": bmo.BTB_ENTRIES,
            "early": bmo.EARLY, "types": list(TYPES) + ["other"],
            "rels": list(RELS),
            "rel_labels": [bmo.GROUP_LABELS.get(r, r) for r in RELS],
            "tasks": tasks}


def shared():
    """The style sheet and the chart helpers of switch_footprint_report."""
    p = sfr.PAGE
    style = p[p.index("<style>") + 7:p.index("</style>")]
    js = p[p.index("const NS ="):p.index("const T = () =>")]
    return style, js


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BTB misses and where they come from: __RUN__</title>
<style>
__STYLE__
.viz-root { --s-same: #1a7f64; --s-other: #6a4ce2; --s-exec: #a3a3a3;
  --s-wrong: #f47230; }
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    --s-same: #3fbf98; --s-other: #9887ef; --s-exec: #6b6b6b;
    --s-wrong: #e76624; }
}
:root[data-theme="dark"] .viz-root { --s-same: #3fbf98; --s-other: #9887ef;
  --s-exec: #6b6b6b; --s-wrong: #e76624; }
</style>
</head>
<body>
<div class="viz-root">
<h1>BTB misses and where they come from</h1>
<p class="sub" id="sub"></p>
<div class="filters">
  <label>Task <select id="task"></select></label>
  <label>Group <select id="group"></select></label>
  <label>Code <span class="seg" id="side"><button data-v="all">user and kernel</button><button data-v="u">user</button><button data-v="k">kernel</button></span></label>
  <label>Branches <span class="seg" id="what"><button data-v="miss">misses</button><button data-v="taken">all taken</button></span></label>
  <label>Show <span class="seg" id="mode"><button data-v="count">counts</button><button data-v="share">share</button></span></label>
  <label class="theme">Theme <span class="seg" id="theme"><button data-v="">auto</button><button data-v="light">light</button><button data-v="dark">dark</button></span></label>
</div>
<div class="tiles" id="tiles"></div>

<div class="grid2">
  <div class="card"><h2 data-what="after switch-in">Misses by position after switch-in</h2>
    <p class="cap">BTB misses (or, with <i>all taken</i>, all committed taken branches) per 1,000 instructions committed at that position in a slice (instructions since switch-in), by where the branch was taken before: by this thread how many of its slices ago (darker = more recent), only by other threads, never taken, never executed. Under each position: the instructions committed there. The table gives the misses per 1,000 taken branches.</p>
    <div class="legend" data-legend="org"></div><div id="c-pos"></div></div>
  <div class="card"><h2 data-what="before switch-out">Misses by position before switch-out</h2>
    <p class="cap">The same, by the instructions left before the slice's switch-out (&lt;1K: the last 1,000 instructions).</p>
    <div class="legend" data-legend="org"></div><div id="c-out"></div></div>
</div>

<div class="grid2">
  <div class="card"><h2 data-what="by branch type">Misses by branch type</h2>
    <p class="cap">The same classes for each branch type, as gem5 types them (for all taken branches, from the mnemonic).</p>
    <div class="legend" data-legend="org"></div><div id="c-type"></div></div>
  <div class="card"><h2>The thread's last N slices, at switch-in</h2>
    <p class="cap">Columns: distinct taken branches this thread took in its last N slices, the mean over its switch-ins (user and kernel code), with the BTB's size. Under each: the share of the misses whose branch the thread last took 1 to N of its slices ago, the most that branches from those slices could cover (misses on branches taken in the same slice, by other threads only, or never, are outside it). The table adds the median per switch-in.</p>
    <div class="legend" data-legend="rec"></div><div id="c-rec"></div></div>
</div>
<div id="tip" role="tooltip"></div>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById("data").textContent);
const WHOLE = -1;
__JS__
const ORG = [["same", "this slice", "--s-same"], ["age1", "1 slice ago", "--a1"], ["age2", "2 ago", "--a2"], ["age3-4", "3–4 ago", "--a3"], ["age5-8", "5–8 ago", "--a4"], ["age9-16", "9–16 ago", "--a5"], ["age17-32", "17–32 ago", "--a6"], ["age33-64", "33–64 ago", "--a7"], ["age65+", "65+ ago", "--a8"], ["other", "only other threads", "--s-other"], ["exec", "executed, never taken", "--s-exec"], ["never", "never executed", "--s-new"]];
const REC = [["u", "user code", "--a2"], ["k", "kernel code", "--a6"]];
const state = { task: D.tasks[0].key, group: "all", side: "all", mode: "count", what: "miss" };
const taken = () => state.what === "taken";
const T = () => D.tasks.find(t => t.key === state.task);
const G = () => T().groups.find(g => g.key === state.group) || T().groups[0];
const P = () => G().sides[state.side];
const share = () => state.mode === "share";

function legends() {
  for (const [name, list] of [["org", ORG], ["rec", REC]])
    document.querySelectorAll(`[data-legend="${name}"]`).forEach(L => {
      L.replaceChildren();
      for (const [, lab, v] of list) {
        const s = el("span", {}, L); const i = el("i", {}, s); i.style.background = css(v);
        s.appendChild(document.createTextNode(lab));
      }
    });
}
const kfmt = n => n >= 1 << 20 ? (n / (1 << 20)) + "M" : n >= 1024 ? (n / 1024) + "K" : String(n);
const posLabel = b => b === 0 ? "<1K" : b === 15 ? "16M+" : kfmt(1024 << (b - 1)) + "–" + kfmt(1024 << b);

function renderTiles() {
  const g = G(), n = P().n, host = document.getElementById("tiles"); host.replaceChildren();
  const insts = g.insts.reduce((a, b) => a + b, 0);
  const tiles = [
    ["BTB misses", n.misses.toLocaleString(), `${fmt(1000 * n.misses / insts)} per 1,000 instructions`],
    ["Per taken branch", fmt(1000 * n.misses / sumAll(P().tpos)), "misses per 1,000 committed taken branches"],
    ["Taken before", pct(n.taken, n.misses), "the BTB could have held it"],
    ["Evicted entries", pct(n.evicted, n.misses), `cold (never inserted): ${pct(n.cold, n.misses)}`],
    [`First ${kfmt(D.early)} of a slice`, pct(n.early, n.misses), "of the misses"],
  ];
  for (const [l, v, t] of tiles) {
    const d = el("div", { class: "tile" }, host);
    el("div", { class: "label" }, d, l); el("div", { class: "value" }, d, v); el("div", { class: "note" }, d, t);
  }
}

const sumAll = v => Object.values(v).reduce((a, x) => a + x.reduce((b, y) => b + y, 0), 0);
const colSum = (v, i) => Object.values(v).reduce((a, x) => a + x[i], 0);

// Stacked columns of ORG classes. get(o, i) = value; labels, subs per column.
// ratio(i) = [misses, taken branches] adds a misses-per-1K-taken column.
function orgChart(id, n, labels, get, { subs = null, subName = "insts", unit = "misses", head = "", ratio = null } = {}) {
  const host = document.getElementById(id);
  const cols = [];
  for (let i = 0; i < n; i++)
    cols.push({ label: labels(i), sub: subs ? subs(i) : null, tip: head + labels(i),
                parts: ORG.map(([o, lab, v]) => ({ v: get(o, i), color: css(v), name: lab })) });
  if (!cols.some(c => c.parts.some(p => p.v > 0))) {
    host.replaceChildren(); el("p", { class: "cap" }, host, "None here."); return;
  }
  stacked(host, cols, { share: share() });
  if (subs) host.querySelectorAll("svg text.sub").forEach(t => { if (t.textContent === "slices") t.textContent = subName; });
  table(host, [head || "", unit].concat(ratio ? ["misses per 1K taken"] : [], ORG.map(o => o[1])), cols.map((c, i) => {
    const t = c.parts.reduce((a, p) => a + p.v, 0);
    const r = ratio ? ratio(i) : null;
    return [c.label, fmt(t)].concat(r ? [r[1] ? fmt(1000 * r[0] / r[1]) : "–"] : [], c.parts.map(p => pct(p.v, t)));
  }));
}

// Stacked columns with a dashed reference level. cols as stacked(), with sub.
function refBars(host, cols, ref, refLabel) {
  host.replaceChildren();
  const W = 560, H = 230, ml = 44, mr = 8, mt = 10, mb = 40;
  const svg = el("svg:svg", { viewBox: `0 0 ${W} ${H}`, role: "img" }, host);
  const tot = c => c.parts.reduce((a, p) => a + p.v, 0);
  const ymax = niceMax(Math.max(ref * 1.05, ...cols.map(tot)));
  const pw = W - ml - mr, ph = H - mt - mb, band = pw / cols.length, bw = Math.min(28, band * 0.6);
  const y = v => mt + ph - (v / ymax) * ph, nt = ticks(ymax);
  for (let i = 0; i <= nt; i++) {
    const v = ymax * i / nt;
    el("svg:line", { class: i ? "grid" : "axis", x1: ml, x2: W - mr, y1: y(v), y2: y(v) }, svg);
    el("svg:text", { x: ml - 6, y: y(v) + 4, "text-anchor": "end" }, svg, fmt(v));
  }
  el("svg:text", { x: ml - 6, y: H - 8, "text-anchor": "end", class: "sub" }, svg, "cover");
  cols.forEach((c, i) => {
    const cx = ml + band * i + band / 2, t = tot(c), g = el("svg:g", { class: "col" }, svg);
    let acc = 0;
    c.parts.filter(p => p.v > 0).forEach((p, k) => {
      const y0 = y(acc), y1 = y(acc + p.v); acc += p.v;
      const h = Math.max(0, y0 - y1 - (k ? 2 : 0));
      if (h > 0) { const r = el("svg:rect", { x: cx - bw / 2, y: y1, width: bw, height: h }, g); r.style.fill = p.color; }
    });
    el("svg:text", { x: cx, y: H - 22, "text-anchor": "middle" }, svg, c.label);
    el("svg:text", { x: cx, y: H - 8, "text-anchor": "middle", class: "sub" }, svg, c.sub);
    const hit = el("svg:rect", { class: "hit", x: cx - band / 2, y: mt, width: band, height: ph, tabindex: 0 }, svg);
    const on = ev => { g.classList.add("hover"); showTip(ev, c.tip, c.parts.map(p => ({ color: p.color, value: fmt(p.v), label: p.name })).concat([{ value: fmt(t), label: "distinct taken branches" }, { value: c.sub, label: "of the misses covered" }])); };
    hit.addEventListener("pointermove", on);
    hit.addEventListener("focus", () => { const b = hit.getBoundingClientRect(); on({ clientX: b.right, clientY: b.top }); });
    const off = () => { g.classList.remove("hover"); hideTip(); };
    hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  });
  el("svg:line", { class: "axis", x1: ml, x2: W - mr, y1: y(ref), y2: y(ref), "stroke-dasharray": "3 3" }, svg);
  el("svg:text", { x: ml + 4, y: y(ref) - 4 }, svg, refLabel);
}

function render() {
  legends(); renderTiles();
  const g = G(), p = P();
  const tk = taken(), noun = tk ? "taken branches" : "misses";
  document.querySelectorAll("h2[data-what]").forEach(h => {
    const w = h.dataset.what;
    h.textContent = (tk ? "Taken branches " : "Misses ") + (w.startsWith("by") ? w : "by position " + w);
  });
  const rate = (a, b) => (o, i) => g.insts[i] ? 1000 * (tk ? b : a)[o][i] / g.insts[i] : 0;
  orgChart("c-pos", 16, posLabel, rate(p.pos, p.tpos),
           { subs: i => fmt(g.insts[i]), unit: noun + " per 1K instructions", head: "after switch-in ", ratio: i => [colSum(p.pos, i), colSum(p.tpos, i)] });
  orgChart("c-out", 16, posLabel, rate(p.out, p.tout),
           { subs: i => fmt(g.insts[i]), unit: noun + " per 1K instructions", head: "before switch-out ", ratio: i => [colSum(p.out, i), colSum(p.tout, i)] });
  // The thread's last N slices at switch-in: their distinct taken branches
  // and the misses they could cover (taken 1 to N slices ago).
  const cum = []; { let a = 0; ORG.slice(1, 8).forEach(([o]) => { a += p.pos[o].reduce((x, y) => x + y, 0); cum.push(a); }); }
  const tot = P().n.misses, recN = [1, 2, 4, 8, 16, 32, 64];
  const recOf = s => state.side === "all" ? G().sides[s].rec : s === state.side ? p.rec : null;
  const rcols = recN.map((N, i) => ({ label: String(N), sub: pct(cum[i], tot), tip: `last ${N} slice${N > 1 ? "s" : ""}`,
    parts: REC.map(([s, lab, v]) => ({ v: recOf(s) ? recOf(s)[i] : 0, color: css(v), name: lab })) }));
  const recHost = document.getElementById("c-rec");
  refBars(recHost, rcols, D.btb, kfmt(D.btb) + " entries");
  table(recHost, ["last N slices", "mean distinct taken branches", "median (user and kernel)", "misses covered"],
        rcols.map((c, i) => [c.label, fmt(p.rec[i]), fmt(g.rec_med[i]), c.sub]));
  const TY = { DirectCond: "cond", DirectUncond: "b", CallDirect: "bl", CallIndirect: "blr", IndirectUncond: "br", IndirectCond: "ind. cond", Return: "ret", other: "other" };
  orgChart("c-type", D.types.length, i => TY[D.types[i]] || D.types[i], (o, i) => (tk ? p.ttype : p.type)[o][i],
           { head: "", unit: noun, ratio: i => [colSum(p.type, i), colSum(p.ttype, i)] });
}

function seg(id, key) {
  const s = document.getElementById(id);
  const sync = () => s.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === state[key])));
  s.addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; state[key] = b.dataset.v; sync(); render(); });
  sync();
}
document.getElementById("sub").textContent =
  `${D.title} (${D.sweep}). BTB misses: committed taken branches that had no BTB entry when predicted (with the decoupled front end, taken branches the front end did not detect), from gem5's BTB miss trace matched to the PC trace by commit tick. ` +
  `Misses in slices inside the stats window. "Taken before" looks at the committed stream only, user code per process, kernel code by address; "slices ago" counts the missing thread's own slices (this slice = taken earlier in the same slice). ` +
  `With several tasks, "All tasks" pools their misses. Kernel and user rates are per 1,000 instructions of all code.`;
const sel = document.getElementById("group");
function fillGroups() {
  sel.replaceChildren();
  for (const g of T().groups) el("option", { value: g.key }, sel, `${g.label} (${g.sides.all.n.misses.toLocaleString()} misses)`);
  if (!T().groups.some(g => g.key === state.group)) state.group = T().groups[0].key;
  sel.value = state.group;
}
sel.addEventListener("change", () => { state.group = sel.value; render(); });
const tsel = document.getElementById("task");
for (const t of D.tasks) el("option", { value: t.key }, tsel, t.label);
tsel.addEventListener("change", () => { state.task = tsel.value; fillGroups(); render(); });
fillGroups();
seg("side", "side"); seg("what", "what"); seg("mode", "mode");
const th = document.getElementById("theme");
th.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.v) document.documentElement.setAttribute("data-theme", b.dataset.v);
  else document.documentElement.removeAttribute("data-theme");
  th.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
  render();
});
th.querySelector("button").setAttribute("aria-pressed", "true");
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
render();
</script>
</body>
</html>
"""


def write_html(runs, path):
    style, js = shared()
    data = json.dumps(page_data(runs), separators=(",", ":"))
    title = runs[0][0].name if len(runs) == 1 else f"{len(runs)} tasks"
    html = (PAGE.replace("__STYLE__", style).replace("__JS__", js)
            .replace("__RUN__", title)
            .replace("__DATA__", data.replace("</", "<\\/")))
    path.write_text(html, encoding="utf-8")
    return path


def write_report(run, out):
    return write_html([(run, out)], out / "report.html")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", type=Path, nargs="?")
    ap.add_argument("--run", type=Path)
    ap.add_argument("--suite", type=Path, nargs="+", metavar="RUN",
                    help="one page over several runs (each with its "
                    "btb_miss_origin/ output), written to -o")
    ap.add_argument("-o", "--output", type=Path,
                    help="the --suite page's path")
    args = ap.parse_args()
    if args.suite:
        if not args.output:
            ap.error("--suite needs -o")
        print(write_html([(r, r / "btb_miss_origin") for r in args.suite],
                         args.output))
    else:
        print(write_report(args.run or args.out.parent, args.out))


if __name__ == "__main__":
    main()
