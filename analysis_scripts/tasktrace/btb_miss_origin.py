#!/usr/bin/env python3
"""Where a run's BTB misses come from: the BTB miss trace joined to the PC trace.

gem5's BTB miss trace (--btb-miss-trace; btb_miss.tsv.gz) has one record
per committed taken branch that had no BTB entry when it was predicted (with
the decoupled front end: a taken branch the front end did not detect), with
its commit tick and what the BTB knew about the address: never inserted
("cold"), evicted (when, by which branch) or flushed. One C++ pass over the
PC trace (btb_miss_origin.cc, built with g++ on first use) matches each
record to its committed instruction by commit tick and PC and classes the
branch by the committed stream before it: never executed, executed but never
taken, or taken, and if taken, by whom (this thread in this slice, its
previous slice, an earlier one, or another thread), how long ago, and its
LRU stack distance in distinct taken branches. This script joins each miss
to its slice and group (as switch_footprint.py: OpenCode, OpenCode's git,
tools, other user processes, kernel threads, the replay driver) and writes:

  slices.tsv, misses.tsv  the pass's raw output (see btb_miss_origin.cc)
  misses.csv              one row per matched miss in the stats window, with
                          its group and the evicting slice's group
  summary.md              the tables
  report.html             interactive page (btb_miss_origin_report.py)

The stats window comes from analysis/blocks.csv (slices entirely inside it,
as switch_footprint.py); without it every slice counts.

usage: btb_miss_origin.py RUN [-o OUT] [--limit N] [--summary-only]
"""

import argparse
import csv
import hashlib
import os
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import process_views as pv  # noqa: E402
import trace_analysis as ta  # noqa: E402
from pc_footprint import vector_tables  # noqa: E402
from pc_trace import DEFAULT_VMLINUX  # noqa: E402

SRC = Path(__file__).with_name("btb_miss_origin.cc")
GROUPS = ("opencode", "opencode git", "tools", "other", "kernel", "driver")
GROUP_LABELS = {"opencode": "OpenCode", "opencode git": "OpenCode's git",
                "tools": "tools", "other": "other user",
                "kernel": "kernel threads and idle",
                "driver": "replay driver (left out)"}
BTB_ENTRIES = 12288   # NeoverseV2_BTB
EARLY = 16384         # "early in the slice": the first 16K instructions


def build():
    digest = hashlib.sha1(SRC.read_bytes()).hexdigest()[:12]
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    exe = cache / "gem5-analysis" / f"btb_miss_origin-{digest}"
    if not exe.exists():
        exe.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe),
                        str(SRC)], check=True)
    return exe


def run_pass(run, out, vmlinux, limit, misses, window):
    exe = build()
    v0, v1 = vector_tables(vmlinux)
    src = f"zstd -dc {run / 'pc_trace.zst'}"
    if limit:
        src = f"{{ {src} || [ $? -eq 141 ]; }} | head -n {int(limit)}"
    subprocess.run(["bash", "-o", "pipefail", "-c",
                    f"{src} | {exe} {out} {v0} {v1} {misses} {window}"],
                   check=True)


def load(run, out):
    """Slices (by index) with group and window flag, and the misses."""
    events = ta.load_events(run / "tasktrace.jsonl")
    tree = ta.Tree(events)
    oc = {t for t, ns in tree.names.items() if ns[-1] == "opencode"}
    sw = [e for e in events if e["event"] == "switch"]
    blocks = run / "analysis" / "blocks.csv"
    if blocks.exists():
        b = pv.load_blocks(run)
        lo, hi = b["s"][0], b["s"][-1] + int(b["n"][-1])
    else:
        print(f"{blocks} missing: every slice counts", file=sys.stderr)
        lo, hi = 0, float("inf")

    slices = {}
    with open(out / "slices.tsv") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            m = int(r["slice"])
            task = sw[0]["prev"] if m == 0 else sw[m - 1]["next"]
            start = 0 if m == 0 else sw[m - 1]["insts"]
            end = sw[m]["insts"] if m < len(sw) else None
            g, proc = pv.entity(task, tree, oc)
            if g == "harness":
                g = "opencode" if proc == "opencode" else "opencode git"
            if blocks.exists():
                inw = end is not None and start >= lo and end <= hi
            else:
                inw = True
            r.update(group=g, in_window=inw, len=int(r["len"]))
            slices[m] = r
    with open(out / "misses.tsv") as f:
        misses = list(csv.DictReader(f, delimiter="\t"))
    return slices, misses


def evictor_relation(m, slices):
    """Who ran when the miss's entry was evicted, relative to the miss."""
    e = int(m["evict_slice"])
    if e < 0:
        return "-"
    s, es = slices[int(m["slice"])], slices[e]
    if es["pid"] == s["pid"]:
        return "same thread"
    if es["tgid"] == s["tgid"] and es["kthread"] == "0":
        return "same process"
    return es["group"]


def pct(a, t):
    return f"{100 * a / t:.0f}%" if t else "-"


def summarize(run, out):
    slices, misses = load(run, out)
    unmatched = sum(1 for m in misses if m["line"] == "-1")
    rows = []
    for m in misses:
        if m["line"] == "-1":
            continue
        s = slices[int(m["slice"])]
        if not s["in_window"]:
            continue
        m = dict(m, group=s["group"], process=s["process"], comm=s["comm"],
                 pid=s["pid"], tgid=s["tgid"],
                 evictor_group=evictor_relation(m, slices))
        rows.append(m)
    if rows:
        with open(out / "misses.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    insts = Counter()
    for s in slices.values():
        if s["in_window"]:
            insts[s["group"]] += s["len"]
    by = defaultdict(list)
    for m in rows:
        by[m["group"]].append(m)
    groups = [g for g in GROUPS if by.get(g)]
    shown = [g for g in groups if g != "driver"]
    allx = [m for g in shown for m in by[g]]

    current = [None]   # the group table() is on, for fn

    def table(head, cols, fn):
        L = ["| group | " + " | ".join(head) + " |",
             "|---" * (len(head) + 1) + "|"]
        for g in shown + ["all but the driver"] + \
                (["driver"] if "driver" in groups else []):
            ms = allx if g == "all but the driver" else by[g]
            label = GROUP_LABELS.get(g, g)
            n = sum(insts[x] for x in shown) \
                if g == "all but the driver" else insts[g]
            current[0] = g
            L.append(f"| {label} | " + " | ".join(fn(ms, c, n) for c in cols)
                     + " |")
        return L

    def share(key, ms, v):
        n = sum(1 for m in ms if m[key] == v)
        return pct(n, len(ms))

    L = [f"# BTB misses and where they come from: {run.name}", "",
         "Committed taken branches that had no BTB entry when predicted "
         "(with the decoupled front end: undetected taken branches), in "
         "slices inside the stats window. Shares are of each group's "
         f"misses. {len(misses)} records, {unmatched} not matched to the "
         "PC trace.", ""]
    L.append("## Misses")
    L.append("")
    L += table(["misses", "per 1K instructions", "mispredicted",
                f"in the first {EARLY // 1024}K of a slice", "kernel code"],
               range(5), lambda ms, c, n: [
                   str(len(ms)), f"{1000 * len(ms) / n:.2f}" if n else "-",
                   pct(sum(int(m["mispred"]) for m in ms), len(ms)),
                   pct(sum(int(m["off"]) < EARLY for m in ms), len(ms)),
                   pct(sum(m["kernel"] == "1" for m in ms), len(ms))][c])
    L += ["", "## Seen before in the committed stream", "",
          "Keyed by address space (user code by process and PC, kernel "
          "code by PC). *never executed*: compulsory in this trace; "
          "*executed, never taken*: the BTB holds taken branches only; "
          "*taken*: the BTB could have held it.", ""]
    L += table(["never executed", "executed, never taken", "taken before"],
               ("none", "executed", "taken"),
               lambda ms, v, n: share("seen", ms, v))
    L += ["", "## Misses on branches taken before", "",
          "Of the misses whose branch was taken before: when this thread "
          "last took it (this slice, its previous slice, an earlier one, "
          "never: only other threads did), whether another thread took it "
          "since, and the LRU stack distance in distinct taken-branch PCs "
          f"(below {BTB_ENTRIES}: a fully associative LRU BTB of the same "
          "size, filled with committed taken branches, would have held it).",
          ""]

    def taken(ms):
        return [m for m in ms if m["seen"] == "taken"]
    L += table(["taken before", "this slice", "previous slice",
                "older slice", "only other threads", "another thread last",
                f"stack distance < {BTB_ENTRIES // 1024}K"],
               range(7), lambda ms, c, n: (lambda t: [
                   str(len(t)),
                   share("self", t, "same"), share("self", t, "prev"),
                   share("self", t, "older"), share("self", t, "never"),
                   share("last_by", t, "other"),
                   pct(sum(0 <= int(m["sdist"]) < BTB_ENTRIES for m in t),
                       len(t))][c])(taken(ms)))
    recN = (1, 4, 16, 64)
    recs = defaultdict(list)
    for s in slices.values():
        if s["in_window"]:
            v = [int(a) + int(b) for a, b in zip(s["rec_u"].split(","),
                                                  s["rec_k"].split(","))]
            recs[s["group"]].append(v)
            if s["group"] != "driver":
                recs["all but the driver"].append(v)
    L += ["", "## The thread's last N slices, at switch-in", "",
          "Mean distinct taken branches (user and kernel code) the thread "
          "took in its last N slices, per switch-in, and the share of the "
          "misses whose branch it last took 1 to N of its slices ago (the "
          f"most those branches could cover). The BTB holds {BTB_ENTRIES}.",
          ""]

    def rec(ms, c, n, g):
        i, N = c
        r = recs.get(g, [])
        if not r:
            return "-"
        mean = sum(x[i] for x in r) / len(r)
        cov = sum(1 <= int(m["self_age"]) <= N for m in ms)
        return f"{mean:.0f} ({pct(cov, len(ms))})"
    L += table([f"last {N}" for N in recN],
               [(i, N) for i, N in zip((0, 2, 4, 6), recN)],
               lambda ms, c, n: rec(ms, c, n, current[0]))
    L += ["", "## What the BTB knew", "",
          "*cold*: never inserted since the core's BTB started (the "
          "atomic settle trains no BTB, so a branch taken only there is "
          "cold); *evicted*: replaced by another branch's insertion; "
          "*resident*: inserted between the front end's search and the "
          "fetch of the branch.", ""]
    L += table(["cold", "evicted", "flushed", "resident",
                "cold but taken before"],
               range(5), lambda ms, c, n: [
                   share("btb", ms, "cold"), share("btb", ms, "evicted"),
                   share("btb", ms, "flushed"), share("btb", ms, "resident"),
                   pct(sum(m["btb"] == "cold" and m["seen"] == "taken"
                           for m in ms), len(ms))][c])
    L += ["", "## Who evicted it", "",
          "For misses on evicted entries: who was running when the entry "
          "was evicted, relative to the thread that missed, and whether "
          "the evicting branch committed within the window after its "
          "insertion (if not, it was on a wrong path).", ""]
    rel = ["same thread", "same process", "opencode", "opencode git",
           "tools", "other", "kernel", "driver"]

    def ev(ms):
        return [m for m in ms if m["btb"] == "evicted"]
    L += table(["evicted"] + [GROUP_LABELS.get(r, r) for r in rel] +
               ["wrong path", "median cycles since eviction"],
               range(len(rel) + 3), lambda ms, c, n: (lambda e: (
                   [str(len(e))] +
                   [share("evictor_group", e, r) for r in rel] +
                   [pct(sum(m["evictor_committed"] == "0" for m in e),
                        len(e)),
                    str(sorted(int(m["evict_cycles"]) for m in e)
                        [len(e) // 2]) if e else "-"])[c])(ev(ms)))
    (out / "summary.md").write_text("\n".join(L) + "\n")
    return out / "summary.md"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--misses", type=Path,
                    help="the BTB miss trace (default RUN/btb_miss.tsv.gz)")
    ap.add_argument("--vmlinux", default=DEFAULT_VMLINUX)
    ap.add_argument("--window", type=int, default=10000,
                    help="cycles within which an evicting branch must "
                    "commit to count as on the correct path")
    ap.add_argument("--limit", type=float,
                    help="read only the first N lines of the PC trace")
    ap.add_argument("--summary-only", action="store_true",
                    help="reformat an existing OUT without rerunning")
    args = ap.parse_args()
    out = args.out or args.run / "btb_miss_origin"
    out.mkdir(parents=True, exist_ok=True)
    if not args.summary_only:
        run_pass(args.run, out, args.vmlinux, args.limit,
                 args.misses or args.run / "btb_miss.tsv.gz", args.window)
    print(summarize(args.run, out))
    import btb_miss_origin_report
    print(btb_miss_origin_report.write_report(args.run, out))


if __name__ == "__main__":
    main()
