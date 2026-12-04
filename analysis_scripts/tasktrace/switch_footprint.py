#!/usr/bin/env python3
"""Code and branch footprint around context switches, per thread slice.

For every slice of a thread (its run between two context switches), the
distinct instructions, 64-byte lines, branches and taken branches it
touches, user and kernel code apart, as they accumulate from the
switch-in; and, when the thread comes back, how much of each was already
used in its previous slice ("prev"), only in an earlier one ("older"), or
never ("new"). Also the footprint of the last N instructions before each
switch-out, and how close to that switch-out the reused items were last
used. Cycles to commit the first N instructions of each slice come from
the PC trace's commit ticks (v3).

One C++ pass over pc_trace.zst (switch_footprint.cc, built with g++ on
first use), then this script joins each slice to its switch event, groups
it as process_views.py does (OpenCode, OpenCode's git snapshots, tools,
other user processes, kernel threads, and the replay driver, which the
summary leaves out), and writes:

  slices.tsv, fp.tsv   the pass's raw output (see switch_footprint.cc)
  slices.csv           one row per slice in the stats window: group, length,
                       time away, cycles, and the user/kernel instruction and
                       line footprint (whole slice) split prev/older/new
  curves.csv           per group, returning slices summed: cumulative
                       footprint at N = 2^b instructions after switch-in,
                       by category and class (prev / older / new, and the
                       age classes: how many of the thread's slices ago an
                       item was last used, 1, 2, 3-4, ..., 65+), and before
                       the switch-out
  summary.md           the tables
  report.html          interactive page (switch_footprint_report.py)

A returning slice is a thread's second or later slice, with no exec of its
process between the start of its previous slice and its end (an exec
changes the address space). Only slices inside the stats window
(analysis/blocks.csv) are summarized; every slice counts for the history.
User code is keyed by virtual address within the thread.

usage: switch_footprint.py RUN [-o OUT] [--limit N] [--summary-only]
"""

import argparse
import csv
import hashlib
import os
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_views as pv  # noqa: E402
import trace_analysis as ta  # noqa: E402
from pc_footprint import vector_tables  # noqa: E402
from pc_trace import DEFAULT_VMLINUX  # noqa: E402

SRC = Path(__file__).with_name("switch_footprint.cc")
NB = 36
BRANCHES = ("cond", "direct", "call", "indirect_call", "indirect_jump",
            "return", "exception_return")
GROUPS = ("opencode", "opencode git", "tools", "other", "kernel", "driver")
GROUP_LABELS = {"opencode": "OpenCode", "opencode git": "OpenCode's git",
                "tools": "tools", "other": "other user",
                "kernel": "kernel threads and idle",
                "driver": "replay driver (left out)"}
CHECKS = (10, 12, 14, 16, 18, 20)   # 2^b: 1K .. 1M instructions
CLASSES = ("prev", "older", "new")
AGES = ("age1", "age2", "age3-4", "age5-8", "age9-16", "age17-32",
        "age33-64", "age65+")
AGE_LABELS = ("1", "2", "3-4", "5-8", "9-16", "17-32", "33-64", "65+")


def build():
    digest = hashlib.sha1(SRC.read_bytes()).hexdigest()[:12]
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    exe = cache / "gem5-analysis" / f"switch_footprint-{digest}"
    if not exe.exists():
        exe.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe),
                        str(SRC)], check=True)
    return exe


def run_pass(run, out, vmlinux, limit):
    exe = build()
    v0, v1 = vector_tables(vmlinux)
    src = f"zstd -dc {run / 'pc_trace.zst'}"
    if limit:
        src = f"{{ {src} || [ $? -eq 141 ]; }} | head -n {int(limit)}"
    subprocess.run(["bash", "-o", "pipefail", "-c",
                    f"{src} | {exe} {out} {v0} {v1}"], check=True)


def size(b):
    n = 1 << b
    return f"{n >> 20}M" if n >= 1 << 20 else f"{n >> 10}K" if n >= 1024 \
        else str(n)


def load(run, out):
    """Slices (dicts) with group, window and returning flags, and their
    bucket lists {(slice, cat, cls): [counts]}."""
    events = ta.load_events(run / "tasktrace.jsonl")
    tree = ta.Tree(events)
    oc = {t for t, ns in tree.names.items() if ns[-1] == "opencode"}
    sw = [e for e in events if e["event"] == "switch"]
    execs = defaultdict(list)
    for e in events:
        if e["event"] == "exec":
            execs[e["task"]["tgid"]].append(e["insts"])
    blocks = pv.load_blocks(run)
    lo, hi = blocks["s"][0], blocks["s"][-1] + int(blocks["n"][-1])

    slices = []
    with open(out / "slices.tsv") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            m = int(r["slice"])
            task = sw[0]["prev"] if m == 0 else sw[m - 1]["next"]
            start = 0 if m == 0 else sw[m - 1]["insts"]
            end = sw[m]["insts"] if m < len(sw) else None
            g, proc = pv.entity(task, tree, oc)
            if g == "harness":
                g = "opencode" if proc == "opencode" else "opencode git"
            r.update(group=g, start=start, end=end,
                     in_window=end is not None and start >= lo and end <= hi)
            for k in ("slice", "k", "len", "u_len", "k_len", "cycles"):
                r[k] = int(r[k])
            r["cyc"] = [int(r.pop(f"cyc_{b}")) for b in range(NB)]
            slices.append(r)
    # Previous slice of the same thread, time away, exec in between.
    last = {}
    for r in slices:
        p = last.get(r["pid"])
        r["prev"] = p
        r["away"] = r["start"] - p["end"] if p and p["end"] is not None \
            else None
        tg = int(r["tgid"]) if r["tgid"].lstrip("-").isdigit() else None
        r["exec"] = bool(p) and any(
            p["start"] <= x <= (r["end"] or float("inf"))
            for x in execs.get(tg, []))
        r["returning"] = bool(p) and not r["exec"]
        last[r["pid"]] = r

    fp = {}
    with open(out / "fp.tsv") as f:
        next(f)
        for line in f:
            s, cat, cls, bs = line.rstrip("\n").split("\t")
            v = [0] * NB
            for item in bs.split(","):
                b, n = item.split(":")
                v[int(b)] = int(n)
            fp[(int(s), cat, cls)] = v
    return slices, fp


def cum(v, b):
    return sum(v[:b + 1])


def pct(a, t):
    return f"{100 * a / t:.0f}%" if t else "–"


def fmtn(x):
    if x >= 1e6:
        return f"{x / 1e6:.1f}M"
    if x >= 1e4:
        return f"{x / 1e3:.0f}K"
    if x >= 1e3:
        return f"{x / 1e3:.1f}K"
    return f"{x:.0f}"


def summarize(run, out):
    slices, fp = load(run, out)
    z = [0] * NB
    get = lambda s, cat, cls: fp.get((s, cat, cls), z)  # noqa: E731
    cats = ["u_inst", "k_inst", "u_line", "k_line"] + [
        f"{m}_{k}_{b}" for k in ("br", "tk") for b in BRANCHES
        for m in ("u", "k")]

    # Per slice CSV.
    rows = []
    for r in slices:
        if not r["in_window"]:
            continue
        row = {k: r[k] for k in ("slice", "pid", "tgid", "process", "comm",
                                 "group", "k", "start", "len", "u_len",
                                 "k_len", "cycles")}
        row.update(away=r["away"], returning=int(r["returning"]),
                   exec=int(r["exec"]))
        for cat in ("u_inst", "k_inst", "u_line", "k_line"):
            for cls in CLASSES:
                row[f"{cat}_{cls}"] = sum(get(r["slice"], cat, cls))
            row[f"{cat}_before"] = sum(get(r["slice"], cat, "before"))
        rows.append(row)
    with open(out / "slices.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    # Per group, returning slices in the window, summed.
    ret = defaultdict(list)
    for r in slices:
        if r["in_window"] and r["returning"]:
            ret[r["group"]].append(r)
    agg = {}   # (group, cat, cls) -> summed bucket list
    before = {}   # previous slice's "before" footprint, same pairs
    for g, rs in ret.items():
        for cat in cats:
            for cls in CLASSES + ("rdist",) + AGES:
                agg[(g, cat, cls)] = [sum(x) for x in zip(
                    *(get(r["slice"], cat, cls) for r in rs))] or z
            before[(g, cat)] = [sum(x) for x in zip(
                *(get(r["prev"]["slice"], cat, "before") for r in rs))] or z
    with open(out / "curves.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["group", "category", "class", "returning_slices"] +
                   [f"le_{1 << b}" for b in range(NB)])
        for (g, cat, cls), v in sorted(agg.items()):
            w.writerow([g, cat, cls, len(ret[g])] +
                       [cum(v, b) for b in range(NB)])
        for (g, cat), v in sorted(before.items()):
            w.writerow([g, cat, "before_prev", len(ret[g])] +
                       [cum(v, b) for b in range(NB)])

    L = [f"# Footprint around context switches: {run.name}", ""]
    L.append("Slices in the stats window. A *returning* slice is a thread's "
             "second or later slice with no exec in between. Footprint "
             "counts are summed over a group's returning slices; "
             "**prev** = already used in the thread's previous slice, "
             "**older** = only in an earlier slice, **new** = never. "
             "At N, an item counts if its first touch in the slice is within "
             "the first N instructions (a slice shorter than N counts "
             "whole).")
    L += ["", "## Slices", "",
          "| group | slices | returning | exec between | median length | "
          "median away | median cycles per instruction, first 1K / 16K / "
          "whole |", "|---|---|---|---|---|---|---|"]
    for g in GROUPS:
        rs = [r for r in slices if r["in_window"] and r["group"] == g]
        if not rs:
            continue
        rt = [r for r in rs if r["returning"]]
        away = [r["away"] for r in rt if r["away"] is not None]

        def cpi(b):
            v = [r["cyc"][b] / (1 << b) for r in rt if r["cyc"][b] >= 0]
            return f"{statistics.median(v):.2f}" if v else "–"
        whole = [r["cycles"] / r["len"] for r in rt if r["len"]
                 and r["cycles"] >= 0]
        L.append(f"| {GROUP_LABELS[g]} | {len(rs)} | {len(rt)} | "
                 f"{sum(r['exec'] for r in rs)} | "
                 f"{fmtn(statistics.median(r['len'] for r in rs))} | "
                 f"{fmtn(statistics.median(away)) if away else '–'} | "
                 f"{cpi(10)} / {cpi(14)} / "
                 f"{statistics.median(whole) if whole else 0:.2f} |")

    def footprint_table(title, pairs):
        nonlocal L
        L.extend(["", f"## {title}", ""])
        for g in GROUPS[:-1]:
            if g not in ret:
                continue
            n = len(ret[g])
            L += [f"**{GROUP_LABELS[g]}** ({n} returning slices; mean "
                  "distinct items per slice, and the share already used "
                  "before)", ""]
            hdr = "| first N | " + " | ".join(
                f"{lab} | prev | older | new" for lab, _ in pairs) + " |"
            L += [hdr, "|---|" + "---|---|---|---|" * len(pairs)]
            for b in CHECKS + (NB - 1,):
                cells = []
                for _, cat in pairs:
                    v = [cum(agg[(g, cat, c)], b) for c in CLASSES]
                    t = sum(v)
                    cells.append(f"{fmtn(t / n)} | " +
                                 " | ".join(pct(x, t) for x in v))
                lab = "whole slice" if b == NB - 1 else size(b)
                L.append(f"| {lab} | " + " | ".join(cells) + " |")
            L.append("")

    footprint_table("Instructions after switch-in",
                    [("user", "u_inst"), ("kernel", "k_inst")])
    footprint_table("Lines (64 B) after switch-in",
                    [("user", "u_line"), ("kernel", "k_line")])

    L += ["", "## Before the switch-out and what comes back", "",
          "Mean distinct items in the last N instructions of the previous "
          "slice (before), and of the items the returning slice reuses from "
          "that slice (prev, whole slice), the share last used within its "
          "last N instructions.", ""]
    for g in GROUPS[:-1]:
        if g not in ret:
            continue
        n = len(ret[g])
        L += [f"**{GROUP_LABELS[g]}**", "",
              "| last N | user insts before | reused within | "
              "kernel insts before | reused within | user lines before | "
              "reused within |", "|---|---|---|---|---|---|---|"]
        for b in CHECKS + (NB - 1,):
            cells = []
            for cat in ("u_inst", "k_inst", "u_line"):
                rd = agg[(g, cat, "rdist")]
                cells.append(f"{fmtn(cum(before[(g, cat)], b) / n)} | "
                             f"{pct(cum(rd, b), sum(rd))}")
            lab = "whole slice" if b == NB - 1 else size(b)
            L.append(f"| {lab} | " + " | ".join(cells) + " |")
        L.append("")

    L += ["", "## How many slices ago", "",
          "Share of the distinct items of returning slices by how many of "
          "the thread's own slices ago they were last used (1 = the "
          "previous slice), or never; first 16K instructions and whole "
          "slice.", ""]
    for g in GROUPS[:-1]:
        if g not in ret:
            continue
        L += [f"**{GROUP_LABELS[g]}**", "",
              "| items | first N | " + " | ".join(AGE_LABELS) + " | never |",
              "|---|---|" + "---|" * (len(AGES) + 1)]
        for cat, lab in (("u_inst", "user insts"), ("k_inst", "kernel insts"),
                         ("u_line", "user lines"), ("k_line", "kernel lines"),
                         *((f"u_tk_{b}", f"user taken {b}")
                           for b in ("cond", "call", "indirect_jump",
                                     "return"))):
            for b in (14, NB - 1):
                v = [cum(agg[(g, cat, a)], b) for a in AGES + ("new",)]
                t = sum(v)
                L.append(f"| {lab} | {'whole' if b == NB - 1 else size(b)}"
                         " | " + " | ".join(pct(x, t) for x in v) + " |")
        L.append("")

    for kind, title in (("br", "Branches"), ("tk", "Taken branches")):
        L += ["", f"## {title} after switch-in, by type", "",
              "Mean distinct per returning slice at 16K instructions and "
              "whole slice, and the share used in the previous slice "
              "(prev) or only earlier (older).", ""]
        for g in GROUPS[:-1]:
            if g not in ret:
                continue
            n = len(ret[g])
            L += [f"**{GROUP_LABELS[g]}**", "",
                  "| type | user 16K | prev | older | user whole | prev | "
                  "older | kernel 16K | prev | older | kernel whole | prev | "
                  "older |", "|---|" + "---|" * 12]
            for br in BRANCHES:
                cells = []
                for m in ("u", "k"):
                    cat = f"{m}_{kind}_{br}"
                    for b in (14, NB - 1):
                        v = [cum(agg[(g, cat, c)], b) for c in CLASSES]
                        t = sum(v)
                        cells.append(f"{fmtn(t / n)} | {pct(v[0], t)} | "
                                     f"{pct(v[1], t)}")
                L.append(f"| {br} | " + " | ".join(cells) + " |")
            L.append("")
    (out / "summary.md").write_text("\n".join(L) + "\n")
    print(f"{out / 'summary.md'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--vmlinux", default=DEFAULT_VMLINUX)
    ap.add_argument("--limit", type=float,
                    help="read only the first N lines of the PC trace")
    ap.add_argument("--summary-only", action="store_true",
                    help="reformat an existing OUT without rerunning")
    args = ap.parse_args()
    out = args.out or args.run / "switch_footprint"
    out.mkdir(parents=True, exist_ok=True)
    if not args.summary_only:
        run_pass(args.run, out, args.vmlinux, args.limit)
    summarize(args.run, out)
    import switch_footprint_report
    print(switch_footprint_report.write_report(args.run, out))


if __name__ == "__main__":
    main()
