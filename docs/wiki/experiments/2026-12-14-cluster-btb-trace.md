---
type: experiment
status: open
updated: 2026-12-15
sources:
  - runs/sweep/20261214-1807-btbtrace
  - runs/sweep/20261212-185624
  - "[[btb-miss-trace]]"
  - "[[pc-trace]]"
tags: [cluster, sweep, btb, pc-trace, front-end]
---

# BTB behaviour on the cluster baseline: PC trace and BTB miss trace

**Status:** sweep done 2026-12-15 08:15: 130 of 132 runs complete, two
at the 12 h limit; IPC equal to the baseline on every complete run.
Miss-origin join done on the 130 complete runs; BTB results not read
yet.

## Question

What the BTB does on the new cluster baseline
([[2026-12-13-cluster-baseline-vs-fe8-l1i1]]), on all 132 agentic
checkpoints instead of the 27 of the local traced fe8-l1i1 sweep. That
earlier BTB miss reading ([[btb-miss-trace#Across the suite
(2026-12-08)]]) predates the v26 merge, so it used the duplicating BTB
and an older core model. Which misses are cold, evicted, or capacity,
and from which slices? This feeds the
[[2026-12-03-switch-state-retention|switch state retention]] study.

## Setup

- Sweep `runs/sweep/20261214-1807-btbtrace` on the cluster clone
  ([[slurm-cluster]]), commit `033bf7c772` (the binary built
  2026-12-10, as in the baseline and the limit studies).
- All 132 agentic checkpoints on the v26 mirror; no SPEC (the miss origin
  pass groups by agentic process).
- Same window and model as the baseline `20261212-185624`: settle 1,
  50M warm-up, 1B detailed, 200k-instruction blocks, default options.
- Added: `PC_TRACE=1` (compact PC trace with commit ticks,
  [[pc-trace]]) and `--btb-miss-trace` ([[btb-miss-trace]]). Stats
  compressed (the cluster default). 2 cores per job (gem5 and the
  trace reducer), 12 h limit, memory from `mem_peaks.tsv`.
- `BASELINE` = `20261212-185624`, so the summary's comparison doubles as
  a suite-wide no-perturbation check: IPC should be unchanged.
- The per-run join (`btb_miss_origin.py`) is not part of the cluster run
  job. It runs afterwards as its own jobs, with `--vmlinux` set to the
  cluster kernel (the default is the local path).

## Results

**The sweep** (finished 2026-12-15 08:15, summary and comparison done):
- 130 runs complete. Two failed at the 12 h limit: jekyll-8167@3
  (3,588 of 5,000 blocks; it also timed out in the baseline) and
  nushell-13831@3 (4,893 of 5,000).
- **No perturbation:** IPC equal to the baseline's on all 130 complete
  runs. The suite geomean (0.998×) differs only through the two partial
  windows.
- Size: PC traces 22 GB in all (about 170 MB a run, 0.16 bytes per
  instruction with commit ticks), miss traces 3.9 GB, the sweep 29 GB.
- 109 runs log "switch ticks before their Exec tick", the known
  late-fetch case of the switch hook ([[pc-trace]]); the join is by PC
  count and is not affected.

**The join** (2026-12-15, one Slurm job per run): done on the 130
complete runs, every one of 115,817,361 miss records matched to the PC
trace. Slowest run 9 min 42 s, peak 5.2 GB. The two timed-out runs
cannot be joined: gem5 was stopped, so their miss traces are cut off
mid-file. Sweep with the join's outputs: 42 GB.

Local copy for analysis: `/home/snapshots/cluster-runs/20261214-1807-btbtrace`
(rsync of the cluster sweep folder, 2026-12-15).

BTB results: not read yet.

## Decisions

- Agentic only, all checkpoints (2026-12-14): the question is about the
  new agentic checkpoints, and the join's groups are agentic processes.
- Test before launch (2026-12-14): PC tracing had never run on the
  cluster, and its cost on O3 had not been measured (**cluster trace
  test**).

## Open

- The suite page (`btb_miss_origin_report.py --suite`) and the reading.
- jekyll-8167@3 and nushell-13831@3: resubmit with a longer limit, or
  leave out.
- Compare with the pre-v26 reading of the 27 local checkpoints.

## Checks and one-offs

- **cluster trace test** (2026-12-14): gin-2121@0, 50M warm-up + 20M
  detailed, from the scratch copy, with and without PC trace + BTB miss
  trace. Same block ticks in both (no perturbation); speed 224 vs 229
  min per billion instructions on different nodes, so no visible cost;
  peak 2.4 GB in both. PC trace 18.8 MB, miss trace 2.6 MB. The join
  matched all 83,700 records (22 s, 160 MB), once given the cluster
  kernel.
- **kratos10 node failure** (2026-12-14, at launch): 43 jobs placed on
  kratos10 ended `NODE_FAIL` within 20 s, with no output. The node did
  not reboot and had memory free; Slurm requeued them (`JobRequeue=1`),
  and 20 minutes later all 132 were running.
