---
type: howto
status: current
updated: 2026-12-14
sources:
  - "[[legacy-log/agentic/task-tracing-guide]]"
  - "[[legacy-log/research-log/agentic/2026-10-08-task-tracer]]"
  - run_scripts/tasktrace/sweep.sh
  - run_scripts/tasktrace/smart_sweep.sh
tags: [sweep, comparison, methodology]
---

# Sweeps: every checkpoint, one configuration

**What it is:** `run_scripts/tasktrace/sweep.sh [BASE]` runs one detailed
window per local checkpoint, every SPEC benchmark (`spec-window.sh`, 200M
detailed) and every agentic task (`o3-window.sh`, 400M), each after 1
atomic instruction and 20M of O3 warm-up, in 200K-instruction
[[stats-blocks]] with the [[task-tracer]], into
`runs/sweep/<stamp>/{spec,agentic}/<name>/`. Each finished run is analysed
by [[trace-analysis]] and the [[viewers]] and marked `done` (or `failed`
with its block count). `progress.log` lists finished runs, `sweep.conf`
the parameters, flags and commit. Rerunning with the same `BASE` resumes.

```sh
nohup run_scripts/tasktrace/smart_sweep.sh > runs/sweep.log 2>&1 &
```

Environment: `PAR` (runs in parallel), `SETTLE`, `WARM`, `IVL`, `SPEC_DET`,
`AGENTIC_DET`, `ONLY="<name> ..."`, `PY` (an interpreter with matplotlib for
PDFs, e.g. `runs/venv/bin/python`), `EXTRA` (flags for every run),
`BASELINE` (a sweep to compare against at the end), `COMPRESS_STATS=1`
(each run's `stats.txt` becomes the checked `stats.tsv.zst` table when it
finishes, about 75× smaller, [[stats-blocks]]; recorded in `sweep.conf`),
`PC_TRACE=1` (each run also writes `pc_trace.zst`, [[pc-trace]]; recorded in
`sweep.conf`).

On the Slurm cluster, `cluster_scripts/submit_sweep.sh` takes the same
settings and writes the same layout, one run per checkpoint:
[[slurm-cluster]].

## Use `smart_sweep.sh`

Same arguments and outputs as `sweep.sh`, with memory-aware launching and
per-run memory caps. A run holds 2.5–22 GB, and unguarded parallel sweeps
got the whole terminal scope OOM-killed ([[sweep-memory-exhaustion]]).

**Launch gate.** Each launch takes a lock shared by all of this user's smart
sweeps (`LOCK`), waits until both hold, starts the run, and keeps the lock
`STAGGER` s (default 60):
- `MemAvailable − headroom ≥ need + RESERVE_GB` (default 8);
- memory pressure (`/proc/pressure/memory`, `some` avg10) ≤ `PSI_MAX`
  (default 10%). A full swap alone does not block: it can hold idle pages
  swapped out long ago, with no pressure.

*need* is the task's measured peak RSS +15% +0.5 GB from `PEAKS`, or
2 GB + 6× the compressed `*.pmem` size for a task never measured.

**The peaks file** is `run_scripts/tasktrace/mem_peaks.tsv`, **tracked in
git** since 2026-11-03 so every clone and user gets the measurements
(before, a gitignored copy under `runs/sweep/`). One row per task: peak MB,
date set, and the run that set it. The peak is the largest gem5 `VmHWM`
over all smart-sweep runs of the task, whatever the configuration or
window length.
- **Updated continuously:** every running run writes its peak every 5
  minutes and at the end, under a lock. A row only goes up. An OOM-killed
  run writes its cap as `oom-cap <run>`, a lower bound.
- **Commit it after a sweep** (`git-commit`). Until then the update lives
  only in the working tree of the clone that ran the sweep. Another
  user's sweeps read their own clone's copy, so they see the update only
  after they merge it.
- It is left out of the `-dirty` check in `sweep.conf`, so a sweep running
  while the file changes doesn't mark the next sweep dirty.
- Rows are sorted by task, so a diff shows only the rows that changed.
- Hand-run windows and `sweep.sh` don't update it.

*headroom* is memory still to come from **every `gem5.opt` on the host**,
whoever started it: another user's runs, `sweep.sh`, a hand-run window
(2026-11-03; before that only this user's smart-sweep runs counted). Per
process it is expected peak − `VmRSS`:
- younger than `RAMP_MIN` minutes (default 10): the expected peak is the
  need of its `--restore-dir` checkpoint, and at least its `VmHWM`;
- older: its `VmHWM`. A run takes nearly all its memory in the restore and
  then stays flat, so this drops the conservative estimate of unmeasured
  tasks once they are past it;
- pages swapped out since the peak (`VmHWM` above `VmRSS`) count as still
  to come.

**Per-run cap** (`CAP=1`, default; 2026-11-03). Each run goes in its own
systemd user scope (`systemd-run --user --scope`), with `MemoryMax = need
+ max(need/4, 2 GB)`, no swap and `OOMPolicy=continue`. A run that grows
past its cap is OOM-killed alone: the kernel kills gem5, the launcher
finishes (stats compression included), the scope's `oom_kill` count goes to
the run's `oom_kill` file, and the run is marked `failed` "out of memory".
Its cap goes into `PEAKS` as a lower bound on its peak, so a resume asks for
more. Separate scopes also mean systemd-oomd, which watches each user's
service tree for pressure, would kill one run's scope, not the terminal's.
The sweep refuses to start if user scopes don't work; `CAP=0` runs
uncapped.

Launches are logged in `BASE/launch.log` with the need, available memory,
headroom, pressure, cap and wait.

## Watch a sweep: `sweep_status.py`

`run_scripts/tasktrace/sweep_status.py [BASE...]` shows where smart sweeps
stand, from their files and `/proc` only, so it is safe to run at any time.
- **Per sweep:** its extra flags, number of runs, disk size, a progress
  bar and the runs done, failed, analysing,
  running, waiting at the memory gate, and queued. It flags a sweep whose
  `smart_sweep.sh` is gone before `sweep.conf` says `finished`.
- **Per run** (`-r` the active runs, `-a` all): progress (committed over
  warm-up plus detailed instructions), IPC, host KIPS over the last 30
  progress lines, CPU use, RSS against the run's cap, elapsed time and time left.
- **Host:** CPU use (over the last second, or since the last refresh),
  memory, swap and pressure, disk use of the file system holding the
  sweeps, and gem5s per user.
- **Time left for the set:** remaining instructions over the current total
  speed. It assumes the present concurrency, so it is rough while the
  gate is still filling the machine. `--pending-runs N` adds runs of
  sweeps not started yet.

`-w 60` refreshes every minute. With no BASE it takes the newest stamp
under `runs/sweep/`.

## Summaries: `sweep_summary.py`

Runs at the end of a sweep, or by hand on any set of window runs. Per run,
over the window: each metric's **window value** from summed stats, its
**coefficient of variation** over blocks, and context-switch counts, rates
and CVs by kind. Writes `summary/sweep.csv`, `summary/sweep.view.json`
(everything, for the comparisons) and with matplotlib `violins*.pdf/png`.
Since 2026-11-05 there is no page for a single sweep: every result is read
against a baseline with `sweep_compare.py`. Summaries written earlier still
have a `sweep.html`. `--skip-insts N` leaves out each window's
first N instructions without re-simulating ([[warmup-and-skip]]); write
such summaries elsewhere with `-o`.

**Slice categories (agentic).** Each agentic window is also split by who
runs (2026-10-29): it is cut at every context switch, and each slice goes
to the category of the task switched in.
- **Harness:** OpenCode itself.
- **Tools:** processes under the bash and rg tool wrappers.
- **Harness git:** processes OpenCode starts outside tool calls, which are
  its git snapshots.
- **Replay infra:** the `run.sh` tree and the Docker daemons.
- **Other:** other user processes, kernel threads and idle.

The groups are those of `process_views.py` ([[long-runs#Process views]]),
with git split out and the kernel folded into "other".

Per category, the summary records the share of the window's simulated time
and of its instructions, and every metric over that category's slices.
The slices are summed per process (tgid) first, and the processes are then
summed per category (2026-10-30). A category's value is therefore its
processes' values averaged with each metric's own denominator as the
weight: instructions for MPKI, cycles for IPC and stall fractions. Every
process is kept.
Cycles are the slices' ticks over the clock period, so IPC is exact. Event
counts are an estimate: they're shared out from the 200K-instruction blocks
by instruction overlap. A short slice therefore partly inherits its block's
other slices' events, and stall cycles are split by instructions, not
time. Idle WFI time
counts in "other" ([[numcycles-excludes-wfi]]). A category with under 1M
instructions in a window has shares but no values.

The comparison page shows each category's time share (or instruction
share) and has a slice switch for every view. SPEC always shows the whole
window. `summary/sweep_slices.csv` has one row per agentic run
and category, and `summary/sweep_processes.csv` one row per agentic run and
process: category, tgid, name, shares, instructions and every metric. The
pages show categories only. Whole-window values are unchanged by the split
(split check).

**Scheduling metrics** (2026-10-30), from the switch events:
- **Switch frequency:** switches per millisecond of simulated time, in kHz.
- **Time between switches:** the mean, in µs.
- **Scheduler instructions:** Σ `sched_insts` ÷ instructions. This is the
  direct cost from `__schedule` to `__switch_to` only
  ([[task-tracer]]), without the switch's tail or the trap that led to it.

Per category, frequency and gap use the category's own time; for frequency
that's switches into the category, which makes the gap its mean slice
length. Scheduler instructions count for the category switched *out of*,
whose context they run in.

**Edge blocks** (2026-10-30), for the indirect cost of a switch:
- At setting k = 1, 3 or 5, every block within k − 1 of a block holding a
  switch is dropped. That's the first and last k blocks of every thread
  run. Every metric is then recomputed over the rest: whole window,
  categories and processes.
- A kept block holds no switch, so it belongs whole to one slice, and the
  category values at k ≥ 1 involve no prorating.
- Switch metrics and time shares stay whole-window.
- The pages have a 0/1/3/5 switch and say how much of the instructions
  each setting keeps. `summary/sweep_edges.csv` has every run, setting and
  category; `sweep_processes.csv` has an `edge_blocks` column.
- In the 27 baseline agentic windows, k = 1, 3, 5 keep 72–95%, 54–88% and
  42–84% of the instructions.
- The difference from k = 0 is not purely the switch's cold-start cost.
  The dropped stretches are also the switch-heavy phases (docker CLI
  ping-pong, short tool processes), so a work-mix difference rides along.
- **Isolated switches only** (2026-11-16, settings `1i`, `3i`, `5i`): the
  same k blocks are dropped, but only around a switch that is alone in its
  block, with no other block holding a switch within k blocks either side
  (the isolation rule of the window view's event list). Blocks around
  clustered switches are kept, so a kept block may hold a switch. It is
  then shared out across its slices by instruction overlap (cycles by
  tick overlap), as at k = 0. Isolated switches are rare: on axios-5892,
  babel-15649 and carbon-2752 (base sweep) k = 1 drops 0.6–1.5% of the
  instructions around isolated switches, against 7–29% around every switch.

**No-infra values** (2026-11-16). Every agentic summary also has a
`noinfra` entry next to the categories, at every edge setting: the values
over every slice but the replay infra's and the idle task's (pid 0). It
is not a slice category (no time share, no page button). Idle is left out
because its WFI time would count as cycles there, while the whole window's
cycles are the core's `numCycles`, which stop in WFI
([[numcycles-excludes-wfi]]). Keeping idle in made axios-5892's no-infra
IPC 0.019 (74% of its time is idle) against 0.83 without it.
Like a category, it shares events out by instruction overlap at k = 0, so
the default view carries that approximation for blocks shared with infra
or idle. Every value table also has `kept_insts`, the instructions its
values are over.

## Comparisons: `sweep_compare.py`

```sh
sweep_compare.py A B [C ...] [--labels ...] [-o OUT] [--pdf]
```

Pairs runs by suite and checkpoint (A is the baseline) and compares 2 to 26
sweeps, lettered A to Z, the same way (2026-11-05: two sweeps no longer have a page of their
own). Writes `compare.{html,csv,view.json}`, in `B/compare-<A>/` for two
sweeps and `A/compare-multi/` for more (`-o` overrides). Labels come from
`--labels`, or `--label-a`/`--label-b` for two, else each sweep's `extra`.
Outputs written before 2026-11-05 are named `compare_multi*` (three or more
sweeps) or have the old two-sweep columns (`compare.csv`: `_a`, `_b`,
`_diff`, `_rel`).

**What is shown** (2026-11-09; before, at most 8 sweeps, all always shown):
- **The legend is the sweep picker.** Click a sweep to show or hide it in
  every table and chart, the aggregate table and top-down bars included;
  *all* and *only A* reset it. A stays, since every change is against it.
  The choice is remembered per comparison (by label).
- **SPEC: Shown / Hidden** drops the SPEC runs from every view (offered
  only when the comparison has SPEC runs).
- **Colours:** 16 categorical slots (`--s0`…`--s15`), cycling beyond that;
  a sweep keeps its colour whatever is hidden. Neighbouring slots can look
  alike, so the letters under every bar and violin are what identify a
  sweep. The `--pdf` violins use the same 16 colours and show every sweep.

**The page leads with the aggregate over checkpoints**, per suite:
- **Top-down** ([[top-down-accounting]]): one stacked bar per sweep and
  suite, the plain mean of the checkpoints' shares, with the window view's
  level controls (*Level 1*, or *Level 2/3* plus the one category whose
  parts are shown; Level 3 is memory bound only since the fetch-latency
  split was dropped as non-paper). Segments tall enough are labelled.
- **Every metric in one table**, SPEC and agentic side by side (also
  `compare_geomean.csv`, column `aggregate`).

  > [!superseded] Aggregation rule changed 2026-11-17 (the user's rule)
  > Geometric means are for speedups only: IPC keeps the geomean of
  > per-checkpoint ratios. Every other metric is now the arithmetic mean
  > over checkpoints, and a sweep's change is the ratio of its mean to A's
  > over the checkpoints both have (zeros included), shown as a relative
  > change for rates and counts, in percentage points for shares, and as a
  > difference for rows whose parts add up (top-down, cache hierarchy,
  > branches). `sweep_compare.SPEEDUP` lists the geomean metrics. Pages
  > built before 2026-11-17 used the rule below for every rate and count;
  > their non-IPC aggregates differ (SPEC baseline mispredicts: geomean
  > 0.476, mean 2.49 PKI).

  Before 2026-11-17, rates and counts: the
  geometric mean of A's window values, and each other sweep's geometric
  mean of its per-checkpoint ratio to A (for IPC, the speedup), shown as a
  change (ratio − 1: 1.075× is +7.5%) and kept as ratios in the CSV. A
  checkpoint with a zero in either sweep has no ratio and is left out of
  that mean (counted on the page). That understates a drop to zero. A mean
  over fewer than half the checkpoints is left empty (for example SPEC
  switch rates, zero in most windows). Top-down shares add up, so they are
  averaged instead: the plain mean of A's shares, and each other sweep's
  difference from it in percentage points (in the CSV, the ratio of the
  means over the checkpoints both sweeps have). Branch resteers, which
  `tdm.cc` reports but Yasin's tree has no node for, is listed under fetch
  latency but stacked nowhere.
- **Every metric any compared sweep has gets a row** (2026-11-05; before,
  only the metrics all sweeps had, so L1I misses vanished next to a
  perfect L1I and L2 misses next to a perfect L2). A value a sweep lacks,
  or a mean left empty, shows as "N/A", also in the per-checkpoint bars.

**Collapsible sections** (2026-11-17): *Over all checkpoints* and its
three parts (*Top-down*, *Cache hierarchy*, *Every metric*) are
`<details>` that start open; *Expand all* / *Collapse all* under the
filters set every section. In the table, a click (or Enter) on a group's
row folds that group. Open sections and folded groups are remembered.

### Branches

Since 2026-11-17 (`window_view.branch_metrics`) a *Branches* group in the
table, from the branch predictor's per-type counters: committed and
mispredicted branches per 1000 instructions, by type (conditional; direct
unconditional and calls; indirect jumps and calls; returns; plus
mispredicted non-branches, likely stale BTB entries), the indirect and
return mispredicts split into BTB miss and BTB hit with a wrong target,
the mispredict rate per type, where predicted targets came from (BTB,
return stack, indirect predictor) and the indirect predictor's hit rate.
Like the cache rows, they are plain means with differences from A, since
SPEC has many zero counts. Also new in the table: issue rate, FTQ full,
decode blocked, fetch squashing, memory-order violations, rename blocked
and registers full (already window-view metrics). The old *Conditional
mispredicts* row is relabelled *Mispredicts*: gem5's `condIncorrect`
counts every committed mispredict ([[metric-definitions]]). Definitions:
[[metric-definitions#Branches]].

### Cache hierarchy

Since 2026-11-13 the page has a *Cache hierarchy* block under the
top-down bars, and the same quantities as metric rows (group *Cache
hierarchy*), split by **instruction** (the L1I's demand accesses: fetch
requests for one line, not instructions) and **data** (the L1D's: loads
and stores). Page-table walks go through the MMU cache and are on neither
side. Definitions are in `window_view.py` (`cache_values`):

- **Served from** (`res_{l1,l1fly,l2,l2fly,mem,own}_{i,d}`, adding up
  to 100%): L1 hits; *L1 in flight*, misses that join a miss or prefetch
  the L1 already has outstanding; then the new misses by what they
  became at the L2: an L2 hit, *L2 in flight* (joining a miss or prefetch
  the L2 has outstanding; that fill comes from memory), a new L2 miss
  (memory), or, data side only, an *ownership* request that moves no
  data (whole-line writes and upgrades).
- **L2 hit rate** per side (`l2_hit_{i,d}`).
- **AMAT** (`amat_{i,d}`) and its parts (`amat_{l1,l1fly,l2,l2fly,mem,own}_{i,d}`):
  the L1 lookup, the L1 in-flight waits, and the new misses' time split
  into memory and L2 in flight (both the L2's own measured times),
  ownership, and L2 (the remainder: the way to the L2 and back and its
  lookup).
- **Blocked** (`blk_{l1i,l1d,l2}` and by cause `_mshr`, `_tgt`, `_wb`,
  since 2026-11-16): share of cycles a cache accepted no new request.
  The wait of an access refused then is in no cache latency, so AMAT
  understates where the L1D is blocked much.
- **Exact formulas, the gem5 statistics behind each row, how exact each
  part is and what it leaves out: [[metric-definitions]].**
- History: 2026-11-13 L1 / L2 / memory with all L1 misses shared out by
  the L2's ratio; 2026-11-16 in-flight parts, ownership, the L2's own
  times, blocked rows. Pages built before 2026-11-16 overstate the L2
  and memory parts.
- A perfect L1 has no accesses, so its side is "N/A"; with a perfect L2
  the parts of the new misses are "N/A" and the L1 share and AMAT total
  remain.

On the page: *AMAT* shows one stacked bar per sweep (L1 lookup, L1
in flight, L2, L2 in flight, memory, ownership; the total above the bar), per side and suite, on an axis shared
by the suites of a side. *Served from* shows the shares; *Zoom on misses*
cuts the axis just below the lowest L1 share. *Per checkpoint* has
"Cache hierarchy, instruction/data (stacked)": a card per checkpoint in
the view chosen above. In the aggregate table these rows are plain means
with the difference from A (percentage points, or cycles), like the
top-down shares. Slice categories and edge settings apply.

Summaries written before 2026-11-13 lack these metrics: rerun
`sweep_summary.py` (with `-o` to leave the old summary alone).

**Collapsed below** (open state remembered):
- *Where the agentic time goes*: violins of each slice category's share of
  time or instructions, per sweep.
- *Per checkpoint*: one metric, or the top-down breakdown, checkpoint by
  checkpoint. A metric gets a column chart: every checkpoint on the x axis,
  a vertical bar per sweep (named in a legend above the chart), as window
  values, ratio to A or difference from A (these two leave A out), sorted
  by name, A's value or the change of the first shown sweep after A, plus a sortable table. The breakdown gets a card per
  checkpoint with a stacked bar per sweep, at the level chosen above, on
  an axis shared by every card.
  Checkpoints are grouped by task (2026-12-14): a run's task is its name
  before `@` (cluster runs are `<task>@<cpt>`; a SPEC task is a benchmark,
  its checkpoints simpoints; a name without `@` is a task of one
  checkpoint). Without *Aggregate metrics*, every checkpoint is shown, a
  task's checkpoints side by side under a bracket with the task's name
  (cards: in a dashed box headed by the task), tasks sorted as above by
  their aggregate value. With *Aggregate metrics*, one unit per task: the
  mean of its checkpoints' values with **equal weights**, geometric for
  IPC and arithmetic for every other metric (the stacked shares and parts
  included), over only the checkpoints with a value in every shown sweep,
  so every sweep averages the same checkpoints; ratios and differences are
  then between task values. SPEC simpoints also weigh equally, not by
  their SimPoint weights (the user's choice; the page says so). The table
  gains a Checkpoints column ("n of N") and shows the mean coverage. Each
  checkpoint's value is still pooled over its kept stats blocks or slices
  (stats summed, then the formula), whatever blocks are excluded. The suite
  aggregates (strip, aggregate table, top-down and cache bars) still
  average over checkpoints, not tasks.
- The page has no footer (removed 2026-12-14): each note sits in the hint
  of the section it explains, and metric definitions show on hovering a
  row of *Every metric*.
- *Distributions over checkpoints*: violins of every Level 1 metric, SPEC
  beside agentic, a violin per sweep, as values, ratios or differences.

**Per process** (2026-12-02), collapsed under *Per checkpoint*, agentic
only. Every metric for each process seen in the compared sweeps, from each
summary's `sweep_processes.csv`. `merge_suites.py` (untracked, in
`runs/fe8-pl1i/`) now also concatenates them into the merged directory.
- **A process** is a slice category and a process name (the tgid's
  dominant name). `git` as OpenCode's snapshots (*Harness git*) and `git`
  under a tool call (*Tools*) are separate rows. `kworker/*` are folded into
  one `kworker`, and tgid 0 is `idle`.
- **An invocation** is one tgid in one checkpoint. Its slices are pooled
  (stats summed, as for the categories), so recurring runs of one process
  count once.
- **Value:** the mean over the invocations with at least 1M instructions
  (kept instructions at an edge setting), the geometric mean for IPC.
  Shorter invocations are counted (*avg / inv*) but not averaged, because
  their events are mostly shared out from other slices' stats blocks.
- **Across sweeps:** each sweep averages its own invocations, unpaired. A
  fixed window covers somewhat different work per configuration: git
  snapshots number 93 in the fe8-l1i1 base, 115 with a perfect L1D. A
  sweep's change against A is that of its mean, shown as in the aggregate
  table (relative, percentage points, or a difference for parts that add
  up).
- **On the page:** a metric picker, change against A or values, a floor on
  the process's instructions (0, 1M, 10M or 100M in any shown sweep), a
  process search, and a sort on any column. The slice category, the
  replay-infra switch (infra and idle hidden when excluded) and the edge
  setting apply.
- `compare_processes.csv` has every metric per process, edge setting and
  sweep. It adds about 0.2 MB of page data per sweep (the 17-sweep
  fe8-l1i1 page went from 23.5 to 27.2 MB).

**Replay infra excluded by default** (2026-11-16). The agentic values of
"All slices" are the summary's `noinfra` values: no replay infra, no idle.
A switch ("Replay infra: Excluded / Included") brings the whole window
back. The "Replay infra" category button shows only while the infra is
included. `compare.csv`, `compare_geomean.csv` and the violins use the
same default; `sweep_compare.py --with-infra` makes the whole window the
default instead. `compare_geomean_edges.csv` keeps category `all` as the
whole window and adds `noinfra`. SPEC always shows the whole window.

**Coverage** (2026-11-16). A line under the filters gives, per suite, how
much of each checkpoint the shown values are over in A: stats blocks
kept (exact when only whole blocks are kept, else instructions over the
mean block length, marked ≈), the share of the work without infra and
idle, and the share of the whole window (median and range). It also names
the lowest checkpoint when it falls under half. The strip
repeats the medians, chart hints append them, and the per-checkpoint table
has a "Coverage (A)" column. `compare.csv` has `kept_share:<label>` per
sweep. With edges on, a switch picks every switch or isolated switches
only.

The slice category, edge setting and checkpoint search apply to every view.
A category's aggregates are over the checkpoints where it ran in the
baseline (at least 1M instructions), n in the table; `compare_slices.csv`
and `compare_geomean_slices.csv` hold the per-category values and
aggregates. With edge settings in the summaries, every view and aggregate
is also available at each setting, and `compare_geomean_edges.csv` has
them at k = 0, 1, 3, 5, per suite and per category. A category with under
1M kept instructions in a window has no value. So at high k, a category
that runs only in short bursts can drop out of a checkpoint (json-4237's
harness at k = 3 and 5).

Summaries written before 2026-10-29 have no categories; rerun
`sweep_summary.py` first (done for the limit-study sweeps: slice
re-summary).
Accepts sweep directories or summary directories. Mismatched window
settings, missing checkpoints and unequal windows are listed on the page.

Configuration sweeps:

```sh
for v in "infbtb:--infinite-btb" "inftlb:--infinite-tlb"; do
  PAR=4 EXTRA="${v#*:}" BASELINE=runs/sweep/<fdp> \
    nohup run_scripts/tasktrace/smart_sweep.sh runs/sweep/<stamp>-${v%%:*} \
    > runs/sweep/<stamp>-${v%%:*}.log 2>&1 < /dev/null &
done
```

Resuming a sweep with different `EXTRA` is refused. How to read the
comparison: [[comparing-configurations]].

## Known sweeps

| sweep | what | page |
|---|---|---|
| `runs/sweep/20261014-110051` | baseline (FDP on) | [[2026-10-14-baseline-sweep]] |
| `runs/sweep/20261014-154546-nofdp` | `--disable-fdp` | [[2026-10-14-fdp-off-sweep]] |
| `runs/sweep/20261016-172546-{infbtb,inftlb,infbtb-inftlb}` | limit studies | [[2026-10-16-btb-tlb-limit-study]] |
| `runs/sweep/20261104-1115-*` | 9 perfect L1I / L2 / TLB and FDP-off configs, 1B windows | [[2026-11-02-perfect-l2]], [[2026-11-03-perfect-l1i]] |
| `runs/sweep/20261104-1115-base/compare-1B-all/` | every agentic 1B-window sweep (13: the 11-04 nine, `20261105-1143-fe8`, `20261106-2004-{pl1d,pl1d-pl1i,pl1d-ptlb}`) against the 11-04 base | [[2026-11-06-perfect-l1d]], [[2026-11-05-front-end-width]] |
| `runs/sweep/20261112-1720-spec4-*` | SPEC 400M counterparts of 16 configurations | [[2026-11-12-spec-400m-sweeps]] |
| `runs/sweep/20261113-1805-{fe8-l1i1-nopf,spec4-fe8-l1i1-nopf}` | every prefetcher off, width 8, 1-cycle L1I (agentic 1B, SPEC 400M); page `20261113-1805-compare-nopf/` | [[2026-11-13-no-prefetch-cache-hierarchy]] |
| `runs/sweep/20261019-compare-5way/` | five-way comparison | same |
| `runs/sweep/20261020-skip100M/` | the five re-summarised skipping 100M | same |

## Checks and one-offs

- **split check** (2026-10-29): whole-window values of the first summary with
  slice categories against the previous summary: all 53 rows identical.
- **slice re-summary**: a script (not kept) reran `sweep_summary.py` on the
  limit-study sweeps to add the slice categories.
