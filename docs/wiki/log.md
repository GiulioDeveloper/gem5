---
type: meta
status: current
updated: 2026-10-21
---

# Log

Append-only timeline of the wiki: ingests, experiments, queries, lint
passes, publishes, restructures. Newest last. Format: [[SCHEMA#log.md format]].

## [2026-10-21] restructure | Pass 1: knowledge base scaffold

Decided with the user: the knowledge moves to an LLM-maintained wiki
(`~/llm-wiki/llm-wiki.md`). The current project is CPU architecture for agentic
workloads; Garfield is kept as a reference.

- Moved `docs/{research-log,garfield,superpowers,agentic,commit-notes}` to
  `docs/legacy-log/` (frozen, see [[legacy-log/README]]). Updated the path
  references in `src/`, `configs/`, the READMEs and the skills.
- Created `docs/raw/` (immutable sources) and the wiki: [[SCHEMA]],
  [[index]], this log, [[publish]], stubs for [[overview]] and [[questions]].
- Moved the gem5 technical material out of `CLAUDE.md` into `gem5/` pages
  ([[gem5-overview]] and nine others). The Anaconda build section, dropped
  from CLAUDE.md in a5b74be687, was restored from 99aeb0d7f6 into
  [[building]].
- CLAUDE.md is now a short project summary plus how to use the wiki.
- Commit notes are discontinued: commit messages and this log are the
  record. The `git-commit` and `git-pull` skills were updated to match.
- Added `docs/tools/wiki_lint.py`.
- Publish target: HTML artifacts, registered in [[publish]].

## [2026-10-21] ingest | Pass 2: the agentic material

Ingested the agentic legacy notebooks, the tracing guide, the
infinite-BTB/TLB design notes and the configs. Added a raw snapshot of the
checkpoint archive's README
([[raw/external/2026-10-21-agentic-checkpoints-README]]).

- **Workloads:** [[agentic-suite]], [[spec-cpu-2026]], [[opencode-harness]].
- **Hardware:** [[neoverse-v2]] (from the config file, which is
  authoritative), [[decoupled-front-end]], [[btb]], [[tlb-hierarchy]],
  [[infinite-btb-model]], [[infinite-l2-tlb]].
- **Infrastructure** (the tracing guide split up): [[checkpoints]],
  [[task-tracer]], [[trace-format]], [[trace-analysis]], [[stats-blocks]],
  [[viewers]], [[sweeps]], [[run-and-analysis-scripts]],
  [[running-a-traced-window]].
- **Experiments:** [[2026-10-08-tool-call-windows]],
  [[2026-10-14-event-windows]], [[2026-10-14-baseline-sweep]],
  [[2026-10-14-fdp-off-sweep]], [[2026-10-16-btb-tlb-limit-study]].
- **Findings:** [[agentic-front-end-bound]], [[btb-tlb-limits]],
  [[fdp-value]], [[agentic-ipc-variability]],
  [[switch-cost-is-around-the-switch]], [[tool-call-runup-is-cold]] (draft).
- **Methodology:** [[window-placement]], [[warmup-and-skip]],
  [[aggregating-metrics]], [[comparing-configurations]],
  [[validation-checks]], [[instruction-counts]],
  [[context-switch-classification]].
- **Pitfalls:** ten pages, from [[l2-tlb-disconnected]] to
  [[gem5-tracing-under-kaslr]].
- Wrote [[overview]] (the current thesis) and [[questions]].
- Conflicts flagged: the SPEC suite size against Garfield
  ([[spec-cpu-2026]]), and `window_view.py`'s BTB-miss row ([[viewers]]).
  The ROB size is 320, from the config ([[neoverse-v2]]).
- Repointed the code comments and help text (`infinite_btb.hh`,
  `BranchPredictor.py`, `sim_opts.py`, `neoverse_v2.py`, `smart_sweep.sh`)
  and the `run_scripts` and `analysis_scripts` READMEs to wiki pages.
- [[building]]: replaced the restored Anaconda section with a short note
  (the user said it is no longer an issue).

## [2026-10-21] restructure | Findings marked provisional

At the user's request, findings are flagged as volatile working hypotheses
so that agents do not take them as truth. Added the rule
[[SCHEMA#Findings are provisional]], a *Provisional finding* callout on every
`findings/` page, a note on the Findings section of [[index]] and on the
thesis in [[overview]], and a working rule in `CLAUDE.md`.

## [2026-10-21] ingest | Pass 3: Garfield as reference

Ingested the Garfield north-star README, `mrn-ideas.md`, the three MRN and
five VP reports (key ideas, methodology, key results), and the Stage 1/2,
restore, watchdog and FDP-fix commit notes.

- [[garfield-overview]]: the idea, what each stage produced, the code still
  in the tree (all off by default), the Garfield-era methodology.
- Per stage: [[ghost-execution]], [[memory-renaming]], [[value-prediction]].
- [[garfield-lessons]]: what transfers (measuring, trusting the simulator,
  O3 facts, FS restore mechanics).
- New shared pitfalls: [[o3-wrong-path-counting]], [[simulation-hangs]].
  [[checkpoints]] links the restore mechanics.
- Conflicts flagged on [[garfield-overview]]:
  - The reports' ROB sizes (512, 256) are wrong. The config has had 320
    entries since its first commit (360b14ca7f).
  - The README's status ("Next: Stage 1", FFT benchmark set) is stale.
  - `mrn-ideas.md` mixes eras.
  - All Garfield O3 runs predate the L2 TLB fix.
- Lint now warns about backticks inside wikilinks (Obsidian matches the raw
  heading text).

## [2026-10-21] publish | Task tracer guide and design pages

The first outputs registered in [[publish]], both HTML artifacts built from
the wiki:
- `tracer-guide`, for users: setup, commands, flags, window placement,
  analysis outputs, viewers, sweeps, trace format, reading the numbers,
  checks, debugging, limits.
- `tracer-design`, for collaborators: the problem, why gem5's tools do not
  fit, the hooks, reading memory without the MMU, KASLR and offsets,
  instruction counts, validation, what it has shown (marked provisional),
  limits, extending.

The source HTML is in `docs/wiki/_publish/`.

## [2026-10-22] query | Is OpenCode's JIT runtime the problem?

The user asked whether OpenCode's JIT causes most context switches and
whether JIT-compiled TypeScript is known to be slow on the core.
Re-analysed the baseline sweep traces:
[[2026-10-22-opencode-thread-breakdown]]. OpenCode runs 42.5% of the
instructions and causes 14% of the switches (`JITWorker` 7.2% and ~8.5%);
the Docker polling of the replay driver causes over half. Updated
[[opencode-harness]], [[replay-polling-in-measurement]], [[questions]].

## [2026-10-23] ingest | PC trace for footprint and branch studies

At the user's request (no gem5 changes): `analysis_scripts/tasktrace/pc_trace.py`
reduces gem5's Exec trace to one line per committed instruction (address
only when not PC+4, plus the mnemonic) with task markers joined by tick
from the task tracer; `run_scripts/tasktrace/pc-trace.sh` streams the Exec
trace through a named pipe so only the reduced file is stored. Validated on
gin-2121 (2M instructions): exact PC-for-PC expansion, tracer counts match,
138 KB vs 30 MB. Found that the full `Exec` flag set includes
`ExecFaulting`, which adds instructions that did not commit. New page
[[pc-trace]]; updated [[run-and-analysis-scripts]], [[index]] and the two
script READMEs.

## [2026-10-23] fix | PC trace joins tasks by PC, works on O3

`pc_trace.py` now places task markers at each committed instruction at
`__switch_to`'s slid address instead of by tick: O3's Exec lines carry the
fetch tick (4–99 ns before the tracer's commit tick in the check), which
would misplace markers. `pc-trace.sh` gained `O3="SETTLE WARMUP DETAILED"`.
Checked on atomic (unchanged result) and on an O3 window (exact PC stream;
slice count equal to the tracer's without NOPs). Updated [[pc-trace]].

## [2026-10-23] experiment | PC-trace smoke test on rubocop (O3)

`pc-trace.sh` gained `GEM5_OPTS` (default: stats without descriptions).
Smoke test on rubocop-13560, 1 + 1M + 20M O3 instructions in 1M blocks:
181K instructions/s, 2.7 GB peak, 0.041 bytes per instruction of PC trace,
62/62 switches joined, 61/61 slices equal to the tracer's count without
NOPs. Planning numbers for a 15G run are in [[pc-trace]].

## [2026-10-23] ingest | Stats as a values-only table

`analysis_scripts/tasktrace/stats_table.py` converts `stats.txt` to
`stats.tsv.zst` (names once, one row of values per dump; checked, then the
text deleted): 637 MB → 8.5 MB on a sweep window. `trace_analysis.py`,
`window_view.py` and the sweep tools read either form (outputs identical on
fmt-3901); `pc-trace.sh` converts at the end of each run. Updated
[[stats-blocks]], [[pc-trace]], [[run-and-analysis-scripts]].

## [2026-10-25] experiment | rubocop 15G: caches ×1/×4/×8 × infinite BTB+TLB

Six 15G-instruction O3 runs of rubocop-13560 with PC traces and 200K
blocks (new `--cache-scale` in `sim_opts.py`). All runs hit a guest stall
at tick ≈ 4.6228e12; the two ×8 runs finished before it, `normal` and
`infbtbtlb` were stopped. Stall parts moved to `<run>/stall/`. The
configurations do different work over the same instructions (the Ruby test
run grows from 3% to 16%), so per-process comparison is the main result:
×8 caches +12–25% IPC, infinite BTB+TLB +2–11%, additive. New
[[2026-10-23-rubocop-15g-cache-btb-tlb]]; updated [[btb-tlb-limits]],
[[comparing-configurations]], [[neoverse-v2]], [[pc-trace]], [[questions]].
`trace_analysis.load_blocks` now streams the stats dumps (a 75K-block run
does not fit in memory as dicts).

## [2026-10-25] ingest | Guest stall: TRNG HVC into the EL2 hyp stub

From the stall's PC trace: `crng_reseed` (timer-driven kworker) →
`arch_get_random_seed_longs` → SMCCC TRNG over HVC → the kernel's hyp stub
at EL2 (`0x41068000`), which loops at its current-EL sync vector forever.
New pitfall [[guest-trng-hvc-stall]]; linked from [[simulation-hangs]].

## [2026-10-26] experiment | Instruction footprint per process (rubocop 15G)

New `analysis_scripts/tasktrace/pc_footprint.py` (+ `pc_footprint.cc`):
one pass over a PC trace for distinct instructions/lines/pages, LRU stack
distances (private and shared) at the L1I/L2 sizes, and distinct branches
by type, per process name with execs placed exactly. On cache8x: OpenCode
has ~10 MB of code but fits an 8 MB L2; the rest fits 512K–2M; docker and
git misses are cold. New [[2026-10-26-rubocop-instruction-footprint]];
updated [[pc-trace]], [[run-and-analysis-scripts]], [[questions]],
[[index]].

## [2026-10-26] experiment | Footprint per PID and aggregated by name

`pc_footprint.py` now reports three views: per PID (`instances.csv`), per
name with each process separate, and per name with same-name processes
sharing addresses. On rubocop cache8x the aggregation barely shrinks
docker's and git's code (overlap 0.98–0.99): runs load at randomized
addresses, so cross-run sharing needs load addresses. Updated
[[2026-10-26-rubocop-instruction-footprint]], [[pc-trace]].

## [2026-10-27] experiment | Footprint per thread, repeat distance per PC

`pc_footprint.py` now also reports per thread (each thread's user and
kernel code on its own), with the repeat distance per instruction address
next to the one per line, and writes `report.html` (new
`pc_footprint_report.py`), a per-thread page for every future pass. On
rubocop cache8x (944 threads): OpenCode's main thread holds 7.0 MB of its
9.5 MB and repeats much sooner than the interpreters (median 68
instructions vs ~500) but has a longer tail. Updated
[[2026-10-26-rubocop-instruction-footprint]], [[pc-trace]],
[[run-and-analysis-scripts]].

## [2026-10-27] infra | Footprint report: user/kernel split, process filter

`report.html` (`pc_footprint_report.py`) now splits each thread's
instructions and code size between user and kernel mode, can count user
code only or kernel code only against the cache sizes, and hides
processes by name. Updated [[pc-trace]].

## [2026-10-27] infra | Footprint pass: NOP counting for atomic traces

Checked `pc_footprint.py` on five other traces. On the atomic core the
tracer's instruction count includes NOPs (O3's does not), so the pass,
which always left them out, would place execs early on atomic traces.
It now keeps both counts and uses the one the first switch matches. O3
results (all rubocop runs) are unchanged. Updated [[pc-trace]].

## [2026-10-27] infra | Long-run tools in analysis_scripts

The rubocop-15G scripts that are not specific to that study are now
tracked tools in `analysis_scripts/tasktrace/`: `split_stall.sh` (moves a
trailing guest stall aside, found from the data), `check_pc_slices.sh`
(PC trace against the task trace, slice by slice), `compare_runs.sh`
(per-run analysis, common region through the sweep tools, process views)
and `process_views.py` (harness / tools / replay driver / other / kernel,
per process, over whole slices and with 1/3/6 blocks trimmed at each
switch; clock from config.ini). Tested on copies of the rubocop smoke run;
`process_views.py` reproduces the dashboard's numbers on the six 15G runs
(0.1% apart in the whole-slice IPC: 333 ticks per cycle from config.ini
instead of 333.33). New [[long-runs]]; updated [[run-and-analysis-scripts]],
`analysis_scripts/README.md`.

## [2026-10-27] experiment | rubocop 15G: harness vs tools, cost around switches

Added the per-process views, the harness-vs-tools comparison and the
switch-exclusion bound to [[2026-10-23-rubocop-15g-cache-btb-tlb]], with
the dashboard's link and where its source is kept.

## [2026-10-27] publish | Long Runs Guide

New output `long-runs-guide` (https://claude.ai/artifact/Q59pV5tfkzizJsRkw87vGH),
built from [[long-runs]] and the pages listed in [[publish]].


## [2026-10-27] fix | Long-run guest hang marked as open

The user asked to treat the hang of long runs as something to
investigate, not a settled cause. [[guest-trng-hvc-stall]] is now
`status: open` with a provisional warning: the hang is observed, while the
RNG-reseed / TRNG-HVC mechanism is a hypothesis from one checkpoint's PC
trace. Cutting the hang off is a workaround. Updated [[long-runs]],
[[2026-10-23-rubocop-15g-cache-btb-tlb]], [[questions]], and the Long Runs
Guide.

## [2026-10-28] tool | Geometric means in the multi-sweep comparison

The user asked for the five-way comparison to report standard
computer-architecture summaries: the baseline as an absolute value, every
other configuration as the geometric mean of per-checkpoint ratios.
`sweep_compare.py` (three or more sweeps) now writes
`compare_multi_geomean.csv`, and the page has a geomean table per suite
with the geomean IPC speedups in its summary strip. Its "Change against A"
mode became "Ratio to A (×)", and so did `violins_multi_change`. Zeros have
no ratio and are left out (counted); a mean over fewer than half the
checkpoints is left empty. Regenerated `runs/sweep/20261019-compare-5way/`
and `runs/sweep/20261020-skip100M/compare-5way/`; the per-checkpoint data
is unchanged. Agentic inf-BTB+TLB is 1.069× (1.075× after the skip). At the user's request the page's
tables and strip show each geomean ratio as a percentage change against
the baseline (one decimal); the CSV keeps the ratios.
Updated [[2026-10-16-btb-tlb-limit-study]], [[sweeps]],
[[comparing-configurations]], [[aggregating-metrics]],
`analysis_scripts/README.md`.

## [2026-10-28] query | iTLB misses above L1I misses around bash and cat

The user asked why iTLB misses exceed L1I misses near 11.5G instructions of
the rubocop 15G `normal` run, and whether gem5's L1I is VIPT. Over
11.3–11.7G, `itb.misses` = `inserts` + `prefetchFaults` (39.1 = 5.9 +
33.0 PKI). FDP prefetch translations dominate, and dominate most in the
short-lived tools (bash 64 of 71). Completed instruction walks (0.2–0.4
PKI) are below the L1I miss rate. Fetch translates first and accesses a
physically indexed, physically tagged L1I, and TLB hits are free. Updated
[[fdp-inflates-itlb-misses]] and [[tlb-hierarchy]].

## [2026-10-28] lint | Stats blocks vs schedule and trace (rubocop 15G `normal`)

Checked that the window view's stats blocks line up with the guest
schedule and the PC trace. All 67,338 blocks (main and stall) match
`intervals.csv` exactly: block numbers, contiguous ticks and instructions,
`simTicks`, `simInsts` and `numInstsNotNOP` equal the interval deltas.
Of 23,894 tracer events inside the blocks, all but one fall in the same
block by instruction count and by tick; the exception is a switch whose
instruction is the last of its block and commits at the dump tick.
Recounting the 13.6G-instruction PC trace per block gives the same
non-NOP count in every block, the same NOP-inclusive and user counts up
to NOPs at block boundaries, and its 20,215 task markers sit exactly at
the tracer's instruction counts, ticks and PIDs. The window page's
segments are the switches one for one. Found that `numCycles` leaves out
WFI time, which breaks the miss-latency conversion:
[[numcycles-excludes-wfi]].

## [2026-10-29] query | Baseline core configuration table

The user asked for a summary table of the baseline core for a recap
presentation. Checked [[neoverse-v2]] against the baseline sweep's
`config.ini` (gin-2121): all values match. Added MSHRs, replacement
policies, prefetcher degrees, the MMU cache geometry, the DDR5
subchannels and the indirect predictor to [[neoverse-v2]].

## [2026-10-29] tool | Slice categories in the sweep pages

The user asked for the sweep and comparison pages to switch between all
slices, the harness, its tools, its own git and the rest (replay infra,
other), with the time share of each as violins on top. The user chose
these definitions:
- Slices are cut at context switches.
- Cycles come from ticks.
- Events are shared out by instruction overlap.
- Kernel and idle go in "other".

`sweep_summary.py` writes per-category values and shares (`sweep_slices.csv`).
`sweep_compare.py` writes them per sweep and geomeans per category over the
windows where it ran. `sweep_view.html` has the slice switch and the share
violins. `window_view.block_metrics` now also returns each block's start
tick. All five limit-study summaries (full and skip 100M) and both five-way
comparisons were regenerated with `runs/sweep/resummarise-slices.sh`.
Whole-window values and geomeans are byte-identical to the previous ones.
Results are in [[2026-10-16-btb-tlb-limit-study]]: harness +9.0% with both
limits (TLB +5.3%), tools +4.6%, git +2.3%. Updated [[sweeps]] and
`analysis_scripts/README.md`.

## [2026-10-30] tool | Per-process split under the slice categories

`sweep_summary.py` now sums each agentic window's slices per process (tgid)
first, and then sums the processes per category. A category's value is its
processes' values weighted by each metric's denominator. The category
values are unchanged: `sweep.csv`, `sweep_slices.csv` and `sweep.view.json`
are byte-identical on the baseline sweep. The new `sweep_processes.csv`
keeps every process (509 rows over the 27 baseline windows); the pages
still show categories only. Per-category event counts remain an estimate,
prorated from the 200K-instruction blocks by instruction overlap.
Regenerated all ten summaries with `runs/sweep/resummarise-slices.sh`.
Updated [[sweeps]] and `analysis_scripts/README.md`.

## [2026-10-30] tool | Edge blocks and scheduling metrics in the sweep pages

`sweep_summary.py`:
- New scheduling metrics: switch frequency (kHz), mean time between
  switches (µs), and scheduler instructions (Σ `sched_insts` ÷
  instructions, counted for the category switched out of).
- Edge settings k = 1, 3, 5: drop the stats blocks within k − 1 of a block
  holding a switch, then recompute every metric (window, categories,
  processes) over the rest.
- A kept block lies in one slice, so nothing is prorated.
- An all-blocks mask reproduces every window value exactly.
- New `sweep_edges.csv`; `sweep_processes.csv` gains `edge_blocks`.

`sweep_compare.py` carries the settings and their geomeans
(`compare_multi_geomean_edges.csv`). `sweep_view.html` has a 0/1/3/5
switch and a kept-instructions hint.

All ten summaries and both five-way comparisons were regenerated.

Result in [[2026-10-16-btb-tlb-limit-study]]: the agentic gain from both
limits falls from +6.9% to +3.7% at k = 5 (harness +9.0% → +5.0%, replay
infra +5.1% → +0.6%). Updated [[sweeps]] and `analysis_scripts/README.md`.

## [2026-10-30] experiment | Footprint per bin: window length vs program

`pc_footprint.py`/`.cc` now also count each thread's distinct code and
branches per bin of 100M, 500M and 1G instructions, cut by the thread's
own instructions or by run windows (`thread_bins.csv`); `report.html` can
show the bins instead of the whole stream and plots footprint growth
against the bin size. It also fixes the report's "All numbers" table,
which never rendered (wrong default sort key). Checked against a
brute-force count on a 20M prefix; the earlier outputs are unchanged. On
rubocop cache8x, OpenCode's main thread touches 2.4 MB per 100M of its
own work and 4.9 MB per 1G, against 7.0 MB over the whole stream; docker
uses its full 1.2 MB in each short life. Republished
https://claude.ai/artifact/WggFB79GWaW6x7nUsun7So. Updated
[[2026-10-26-rubocop-instruction-footprint]], [[pc-trace]].

## [2026-11-02] infrastructure | Footprint pass: cache sizes as a parameter

`pc_footprint.py --caches LEVEL:SIZE,...` sets the cache sizes for the LRU
hit rates and footprint multiples (default: the Neoverse V2 L1I and L2 at
×1/×4/×8, as before). The pass saves them in `caches.json`; the summary
tables and `report.html` follow the list (any number of levels). Checked
with a three-level list on `runs/traced-test/rubocop-smoke`; the rubocop
cache8x outputs are unchanged apart from the summary's number rounding and
the PID tables' extra largest-size columns. Updated [[pc-trace]].

## [2026-11-02] fix | Stats compression flag for every launcher

`COMPRESS_STATS=1` makes the launchers replace a run's `stats.txt` by the
checked `stats.tsv.zst` table when gem5 exits, through the new
`run_scripts/compress-stats.sh` (the step `pc-trace.sh` already ran, now
shared). `run_agent.sh`, `run_spec.sh`, `atomic.sh`, `o3-window.sh`,
`spec-window.sh` and both sweeps honour it (the sweeps record it in
`sweep.conf`); `pc-trace.sh` keeps it on by default. Off by default
elsewhere, so `o3-window.sh` no longer converts unconditionally. The
launchers keep gem5's exit status. Checked on a synthetic `stats.txt`
(off, on, `KEEP_STATS`, no stats file). Updated
[[run-and-analysis-scripts]], [[sweeps]], [[stats-blocks]].

## [2026-11-02] fix | PC trace option for windows and sweeps

`PC_TRACE=1` makes `o3-window.sh`, `spec-window.sh`, `sweep.sh` and
`smart_sweep.sh` also record the compact, zstd-compressed PC trace
(`pc_trace.zst`). The named-pipe and reducer setup moved from `pc-trace.sh`
into `run_scripts/tasktrace/pc-trace-lib.sh`, which all of them source; it
also releases a reducer left waiting when gem5 dies before opening the pipe.
`PC_TRACE_LEVEL` sets the zstd level. The sweeps record the flag in
`sweep.conf`. Checked with a fake trace (normal and gem5-died cases) and a
real gin-2121 O3 window with `PC_TRACE=1 COMPRESS_STATS=1`. Updated
[[pc-trace]], [[run-and-analysis-scripts]], [[sweeps]].

## [2026-11-02] fix | O3 switch ticks before their fetch, explained

The reducer's "switch ticks before their Exec tick" warning now has a cause
on [[pc-trace]]: O3 commit services PC events after it commits an
instruction and advances its PC, so the `__switch_to` hook fires when the
`bl` into it commits; when `__switch_to` is fetched late (a front-end miss),
that is before its fetch tick, which O3 Exec prints. Read from the code; the
per-configuration counts (68 baseline … 1 with inf BTB+TLB and ×8 caches)
fit it. The join is unaffected; rechecked on o3-check (`verify`),
rubocop-smoke and the 15G `normal` run (20,213 slices, 0 different).
`pc_trace.py`'s docstrings say "next to commit" instead of "commits". Also
corrected the direction of the O3 tick offset on [[pc-trace]] (the tracer's
tick is the later one). Updated [[long-runs]].

## [2026-11-02] publish | Rebuilt the three guides; compression page

New page [[run-output-compression]] (`COMPRESS_STATS`, `PC_TRACE`, sizes,
readers, checks), in [[index]] and as a source of tracer-guide and
long-runs-guide. Rebuilt and republished all three outputs at their URLs
(registry in [[publish]]): tracer-guide (compression switches, sweep slice
categories, scheduling metrics, edge blocks, geometric means, WFI cycles),
tracer-design (the replay driver's and OpenCode's shares of switches and
instructions), long-runs-guide (compression on other launchers, the switch
tick explanation, footprint bins and `--caches`, geomeans, the stats-block
cross-check).

## [2026-11-02] fix | Old run outputs moved to runs/old-tests

`runs/` now holds only `sweep/`, `rubocop-15G/`, `venv/` and
`old-tests/`. Everything else (the early `tasktrace/` runs, `traced-test/`,
`analysis/`, `btb/`, `tlbflush/`, screenshots, old sweep logs, the
2026-11-02 `PC_TRACE` test window) moved into `runs/old-tests/`, kept
rather than deleted. Paths updated in [[2026-10-08-tool-call-windows]],
[[2026-10-14-event-windows]], [[2026-10-22-opencode-thread-breakdown]] and
[[pc-trace]]; older log entries keep the paths of their time. The
launchers still write new runs to `runs/tasktrace/<stamp>` by default.

## [2026-11-02] experiment | Perfect-L2 switch, validated

New switch `--perfect-l2` (`--perfect-l2-cycles`, default 11) in
`sim_opts.py` and `cache_hierarchy.py`. It removes the L2 and the per-core
L2 crossbar; the L1s and MMU cache sit on a memory bus with the L2
crossbar's timing, in front of a fixed-latency `SimpleMemory` at the L2
hit latency. Decided with the user: build the perfect L2 as a
fixed-latency memory under the L1s rather than a zero-latency DRAM under
the L2, and stop after validation for now. A shared crossbar in front of
the memory bus panicked the snoop filter (double request), so the L1s
connect to the bus directly. Validated on jq-2598 (5M): restore into
`SimpleMemory` works, results are deterministic, and L1 misses take about
17–21 cycles. New page [[2026-11-02-perfect-l2]]; updated
[[neoverse-v2]] and [[index]]. The 1B sweep is still to do.

## [2026-11-02] experiment | Perfect-TLB switch, validated

New switch `--perfect-tlb`: `ArmMMU.perfect_tlb` makes `MMU::getTE` serve
a timing translation's TLB miss with a functional table walk, which fills
the TLBs and takes no time; counted in the new stat `mmu.perfectWalks`.
Decided with the user: prefetch translations still drop on a miss, so FDP
reach does not mix into the TLB effect. Validated on the perfect-L2
window (jq-2598, 5M): switch-off run identical to the earlier baseline,
deterministic, no timed walks and no MMU cache traffic; +2.6% IPC alone,
+45% together with `--perfect-l2`. Added to [[2026-11-02-perfect-l2]];
updated [[neoverse-v2]], [[tlb-hierarchy]] and [[index]].

## [2026-11-02] query | Why carbon-2752 loses with the infinite BTB

Investigated the one agentic window that loses with `--infinite-btb`
(−0.9% full, −1.8% after the 100M skip). The front end improves as
elsewhere and stale BTB entries are negligible. Up to ~180M instructions,
and in every process whose work matches (docker, git, `JITWorker`), the BTB
run is faster. After that the clocked replay lays out the work differently:
git snapshots start 41M instructions earlier, the main OpenCode thread runs
a data-heavier stretch (dTLB +28%), and the JIT thread compiles 4× more.
Probably a work-mix effect, not a real loss. A PC-matched check is still
open. Added to [[2026-10-16-btb-tlb-limit-study]].

## [2026-11-03] experiment | Perfect-L1I switch, validated

New switch `--perfect-l1i` (`--perfect-l1i-cycles`, default 2, the L1I
hit latency) in `sim_opts.py`. It sets the new O3 params `perfectICache`
and `perfectICacheLatency`: `Fetch::sendPerfectICacheRead` reads the fetch
block with `sendFunctional` and delivers it to `processCacheCompletion`
after N cycles. The new stat is `fetch.perfectICacheReads`, and
`isDrained` waits for reads in flight. Decided with the user: the caches
see no instruction traffic, so data gets the whole L2; a shadow timed
request was set aside. The FDP prefetcher is detached (the decoupled front
end stays). Validated on jq-2598 (5M): switch-off baseline unchanged,
deterministic, no L1I accesses; IPC +11.2%, with L2 accesses −56% and L1D
miss latency 84 → 75 cycles. Fetch still waits about one cycle per line.
New page [[2026-11-03-perfect-l1i]]; updated [[neoverse-v2]] and [[index]].

## [2026-11-03] fix | smart_sweep: host-wide memory gate and per-run caps

`smart_sweep.sh` now counts every `gem5.opt` on the host in its launch
gate, other users' included (the machine is shared). It reads the task
from `--restore-dir`, and past `RAMP_MIN` (10) minutes it takes a run's
own `VmHWM` as its peak. It holds launches while memory pressure is above
`PSI_MAX` (10%). Each run goes in its own systemd user scope, capped at
need + max(need/4, 2 GB), with no swap. A run that outgrows its cap is
OOM-killed alone and marked failed "out of memory", and its cap goes into
`PEAKS`. The per-UID `STATE` directory is gone. Decided with the user:
improve the smart sweep now; Slurm (configs drafted in `runs/slurm/`) is
set aside for now.
Tested with 1M + 2M windows: jq-2598 completes under its cap, with
compression, analysis and summary. babel-15649 given a 2.5 GB cap against
its ~6 GB footprint is killed 16 s into the restore, with nothing else
touched. Its sweep marks it failed and records the cap.
Updated [[sweeps]], [[sweep-memory-exhaustion]], [[index]] and
`run_scripts/README.md`.

## [2026-11-03] fix | Existing runs converted to stats tables

Freed disk space by converting every `stats.txt` under `runs/` to its
checked `stats.tsv.zst` table with the new `runs/compress-existing.sh`
(dry run by default). The user asked for this and approved a one-sweep
pilot first. 352 files, ~121 GB → 1.8 GB, 0 failures; `runs/` 122 GB →
9.0 GB. Pilot check: `sweep_summary.py` outputs for
`runs/sweep/20261014-110051` are identical from either form.
Updated [[run-output-compression]].

## [2026-11-03] fix | Peaks file tracked in git

At the user's request, the smart sweep's peak-RSS table moved from
`runs/sweep/mem_peaks.tsv` (gitignored) to
`run_scripts/tasktrace/mem_peaks.tsv` (tracked), so the other user's clone
gets it on merge. Rows now hold task, peak MB, date and the run that set
it. OOM-killed runs are marked `oom-cap`, and the rows stay sorted for
clean diffs. Its lock moved to `$LOCK.peaks` in `/tmp`, and `sweep.conf`'s
`-dirty` check ignores the file. The 20 existing rows were carried over
(dated 2026-10-20, their runs not recorded). The old file is left in
place, unused. Updated [[sweeps]], [[sweep-memory-exhaustion]] and
`run_scripts/README.md`.

## [2026-11-03] experiment | Perfect L1I / L2 / TLB sweeps launched

Launched nine agentic-only smart sweeps of 1B-instruction windows at commit
`f15bdb37f0`, `runs/sweep/20261103-1456-*`: base, nofdp, ptlb, pl1i, pl1i-ptlb, pl2, pl2-ptlb,
pl2-nofdp, pl2-nofdp-ptlb. Decided with the user: "FDP off" means
`--disable-fdp`; new 1B baselines (base, nofdp); a perfect-TLB-only sweep
added. `base`, `pl2` and `pl1i` go first. Updated
[[2026-11-02-perfect-l2]], [[2026-11-03-perfect-l1i]] and [[sweeps]].

## [2026-11-03] experiment | Perfect L1I / L2 / TLB sweeps stopped

Stopped by the user about 40 minutes after launch. Only three `base` runs
(bat, caddy, carbon) had started, and none finished. Their peaks went into
`mem_peaks.tsv`: bat 5.6 GB against an 8 GB estimate, caddy 3.6 GB,
carbon 3.5 GB. Updated [[2026-11-02-perfect-l2]], [[2026-11-03-perfect-l1i]]
and [[sweeps]].

## [2026-11-03] experiment | Perfect-sweep leftovers removed

Deleted the stopped sweep's directories and logs
(`runs/sweep/20261103-1456-{base,pl1i,pl2}`). `runs/perfect-sweep/launch.sh`
and `compare.sh` are kept for the relaunch. The user stopped the sweep to
first add top-down counters to gem5 (another session), so the results can
be analysed with them. The three peaks measured before the stop stay in
`mem_peaks.tsv`. Updated [[2026-11-02-perfect-l2]],
[[2026-11-03-perfect-l1i]] and [[sweeps]].

## [2026-11-03] experiment | Top-down accounting merged, fixed and validated

Merged branch `topdown-pr2392` (upstream gem5 PR #2392 plus the fork fix)
into `gfdev`, left uncommitted for review with the user. Its two commit
notes went to `legacy-log/commit-notes/` (the directory moved since). Fixed
the accounting: load stalls need an outstanding load, front-end L2 from
rename, no L3 bins, execution stalls need work in the ROB, bubbles capped
by free ROB/IQ, idle cycles charged consistently, dead counters removed;
stats now under `core.topDown.*`. No timing change. Five 30M windows
(3 SPEC, 2 agentic): front-end bound ~0.5 for SPEC int and agentic alike;
fetch waits on L1I hits 22-31% of cycles. Created [[top-down-accounting]]
and [[2026-11-03-top-down-validation]]; updated [[questions]],
[[overview]], [[agentic-front-end-bound]] and `index.md`.

## [2026-11-03] fix | Top-down breakdown in the window and sweep pages

The analysis scripts now show the top-down counters ([[top-down-accounting]]).
`window_view.py` computes every node (Level 1 to 3) from the raw counters
rather than reading gem5's formulas, so the shares sum over blocks, slice
categories and edge settings like the other metrics. It checks them against
the formulas block by block: they match to within 1e-4 on the five
validation windows ([[2026-11-03-top-down-validation]]), and the window values
match `runs/topdown/fixed.csv`. This replaces the earlier lookup of the four
Level 1 formulas by suffix. `window.html` gets a stacked breakdown panel showing
one level at a time: Level 1, or the parts of one chosen Level 1 (Level 2)
or Level 2 (Level 3) category, as the user asked. `sweep_summary.py` carries
every node (`td_*` columns); `sweep.html`, `compare.html` and
`compare_multi.html` get a collapsible per-checkpoint breakdown, one bar per
sweep, filtered by slice category, edge setting and search. Updated
[[viewers]], [[sweeps]], [[top-down-accounting]] and `index.md`.

## [2026-11-03] experiment | Top-down on 400M windows

727.cppcheck_r and rubocop-13560 (median checkpoints), 50M + 400M, each
also with `--perfect-l1i` at 2 and 1 cycles (`runs/topdown/long/`).
Agentic is more front-end bound than SPEC (0.41 vs 0.31), all in fetch
latency; L1I misses are about 8 points of it; L1I hit latency costs both
alike. The 30M SPEC picks overstated SPEC front-end bound. Updated
[[2026-11-03-top-down-validation]].

## [2026-11-04] fix | Back-end split by stall cause and ROB head removed

The direct back-end split (`topDown.backendSlotsByCause`,
`backendSlotsByRobHead`, added 2026-11-03) is not in Yasin's paper; removed
at the user's request, who wants only the paper's categories for now. Its
2M-instruction readings (cppcheck: physical registers full with a DRAM
load at the ROB head; rubocop: dispatch blocked and serialize) were not
recorded as results. Updated [[top-down-accounting]].

## [2026-11-04] experiment | Top-down merge does not perturb the simulation

Pre-merge `gfdev` vs the merged tree on two agentic and two SPEC windows
(5M + 20M): every simulated stat identical, host time +1-4%. The top-down
results themselves are still under review by the user. Updated
[[2026-11-03-top-down-validation]].

## [2026-11-04] fix | Top-down merge committed

The user decided to commit the merge with every active change (the
top-down viewers, the perfect-sweep notes, `mem_peaks.tsv`), with the
caveat that top-down results are still under review. Removed leftovers:
the pre-merge worktree and the run outputs of the removed back-end split.
Updated [[top-down-accounting]] and [[2026-11-03-top-down-validation]].

## [2026-11-04] run | Perfect sweep relaunched

Relaunched `runs/perfect-sweep/launch.sh` at `5889fe1205` (top-down merge;
binary relinked, only version tags were stale): `runs/sweep/20261104-1115-*`,
9 sweeps × 27 agentic tasks, 1B windows, stats compressed. First runs
simulate at about 200 KIPS (about 1.4 h per run); about two days in all.
Updated [[2026-11-02-perfect-l2]], [[2026-11-03-perfect-l1i]], [[sweeps]].

## [2026-11-04] tool | sweep_status.py

New `run_scripts/tasktrace/sweep_status.py`: a terminal view of smart-sweep
progress (per-sweep state counts, per-run progress, speed, memory against
the cap, time left; host memory and gem5s per user), from the sweep files
and `/proc` only. `runs/perfect-sweep/status.sh` wraps it for the perfect
sweep, counting the group-2 sweeps not started yet. Updated [[sweeps]].

## [2026-11-05] experiment | Front-end width 8

Checked the user's report that gem5's 6-wide fetch/decode bottlenecks the
8-wide rename: confirmed, fetch and decode count micro-ops, so rename gets
at most 6 a cycle. Fetch is at the cap in 11-18% of cycles on the 400M
windows and idle in about two thirds. New `--front-end-width` switch;
validation and sweeps (agentic 1B at 8, SPEC 200M at 6 and 8) in
`runs/front-end-width/`. New [[2026-11-05-front-end-width]].

## [2026-11-05] fix | Comparison page: aggregate first, single-sweep page dropped

Decided with the user: results are always read against a baseline, and the
headline is the aggregate over checkpoints. `sweep_compare.py` now treats
2 to 8 sweeps the same way and writes `compare.{html,csv,view.json}` and
`compare_geomean{,_slices,_edges}.csv` (formerly `compare_multi*` for three
or more; the two-sweep `_a/_b/_diff/_rel` layout is gone).
`sweep_summary.py` writes no page any more, only the data. The page
(`compare_view.html`, formerly `sweep_view.html`) leads with the top-down
breakdown as a stacked bar per sweep and suite and every metric in one
table with both suites side by side. Collapsed below are the category time
shares, one metric (or the breakdown) per checkpoint against A, and the
violins. Top-down aggregates are plain means of the shares, with
differences in percentage points, not geomeans. The fetch-latency split
(branch resteers + other) was dropped from the stacked tree as non-paper;
resteers stay a metric. Updated [[sweeps]], [[viewers]],
[[top-down-accounting]], [[comparing-configurations]] and
[[run-and-analysis-scripts]].

## [2026-11-05] fix | Comparison page: every metric, N/A for missing values

`sweep_compare.py` now keeps every metric that any compared sweep has (it
kept only those all had, so L1I misses vanished next to a perfect L1I and
L2 misses next to a perfect L2); a sweep without the metric gets no value.
`compare_view.html` shows a missing value as "N/A" (table, strip, tooltips,
per-checkpoint bars) and no longer stops drawing when a suite has no
checkpoints (an agentic-only comparison crashed on SPEC's empty geomean IPC,
leaving out the table and the top-down section). The per-checkpoint chart
is now vertical (every checkpoint on the x axis, a bar per sweep) with a
legend naming each sweep's colour. Updated [[sweeps]].

## [2026-11-05] query | Cost of the per-line I-cache wait

From the 400M perfect-L1I windows at 2 and 1 cycles: removing fetch's
one-cycle wait per line gains +3.0% IPC on rubocop-13560 and +6.1% on
727.cppcheck_r. Front-end bound falls 8 points, but most freed slots move
to back-end bound. Updated [[2026-11-03-perfect-l1i]].

## [2026-11-06] experiment | Front-end width 8: interim

12 runs per suite done: width 8 gains a median 1.1% IPC on agentic and
2.2% on SPEC; bandwidth share falls 0.05-0.07 but the slots move to back-end
bound. Updated [[2026-11-05-front-end-width]].

## [2026-11-06] query | Why fetch delivers nothing in 50-60% of cycles

The user asked why fetch is idle in ~70% of cycles. Answer: mostly the
floor of a 6-wide fetch at ~1.2 UPC, back-pressure from the back end (36%
of cycles on agentic), and a 1-cycle wait per L1I line on hits (21-30%),
likely a fetch-model artifact. Updated [[2026-11-05-front-end-width]],
[[2026-11-03-top-down-validation]].

## [2026-11-06] query | Perfect L1D design and functional writes

The user asked how to model a perfect L1D. Compared four designs: the LSQ
serving plain cacheable loads and stores functionally (recommended), a
stateless `PerfectCache` object, a `Cache` that fills misses functionally
(rejected: it bypasses the snoop filters, so eviction panics and DMA reads
go stale), and a huge L1D. From the code: functional writes update every
copy and patch queued packets, except masked (SVE/SME) writes, where the
cache path ignores byte-enables (gap 1) and skips queued masked writes
(gap 2). New [[functional-access]] and [[2026-11-06-perfect-l1d]]; updated
[[memory-system]] and `questions.md`.

## [2026-11-06] build | Perfect L1D built and validated

- `--perfect-l1d` / `--perfect-l1d-cycles` (O3 `perfectDCache`,
  `perfectDCacheLatency`): the LSQ serves plain cacheable loads, stores and
  functor atomics functionally and answers after the L1D hit latency;
  exclusives, MMIO and cache maintenance stay timed. The L1D prefetcher is
  detached. New `lsq0.perfectDCache*` stats.
- `Packet::trySatisfyFunctional`: a masked functional write copies only
  its enabled bytes (gap 1 of [[functional-access]]).
- Validation on jq-2598 (5M): switch off is a no-op, runs are
  deterministic, the L1D sees no access, IPC 0.760 → 1.032. The first
  build left atomics timed, and they missed more than in the baseline;
  they are now functional. Stress: a 50M window and a perfect L1I + L1D
  window complete cleanly.
- Pages: [[2026-11-06-perfect-l1d]], [[functional-access]], [[index]].

## [2026-11-06] sweep | Perfect L1D sweeps launched

- Three agentic smart sweeps, `runs/sweep/20261106-2004-{pl1d,pl1d-pl1i,pl1d-ptlb}`:
  27 tasks, 1B instructions, the same settings as the 11-04 perfect sweeps, against
  whose `base`, `pl1i` and `ptlb` they compare. Launched from the uncommitted tree
  (`src.diff` saved). Page: [[2026-11-06-perfect-l1d]].

## [2026-11-07] analysis | Perfect L1D execution check

- Guest work under `--perfect-l1d` matches base: same tool-call order on all 27 tasks,
  same real failures, 95.9% process-share overlap (perfect L1I: 98.5%); the drift is
  the faster core getting further in the script. `runs/perfect-l1d/check_exec.py`.
  Page: [[2026-11-06-perfect-l1d]].

## [2026-11-07] sweep | Perfect L1D sweeps finished

- 81/81 runs done. Geomean IPC vs base: pl1d 1.432, pl1d+pl1i 1.588, pl1d+ptlb 1.488
  (pl1i 1.096, ptlb 1.043). Page: [[2026-11-06-perfect-l1d]].

## [2026-11-09] tool | Comparison page: more sweeps, sweep picker, SPEC toggle

- `sweep_compare.py` takes up to 26 sweeps (was 8); `compare_view.html` has 16
  colour slots, cycling beyond, and the letters tell sweeps apart.
- The page legend is now a picker: shown sweeps apply to every table and chart
  (A always on), remembered per comparison. A Shown/Hidden toggle drops SPEC
  from every view. "Sort by change" uses the first shown sweep after A.
- Built the 13-sweep comparison of every agentic 1B-window sweep:
  `runs/sweep/20261104-1115-base/compare-1B-all/`. Page: [[sweeps]].

## [2026-11-09] analysis | L2 occupancy: instruction vs data lines

- From `l2caches.tags.occupancies` over the 1B agentic windows: in base,
  instruction lines are ≥28% of the L2 (mostly FDP fills), ≤69% counting the
  mixed writeback and BOP lines, ~45% by a rough proxy; 3.5% without FDP.
  Under pl1i, data rises from 27.5% to 42.4%. Page: [[2026-11-03-perfect-l1i]].

## [2026-11-09] analysis | How top-down measures memory bound

- Read `tdm.cc`, `LSQ::deepestOutstandingLoad`, `BaseCache::incMissCount`.
  Memory bound counts only zero-issue cycles; 1–2-issue cycles with a DRAM
  miss outstanding go to core bound (the paper's definition), which is why it
  shows ~12% of slots while a perfect L1D gives 1.43×. Secondary L1D misses
  stay at depth 1 (L2 bound). Page: [[top-down-accounting]].

## [2026-11-09] run | Width 8 + 1-cycle perfect L1I sweep launched

`runs/sweep/20261109-1619-fe8-pl1i1` (`runs/fe8-pl1i/launch.sh`, PAR 12):
`--front-end-width 8 --perfect-l1i --perfect-l1i-cycles 1`, 27 agentic
tasks × 1B, at `b4f8943064` (binary rebuilt). Tests whether the +9.6% of
`--perfect-l1i` is held back by fetch width or the per-line L1I wait.
Updated [[2026-11-03-perfect-l1i]].
Added the SPEC counterpart, `runs/sweep/20261109-1619-spec-fe8-pl1i1`
(26 × 200M, settings of `20261105-1143-spec-fe{6,8}`).

## [2026-11-10] experiment | Width 8 + 1-cycle perfect L1I results; L1I latency switch

`fe8-pl1i1` and `spec-fe8-pl1i1` finished (53 runs, no failures):
geomean IPC +14.5% agentic, +8.2% SPEC over width 6. Front-end bound
falls to about 18-19% of slots, but the freed slots go mostly to
back-end bound and bad speculation. Comparison with both suites on one
page: agentic and SPEC summaries merged per configuration
(`runs/fe8-pl1i/merge_suites.py`). Added `--l1i-cycles N`
(`ef0ca350ae`: real L1I tag/data/response latency; validated) and
launched `runs/sweep/20261110-0949-{fe8-l1i1,fe8-l1i1-nofdp}` and their
SPEC counterparts. Updated [[2026-11-03-perfect-l1i]].

## [2026-11-10] restructure | Presentations category

- New folder `presentations/` (page type `presentation`, added to SCHEMA and
  `wiki_lint.py`): [[general-guidance]] and one page per deck, starting
  with [[2026-11-10-cache-hierarchy-headroom]] (the Slides artifact of the
  perfect-cache studies, cut by the user from 8 slides to 3).
- User decision: slide titles are neutral ("IPC Comparison"); observations
  go in the body. Keep this side of the wiki compact.
- Decks are the record and are not rebuilt from the wiki; `publish.md`
  points at `presentations/` instead of listing them.
- New `analysis_scripts/presentations/`: `slide_bars.py` (native bar rows
  from `compare_geomean.csv`) and `slide_violins.py` (slide-sized violins in
  `sweep_compare.py --pdf` style).

## [2026-11-10] publish | Cache Hierarchy Headroom deck: polish and top-down slide

- Aligned slides 2-3 to the margins and tightened the observations. Added
  slide 4, "Top-Down Breakdown": stacked slot shares for base and the 8
  perfect configurations, marked work in progress. Observations are the
  user's reading (perfect L1I barely helps the front end; maybe the V2
  model's fetch latency and width). Speaker notes add that per instruction,
  pL2 removes as many front-end slots as pL1I. Page:
  [[2026-11-10-cache-hierarchy-headroom]].

## [2026-11-11] experiment | Width 8 and a 1-cycle real L1I: results

The four `runs/sweep/20261110-0949-*` sweeps finished (106 runs, no
failures; paused about 2.5 h on 2026-11-10 for a build). IPC geomean
against width 6 / 2 cycles: agentic +4.6% (FDP on) and +3.0% (FDP off),
against +14.5% for the 1-cycle perfect L1I; SPEC +6.4% and +5.3%, against
+8.2%. SPEC's perfect-L1I gain is mostly the hit latency; agentic's is
mostly the misses. FDP is worth 1.6% (agentic) and 1.0% (SPEC) at width 8
with a 1-cycle hit, against 3.3% at width 6 with 2 cycles. Comparison
pages under `runs/sweep/20261110-0949-compare*`. Updated
[[2026-11-03-perfect-l1i]] and `index.md`.

## [2026-11-12] experiment | JIT code versions in the PC trace and footprint pass

- New [[2026-11-12-jit-code-versions]]. gem5 debug flag `ExecEncoding`
  (`src/cpu/exetrace.cc`, `src/cpu/SConscript`), on in the PC-trace
  launchers (`pc-trace-lib.sh`); `pc_trace.py` writes format v2
  (encodings where new at a PC, decode key by PC and tgid), `verify`
  checks encodings; `pc_footprint.cc`/`.py` count each encoding at a PC as
  a new instruction and its line (once per visit) as a new line, with
  `rw_` columns and a *Rewritten code* summary section;
  `--mnemonic-versions` for v1 traces.
- Decided with the user: one encoding map per address space keyed by PC,
  the encodings as the value; a PC with two instructions counts twice.
- Found: no per-line cache maintenance in the guest's JIT (Bun's cached
  `CTR_EL0` = `0xb444c004`, IDC = DIC = 1, not gem5's value; origin open);
  on a 1G rubocop window only 38 PCs rewritten against 236 flush calls,
  footprint and branch counts change by under 0.01%.
- Updated [[pc-trace]] (format, flags, new section *Encodings and code
  versions*, footprint and limits), [[2026-10-26-rubocop-instruction-footprint]]
  (open item), [[questions]], [[index]].

## [2026-11-12] publish | Rebuilt tracer-guide and long-runs-guide

- `tracer-guide` (https://claude.ai/artifact/41mPPZTSJuU7EZTC8qssCq): the
  window viewer's top-down breakdown ([[viewers]]); smart sweeps' memory
  gate, per-run caps, tracked peaks file and `sweep_status.py`; summaries
  without a page; comparisons of 2 to 26 sweeps with the aggregate table
  and sweep picker ([[sweeps]], including its uncommitted 2026-11-09
  edits); the 2026-11-03 conversion of old runs ([[run-output-compression]]).
- `long-runs-guide` (https://claude.ai/artifact/Q59pV5tfkzizJsRkw87vGH):
  PC trace v2 with encodings and rewritten code in the footprint pass
  ([[pc-trace]], [[2026-11-12-jit-code-versions]]); the conversion of old
  runs; top-down shares averaged in comparisons
  ([[comparing-configurations]]).
- Rows in [[publish]] updated (built 2026-11-12, commit 68192bbe68).

## [2026-11-12] query | Miss counts vs miss cost (FDP off, perfect L1D)

- New [[2026-11-12-miss-count-vs-miss-cost]], from summed raw counters of
  the 1B `base`, `nofdp`, `pl1d` and the SPEC `spec-fe6` sweeps
  (`runs/metric-why/deep_stats.py`, `pl1d_corr.py`). FDP off: +2 L1I
  misses per 1,000 instructions, mostly L2 hits, 78% of the extra fetch
  stall hidden; ~13 cycles per extra miss. Perfect L1D: agentic misses
  take 88 vs 44 cycles (L2 miss rate 26% vs 8.5%), low overlap; gain
  tracks L2-miss load stall (r 0.96); barriers and atomics anti-correlate.
  SPEC's L1D picture is bimodal, so the median comparison misleads.
- Updated [[fdp-value]] (why the IPC effect is small),
  [[2026-11-06-perfect-l1d]] (Conclusions), [[questions]], [[index]].

## [2026-11-12] query | Top-down memory-bound vs perfect-L1D savings

- [[2026-11-12-miss-count-vs-miss-cost]]: new section. SPEC's suite-mean
  past-L2 share (9.8%) exceeds agentic's (8.1%), driven by five
  benchmarks. Only 39% of agentic's perfect-L1D saving comes out of
  memory-bound; 37% comes out of core bound. A face-value top-down estimate gives
  +14% vs the measured +43%. Whether agentic gains more than SPEC is not
  established without a SPEC perfect-L1D sweep.

## [2026-11-12] experiment | SPEC 400M sweeps of the agentic configurations

- New [[2026-11-12-spec-400m-sweeps]]: 16 SPEC sweeps (26 × 400M), one
  per agentic 1B configuration plus a 400M SPEC baseline,
  `runs/spec-400m/launch.sh`, stamp `20261112-1720`, commit `387f75040f`;
  about 24 runs at once, estimated 13-16 h.
- Smoke test first (`runs/spec-400m/smoke.sh`, 4 benchmarks × 5
  configurations, 5M): all pass; no SVE masked stores; perfect L1D gives
  +72% to +603% on these memory-heavy benchmarks.
- Updated [[index]], [[questions]], [[2026-11-12-miss-count-vs-miss-cost]] (Open).

## [2026-11-12] query | "Issue" in the top-down code vs the paper

- [[top-down-accounting]] (Conventions): this project uses gem5's terms,
  dispatch = rename → IQ and issue = IQ → function units. The paper's
  "issue" is our rename/dispatch and its "executed" is our issue. Added a
  mapping table (`SlotsIssued` = `rename.renamedInsts`, `OpsExecuted` =
  `total_issued` in `countIssueCycle`).

## [2026-11-13] experiment | SPEC 400M: first six configurations

- `spec4-{base,pl1d,nofdp,pl1i,pl2,ptlb}` done (26/26, no failures); the
  other ten about half done, slower than estimated (~2 h per run).
- Perfect L1D: SPEC +46.6% geomean vs agentic +43.2%; perfect L2 +37.4%
  vs +48.2%; perfect L1I +1.5% vs +9.6%; perfect TLB +0.5% vs +4.3%; FDP
  off −2.7% vs −3.2%. Memory-bound holds 51% of SPEC's perfect-L1D saving
  (agentic 39%). cpython −1.7% with a perfect L1D, unexplained.
- Updated [[2026-11-12-spec-400m-sweeps]] (Results),
  [[2026-11-12-miss-count-vs-miss-cost]] (superseded callout and
  Conclusions: "agentic gains more" refuted), [[index]], [[questions]].

## [2026-11-13] experiment | Two-suite comparison page, first five configurations

- `runs/spec-400m/compare.sh`: merges each configuration's agentic 1B and
  SPEC 400M sweeps (`merge_suites.py`) and runs `sweep_compare.py`;
  output `runs/sweep/20261112-1720-compare-5cfg/compare.html` (ptlb, pl1i,
  pl1d, pl2, nofdp vs base, both suites). Recorded in
  [[2026-11-12-spec-400m-sweeps]].

## [2026-11-13] experiment | Top-down on microbenchmarks, review against the paper

- New [[2026-11-13-top-down-microbenchmarks]]: 12 VRG microbenchmarks and
  24 hand-written kernels (`runs/microbench-tma/`), base and
  `--front-end-width 8 --l1i-cycles 1`. Pure cases right. Rename stalls on
  registers or a full SQ leak into front-end bound (0.17-0.45 of slots);
  overlapped work moves memory bound into core bound (L2 chase + 32
  independent adds: memory 0.08, core 0.54).
- [[top-down-accounting]]: added Names (paper, stat, viewer key, raw
  counters) and Known problems, with two conflict callouts (back-end
  Level 2/3 are not the paper's clock-normalised formulas; the "≤ 0.001"
  effect of the ROB/IQ cap does not hold on the kernels). Corrected the
  resteer convention against the paper text. Idle cycles: mostly L1I-miss
  waits.
- User decisions: fix the front-end leak; follow the paper in not forcing
  back-end Level 2 to add up. The back-end split is still under
  discussion. No code changed.
- The paper (Yasin, ISPASS 2014) was read from a PDF the user supplied; it
  is not in `docs/raw/papers/` yet.

## [2026-11-13] publish | top-down-guide

- New output `top-down-guide` (`docs/wiki/_publish/top-down-guide.html`),
  registered in [[publish]]: names, exact formulas, reasons, pitfalls and
  known problems of the top-down accounting.

## [2026-11-13] code | Top-down: register, SQ and LQ stalls no longer front-end bound

- `src/cpu/o3/rename.{cc,hh}` (uncommitted): front-end bubbles are counted
  after the rename loop, and none when it stopped on an LQ, SQ, register
  or serialize-before condition. 12 VRG benches and 48 kernel runs rerun
  (`runs/microbench-tma/`): cycles identical, front-end bound down by up
  to 0.27 of slots (chaseI8-MEM base 0.281 → 0.011), back-end bound up by
  the same.
- Agentic sweeps predate the fix: upper bound of the leak 0.076 of slots
  at the median of `20261104-1115-base`, 0.023 on
  `20261106-2004-pl1d-pl1i`. Flagged as a conflict on
  [[top-down-accounting]]; needs a rerun for the exact effect.
- Left open: the restart lag after a rename stall still counts as fetch
  latency (store-L2 `fe8` 0.156). The user keeps the back-end split
  unchanged for now.
- [[2026-11-13-top-down-microbenchmarks]] and [[top-down-accounting]]
  updated.

## [2026-11-13] publish | top-down-guide rebuilt

- Rebuilt `top-down-guide` after the front-end fix: new front-end rule
  and its reasoning, the warning on runs before the fix, kernel table
  from the rerun, decisions.

## [2026-11-13] experiment | SPEC 400M sweeps complete
- All 16 `20261112-1720-spec4-*` sweeps finished, 26/26 each. Built
  `runs/sweep/20261112-1720-compare-15cfg/compare.html` with
  `runs/spec-400m/compare.sh all`; geomean table for all 15 configurations
  added to [[2026-11-12-spec-400m-sweeps]].

## [2026-11-13] code | --disable-prefetch, cache-hierarchy metrics and page section

- `configs/garfield/arm/{cache_hierarchy,sim_opts}.py` (uncommitted):
  `--disable-l1i-prefetch` (the L1I tagged prefetcher had no switch) and
  `--disable-prefetch` (FDP's prefetcher, L1I tagged, L1D, L2 off; the
  decoupled front end stays). Smoke test `runs/no-prefetch/smoke.sh`: 8
  runs exit 0, no prefetcher in `config.ini`.
- `analysis_scripts/tasktrace/window_view.py`, `sweep_summary.py`,
  `sweep_compare.py`, `compare_view.html` (uncommitted): served-from
  shares (L1 / L2 / memory), L2 hit rate and AMAT with its parts, per
  side (instruction, data); a *Cache hierarchy* block on the comparison
  page (AMAT stack, served-from stack with a zoom, per-checkpoint cards).
  Design choices asked beforehand. Definitions in
  [[sweeps#Cache hierarchy]]; [[neoverse-v2]], [[viewers]] updated.
- Sweeps launched 18:05: `runs/sweep/20261113-1805-fe8-l1i1-nopf`
  (agentic 1B) and `-spec4-fe8-l1i1-nopf` (SPEC 400M), commit
  `9ff7bdd38c-dirty`.

## [2026-11-14] experiment | No-prefetch sweeps complete

- Both sweeps finished, 27/27 and 26/26, no failures. Page
  `runs/sweep/20261113-1805-compare-nopf/compare.html`
  (`runs/no-prefetch/compare.sh`) against the `fe8-l1i1` sweeps,
  re-summarised into `runs/no-prefetch/ref/`.
- New [[2026-11-13-no-prefetch-cache-hierarchy]]: IPC geomean −22.1%
  SPEC, −18.1% agentic; data AMAT 8.8 → 19.0 (SPEC) and 8.4 → 14.4
  (agentic) cycles, instruction AMAT 1.06 → 1.27 and 1.77 → 3.11; vpr,
  abc and omnetpp are faster without prefetchers (unexplained). Conflict
  flagged: the reference sweeps predate the top-down rename fix, so
  top-down shares of the two sides are not comparable.

## [2026-11-16] experiment | Cache hierarchy: in-flight part

- `window_view.py`, `compare_view.html` (uncommitted): L1 misses that
  join a miss or prefetch already outstanding (`demandMshrHits`) are now
  their own part, *In flight*, in the served-from shares and in AMAT
  (`res_fly_*`, `amat_fly_*`). Only new misses (`demandMshrMisses`) are
  shared between L2 and memory by the L2's ratio, so that split no longer
  mixes per-access and per-request counts. Definitions in
  [[sweeps#Cache hierarchy]]. Asked by the user after the estimate
  caveat.
- Page `runs/sweep/20261113-1805-compare-nopf/compare.html` rebuilt
  (all four summaries rerun); AMAT totals unchanged. In
  [[2026-11-13-no-prefetch-cache-hierarchy]]: in-flight waits are the
  largest part of data access time past the L1 lookup in both suites
  (agentic 2.78 of 4.43 cycles with prefetchers, 6.96 of 10.42 without);
  the earlier "memory is most of the time" holds for new misses only.
- Same day: the L2 got the same split. New L1 misses are shared by the
  L2's hits, its own in-flight hits (joining an L2 miss or BOP prefetch)
  and its new misses (memory); keys `res_/amat_{l1,l1fly,l2,l2fly,mem}_*`
  (the L1 part renamed `l1fly`). Page rebuilt. L2 in flight is zero
  without prefetchers and 0.15-0.19 cycles of data AMAT with them (lbm
  2.39). Full-line writes (`DC ZVA`, sent to the L2 as invalidations)
  documented in [[sweeps#Cache hierarchy]].

## [2026-11-16] publish | metric-definitions; cache counters fixed; blocked cycles

- `window_view.py`, `compare_view.html` (uncommitted), the user's choices:
  in flight stays its own label at both levels; ownership requests
  (whole-line writes, upgrades) are their own part on the data side;
  memory and L2 in flight are the L2's own measured times and L2 is the
  remainder of the L1's new-miss time, instead of a proportional share;
  new rows `blk_{l1i,l1d,l2}` (share of cycles a cache accepted no
  request) with parts by cause. Checked on gin-2121: shares add to 100%,
  parts to AMAT, new L1 misses against L2 requests 0.06% apart.
- New [[metric-definitions]] and its published page `metric-definitions`
  (https://claude.ai/artifact/M3M8ih92cteVcaXhkhNSYV): every metric of
  the comparison table, with gem5 stats, formula, what it leaves out and
  pitfalls. Both are written by `docs/tools/metric_definitions.py`.
  [[publish]], [[index]], [[sweeps]], [[viewers]] updated.
- [[2026-11-13-no-prefetch-cache-hierarchy]]: table redone; new
  observation: the L1D is blocked 5.9% → 12.8% of cycles (agentic) and
  8.8% → 11.1% (SPEC), 736.ocio_r 40% → 82%, so data AMAT is understated
  there and part of the no-prefetch loss is the MSHR target limit.
- Reference statistics for the definitions:
  `runs/no-prefetch/reference/gin-2121-{nopf,pf}.cache-stats.txt`.

## [2026-11-16] infra | Comparisons: replay infra excluded by default, coverage, isolated-switch edges

- `sweep_summary.py` (view version 4): a `noinfra` value table next to the
  slice categories, at every edge setting: every slice but the replay
  infra's and the idle task's. Idle is left out because its WFI time would
  count as cycles ([[numcycles-excludes-wfi]]): with it, axios-5892's
  no-infra IPC was 0.019 against 0.83 without. `kept_insts` in every value
  table. Edge settings `1i`/`3i`/`5i` drop blocks only around isolated
  switches; per-category values at those settings share kept blocks
  across slices. The old `1`/`3`/`5` values reproduce exactly.
- `sweep_compare.py` (version 6): agentic defaults to `noinfra` in the
  page, `compare.csv` (with `kept_share` columns), `compare_geomean.csv`
  and the violins; `--with-infra` restores the whole window.
- `compare_view.html`: a Replay infra Excluded/Included switch (the infra
  category button only while included), an Every switch / Isolated
  switches only switch with edges on, a coverage line (blocks kept, share
  of the non-infra work and of the window, lowest checkpoint), coverage in
  the strip, chart hints and a per-checkpoint table column.
- Re-summarised the 13 sweeps of `compare-1B-all`
  (`runs/sweep/resummarise-noinfra.sh`; old summaries in `summary-v3/`,
  old comparison in `compare-1B-all-v5/`). The page grew from 3.2 to
  11.8 MB. Perfect-cache IPC changes shift by at most 1.1 points
  ([[2026-11-10-cache-hierarchy-headroom#Without replay infra (2026-11-16)]]);
  new slide figures in `runs/perfect-slides-noinfra/`.
- Isolated switches are rare: at k = 1 they cover 0.6–1.5% of the
  instructions on three base checkpoints, against 7–29% for every switch.
- Pages: [[sweeps]], [[metric-definitions]] (regenerated, not republished).

## [2026-11-16] experiment | SPEC 400M comparison rebuilt with the no-infra method
- `runs/spec-400m/resummarise.sh`: re-summarised the 16 SPEC 400M sweeps
  and the agentic `fe8-pl1i1`, `fe8-l1i1`, `fe8-l1i1-nofdp` sweeps (view
  version 3 → 4; old in `summary-v3/`), then rebuilt
  `runs/sweep/20261112-1720-compare-15cfg/compare.html` (old in `-v5/`).
  SPEC geomeans unchanged; agentic without replay infra moves by at most
  2.0 points (width 8 + perfect 1-cycle L1I: +14.5% → +12.5%). Table in
  [[2026-11-12-spec-400m-sweeps]].

## [2026-11-17] experiment | Distinct targets per branch
- New [[2026-11-17-branch-targets]], on the user's question. The footprint
  pass (`pc_footprint.cc`) keeps per static branch its executions, taken
  executions and distinct taken targets (`branches.tsv`);
  `pc_footprint.py` writes `branch_targets.csv` and a *Branch targets*
  summary section (mean over branches ever taken, weighted by taken and by
  all executions, distribution, per scope, process and type).
- Fixed the pass's exception rule: with KPTI, EL0 enters through the
  trampoline vectors' fixmap alias, which the pass did not exclude, so an
  IRQ or fault after a user branch counted as a taken branch; now any user
  → kernel transfer is an entry, the trampoline's own jumps are ordinary
  branches, and a branch an entry follows is resolved at the matching
  `eret` (per-thread stack). Changes *taken ever* counts slightly (1G
  rubocop: −242 cond, +2 return of ~311K).
- 1G rubocop (atomic, v2): 1.04 targets per branch outside returns, 1.22
  weighted by taken executions; indirect calls 6.8, indirect jumps 13,
  returns 55 weighted. 15G pass running
  (`runs/rubocop-15G/cache8x/footprint-targets/`).
- Updated [[pc-trace]] (branches, branch targets), [[questions]], [[index]].

## [2026-11-17] infra | Footprint report: reference size, JIT columns, UTF-8
- `pc_footprint_report.py` (user request): declares UTF-8 (a browser
  could show `Â·`); the code-vs-cache-size cells, cache gridlines and
  cache reference lines are gone; a *Reference* size typed into the page
  is drawn on every chart (code size, instructions, lines) and adds LRU
  miss-ratio columns at that size; repeat distance per 64-byte line
  labelled as such (it was there, likely off-screen right of the cells),
  with a sort option; a *Rewritten (JIT)* column, tooltip and table
  columns from `threads.csv` on v2 traces. Checked by screenshot on the
  1G rubocop report, with and without a reference.
- Updated [[pc-trace]], [[2026-11-12-jit-code-versions]] (open item done).

## [2026-11-17] infra | Footprint report: instruction and branch sections; targets per thread
- `pc_footprint.cc` counts, per thread and branch type, the branches the
  thread took, their taken executions, distinct targets and targets x
  taken; `threads.csv` gains `te_`/`tk_`/`tg_`/`tmean_`/`twavg_` per type.
  Checked on the 1G rubocop window (taken executions sum to the
  per-branch totals; taken counts match the existing column).
- `pc_footprint_report.py` (user request): collapsible *Instructions* and
  *Branches* sections; the branch section shows distinct targets by type
  and mean / weighted targets for no-returns, indirect call, indirect
  jump and return, with its own growth plot and table.
- 15G rubocop rerun with the new pass:
  `runs/rubocop-15G/cache8x/footprint-targets-new/`.
- Updated [[pc-trace]], [[2026-11-17-branch-targets]].

## [2026-11-17] experiment | Branch targets on the 15G rubocop run
- `runs/rubocop-15G/cache8x/footprint-targets/` (56 min, 13.4 GB): 1.04
  targets per branch outside returns, 2.04 weighted by taken executions;
  indirect jumps 25, returns 126 weighted; Ruby and Python interpreters
  4–4.7 outside returns against OpenCode 1.6. Added to
  [[2026-11-17-branch-targets]] and [[index]].
- Per-thread rerun done (58 min, 14.4 GB) and moved into
  `footprint-targets/` (shared outputs identical to the first pass);
  `report.html` rebuilt with the *Branches* section.


## [2026-11-17] experiment | No-prefetch run added to the SPEC 400M comparison
- `runs/spec-400m/compare.sh`: new configuration `fe8-l1i1-nopf` (the
  `20261113-1805` no-prefetch sweeps, SPEC dir given explicitly). Both
  sweeps re-summarised to view version 4 in place (old in `summary-v3/`);
  the no-prefetch page `20261113-1805-compare-nopf` is not rebuilt.
- New page `runs/sweep/20261112-1720-compare-16cfg/compare.html`. IPC
  against base: SPEC 0.827, agentic (no replay infra) 0.860; against
  `fe8-l1i1` −22.2% and −16.9% (the no-prefetch page's −18.1% for agentic
  is the whole window). [[2026-11-12-spec-400m-sweeps]] updated.

## [2026-11-17] infra | Branch metrics and collapsible sections on the comparison page
- `window_view.py`: new *Branches* group (`branch_metrics`): committed and
  mispredicted branches by type (plus mispredicted non-branches), indirect
  and return mispredicts by cause (BTB miss / BTB hit), mispredict rate per
  type, target sources, indirect-predictor hit rate; plain means over
  checkpoints. `sweep_summary.py` KEYS also gain issue rate, FTQ full,
  decode blocked, fetch squashing, memory-order violations, rename blocked
  and registers full. `br_mpki` relabelled *Mispredicts*: gem5's
  `condIncorrect` counts every committed mispredict, not only conditional
  ones; conflict flagged on [[2026-10-14-baseline-sweep]], fixed in
  [[metric-definitions]].
- `compare_view.html`: *Over all checkpoints*, *Top-down*, *Cache
  hierarchy* and *Every metric* are collapsible (start open), *Expand all*
  / *Collapse all*, table groups fold on a click; state remembered.
- Re-summarised the 34 sweeps of the 16-configuration comparison
  (`runs/spec-400m/resummarise-all.sh`) and rebuilt
  `runs/sweep/20261112-1720-compare-16cfg/compare.html` (23 MB, was 16).
- [[metric-definitions]] and `_publish/metric-definitions.html`
  regenerated (`docs/tools/metric_definitions.py`), not republished.
  [[sweeps]], [[2026-11-12-spec-400m-sweeps]] updated.

## [2026-11-17] infra | Arithmetic means for every metric but the IPC speedup
- The user's rule: geometric means only for speedups. `sweep_compare.py`
  (`SPEEDUP = {"ipc"}`): every other metric is the arithmetic mean over
  checkpoints, a sweep's change the ratio of means over the checkpoints
  both have, zeros included. `compare_view.html` shows it as a relative
  change for rates, percentage points for shares, a difference for parts
  that add up. README and `slide_bars.py` wording updated; [[sweeps]]
  carries the superseded rule.
- Prompted by SPEC baseline mispredicts showing 0.476 PKI (geomean) in Bad
  speculation and 2.49 (mean) in Branches: the same counter
  (identical per run), different averages. Now both 2.49.
- Rebuilt `runs/sweep/20261112-1720-compare-16cfg/compare.html`. IPC
  aggregates unchanged; the non-IPC aggregates of comparison pages built
  earlier are geomeans.

## [2026-11-18] lint | Which MRS reads serialize
- Code check: only system registers marked serializing decode to the
  serialize-before `Mrs64`; `TPIDR_EL0` reads are `MrsNonSer64`, while
  `CNTVCT_EL0` reads serialize. Flagged as a conflict on
  [[top-down-accounting]], whose Serialize section said every `MRS`
  serializes and named `TPIDR_EL0` as a cause.

## [2026-11-26] fix | PC trace v3: commit ticks
- New gem5 debug flag `ExecCommitTick` (`src/cpu/exetrace.cc`,
  `src/cpu/SConscript`, in `ExecAll`): prints `C=<tick>`, the tick the
  record is printed at, which is commit; O3's leading Exec tick is fetch.
- `pc_trace.py` writes format v3: `tick_unit` header, commit-tick steps
  per instruction, absolute ticks after every marker; `read_pc_trace(...,
  ticks=True)`, `verify` checks ticks. `pc-trace-lib.sh` turns the flag on
  (`PC_TRACE_TICKS=0` off, `PC_TRACE_TICK_UNIT` default 333);
  `pc_footprint.cc` skips the field; `split_stall.sh` copies every header
  line.
- Fixed `check_pc_slices.sh`: NOP lines with an encoding or tick were not
  counted as NOPs (v1 results unaffected).
- Checked on gin-2121 O3 1 + 200K + 2M (`runs/commit-tick-check/`):
  `verify` identical for 2,236,568 instructions, ticks included; trace
  2.3× larger with ticks.
- Updated [[pc-trace]], [[index]].

## [2026-12-01] experiment | Context-switch kinds and causes from the PC trace

New page [[2026-12-01-switch-causes]]. `runs/kernel-cs/cscause.cc` tracks
exception contexts and the need_resched setter (first `resched_curr`
since the last `__schedule`) in each PC trace of the traced fe8-l1i1
baseline; `classify.py` joins them with the task tree. 14,630 switches in
the 27 windows without the replay infra (which is on one side of 66% of
switches, excluded at the user's request): thread 54%, kernel thread 31%,
process 15%; voluntary 53%, yield 13%, wakeup by a task 19%, wakeup in an
interrupt 7%, time slice 7%, exit 2%. User's choices: five-way cause split
(plus yield), kernel threads as their own kind, exec as a process kind.

## [2026-12-01] experiment | Kernel mode by exception from the PC trace

New page [[2026-12-01-kernel-mode-breakdown]]. `runs/kernel-cs/kmode.cc`
attributes every kernel instruction and its commit-tick cycles to the
exception it runs in (classified at `eret`), kernel threads, or the
switch path; replay infra and the idle task left out. Kernel 14.5% of
instructions and 17.6% of cycles over the 27 windows (5–59% per task);
system calls 11.7% and page faults 4.1% of cycles. Interrupt cost per
entry (56K cycles) flagged as unchecked.

## [2026-12-01] experiment | Who makes the system calls

[[2026-12-01-kernel-mode-breakdown]]: `kmode.cc` keeps system calls per
pid; `sys_callers.py` groups them as the sweep summaries do. OpenCode's
git snapshots make 46.8% of system-call cycles (newfstatat, getdents64,
openat; babel, fastlane), tool processes 38.1% (javac and chrome futex),
OpenCode itself 13.8%. Fixed a double count of exceptions open at the end
of the trace (totals unchanged at the precision shown).

## [2026-12-02] experiment | Why short-lived processes are expensive to exit
New `runs/kernel-cs/exitprof.cc`: per-exit profile from `do_exit`. git
`exit_group` costs ~489K cycles per exit; 76% is `__mmput` (address-space
teardown, IPC 1.10), 9% file close. See [[2026-12-01-kernel-mode-breakdown]].

## [2026-12-02] meta | runs/ keeps sweeps only; one-offs go to a scratchpad
Deleted every one-off experiment under `runs/` (25 dirs plus the build logs
and the compress-existing script; about 1.6 GB of 45 GB). Kept: `runs/sweep/`,
the sweep launcher dirs (fe8-*, front-end-width, ittage,
l1i-latency, mem-iq, no-prefetch, perfect-l1d, perfect-sweep, rubocop-15G,
spec-400m, ssit) and `runs/venv`. From now on throwaway runs and analysis
scripts live in the session scratchpad and are not kept. [[SCHEMA]] now says
pages describe one-offs by method and never link them by path; the 20 pages
that cited the deleted dirs were rewritten that way, with no number or
conclusion changed. Log entries above that name those paths are history.

## [2026-12-02] meta | Sweep folders cleaned; one-offs brief and modular
Removed one-off material from the sweep area (about 230 MB):
- in `runs/sweep/`: the two single-task format tests of 2026-10-16, the
  superseded `-v5`/`-prev` comparison snapshots, a partial SPEC comparison,
  the stale `mem_peaks.tsv` copy and the re-summarise scripts;
- in the launcher dirs: smoke, validate, stress and partial runs and
  ad-hoc scripts.

Every sweep, `launch.sh`, `compare.sh`, `merged/` and `stamp` is kept.
[[SCHEMA]] now sets a format for one-offs: one bullet each in a final
`## Checks and one-offs` section, cited from the body by a short name. 23
pages were converted, with no number or finding changed (runtimes and
script options dropped).
Also removed `runs/btb-model` (the offline BTB/ITLB model and its one
validation run) and the per-process averages; both will be redone.

## [2026-12-02] tool | Per-process section in the sweep comparison
`sweep_compare.py` (page data version 7) and `compare_view.html`: a
collapsed *Per process* section. Each process, keyed by slice category and
name, gets every metric averaged over its invocations (tgids) with at least
1M instructions, the geometric mean for IPC. Each tgid's slices are pooled,
and each sweep is compared against A by its mean, unpaired. The table shows
one picked metric and sorts on any column. New `compare_processes.csv`.
`runs/fe8-pl1i/merge_suites.py` now carries `sweep_processes.csv`.
Rebuilt `runs/sweep/20261118-1717-compare-all/` (`runs/fe8-l1i1-all/compare.sh`,
17 configurations): other outputs unchanged, page 27.2 MB. See
[[sweeps]] (*Per process*).

## [2026-12-02] experiment | Threads on each side of a context switch
Counted the outgoing and incoming thread of every in-window switch (infra
excluded, 14,630) by group and thread; slide 5 added to the kernel-mode
deck. OpenCode's threads leave the CPU in 58% of switches, 48% go
OpenCode → OpenCode. See [[2026-12-01-switch-causes]].

## [2026-12-02] experiment | What the kernel threads do
Profiled kernel-thread instructions in the 27 traced windows: ksoftirqd
(55% of kthread cycles) runs RCU callbacks that free VMA, maple-tree,
dentry, inode and task memory; rcu_preempt (23%) runs grace periods;
kworkers mostly `delayed_vfree_work`; jbd2 journal commits. See
[[2026-12-01-kernel-mode-breakdown]].

## [2026-12-03] experiment | Design: front-end state retention across switches
New draft [[2026-12-03-switch-state-retention]]: whether saving and
restoring a thread's L1I, BTB, predictor, RAS and iTLB state across context
switches would recover performance. Three phases with gates (offline model
of baseline / flush / oracle restore on the traced fe8-l1i1 sweep, oracle
save/restore in gem5, realistic mechanisms). First look from existing
outputs: slice and absence lengths per group; per-thread private vs shared
LRU misses, which turn out not to bound a restore. Noted that gem5's
`SimpleBTB` has no ASID tag. Added to [[questions]] and [[index]].
Added the median / mean / instruction-weighted slice lengths: the ~1–2M
"time between switches" of the sweep comparison is a mean; medians are
4K–69K, but most instructions run in slices of 3–14M.

## [2026-12-03] experiment | Code and branch footprint around switches (rubocop)
New `analysis_scripts/tasktrace/switch_footprint.{py,cc}`: per thread
slice, the instructions, lines and branches by type (user and kernel) it
touches after switch-in, split by whether the thread used them in its
previous slice, only earlier, or never; the last-N footprint before
switch-out; commit-tick cycles of the first 2^b instructions. Checked
against a brute-force recount. On rubocop-13560: a returning OpenCode
thread's code is 90–97% already run, but mostly in older slices (25–53%
in the previous one), and what returns from the previous slice was mostly
used long before its switch-out. See [[2026-12-03-switch-state-retention]];
catalog entry in [[run-and-analysis-scripts]].

## [2026-12-03] tool | Interactive page for the switch footprint
New `analysis_scripts/tasktrace/switch_footprint_report.py`, also run at the
end of `switch_footprint.py`: a self-contained `report.html` with the
footprint after switch-in, the reuse distance before switch-out, branches
by type and the CPI after switch-in, per group, with tables. Built for
rubocop-13560. See [[run-and-analysis-scripts]].

## [2026-12-03] experiment | Footprint by how many slices ago
`switch_footprint` now classes every reused item by how many of the
thread's own slices ago it was last used (1, 2, 3-4, ..., 65+); checked
against the brute-force recount (1,584 cells, 0 differences); the page's
stacked bars and `summary.md` show the ages. Rubocop OpenCode user code in
the first 16K instructions: 32% from the previous slice, 59% within the
last 2, 81% within the last 8, 5% never. See
[[2026-12-03-switch-state-retention]].

## [2026-12-03] tool | Branch rows per type in the switch footprint page
`switch_footprint_report.py`: the branch section now has one row per
branch type, user and kernel side by side, each the same stacked view over
the first N instructions as for instructions (by slices ago), all or taken
branches. See [[run-and-analysis-scripts]].

## [2026-12-03] tool | Branch type selector and slice depths in the switch footprint page
`switch_footprint_report.py`: the branch section is one view with a type
selector (user and kernel side by side); under every N of each chart, how
many returning slices are at least N long (previous slices for the reuse
chart), also in the tables and tooltips. See [[run-and-analysis-scripts]].

## [2026-12-03] tool | Average over all slices or the slices still running
`switch_footprint_report.py`: an *Average over* switch for the footprint
charts: all returning slices (a slice that ended before N counts with its
whole footprint) or only the slices still running at N, whose count is the
number under each N. Rubocop, user instructions in the first 32K: 2.7K
per slice over all 706 slices, 5.1K over the 330 still running. See
[[run-and-analysis-scripts]].

## [2026-12-03] experiment | Switch footprint across the 27 agentic tasks
Ran `switch_footprint.py` on every run of the traced fe8-l1i1 sweep
(43,971 slices) and built one page over all of them with
`switch_footprint_report.py --suite`
(`runs/sweep/20261127-1529-fe8-l1i1-trace/summary/switch_footprint.html`;
task selector, all tasks pooled). OpenCode, first 16K instructions after
switch-in: 36% of user code from the previous slice, 83% from the last 8,
4% new; tools 83% from the previous slice. See
[[2026-12-03-switch-state-retention]].

## [2026-12-07] config | Optional shared L3 in the Neoverse V2 hierarchy
Ported the L3 from the rbdev PR (rahulbera/gem5#3) onto gfdev:
`--enable-l3` (`--l3-size`, `--l3-assoc`) puts an L3 class from
`neoverse_v2.py` (36 MiB, 18 ways, NINE, about Graviton 4's CMN-700 SLC)
below the private L2s; off by default, so earlier runs are unchanged. On
gfdev it is not scaled by `--cache-scale` and is rejected with
`--perfect-l2`. See [[neoverse-v2]].

## [2026-12-07] query | Where gem5 O3 cracks macro-ops
Rechecked against the code because the gem5 docs say "decode": both the
ISA decode and micro-op expansion run in `Fetch::fetch`; the O3 decode
stage only forwards micro-ops. Note added to [[2026-11-05-front-end-width]].

## [2026-12-07] experiment | BTB miss trace and its join to the PC trace
New tool, asked for by the user to complement the switch footprint study:
which BTB misses come from code already seen. `--btb-miss-trace` makes the
branch predictor write every committed taken branch that had no BTB entry,
with its exact commit tick (stamped by the O3 commit stage, so it matches
the PC trace line for line) and the BTB's history of the address (cold,
evicted when and by which branch, flushed). `btb_miss_origin.py` (C++ pass
`btb_miss_origin.cc`) matches it to the PC trace and classes every miss by
where the branch was taken before. Checked: no perturbation, record count
equal to `mispredictDueToBTBMiss`, every record matched, a brute-force
recount. New page [[btb-miss-trace]]; [[btb]], [[run-and-analysis-scripts]],
[[index]] and [[2026-12-03-switch-state-retention]] updated.

First look on a 100M-instruction rubocop window (fe8-l1i1 options): 81% of
OpenCode's BTB misses are on branches already taken. Of those, the thread
last took the branch in its previous slice for 18% and in an earlier slice
for 66%; 42% fall within a fully associative 12K LRU's reach. Added to
[[btb-miss-trace]] and [[2026-12-03-switch-state-retention]].
Added the interactive page for it, `report.html` (`btb_miss_origin_report.py`,
with `--suite` over several runs), in the style of the switch footprint report;
the pass gained a `self_age` column. [[btb-miss-trace#The interactive page]].

## [2026-12-07] presentation | Paper-Motivation deck started
New slide deck for the paper's motivation, from the research meeting
notes: Ignite's record-once assumption, record-the-last-slice coverage,
and the iTLB and RAS in the per-process metadata package. Cover and three
placeholder slides; evidence to be added one point at a time. New page
`2026-12-07-paper-motivation` (deleted 2026-12-14); [[index]] updated.

## [2026-12-07] experiment | BTB miss sweep launched
User's request: the BTB miss trace over the whole suite.
`runs/sweep/20261207-1424-fe8-l1i1-btbmiss`: the 27 agentic tasks of the traced
fe8-l1i1 baseline with its options (settle 1, 20M warm-up, 1B detailed,
`--front-end-width 8 --l1i-cycles 1`, PC trace) plus `--btb-miss-trace`,
compared against `20261127-1529-fe8-l1i1-trace` (it should match exactly). The
code was uncommitted (`efcba6fd08-dirty`); its diff is the sweep's
`uncommitted.patch`. Noted in [[2026-12-03-switch-state-retention]].

## [2026-12-08] experiment | BTB misses across the suite
The BTB miss sweep (`runs/sweep/20261207-1424-fe8-l1i1-btbmiss`) finished:
identical to the traced fe8-l1i1 baseline, record counts equal to
`mispredictDueToBTBMiss` and every record matched in all 27 runs. Pooled
without the replay driver: 0.90 misses per 1,000 instructions. 88% are on
branches taken before; OpenCode last took most of them in an older slice
than the previous one (66%); 37% are within a fully associative 12K LRU's
reach. Few misses come right after switch-in, and evictions follow each
group's instruction share. Added to [[2026-12-03-switch-state-retention]] and
[[btb-miss-trace]]; the "Limits" heading of [[btb-miss-trace]] restored.

## [2026-12-08] tool | BTB miss origin: all taken branches, last N slices, switch-out
User's request: show the misses against all taken branches and add the
switch-out view. `btb_miss_origin.cc` now:
- classes every committed taken branch as it classes the misses;
- records at each switch-in the distinct taken branches of the thread's
  last 1 to 64 slices;
- adds the switch-out side: `out_dist` per miss, plus the distinct taken
  branches in the last 1K to 16M instructions of each slice.

The page gains a misses / all-taken switch and three charts: position
before switch-out, the last N slices against the BTB size with the misses
they could cover, and when before its switch-out a branch was last taken.
`summary.md` gains the last-N table. Checked: old outputs unchanged, and a
brute-force recount matches. The sweep is rejoined. OpenCode's last 4
slices hold 5.8K distinct taken branches on average and could cover at most
37% of its misses; at 16 slices they would cover 59% but hold 13K, more
than the BTB. [[btb-miss-trace]], [[run-and-analysis-scripts]] and
[[2026-12-03-switch-state-retention]] updated.

## [2026-12-08] tool | BTB miss page trimmed to the asked-for charts

The interactive BTB miss page keeps the positions after switch-in and
before switch-out, branch type, and the last N slices against the BTB size.
Stack distance, evictor, timing and when-last-taken charts are gone from
the page; their data stays in the pass's outputs. [[btb-miss-trace]] and
[[run-and-analysis-scripts]] updated.

## [2026-12-08] tool | BTB miss trace moved to probe points

The BTB miss trace is now a probe listener, `BTBMissTrace`
(`src/cpu/o3/probe/`), so it stays out of gem5's own code for upstream
merges: the predictor, BTB and BAC carry only probe points (about 50
lines), and the commit stage is back to upstream (its `Commit` probe gives
the commit tick). Same output: a 5M-instruction window gives a
byte-identical trace and stats. The sweep's traces stay valid.
[[btb-miss-trace]] updated.

## [2026-12-08] publish | BTB miss trace guide

New output `btb-miss-trace-guide` (`_publish/btb-miss-trace-guide.html`):
the method (probe points, listener, join, classes, page), its checks, the
first suite results, and what other BTB designs and upstream merges imply.
For it, [[btb-miss-trace]] gains "Other BTBs and upstream merges".
Registered in [[publish]].

## [2026-12-09] ingest | Upstream rbdev's perf-opt build recipe
Merging upstream `rbdev` (rahulbera/gem5, at `618a307ad2`: gem5 v26.0 plus
the perf-opt changes) into `gfdev`. Upstream documents its faster build
recipe (`gem5.fast` with LTO, tcmalloc and a memset flag, plus PGO; 1.55×
and 1.83× the speed of `gem5.opt` with identical stats, measured on SPEC)
in its CLAUDE.md. The merge keeps our CLAUDE.md, so the recipe moves to
[[building]], with a note that it is unchecked on this fork and that a
study must not mix binaries. Its notes went to `docs/legacy-log/` and its
campaign log stays in `docs/perf-opt/`.

## [2026-12-09] fix | BTB duplicate fix arrives with upstream rbdev
The `rbdev` merge (gem5 v26) brings upstream's fix #3044: `SimpleBTB` no
longer duplicates a branch on a target update. Merged with our probe
points and eviction count (counted on the miss path only) and with
upstream's faster `tagMirror` lookup. `InfiniteBTB::lookup` returns v26's
`BTBLookupResult`. The BTB miss trace ignores `Update` on an entry that
already holds the branch, and refuses `MultiLevelBTB`. All BTB results so
far used the duplicating BTB: conflict notes added to [[btb]],
[[btb-miss-trace]], [[2026-12-03-switch-state-retention]] and
[[btb-tlb-limits]]. Not remeasured yet.

## [2026-12-09] fix | Top-down memory bins and the optional L3
With `--enable-l3` (the L3 PR), a load that hits the L3 is at depth 2,
so top-down's `extMemBound` counts L3 hits with DRAM. Conflict note on
[[top-down-accounting]]; default runs (no L3) are unaffected. No code
change yet.

## [2026-12-09] experiment | Flags and summaries after the v26 merge
User's request: run the perfect-cache and front-end flags on short
windows and validate the summaries behind the comparison pages. Restoring
the agentic checkpoints on v26 needed the `QEMU_Virt` platform ported to
v26's PCI host and a new checkpoint upgrader, `cond-bpred-clocked`, next
to upstream's `arm-sme2`; the local store is not upgraded yet (user to
decide). 14 configurations on one 10M gin-2121 window against the first
10M of their old sweeps: effects match where the guest schedule matches,
the BTB duplicate fix cuts BTB-miss mispredicts by 14–17%, IPC rises
5–8%, and the summaries equal the raw stats. New
[[2026-12-09-v26-merge-check]]; [[checkpoints]], [[btb]] and [[index]]
updated.

## [2026-12-09] experiment | Every checkpoint restores after the v26 upgrade
User's request: test all checkpoints before planning the next step.
Upgraded copies of all 27 agentic and 26 SPEC checkpoints restore and run
on the merged build, with the same KASLR slide, task snapshot and switch
order as the 2026-11-18 sweep. Added to [[2026-12-09-v26-merge-check]]
and [[checkpoints]].

## [2026-12-10] ingest | Slurm cluster setup
User's request: scripts to run workloads on the SAFARI Slurm cluster.
Created `cluster_scripts/` with a README summarizing the cluster guide
(general rules only; the user asked to keep it free of our setup). New
[[slurm-cluster]] (draft): account `rahbera`, the checkpoint copy at
`/mnt/galactica/rahbera/tracezoo/gem5` (same 53 as here), partition
limits from `sinfo` (`cpu_part` also stops at 1 day, unlike the guide:
conflict noted), and the planned storage design decided with the user:
each job runs in `/mnt/local/rahbera/giulio/<job id>` and copies its run
to `/mnt/galactica` when it ends. [[checkpoints]] and [[index]] updated.

## [2026-12-10] ingest | Cluster build script
Added `cluster_scripts/build.sh`: submits a Slurm job that builds gem5 in
the clone it belongs to (tested with a stand-in `sbatch` only; the first
real build is pending). [[slurm-cluster]] gained a "Building gem5"
section; `cluster_scripts/README.md` a scripts table.

## [2026-12-10] ingest | gem5 built on the Slurm cluster
`build/ARM/gem5.opt` built in a job on `kratos18` (gfdev b5861f3a42),
against the system Python 3.14 after a first attempt picked up the
account's conda Python through the inherited environment. Recipe and
the reason for the clean job environment added to [[slurm-cluster]];
[[index]] updated. No simulation run yet.

## [2026-12-10] ingest | v26-upgraded checkpoint mirror on the cluster
User's request: patch the cluster checkpoints in a separate folder,
`rpoint_ckpts_v26_patched`, leaving the shared `tracezoo` store as it is.
New `util/cpt-upgrade-shadow.sh` (symlink mirror, `m5.cpt` copied and
upgraded); all 233 checkpoints upgraded, originals untouched. Documented
in [[checkpoints]] and [[slurm-cluster]]. SPEC not mirrored yet; no
restore on the cluster yet.

## [2026-12-11] ingest | Neoverse V2 model resynced with gem5 v26
User's request: replace our pre-v26 copy of the Neoverse V2 model with
upstream's v26 model plus our changes. Three-way merge of upstream's
changes into `configs/garfield/arm/neoverse_v2.py`, with upstream's FU
latencies and op classes, ITTAGE, `LeastLoaded` IQ and 16 L1 MSHRs. Kept
LRU L1s, BOP in the L2, the L3, the limit-study BTB/TLB and the
`SimdPredAlu`/`Bf16Cvt` FUs upstream lacks; the "predates v26" warning
removed. New [[2026-12-11-neoverse-v2-v26-resync]] (14 configs on one
10M window, 4 SPEC restores); [[neoverse-v2]] and [[index]] updated.

## [2026-12-11] ingest | Cluster sweep scripts
User's request: scripts to run sweeps on the cluster, reusable by others
(`RUN_USER` instead of a name), independent of the local sweep scripts.
Decided with the user: every checkpoint by default (`CPTS=all`, a run is
`<name>@<cpt>`), no concurrency cap, memory sized from a cluster-only
measurements file kept untracked in the user's folder (32 GB when
unmeasured), SPEC checkpoints weighted equally when combined (no SimPoint
weights exist for them; combining deferred). Wrote `submit_sweep.sh`,
`run_one.sbatch`, `summarize.sbatch`, `update_mem_peaks.py`, `lib.sh`,
`cluster.conf.example`; tested locally (one-offs on [[slurm-cluster]]).
Built the SPEC v26 mirror `fs_ckpts_v26_patched` (190 checkpoints).
[[slurm-cluster]], [[sweeps]] and [[index]] updated. Not yet run on the
cluster.

## [2026-12-11] ingest | Load-to-use latency measured
User's request: measure the L1D load-to-use latency for several `MemRead`
and `FloatMemRead` values. New [[2026-12-11-load-to-use-latency]]: SE
pointer chase gives `MemRead` + 4 cycles exactly (8 with v26's value),
the same for FP loads; `FloatMemRead` is never used by the Arm ISA.
Notes added to [[2026-12-11-neoverse-v2-v26-resync]], [[neoverse-v2]]
and [[metric-definitions]] (AMAT leaves out the FU latency).
Added a comparison on the host i9-14900 (x86 port of the kernel, perf
cycles): integer load-to-use 5 on a P-core, 3 on an E-core.

## [2026-12-11] publish | Cluster sweeps guide
User's request: a published guide to how the cluster scripts work and how
to use them. New output `cluster-sweeps-guide`
(`_publish/cluster-sweeps-guide.html`), built from [[slurm-cluster]],
[[sweeps]] and [[checkpoints]]; registered in [[publish]].

## [2026-12-11] change | L1D load-to-use recalibrated to 4 cycles
User's request, after measuring 4 cycles on a real Neoverse V2: `MemRead`
4 → 1 and L1D tag/data latency 4 → 3 in `neoverse_v2.py`. The pointer
chase now gives 4 cycles. Six SPEC windows (10M, same code): IPC +7.3%
geomean (−0.8 to +17.7%). gin-2121 with a perfect L1D: +21%; base and
`fe8-l1i1` ran different guest code, so their +17% and +4% are not
clean. Store-to-load forwarding is now 1 cycle (too fast; not
modelled). Updated [[2026-12-11-load-to-use-latency]], [[neoverse-v2]]
and [[2026-12-11-neoverse-v2-v26-resync]] (its IPCs are no longer the
baseline).

## [2026-12-11] change | Width 8 and 1-cycle L1I become the model defaults
User's request: the `fe8-l1i1` configuration (`--front-end-width 8
--l1i-cycles 1`) is now the default of `neoverse_v2.py` (fetch/decode
width 8, L1I latency 1/1/1). The options stay as overrides, since older
study launch scripts pass them; `--perfect-l1i-cycles` now defaults to
1. A SPEC window with no flags gives stats identical to one with the
two flags. From now on, "base" means what `fe8-l1i1` meant, with the
4-cycle load-to-use. Updated [[neoverse-v2]].

## [2026-12-11] ingest | First cluster test; stats compressed by default
Ran the cluster scripts for the first time: gin-2121@0 and
721.gcc_r@0.3 with a 2M window (sweep `20261211-152131`). Every step
worked: jobs, analyses, copy out, node-local cleanup, summary job,
measurements file, resume. User's request: `submit_sweep.sh` now
compresses stats by default (`COMPRESS_STATS=1`, unlike `sweep.sh`;
`0` keeps `stats.txt`). The test's `mem_peaks.tsv` rows come from 2M
windows and are to be deleted before the first full sweep.
[[slurm-cluster]], [[run-output-compression]] and [[index]] updated;
`cluster-sweeps-guide` rebuilt and republished ([[publish]]).

## [2026-12-11] ingest | Memory pilot on the cluster; 1.5x memory margin
User's choice: measure every checkpoint's peak with a 20M window before
the full sweep, then size requests at peak x1.5 + 1 GB (was x1.15),
to revisit after the first full sweep. Pilot `20261211-pilot-mem20m`
submitted (322 runs at 32 GB). The local peaks' history shows no task
more than about 30% over its first measurement. Found: Slurm here does
not enforce `--mem` (no `OverMemoryKill`, no cgroup); a job self-limit
was proposed and declined for now. `MEM_MARGIN` default 1.5 in
`lib.sh` and `cluster.conf.example`; [[slurm-cluster]] updated;
`cluster-sweeps-guide` rebuilt ([[publish]]).

## [2026-12-11] ingest | Node-local folder moved to rahbera2
The memory pilot lost 196 of 322 jobs on `safari-nexus1`, where
`/mnt/local/rahbera` belongs to another uid (513015, mode 700): every job
failed at once with "mkdir: Permission denied". User's fix: the clone's
`LOCAL_ROOT` is now `/mnt/local/rahbera2/giulio` on every node; the
failed runs are resubmitted into the same pilot folder. Also recorded:
every node type in `cpu_part` has the OS and libraries the build needs.
[[slurm-cluster]] updated; `cluster-sweeps-guide` rebuilt ([[publish]]).

## [2026-12-12] change | Cluster sweeps: one 12 h time limit, longer windows
User's choice: `submit_sweep.sh` gives every run the same `TIME_LIMIT`
(12 h default) instead of a per-run estimate and the long-partition
switch, and its windows default to 50M warm-up, 1B agentic and 400M
SPEC detailed instructions. 4 h was first chosen; a projection from the
pilot's per-block speeds puts 14 agentic runs past it (max about
380 min), so the default is 12 h. [[slurm-cluster]] and [[index]]
updated; `cluster-sweeps-guide` rebuilt ([[publish]]).

## [2026-12-12] ingest | First full cluster sweep launched
Sweep `20261212-182142` on the cluster, at `316ee8fa4f`: all 322
checkpoints (132 agentic, 190 SPEC), default model, 50M warm-up + 1B /
400M detailed, 12 h limit on `cpu_part`, memory from the pilot (6–36
GB). The cluster clone's `cluster.conf` lost the old time settings and
gained `TIME_LIMIT`. At submission 300 jobs were running. [[slurm-cluster]]
updated.

## [2026-12-12] change | First cluster sweep cancelled; jobs named agentic:
User's request: sweep `20261212-182142` cancelled minutes after launch
because of its job names (`giulio:<name>@<cpt>`), and its folder and
submit log deleted (`mem_peaks.tsv` untouched; the summary job never
ran). 22 jobs held after a failed launch survived the first `scancel`.
Job names now come from `JOB_PREFIX` (default `agentic`):
`agentic:<name>@<cpt>`, `agentic:summary`. [[slurm-cluster]] updated;
`cluster-sweeps-guide` rebuilt locally ([[publish]]).

## [2026-12-12] ingest | First full cluster sweep relaunched
Sweep `20261212-183122` at `0581664ab0`: all 322 checkpoints, default
model, 50M warm-up + 1B / 400M detailed, 12 h limit on `cpu_part`,
memory from the pilot, jobs named `agentic:<name>@<cpt>`. A minute after
submission all 322 were running; summary job 15831480 waits on them.
[[slurm-cluster]] updated.

## [2026-12-12] change | SPEC cluster jobs get their own gem5 resource folder
Sweep `20261212-183122` was cancelled: its SPEC jobs waited on gem5's
resource lock in the shared `restore_resources` (a stale lock left by
the first cancelled sweep, then one job at a time, about 10 a minute
against a 900 s timeout). A clean relaunch (`20261212-184555`) hit the
same queue and was cancelled too; both folders deleted. `run_one.sbatch`
now gives each SPEC job its own `GEM5_RESOURCE_DIR` of links to the
kernel and bootloader. [[slurm-cluster]] updated.

## [2026-12-13] experiment | First cluster sweep done; compared with fe8-l1i1
Sweep `20261212-185624` finished: 321 of 322 runs done; jekyll-8167@3
reached the 12 h limit at 3,368 of 5,000 blocks (IPC 0.008 for hours).
User's request: compare with the previous baseline on the checkpoints
the local store has. 53 pairs against the local fe8-l1i1 sweeps: IPC
+26% in both suites, memory-order violations −45%, several changes
combined. New [[2026-12-13-cluster-baseline-vs-fe8-l1i1]]; [[index]]
updated.

## [2026-12-13] ingest | Old SPEC baseline windows cut by the memory cap
In `20261127-1529-spec4-fe8-l1i1-trace`, 21 of 26 SPEC runs were killed
over their 4–6 GB memory cap; nine during the window (24.6M–293M of
400M), twelve after it. Recorded in
[[2026-12-13-cluster-baseline-vs-fe8-l1i1]].

## [2026-12-14] experiment | Five cluster limit-study sweeps recorded
Launched 2026-12-13 19:54 from another session that left no commit or
wiki record; reconstructed from the sweeps' `sweep.conf` and `sweep.env`.
Commit `033bf7c772`, all 322 checkpoints, against `20261212-185624`:
`infbtb-inftlb`, `pl1i`, `pl1i-ptlb`, `pl2`, `pl1d`. At 2026-12-14
10:10, three were done (one time-limit failure each in `infbtb-inftlb`
and `pl1i-ptlb`) and `pl1i` and `pl1d` were running. New
[[2026-12-13-cluster-limit-studies]]; [[slurm-cluster]] and [[index]]
updated.

## [2026-12-14] fix | Comparison page: checkpoints grouped by task, task aggregates
User's request: in *Per checkpoint* of `compare.html`, group checkpoints
by task, and add an *Aggregate metrics* toggle that shows one unit per
task: the equal-weight mean of its checkpoints (geometric for IPC,
arithmetic otherwise), SPEC simpoints equally weighted too, with a note.
Checked first that each checkpoint's metrics are pooled over its kept
blocks (stats summed, then the formula), so dropping blocks keeps the
values consistent. Suite aggregates unchanged (still over checkpoints).
`sweep_compare.py` now exports the speedup metric list. [[sweeps]]
updated.
Also at the user's request: the page's long footer is gone; its notes not
already in a section hint moved next to their section (slices, top-down,
cache hierarchy, violins, per checkpoint).

## [2026-12-14] change | Cluster scratch copy for uncommitted work
User's choice: the local clone is the source of truth. On the cluster,
the git clone takes committed work only (`git pull`) and runs the sweeps
the wiki cites; a non-git scratch copy, `gem5-scratch`, gets the local
tree by rsync, with no commit, for small experiments and analysis
scripts. [[slurm-cluster]] gets **Keeping the cluster clone in step**
(the rsync command, one-time setup, no copying while a scratch sweep is
queued, scratch results rerun from the clone before they are kept).

## [2026-12-14] experiment | Context-switch study page and first headroom reading
User's request: a separate page for the context-switch study. Its first
section, Headroom, leaves out a chosen number of blocks before and after
each switch block (the switch block by default, with a toggle), or the
blocks over a kernel-mode share. Each checkpoint is normalised to its full
window and aggregated with the geometric mean for IPC and the arithmetic
mean otherwise. There is a checkpoint filter, and the measured slices can
be a slice category or a tool program. New `switch_study.py` and
`switch_view.html`. Checked against the summary's edge settings (exact).
First reading on three local sweeps: switch blocks +6.9% IPC, perfect
L1I+TLB +3.7%. New [[switch-study]] and [[2026-12-14-switch-headroom]];
[[index]], [[questions]], [[run-and-analysis-scripts]] updated.
Later the same day, at the user's request: metrics that a perfect cache
zeroes (L1I, L1D, L2 MPKI) no longer blank their row as N/A. Each sweep
column gets "vs A", the configuration's own full-window effect. A chart
of the chosen metric against the blocks removed per side was added under
the grid. [[switch-study]] updated. The 12-sweep page of the 2026-11-18
series is in that series' baseline sweep, under `switch/`.


## [2026-12-14] presentation | Paper-Motivation deck page deleted
At the user's request, the presentation page for the paper-motivation deck
is deleted: the deck will be made again from scratch, and its artifact is
no longer in the account. The link from [[2026-12-03-switch-state-retention]]
is removed, and so is its [[index]] entry.

## [2026-12-14] experiment | Frames on the context-switch page
User's request: a Frames section with k blocks either side of a switch
block, every metric relative to block 0. Ratios are per frame, then
averaged; there is a unique-frames toggle and a filter by switch kind.
The page's numbers are now packed (base64 16-bit log codes), so the
12-sweep local page is 69 MB instead of 118 MB. First reading at the
baseline, unique frames, k = 3: the switch block runs at about half the
IPC of its neighbours, and IPC recovers within two blocks. Also planned
(not started): a tracer update to count the whole direct switch path.
[[switch-study]], [[2026-12-14-switch-headroom]], [[questions]] and
[[index]] updated.


## [2026-12-14] publish | Wiki-built artifacts deleted; outputs stay local
At the user's request, the seven artifacts built from the wiki are deleted:
tracer-guide, tracer-design, long-runs-guide, top-down-guide,
metric-definitions, btb-miss-trace-guide and cluster-sweeps-guide. Their
HTML stays in `_publish/`; from now on an output is published only when it
needs to be shared. The old artifact links in earlier log entries no longer
work. Slide decks and the experiment dashboards are not affected.
[[publish]] (`url` now `local only`) and [[SCHEMA#Publish (human-facing material)]] updated.

## [2026-12-14] experiment | Cluster limit-study sweeps all done
`pl1i` and `pl1d` ended at 14:36 and 14:15, their summaries at 15:55
and 15:32: all five sweeps have `summary/` and comparisons against
`20261212-185624`; three time-limit failures in all.
[[2026-12-13-cluster-limit-studies]] updated.
Later the same day, at the user's request: the page has 45 metrics: the
cache hierarchy (AMAT and its parts, served-from shares, L2 hit rates,
blocked cycles) and the L1 miss latencies. The values moved to
`switch.data/`, one script per sweep and set, loaded on demand (the page
is 120 KB). Frames have a metric-group selector. First cache reading: the
switch block's instruction AMAT is about 2.2× its neighbours'.
[[switch-study]] and [[2026-12-14-switch-headroom]] updated.


## [2026-12-14] experiment | Limit studies compared from the scratch copy
User's request: run the updated `sweep_compare.py` from the cluster
scratch copy, as its own job. The scratch copy `gem5-scratch` was created
and synced from the local tree; job 16101380 compared the baseline with
the five limit-study sweeps. IPC geomean: agentic ×1.08 (inf. BTB+TLB) to
×1.59 (perfect L2), SPEC ×1.01 to ×1.45 (perfect L1D).
[[2026-12-13-cluster-limit-studies]] and [[slurm-cluster]] updated
(analysis jobs from the scratch copy, the `--wrap` pitfall).
The user's copy of `switch.html` showed no data: the page had reached the
browser without its `switch.data/` folder. Added `--inline` (one
self-contained file) and `--sets`. The 12-sweep single file with the
infra-excluded set is in that series' baseline sweep, under
`switch-single/` (30 MB). [[switch-study]] updated.
At the user's request, against the clutter of 45 metrics: a metric
picker, one checkbox per metric with a default selection of 16. It
replaces the Frames chart-group selector. [[switch-study]] updated.


## [2026-12-14] experiment | Limit studies compared on equal windows only
User's request: sync the cluster scratch copy and compare again, without
the checkpoints whose windows differ between the sweeps. After the sync
(only the switch-study files changed) the comparison code and the six
sweeps were the same as for job 16101652, which had already run
`sweep_compare.py --drop-unequal` at 16:30. It was not run again. That
job leaves out immutable-js-2006@1 and jekyll-8167@3. Agentic IPC
geomean, 130 checkpoints: base 1.404 (1.331 with them), ×1.08 (inf.
BTB+TLB), ×1.11 (perfect L1I), ×1.15 (perfect L1I+TLB), ×1.53 (perfect
L2), ×1.50 (perfect L1D). SPEC unchanged.
[[2026-12-13-cluster-limit-studies]] updated.

## [2026-12-14] experiment | Context-switch page on the cluster limit studies
User's request: the context-switch page on the cluster data. Slurm job
16102036 ran `switch_study.py --inline --sets noinfra` from the scratch
copy on the baseline and the five limit-study sweeps (13 min). 130 of 132
agentic checkpoints were measured: fmt-3750@4 and rubocop-13560@4 are out
everywhere, and caddy-4774@2/@4 in some sweeps (no switch before the
window). [[2026-12-13-cluster-limit-studies]] updated.

## [2026-12-14] experiment | BTB trace sweep on the cluster baseline
User's request: a baseline run on the cluster with the PC trace
(compressed) and the BTB miss trace, to see the BTB on the new
checkpoints and the new baseline. First a test from the scratch copy
(gin-2121@0, 20M, with and without tracing): same block ticks, no
visible slowdown, and the miss-origin join matched every record once
given the cluster kernel (`--vmlinux`). Then sweep
`20261214-1807-btbtrace` from the clone at `033bf7c772`: all 132 agentic
checkpoints, the baseline's window and model, compared with
`20261212-185624`. New page [[2026-12-14-cluster-btb-trace]];
[[index]] updated.

## [2026-12-15] experiment | BTB trace sweep done
`20261214-1807-btbtrace` finished at 08:15: 130 of 132 runs complete,
jekyll-8167@3 and nushell-13831@3 at the 12 h limit. IPC equal to the
baseline on every complete run. The miss-origin join is submitted as one
job per run. [[2026-12-14-cluster-btb-trace]] updated.
Later: the miss-origin join finished on the 130 complete runs, with every
record matched; the two timed-out runs have truncated miss traces. The
user copies the sweep to `/home/snapshots/cluster-runs/` for local
analysis.

## [2026-12-15] restructure | Cluster commits squashed; scratch copy for experiments
User's decision: the cluster commits (scripts, launches, sweep records;
`4b64025a1d` to `21597ae390`) are squashed into one and `gfdev` is
force-pushed. The old commits stay under the tag
`archive/gfdev-pre-squash-20261215`, since the cluster sweeps record
`316ee8fa4f` and `033bf7c772`. From now on quick experiments run from the
cluster scratch copy, and only commits with actual work are pushed.
[[slurm-cluster]] updated.
