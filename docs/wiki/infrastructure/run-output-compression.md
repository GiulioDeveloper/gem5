---
type: howto
status: current
updated: 2026-12-11
sources:
  - run_scripts/compress-stats.sh
  - cluster_scripts/submit_sweep.sh
  - run_scripts/tasktrace/pc-trace-lib.sh
  - analysis_scripts/tasktrace/stats_table.py
  - analysis_scripts/tasktrace/pc_trace.py
  - "[[stats-blocks]]"
  - "[[pc-trace]]"
  - "[[long-runs]]"
tags: [compression, stats, pc-trace, runs, workflow]
---

# Run output compression: stats table and PC trace

**What it is:** two switches that keep a run's two big outputs small, with
every value checked and every reader working unchanged.
`COMPRESS_STATS=1` replaces `stats.txt` by a values-only zstd table
(`stats.tsv.zst`, 54–83× smaller) when gem5 exits. `PC_TRACE=1` records the
committed-instruction stream as a compact zstd PC trace (`pc_trace.zst`,
~0.04 bytes per instruction) instead of gem5's Exec trace, which is never
stored. Both are environment variables, read by the launchers in
`run_scripts/` and passed down by the sweeps.

```sh
COMPRESS_STATS=1 PC_TRACE=1 run_scripts/tasktrace/o3-window.sh gin-2121 1 20000000 400000000 200000
COMPRESS_STATS=1 PC_TRACE=1 nohup run_scripts/tasktrace/smart_sweep.sh > runs/sweep.log 2>&1 &
```

## What each output becomes

| output | without | with the switch | size (source) |
|---|---|---|---|
| stats | `stats.txt`, text, one block per dump | `stats.tsv.zst`: stat names once, one row of values per dump (`COMPRESS_STATS=1`) | 637 MB → 8.5 MB on a 2,000-block sweep window (75×); 20–22 GB → 0.23–0.28 GB on the 15G rubocop runs (80–83×) ([[stats-blocks]], [[long-runs]]) |
| instruction stream | not recorded (an Exec trace would be ~15 bytes per instruction gzipped) | `pc_trace.zst`: PC only after a jump, the mnemonic, a task marker per switch (`PC_TRACE=1`) | 0.035–0.041 bytes per instruction on O3; 0.37–0.54 GB per 15G run ([[pc-trace]]) |
| task trace | `tasktrace.jsonl`, plain | unchanged | ~2.5 KB per M instructions; ~23 MB per 15G run |

## Switches, per launcher

| launcher | `COMPRESS_STATS` | `PC_TRACE` |
|---|---|---|
| `o3-window.sh`, `spec-window.sh` | off by default | off by default |
| `sweep.sh`, `smart_sweep.sh` | off by default; passed to every run and recorded in `sweep.conf` | same |
| `cluster_scripts/submit_sweep.sh` ([[slurm-cluster]]) | **on** by default (`COMPRESS_STATS=0` turns it off); recorded in `sweep.conf` | off by default |
| `pc-trace.sh` | **on** by default (`COMPRESS_STATS=0` turns it off) | always (that is its purpose) |
| `run_agent.sh`, `run_spec.sh`, `atomic.sh` | off by default | not available |
| `o3-pair.sh` (diffs the stats text), `landing-all.sh` (no stats used) | ignored | not available |

Related variables: `KEEP_STATS=1` keeps `stats.txt` next to the table;
`PC_TRACE_LEVEL` sets the trace's zstd level (default 9; higher is smaller
but slower, and the reducer must keep up with gem5); `PY` selects the
interpreter (Python 3.14+ for the built-in `compression.zstd`). Every
launcher still exits with gem5's status (or the reducer's, when gem5
succeeded and the reducer failed).

## How it works

- **Stats** (`run_scripts/compress-stats.sh`, the shared end-of-run step):
  runs `stats_table.py`, which writes the table, re-reads both files, and
  deletes `stats.txt` only when every value matches; on a mismatch it keeps
  the text and says so in the run log. The full text exists on disk until
  the run ends, so the disk must hold it for the duration of the run.
  Format and readers: [[stats-blocks]] (values-only table).
- **PC trace** (`run_scripts/tasktrace/pc-trace-lib.sh`, sourced by
  `pc-trace.sh`, `o3-window.sh` and `spec-window.sh`): gem5 writes its
  Exec trace (lean flags) into a named pipe in the run directory, and
  `pc_trace.py reduce` reads it, joins it with the task trace by
  `__switch_to` passes, and writes `pc_trace.zst`. The whole run is traced,
  settle and warm-up included: gem5's debug output cannot be switched on at
  an instruction count. If gem5 dies before opening the pipe, the library
  releases the waiting reducer instead of hanging the run (or a sweep).
  Format, join and validation: [[pc-trace]]. Not measured yet: the speed
  cost of `PC_TRACE=1` on O3 windows (on the atomic core tracing runs at
  about a third of the plain speed).

## Converting existing runs

Runs made before the switch were converted once, on 2026-11-03
(retro-conversion): every `stats.txt` under `runs/sweep` and the one-off
run trees then under `runs/` (old tests, the perfect-L2 and perfect-L1I
limit runs). Result: 352 files, ~121 GB of text → 1.8 GB of tables
(73–234× per file), 0 failures; `runs/` went from 122 GB to 9.0 GB.
`stats.txt` no longer exists for any of these runs, including the five
`o3-pair` tasktrace test directories (their `stats.diff` was kept). To
convert a stray run now, run `stats_table.py` on its `stats.txt`.

## Reading compressed runs

- `stats_table.dumps(run)` reads `stats.txt` if present, otherwise
  `stats.tsv.zst`; `trace_analysis.py`, `window_view.py`, the sweep tools
  and `process_views.py` use it, so they work on either form.
  `compare_runs.sh` and `split_stall.sh` need the table.
- `pc_footprint.py`, `split_stall.sh` and `check_pc_slices.sh` read
  `pc_trace.zst` (only that name).
- gem5's own gzip stats (`--stats-file=stats.txt.gz`) are **not**
  supported by the readers (`stats_table.stats_path` does not look for
  them); use the table.

## Checks and one-offs

- **stats-table equivalence**: `trace_analysis.py`, `window_view.py` and
  `sweep_summary.py` on fmt-3901 from either form: identical outputs.
- **15G conversions**: every 15G run converted and checked ([[stats-blocks]], [[long-runs]]).
- **compress-stats test** (2026-11-02): synthetic `stats.txt` with the switch off,
  on, with `KEEP_STATS=1` and with none; a launcher still returns gem5's status.
- **O3 launcher window** (2026-11-02): both switches on `o3-window.sh`, gin-2121, 200K
  + 1M: exit 0, 1.22M instructions, 77 KB trace, stats checked; no switch, so join: [[pc-trace#Checks and one-offs]].
- **retro-conversion** (2026-11-03): a script (not kept) ran `stats_table.py` on each
  file, 4 jobs at low priority, skipping files changed in the last 30 minutes.
- **retro-conversion check**: `sweep_summary.py` on `runs/sweep/20261014-110051`
  from the tables: summary files byte-identical to the 2026-11-02 text-built one.
