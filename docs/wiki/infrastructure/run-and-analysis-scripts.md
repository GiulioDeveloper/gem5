---
type: howto
status: current
updated: 2026-12-14
sources:
  - run_scripts/README.md
  - analysis_scripts/README.md
tags: [scripts, runs]
---

# Run and analysis scripts

Two tracked folders, mirrored: `run_scripts/` launches gem5 and writes a
fresh directory under `runs/` (gitignored); `analysis_scripts/` reads
finished runs and never runs gem5 (host Python, stdlib only; matplotlib only
for `--pdf`). Run everything from the repo root. Checkpoint root from
`CKPTS` ([[checkpoints]]). A task name is a checkpoint name without
`agentic-`. Extra arguments after the positional ones go to `virt_run.py`
/ `fs_run.py` unchanged. Each folder's `README.md` is the short catalog;
this page is the reference.

## Launchers (`run_scripts/`)

| script | purpose | when |
|---|---|---|
| `run_agent.sh [args]` | gin-2121 cpt.0, 10M warm-up + 50M, no tracer | quickest way to try a config flag |
| `run_spec.sh [bench] [inv] [simpoint] [warmup] [detailed]` | same for one SPEC checkpoint (default 777.zstd_r) | |
| `tasktrace/atomic.sh [task] [max-insts] [args]` | atomic-only traced restore (`GEM5_OPTS` for gem5 options) | tracer work; locating events cheaply |
| `tasktrace/o3-window.sh TASK SETTLE WARMUP DETAILED INTERVAL [args]` | one traced agentic window in stats blocks (`OUTDIR` overrides) | one window; two configs on one window |
| `tasktrace/spec-window.sh BENCH SETTLE WARMUP DETAILED INTERVAL [TAG] [args]` | same for SPEC | |
| `tasktrace/sweep.sh`, `tasktrace/smart_sweep.sh` | every checkpoint ([[sweeps]]) | one config across the suites (prefer smart) |
| `tasktrace/o3-pair.sh [task] [warmup] [detailed]` | same window without and with `--task-trace`, diff `stats.txt`; `PAIR_ON_ARGS=` for a determinism check | after any tracer change |
| `tasktrace/pc-trace.sh TASK MAX_INSTS [args]` | atomic restore (or an O3 window with `O3=`) streaming the Exec trace into `pc_trace.py`, storing only the compact PC trace; converts the stats to a table at the end | footprint, branch and repeat-distance studies ([[pc-trace]]); long runs ([[long-runs]]) |
| `tasktrace/landing-all.sh [insts] [parallel]` | landing check over every checkpoint (`TASKS=` limits) | new checkpoints, slide or task-reading changes |

`compress-stats.sh OUTDIR` is the shared end-of-run step: with
`COMPRESS_STATS=1` it replaces `stats.txt` by the checked `stats.tsv.zst`
table ([[stats-blocks]]; `KEEP_STATS=1` keeps the text too). `run_agent.sh`,
`run_spec.sh`, `atomic.sh`, `o3-window.sh`, `spec-window.sh` and the sweeps
honour it; `pc-trace.sh` has it on by default (`COMPRESS_STATS=0` turns it
off); `o3-pair.sh` (diffs the text) and `landing-all.sh` (no stats used)
ignore it. Each launcher still exits with gem5's status. Overview of both
switches: [[run-output-compression]].

`PC_TRACE=1` makes `o3-window.sh`, `spec-window.sh` and the sweeps also
record the compact PC trace ([[pc-trace]]) through
`tasktrace/pc-trace-lib.sh`, the pipe-and-reducer setup `pc-trace.sh` uses.

How to choose the window numbers: [[running-a-traced-window]].

## Readers (`analysis_scripts/tasktrace/`)

They import each other from that folder, so keep them together.

| script | page |
|---|---|
| `trace_analysis.py <run>` | [[trace-analysis]] |
| `trace_view.py <run>` + `trace_view.html` | [[viewers]] |
| `window_view.py <run>` + `window_view.html` | [[viewers]] |
| `sweep_summary.py <sweep>`, `sweep_compare.py A B ...` + `compare_view.html` | [[sweeps]] |
| `switch_study.py A [B ...]` + `switch_view.html` | [[switch-study]]: context-switch headroom page (`switch.html`) |
| `landing_summary.py <landing run> <checkpoints>` | [[validation-checks]] |
| `pc_trace.py reduce/verify` | [[pc-trace]] |
| `pc_footprint.py <run>` | instruction footprint, LRU hit rates, repeat distance and branches per process, PID and thread from a PC trace, plus the per-thread `report.html` ([[pc-trace#Footprint, hit rates and branches]]) |
| `pc_footprint_report.py <run>/footprint` | rebuilds the per-thread `report.html` from an existing output |
| `switch_footprint.py <run>` | per thread slice: distinct instructions, lines, branches and taken branches by type (user and kernel apart) as they accumulate after switch-in, split by whether the thread used them in its previous slice, only earlier, or never; the footprint of the last N instructions before switch-out; cycles to commit the first 2^b instructions (C++ pass `switch_footprint.cc`; output `<run>/switch_footprint/`, including the interactive `report.html`; [[2026-12-03-switch-state-retention]]) |
| `switch_footprint_report.py <run>/switch_footprint`, or `--suite <run>... -o page.html` | rebuilds that `report.html`, or one page over several runs with a task selector (all tasks pooled, or one task): per group, cumulative footprint after switch-in (prev / older / new, user and kernel, instructions or lines, counts or shares), where in the previous slice the reused code was, branches and taken branches of a chosen type (user and kernel side by side, by slices ago), under every N the number of slices at least N long; means over all slices (a slice that ended before N counts whole) or over only the slices still running at N, CPI over the first N instructions with quartiles; a table under every chart; light and dark |
| `btb_miss_origin.py <run>` | joins the BTB miss trace (`--btb-miss-trace`) to the PC trace of the same run by commit tick and PC; per miss: never executed / executed, never taken / taken before, when this thread last took it (this slice, previous, older, only other threads), LRU stack distance in distinct taken branches, and for evicted entries who ran at the eviction and whether the evicting branch was on a wrong path; also every committed taken branch in the same classes, the distinct taken branches of each thread's last N slices at switch-in, and the switch-out side (C++ pass `btb_miss_origin.cc`; output `<run>/btb_miss_origin/`, including the interactive `report.html`; [[btb-miss-trace]]) |
| `btb_miss_origin_report.py <run>/btb_miss_origin`, or `--suite <run>... -o page.html` | rebuilds that `report.html`, or one page over several runs with a task selector: misses (or all taken branches) per 1,000 instructions by position after switch-in and before switch-out and by branch type, colored by where the branch was taken before (slices ago, other threads, never); the last N slices' distinct taken branches against the BTB size with the misses they cover; user and kernel apart; the style of the switch footprint report |
| `stats_table.py <run>/stats.txt` | [[stats-blocks]] |
| `split_stall.sh <run>`, `check_pc_slices.sh <run>` | [[long-runs]] |
| `compare_runs.sh OUT RUN RUN ...`, `process_views.py RUN ... -o OUT.csv` | [[long-runs]] |

The sweep scripts run the per-run tools themselves; run them by hand only
to regenerate outputs after changing a script.

matplotlib is not in the system Python on this host: `python3 -m venv
--without-pip runs/venv && pip --python runs/venv/bin/python install
matplotlib`.
