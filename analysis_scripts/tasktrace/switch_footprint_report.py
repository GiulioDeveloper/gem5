#!/usr/bin/env python3
"""Interactive page (report.html) for a switch_footprint.py output.

One self-contained HTML file, no network: the aggregates of the returning
slices in the stats window (as in summary.md) for each group and for all
groups but the replay driver, with charts drawn in the page:

  - cumulative footprint after switch-in (mean distinct items per slice,
    first N instructions; averaged over all slices, or over only the slices
    still running at N), split by how many of the thread's slices ago
    each item was last used (1, 2, 3-4, ..., 65+) or never, user and kernel apart;
    instructions or lines, mean counts or shares;
  - what comes back from the previous slice: share of those items last used
    within the last N instructions before its switch-out;
  - branches and taken branches of a chosen type over the first N
    instructions, as for instructions;
  - under every N, how many returning slices are at least N long (for the
    reuse chart, how many previous slices);
  - cycles per instruction over the first N instructions after switch-in
    (median and quartiles over the slices at least N long);
  - a table under every chart.

usage: switch_footprint_report.py OUT [--run RUN]
       switch_footprint_report.py --suite RUN [RUN ...] -o PAGE.html
  OUT      a switch_footprint output directory (RUN defaults to its parent)
  --suite  one page over several runs: a task selector with every task and
           all of them pooled (every slice counts once, so tasks with more
           switches weigh more)
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch_footprint as sf  # noqa: E402

CLASSES = ("prev", "older", "new")
AGES = ("age1", "age2", "age3-4", "age5-8", "age9-16", "age17-32", "age33-64", "age65+")


def quartiles(v):
    if not v:
        return None
    if len(v) == 1:
        return [v[0]] * 3
    q = statistics.quantiles(v, n=4, method="inclusive")
    return [q[0], q[1], q[2]]


MAXB = 24   # the page shows N up to 2^24 and the whole slice
CATS = ["u_inst", "k_inst", "u_line", "k_line"] + [
    f"{m}_{k}_{b}" for k in ("br", "tk") for b in sf.BRANCHES
    for m in ("u", "k")]
Z = [0] * sf.NB


def get(r, cat, cls):
    """A slice's bucket list (each slice carries its run's fp table)."""
    return r["fp"].get((r["slice"], cat, cls), Z)


def short(v):
    """Entries 0..MAXB and the whole slice; 0 for an all-zero list."""
    v = v[:MAXB + 1] + [v[-1]]
    return v if any(v) else 0


def entry(key, label, rs):
    """Page data of one set of slices (one group of one run, or pooled)."""
    ret = [r for r in rs if r["returning"]]
    if not ret:
        return None
    agg, run_agg = {}, {}
    for cat in CATS:
        d, dr = {}, {}
        for cls in AGES + ("new",):
            tot = [sum(x) for x in zip(*(get(r, cat, cls) for r in ret))]
            d[cls] = short([sf.cum(tot, b) for b in range(sf.NB)])
            # Only the slices still running at N (at least 2^b
            # instructions long); the whole slice takes all.
            acc = [0] * sf.NB
            for r in ret:
                v = get(r, cat, cls)
                if v is Z:
                    continue
                c = 0
                for b in range(sf.NB - 1):
                    c += v[b]
                    if r["len"] >= 1 << b:
                        acc[b] += c
                acc[-1] += sum(v)
            dr[cls] = short(acc)
        if cat in ("u_inst", "k_inst", "u_line", "k_line"):
            tot = [sum(x) for x in zip(*(get(r, cat, "rdist") for r in ret))]
            d["rdist"] = short([sf.cum(tot, b) for b in range(sf.NB)])
            tot = [sum(x) for x in zip(
                *(get(r["prev"], cat, "before") for r in ret))]
            d["before"] = short([sf.cum(tot, b) for b in range(sf.NB)])
        agg[cat], run_agg[cat] = d, dr
    cpi = []
    for b in list(range(MAXB + 1)) + [sf.NB - 1]:
        v = [r["cyc"][b] / (1 << b) for r in ret if r["cyc"][b] >= 0]
        q = quartiles(v)
        cpi.append(None if q is None else
                   {"q": [round(x, 3) for x in q], "n": len(v)})
    whole = [r["cycles"] / r["len"] for r in ret
             if r["len"] and r["cycles"] >= 0]
    away = [r["away"] for r in ret if r["away"] is not None]
    return {
        "key": key, "label": label,
        "slices": len(rs), "returning": len(ret),
        "exec": sum(r["exec"] for r in rs),
        "median_len": statistics.median(r["len"] for r in rs),
        "median_away": statistics.median(away) if away else None,
        "whole_cpi": round(statistics.median(whole), 3) if whole else None,
        "reach": [sum(r["len"] >= 1 << b for r in ret)
                  for b in range(MAXB + 1)] + [len(ret)],
        "prev_reach": [sum(r["prev"]["len"] >= 1 << b for r in ret)
                       for b in range(MAXB + 1)] + [len(ret)],
        "agg": agg, "run": run_agg, "cpi": cpi}


def group_entries(win):
    """Entries for all but the driver, then each group present."""
    sets = [("all", "All but the replay driver",
             [r for r in win if r["group"] != "driver"])]
    sets += [(g, sf.GROUP_LABELS[g], [r for r in win if r["group"] == g])
             for g in sf.GROUPS if g != "driver"]
    return [e for e in (entry(*x) for x in sets if x[2]) if e]


def window_slices(run, out):
    slices, fp = sf.load(run, out)
    for r in slices:
        r["fp"] = fp
    return [r for r in slices if r["in_window"]]


def page_data(runs):
    """runs: [(run, out)]. One task: its groups; several: the pooled
    groups first (task "all"), then each task's."""
    per = [(run.name, window_slices(run, out)) for run, out in runs]
    tasks = []
    if len(per) > 1:
        pooled = [r for _, w in per for r in w]
        tasks.append({"key": "all", "label": f"All {len(per)} tasks, "
                      "slices pooled", "groups": group_entries(pooled)})
    for name, w in per:
        tasks.append({"key": name, "label": name,
                      "groups": group_entries(w)})
    first = runs[0][0]
    return {"title": first.name if len(runs) == 1
            else f"{len(runs)} agentic tasks",
            "sweep": first.parent.parent.name, "nb": MAXB + 2,
            "branches": list(sf.BRANCHES), "tasks": tasks}


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Footprint around context switches: __RUN__</title>
<style>
.viz-root {
  color-scheme: light;
  --page: #f9f9f9; --surface-1: #ffffff;
  --text-primary: #191919; --text-secondary: #666666;
  --grid: #e7e7e7; --axis: #c2c2c2; --border: rgba(11,11,11,0.10);
  --a1: #0e3d7e; --a2: #0f4a96; --a3: #1757ac; --a4: #1b64be;
  --a5: #2370cd; --a6: #338ced; --a7: #6aabf1; --a8: #84b9f3;
  --s-prev: #0e3d7e; --s-new: #f47230;
  --s-cpi: #6a4ce2; --wash: rgba(106,76,226,0.10);
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --page: #0b0b0b; --surface-1: #191919;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
    --a1: #cce3fd; --a2: #b6d5f8; --a3: #9dc8f7; --a4: #84b9f3;
    --a5: #6aabf1; --a6: #338ced; --a7: #2370cd; --a8: #1757ac;
    --s-prev: #9dc8f7; --s-new: #e76624;
    --s-cpi: #9887ef; --wash: rgba(152,135,239,0.12);
  }
}
:root[data-theme="dark"] .viz-root {
  color-scheme: dark;
  --page: #0b0b0b; --surface-1: #191919;
  --text-primary: #efefef; --text-secondary: #9c9c9c;
  --grid: #303030; --axis: #474747; --border: rgba(255,255,255,0.10);
  --a1: #cce3fd; --a2: #b6d5f8; --a3: #9dc8f7; --a4: #84b9f3;
  --a5: #6aabf1; --a6: #338ced; --a7: #2370cd; --a8: #1757ac;
  --s-prev: #9dc8f7; --s-new: #e76624;
  --s-cpi: #9887ef; --wash: rgba(152,135,239,0.12);
}
* { box-sizing: border-box; }
body { margin: 0; }
.viz-root {
  background: var(--page); color: var(--text-primary); min-height: 100vh;
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif;
  padding: 24px 28px 48px;
}
h1 { font-size: 20px; font-weight: 600; margin: 0 0 4px; }
h2 { font-size: 15px; font-weight: 600; margin: 0 0 2px; }
.sub { color: var(--text-secondary); margin: 0 0 16px; max-width: 980px; }
.filters { display: flex; flex-wrap: wrap; gap: 16px; align-items: center;
  margin: 0 0 20px; }
.filters label { color: var(--text-secondary); font-size: 13px; }
select, .seg button { font: inherit; font-size: 13px; color: var(--text-primary);
  background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 6px; padding: 4px 8px; }
.seg { display: inline-flex; }
.seg button { border-radius: 0; cursor: pointer; }
.seg button:first-child { border-radius: 6px 0 0 6px; }
.seg button:last-child { border-radius: 0 6px 6px 0; }
.seg button[aria-pressed="true"] { background: var(--text-primary);
  color: var(--surface-1); }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px; margin-bottom: 20px; }
.tile, .card { background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 10px; }
.tile { padding: 12px 14px; }
.tile .label { color: var(--text-secondary); font-size: 12px; }
.tile .value { font-size: 24px; font-weight: 600; margin-top: 2px; }
.tile .note { color: var(--text-secondary); font-size: 12px; }
.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr));
  gap: 16px; margin-bottom: 16px; }
.card { padding: 14px 16px 10px; }
.card .cap { color: var(--text-secondary); font-size: 12.5px; margin: 0 0 8px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12.5px; color: var(--text-secondary);
  margin: 0 0 4px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend i { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
.legend i.line { height: 2px; width: 14px; border-radius: 1px; }
svg { display: block; width: 100%; height: auto; overflow: visible; }
svg text { fill: var(--text-secondary); font-size: 11px;
  font-variant-numeric: tabular-nums; }
svg text.sub { font-size: 10px; opacity: .8; }
svg .grid { stroke: var(--grid); stroke-width: 1; }
svg .axis { stroke: var(--axis); stroke-width: 1; }
svg .hit { fill: transparent; }
svg .col.hover path { opacity: .78; }
svg .cross { stroke: var(--axis); stroke-width: 1; }
details { margin-top: 6px; font-size: 12.5px; }
summary { color: var(--text-secondary); cursor: pointer; }
table { border-collapse: collapse; margin: 8px 0 4px; font-variant-numeric: tabular-nums; }
th, td { padding: 3px 10px; text-align: right; border-bottom: 1px solid var(--grid); }
th:first-child, td:first-child { text-align: left; }
th { color: var(--text-secondary); font-weight: 500; }
#tip { position: fixed; pointer-events: none; background: var(--surface-1);
  border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px;
  font-size: 12.5px; box-shadow: 0 4px 16px rgba(0,0,0,.12); display: none;
  z-index: 10; min-width: 150px; }
#tip .h { color: var(--text-secondary); margin-bottom: 4px; }
#tip .r { display: flex; align-items: center; gap: 8px; }
#tip .r b { font-weight: 600; min-width: 48px; }
#tip .r i { width: 12px; height: 2px; display: inline-block; border-radius: 1px; }
#tip .r span { color: var(--text-secondary); }
.theme { margin-left: auto; }
</style>
</head>
<body>
<div class="viz-root">
<h1>Code and branch footprint around context switches</h1>
<p class="sub" id="sub"></p>
<div class="filters">
  <label>Task <select id="task"></select></label>
  <label>Group <select id="group"></select></label>
  <label>Items <span class="seg" id="unit"><button data-v="inst">instructions</button><button data-v="line">64-byte lines</button></span></label>
  <label>Average over <span class="seg" id="avg"><button data-v="all">all slices</button><button data-v="running">slices still running at N</button></span></label>
  <label>Show <span class="seg" id="mode"><button data-v="count">mean per slice</button><button data-v="share">share</button></span></label>
  <label class="theme">Theme <span class="seg" id="theme"><button data-v="">auto</button><button data-v="light">light</button><button data-v="dark">dark</button></span></label>
</div>
<div class="tiles" id="tiles"></div>

<div class="grid2">
  <div class="card"><h2>User code after switch-in</h2>
    <p class="cap">Distinct items first touched within the first N instructions of a returning slice, by how many of the thread's own slices ago it last used them (darker = more recent), or never.</p>
    <div class="legend" data-legend="cls"></div><div id="c-after-u"></div></div>
  <div class="card"><h2>Kernel code after switch-in</h2>
    <p class="cap">The same for the kernel code run while the thread is current (the return path from the switch first).</p>
    <div class="legend" data-legend="cls"></div><div id="c-after-k"></div></div>
</div>

<div class="grid2">
  <div class="card"><h2>Where in the previous slice the reused code was</h2>
    <p class="cap">Of the items a returning slice reuses from the thread's previous slice (whole slice), the share last used within the last N instructions before that slice's switch-out. User code.</p>
    <div id="c-rdist-u"></div></div>
  <div class="card"><h2>The same for kernel code</h2>
    <p class="cap">Kernel code reused from the previous slice, by how close to its switch-out it was last used.</p>
    <div id="c-rdist-k"></div></div>
</div>

<div class="card" style="margin-bottom:16px">
  <h2>Branches after switch-in, by type</h2>
  <p class="cap">Distinct branches of each type first touched within the first N instructions of a returning slice, by how many of the thread's slices ago they were last used, as for instructions above; pick the type, user and kernel side by side, each on its own scale. Taken: branches whose successor was not the next instruction (what a BTB holds).</p>
  <div class="filters" style="margin:4px 0 8px">
    <label>Type <select id="brtype"></select></label>
    <span class="seg" id="brkind"><button data-v="br">all branches</button><button data-v="tk">taken branches</button></span>
  </div>
  <div class="legend" data-legend="cls"></div>
  <div class="grid2" style="margin:0">
    <div><div class="cap" style="margin:0">User</div><div id="c-br-u"></div></div>
    <div><div class="cap" style="margin:0">Kernel</div><div id="c-br-k"></div></div>
  </div>
</div>

<div class="card">
  <h2>Cycles per instruction after switch-in</h2>
  <p class="cap">Over the first N instructions of a returning slice, from the commit ticks of the O3 run: median (line) and quartiles (band) over the slices at least N long; the hairline is the median over whole slices. Fewer slices count as N grows.</p>
  <div id="c-cpi"></div>
</div>
<div id="tip" role="tooltip"></div>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById("data").textContent);
const CLS = [["age1", "1 slice ago (previous)", "--a1"], ["age2", "2 slices ago", "--a2"], ["age3-4", "3–4 ago", "--a3"], ["age5-8", "5–8 ago", "--a4"], ["age9-16", "9–16 ago", "--a5"], ["age17-32", "17–32 ago", "--a6"], ["age33-64", "33–64 ago", "--a7"], ["age65+", "65+ ago", "--a8"], ["new", "never", "--s-new"]];
const CLSHEAD = CLS.map(c => c[1].replace(" (previous)", ""));
const XS = []; for (let b = 6; b <= 24; b++) XS.push(b);
const WHOLE = D.nb - 1;
// Arrays come trimmed to N <= 2^24 plus the whole slice (index WHOLE); 0 = all zero.
const arr = v => v === 0 ? new Array(D.nb).fill(0) : v;
const A = (o, c) => arr(o[c]);
const X = o => new Proxy(o || {}, { get: (t, k) => arr(t[k] ?? 0) });
const state = { task: D.tasks[0].key, group: "all", unit: "inst", mode: "count", avg: "all", brkind: "br", brtype: "cond" };
const NS = "http://www.w3.org/2000/svg";
const css = v => getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(v).trim();

function nlabel(b) {
  if (b === WHOLE) return "whole";
  const n = 2 ** b;
  return n >= 1 << 20 ? (n >> 20) + "M" : n >= 1024 ? (n >> 10) + "K" : String(n);
}
function fmt(x) {
  if (x == null || isNaN(x)) return "–";
  const a = Math.abs(x);
  if (a >= 1e6) return (x / 1e6).toFixed(1) + "M";
  if (a >= 1e4) return Math.round(x / 1e3) + "K";
  if (a >= 1e3) return (x / 1e3).toFixed(1) + "K";
  if (a >= 10) return Math.round(x).toLocaleString();
  return (Math.round(x * 100) / 100).toString();
}
const pct = (a, t) => t ? Math.round(100 * a / t) + "%" : "–";
function el(tag, attrs, parent, text) {
  const e = tag.startsWith("svg:") ? document.createElementNS(NS, tag.slice(4)) : document.createElement(tag);
  for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v)), m = v / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}
// Tick count giving round steps for a niceMax value.
function ticks(top) {
  const m = top / 10 ** Math.floor(Math.log10(top));
  return Math.abs(m - 2.5) < 1e-9 || Math.abs(m - 5) < 1e-9 ? 5 : 4;
}

// Tooltip: rows [{color, value, label}].
const tip = document.getElementById("tip");
function showTip(ev, head, rows) {
  tip.replaceChildren();
  el("div", { class: "h" }, tip, head);
  for (const r of rows) {
    const d = el("div", { class: "r" }, tip);
    const i = el("i", {}, d); i.style.background = r.color || "transparent";
    el("b", {}, d, r.value); el("span", {}, d, r.label);
  }
  tip.style.display = "block";
  const x = ev.clientX + 14, y = ev.clientY + 14;
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(x, innerWidth - w - 8) + "px";
  tip.style.top = Math.min(y, innerHeight - h - 8) + "px";
}
const hideTip = () => { tip.style.display = "none"; };

function legend() {
  document.querySelectorAll('[data-legend="cls"]').forEach(L => {
    L.replaceChildren();
    for (const [, lab, v] of CLS) {
      const s = el("span", {}, L); const i = el("i", {}, s); i.style.background = css(v);
      s.appendChild(document.createTextNode(lab));
    }
  });
}

function table(host, head, rows) {
  const d = el("details", {}, host); el("summary", {}, d, "Table");
  const t = el("table", {}, d); const tr = el("tr", {}, t);
  head.forEach(h => el("th", {}, tr, h));
  rows.forEach(r => { const x = el("tr", {}, t); r.forEach(c => el("td", {}, x, c)); });
}

// Stacked columns. cols: [{label, parts: [{v, color, name}], tip}]
function stacked(host, cols, { share = false, yfmt = fmt, H = 230 } = {}) {
  host.replaceChildren();
  const W = 560, ml = 44, mr = 8, mt = 10, mb = 40;
  const svg = el("svg:svg", { viewBox: `0 0 ${W} ${H}`, role: "img" }, host);
  const tot = c => c.parts.reduce((a, p) => a + p.v, 0);
  const ymax = share ? 1 : niceMax(Math.max(...cols.map(tot), 0));
  const pw = W - ml - mr, ph = H - mt - mb, band = pw / cols.length;
  const bw = Math.min(24, band * 0.7);
  const y = v => mt + ph - (v / ymax) * ph;
  const nt = share ? 4 : ticks(ymax);
  for (let i = 0; i <= nt; i++) {
    const v = ymax * i / nt;
    el("svg:line", { class: i ? "grid" : "axis", x1: ml, x2: W - mr, y1: y(v), y2: y(v) }, svg);
    el("svg:text", { x: ml - 6, y: y(v) + 4, "text-anchor": "end" }, svg, share ? Math.round(v * 100) + "%" : yfmt(v));
  }
  if (cols.some(c => c.sub != null)) el("svg:text", { x: ml - 6, y: H - 8, "text-anchor": "end", class: "sub" }, svg, "slices");
  cols.forEach((c, i) => {
    const cx = ml + band * i + band / 2, t = tot(c);
    const g = el("svg:g", { class: "col" }, svg);
    let acc = 0;
    const parts = c.parts.filter(p => p.v > 0);
    parts.forEach((p, k) => {
      const v = share ? (t ? p.v / t : 0) : p.v;
      const y0 = y(acc), y1 = y(acc + v); acc += v;
      const top = k === parts.length - 1, gap = k ? 2 : 0;
      const h = Math.max(0, y0 - y1 - gap);
      if (h <= 0) return;
      const r = top ? Math.min(4, h, bw / 2) : 0;
      const x0 = cx - bw / 2, yt = y1, yb = y1 + h;
      const d = `M${x0},${yb} L${x0},${yt + r} Q${x0},${yt} ${x0 + r},${yt} L${x0 + bw - r},${yt} Q${x0 + bw},${yt} ${x0 + bw},${yt + r} L${x0 + bw},${yb} Z`;
      const path = el("svg:path", { d }, g); path.style.fill = p.color;
    });
    if (cols.length <= 10 || i % 2 === (cols.length - 1) % 2)
    { el("svg:text", { x: cx, y: H - 22, "text-anchor": "middle" }, svg, c.label);
      if (c.sub != null) el("svg:text", { x: cx, y: H - 8, "text-anchor": "middle", class: "sub" }, svg, c.sub); }
    const hit = el("svg:rect", { class: "hit", x: cx - band / 2, y: mt, width: band, height: ph, tabindex: 0 }, svg);
    const on = ev => { g.classList.add("hover"); showTip(ev, c.tip, c.parts.map(p => ({ color: p.color, value: share ? pct(p.v, t) : fmt(p.v), label: p.name + (share ? "" : " · " + pct(p.v, t)) }))); };
    hit.addEventListener("pointermove", on);
    hit.addEventListener("focus", () => { const b = hit.getBoundingClientRect(); on({ clientX: b.right, clientY: b.top }); });
    const off = () => { g.classList.remove("hover"); hideTip(); };
    hit.addEventListener("pointerleave", off); hit.addEventListener("blur", off);
  });
}

// Line with optional band and reference. pts: [{label, v, lo, hi, tip: [rows]}]
function line(host, pts, { color, yfmt = fmt, ymax = null, ref = null, refLabel = "", W = 1100 } = {}) {
  host.replaceChildren();
  const H = 254, ml = 60, mr = 70, mt = 10, mb = 40;
  const svg = el("svg:svg", { viewBox: `0 0 ${W} ${H}`, role: "img" }, host);
  const vals = pts.flatMap(p => [p.v, p.hi, ref]).filter(v => v != null);
  const top = ymax ?? niceMax(Math.max(...vals, 0));
  const pw = W - ml - mr, ph = H - mt - mb, step = pw / Math.max(1, pts.length - 1);
  const x = i => ml + i * step, y = v => mt + ph - (Math.min(v, top) / top) * ph;
  const nt = ticks(top);
  for (let i = 0; i <= nt; i++) {
    const v = top * i / nt;
    el("svg:line", { class: i ? "grid" : "axis", x1: ml, x2: W - mr, y1: y(v), y2: y(v) }, svg);
    el("svg:text", { x: ml - 6, y: y(v) + 4, "text-anchor": "end" }, svg, yfmt(v));
  }
  pts.forEach((p, i) => { if (pts.length <= 12 || i % 2 === (pts.length - 1) % 2) {
    el("svg:text", { x: x(i), y: H - 22, "text-anchor": "middle" }, svg, p.label);
    if (p.sub != null) el("svg:text", { x: x(i), y: H - 8, "text-anchor": "middle", class: "sub" }, svg, p.sub); } });
  el("svg:text", { x: ml - 6, y: H - 8, "text-anchor": "end", class: "sub" }, svg, "slices");
  const ok = pts.map((p, i) => [p, i]).filter(([p]) => p.v != null);
  if (ok.some(([p]) => p.lo != null)) {
    const up = ok.map(([p, i]) => `${x(i)},${y(p.hi)}`), dn = ok.slice().reverse().map(([p, i]) => `${x(i)},${y(p.lo)}`);
    const poly = el("svg:polygon", { points: up.concat(dn).join(" ") }, svg); poly.style.fill = css("--wash");
  }
  if (ref != null) {
    el("svg:line", { class: "axis", x1: ml, x2: W - mr, y1: y(ref), y2: y(ref) }, svg);
    el("svg:text", { x: W - mr + 6, y: y(ref) + 4 }, svg, refLabel);
  }
  const path = el("svg:path", { d: ok.map(([p, i], k) => (k ? "L" : "M") + x(i) + "," + y(p.v)).join(" "), fill: "none", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
  path.style.stroke = color;
  if (ok.length) {
    const [lp, li] = ok[ok.length - 1];
    const c = el("svg:circle", { cx: x(li), cy: y(lp.v), r: 4, "stroke-width": 2 }, svg);
    c.style.fill = color; c.style.stroke = css("--surface-1");
    el("svg:text", { x: x(li) + 8, y: y(lp.v) + 4 }, svg, yfmt(lp.v));
  }
  const cross = el("svg:line", { class: "cross", y1: mt, y2: mt + ph, visibility: "hidden" }, svg);
  const hit = el("svg:rect", { class: "hit", x: ml - step / 2, y: mt, width: pw + step, height: ph, tabindex: 0 }, svg);
  hit.addEventListener("pointermove", ev => {
    const b = svg.getBoundingClientRect(), sx = (ev.clientX - b.left) * W / b.width;
    const i = Math.max(0, Math.min(pts.length - 1, Math.round((sx - ml) / step)));
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    showTip(ev, "First " + pts[i].label + " instructions", pts[i].tip);
  });
  hit.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); hideTip(); });
}

const T = () => D.tasks.find(t => t.key === state.task);
const G = () => T().groups.find(g => g.key === state.group) || T().groups[0];

function renderTiles(g) {
  const T = document.getElementById("tiles"); T.replaceChildren();
  const a = X(g.agg["u_" + state.unit]);
  const t = CLS.reduce((s, [c]) => s + a[c][WHOLE], 0);
  const c16 = g.cpi[14];
  const tiles = [
    ["Returning slices", g.returning.toLocaleString(), `of ${g.slices.toLocaleString()} in the window`],
    ["Median slice", fmt(g.median_len), "instructions"],
    ["Median time away", fmt(g.median_away), "instructions by other threads"],
    ["User code already run", pct(t - A(a, "new")[WHOLE], t), `whole slice; ${pct(A(a, "age1")[WHOLE], t)} in the previous slice`],
    ["CPI, first 16K vs whole", c16 ? `${c16.q[1].toFixed(2)} / ${g.whole_cpi?.toFixed(2) ?? "–"}` : "–", "medians over returning slices"],
  ];
  for (const [l, v, n] of tiles) {
    const d = el("div", { class: "tile" }, T);
    el("div", { class: "label" }, d, l); el("div", { class: "value" }, d, v); el("div", { class: "note" }, d, n);
  }
}

function renderAfter(g, side) {
  renderCurve(document.getElementById("c-after-" + side), g, side + "_" + state.unit, "mean distinct");
}

// Stacked columns of one category over the first N instructions, with its table.
function renderCurve(host, g, cat, what, H = 230) {
  const running = state.avg === "running";
  const a = X(running ? g.run[cat] : g.agg[cat]), n = g.returning;
  const div = b => running ? g.reach[b] : n;
  if (!CLS.some(([c]) => a[c][WHOLE])) {
    host.replaceChildren();
    el("p", { class: "cap" }, host, "None in these slices.");
    return;
  }
  const bs = XS.concat([WHOLE]);
  const cols = bs.map(b => ({
    label: nlabel(b), sub: g.reach[b].toLocaleString(),
    tip: (b === WHOLE ? "Whole slice (every slice to its end)" : "First " + nlabel(b) + " instructions") + " · " +
         (b === WHOLE ? "mean over all " + n.toLocaleString() + " slices"
          : g.reach[b].toLocaleString() + " of " + n.toLocaleString() + " slices still running · mean over " +
            (running ? "those" : "all, the ended ones whole")),
    parts: CLS.map(([c, lab, v]) => ({ v: div(b) ? a[c][b] / div(b) : 0, color: css(v), name: lab })),
  }));
  stacked(host, cols, { share: state.mode === "share", H });
  table(host, ["first N", "slices reaching N", what].concat(CLSHEAD), bs.map(b => {
    const t = CLS.reduce((s, [c]) => s + a[c][b], 0);
    return [nlabel(b), g.reach[b].toLocaleString(), fmt(div(b) ? t / div(b) : 0)].concat(CLS.map(([c]) => pct(a[c][b], t)));
  }));
}

function renderRdist(g, side) {
  const host = document.getElementById("c-rdist-" + side);
  const a = X(g.agg[side + "_" + state.unit]), n = g.returning;
  const tot = a.rdist[WHOLE];
  const bs = XS.concat([WHOLE]);
  const pts = bs.map(b => ({
    label: nlabel(b), v: tot ? a.rdist[b] / tot : null, sub: g.prev_reach[b].toLocaleString(),
    tip: [{ value: g.prev_reach[b].toLocaleString(), label: "previous slices at least this long" },{ color: css("--s-prev"), value: pct(a.rdist[b], tot), label: "of the reused items" },
          { value: fmt(a.before[b] / n), label: "mean distinct in the last " + nlabel(b) + " before switch-out" }],
  }));
  line(host, pts, { color: css("--s-prev"), ymax: 1, yfmt: v => Math.round(v * 100) + "%", W: 560 });
  table(host, ["last N", "reused items last used within", "mean distinct before switch-out"],
        bs.map(b => [nlabel(b), pct(a.rdist[b], tot), fmt(a.before[b] / n)]));
}

const BRNAMES = { cond: "Conditional", direct: "Direct (b)", call: "Call (bl)", indirect_call: "Indirect call (blr)", indirect_jump: "Indirect jump (br)", return: "Return (ret)", exception_return: "Exception return (eret)" };
function renderBranches(g) {
  const kind = state.brkind === "tk" ? "taken " : "";
  for (const side of ["u", "k"])
    renderCurve(document.getElementById("c-br-" + side), g, `${side}_${state.brkind}_${state.brtype}`,
                "mean distinct " + kind + "branches");
}

function renderCpi(g) {
  const host = document.getElementById("c-cpi");
  const bs = []; for (let b = 4; b <= 24; b++) bs.push(b);
  const pts = bs.map(b => {
    const c = g.cpi[b];
    return { label: nlabel(b), sub: g.reach[b].toLocaleString(), v: c ? c.q[1] : null, lo: c ? c.q[0] : null, hi: c ? c.q[2] : null,
             tip: c ? [{ color: css("--s-cpi"), value: c.q[1].toFixed(2), label: "median CPI" },
                       { value: c.q[0].toFixed(2) + "–" + c.q[2].toFixed(2), label: "quartiles" },
                       { value: c.n.toLocaleString(), label: "slices at least this long" }] : [{ value: "–", label: "no slice this long" }] };
  });
  line(host, pts, { color: css("--s-cpi"), yfmt: v => v.toFixed(1), ref: g.whole_cpi, refLabel: "whole " + (g.whole_cpi?.toFixed(2) ?? "") });
  table(host, ["first N", "median CPI", "25%", "75%", "slices"], bs.map(b => {
    const c = g.cpi[b]; return c ? [nlabel(b), c.q[1].toFixed(2), c.q[0].toFixed(2), c.q[2].toFixed(2), c.n] : [nlabel(b), "–", "–", "–", 0];
  }));
}

function render() {
  const g = G();
  legend(); renderTiles(g);
  renderAfter(g, "u"); renderAfter(g, "k");
  renderRdist(g, "u"); renderRdist(g, "k");
  renderBranches(g); renderCpi(g);
}

function seg(id, key, cast = x => x) {
  const s = document.getElementById(id);
  const sync = () => s.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(cast(b.dataset.v) === state[key])));
  s.addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; state[key] = cast(b.dataset.v); sync(); render(); });
  sync();
}

document.getElementById("sub").textContent =
  `${D.title} (${D.sweep}). With several tasks, "All tasks" pools their slices: every slice counts once. `+
  ` Returning slices in the stats window: a thread's second or later slice, with no exec in between. ` +
  `Each item is classed by how many of the thread's own slices ago it last used it: 1 = the slice just before; "never" = first time. ` +
  `History is per thread (pid); "used before" does not mean still in a cache. Instructions are committed instructions, NOPs included. ` +
  `Under each N: how many returning slices are still running at N (at least N instructions long). "Average over all slices" counts a slice that ended before N with its whole footprint; ` +
  `"slices still running at N" averages only those. "whole" is every slice to its end.`;
const sel = document.getElementById("group");
function fillGroups() {
  sel.replaceChildren();
  for (const g of T().groups) el("option", { value: g.key }, sel, `${g.label} (${g.returning} returning)`);
  if (!T().groups.some(g => g.key === state.group)) state.group = T().groups[0].key;
  sel.value = state.group;
}
sel.addEventListener("change", () => { state.group = sel.value; render(); });
const tsel = document.getElementById("task");
for (const t of D.tasks) el("option", { value: t.key }, tsel, t.label);
tsel.addEventListener("change", () => { state.task = tsel.value; fillGroups(); render(); });
fillGroups();
const brtype = document.getElementById("brtype");
for (const t of D.branches) el("option", { value: t }, brtype, BRNAMES[t] || t);
brtype.addEventListener("change", () => { state.brtype = brtype.value; render(); });
seg("avg", "avg"); seg("unit", "unit"); seg("mode", "mode"); seg("brkind", "brkind");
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
    data = json.dumps(page_data(runs), separators=(",", ":"))
    title = runs[0][0].name if len(runs) == 1 else f"{len(runs)} tasks"
    html = (PAGE.replace("__RUN__", title)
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
                    "switch_footprint/ output), written to -o")
    ap.add_argument("-o", "--output", type=Path,
                    help="the --suite page's path")
    args = ap.parse_args()
    if args.suite:
        if not args.output:
            ap.error("--suite needs -o")
        print(write_html([(r, r / "switch_footprint") for r in args.suite],
                         args.output))
    else:
        print(write_report(args.run or args.out.parent, args.out))


if __name__ == "__main__":
    main()
