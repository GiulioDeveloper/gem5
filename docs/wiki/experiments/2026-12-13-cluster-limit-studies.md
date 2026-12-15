---
type: experiment
status: open
updated: 2026-12-14
sources:
  - runs/sweep/20261213-1954-infbtb-inftlb
  - runs/sweep/20261213-1954-pl1i
  - runs/sweep/20261213-1954-pl1i-ptlb
  - runs/sweep/20261213-1954-pl1d
  - runs/sweep/20261213-1954-pl2
  - runs/sweep/20261212-185624
tags: [cluster, sweep, limit-study, perfect-cache, btb, tlb]
---

# Limit studies on the cluster baseline

**Status:** all five sweeps done 2026-12-14 (last summary 15:55), with
summaries and comparisons; multi-sweep comparison run, also with the
unequal-window checkpoints left out; IPC read.

## Question

How much each front-end and memory structure costs on the new cluster
baseline (`20261212-185624`, [[2026-12-13-cluster-baseline-vs-fe8-l1i1]]):
the earlier limit studies ([[2026-10-16-btb-tlb-limit-study]],
[[2026-11-02-perfect-l2]], [[2026-11-03-perfect-l1i]],
[[2026-11-06-perfect-l1d]]) ran on the pre-v26 model, on one checkpoint
per task, locally.

## Setup

Launched from another session, which left no commit and no wiki record;
reconstructed from each sweep's `sweep.conf` and `sweep.env` on the
cluster ([[slurm-cluster]]). Common to all five: commit `033bf7c772`
(the binary built 2026-12-10), all 322 checkpoints on the v26 mirrors,
50M warm-up, 1B detailed agentic / 400M SPEC, 200k-instruction blocks,
compressed stats, 12 h limit, memory from `mem_peaks.tsv`, `BASELINE` =
`20261212-185624` (so the summary job also writes
`compare-20261212-185624/`).

| sweep (`runs/sweep/`) | extra options | started | finished | done | failed |
|---|---|---|---|---|---|
| `20261213-1954-infbtb-inftlb` | `--infinite-btb --infinite-tlb` | 12-13 19:54 | 12-14 07:45 | 321 | 1 |
| `20261213-1954-pl1i` | `--perfect-l1i` | 12-13 19:54 | 12-14 14:36 | 321 | 1 |
| `20261213-1954-pl1i-ptlb` | `--perfect-l1i --perfect-tlb` | 12-13 19:55 | 12-14 09:03 | 321 | 1 |
| `20261213-1954-pl2` | `--perfect-l2` | 12-13 19:56 | 12-14 07:57 | 322 | 0 |
| `20261213-1954-pl1d` | `--perfect-l1d` | 12-13 19:57 | 12-14 14:15 | 322 | 0 |

The last runs were fastlane-20958@0 (`pl1i`, 5 h 55 min) and
json-4237@3 (`pl1d`). The summary jobs took 30–42 min for the first
three sweeps and about 1 h 17 min for `pl1i` and `pl1d` (both on
kratos3).

Failed runs, all at the 12 h limit (**time-limit failures**):
- jekyll-8167@3 in `infbtb-inftlb`: 4,952 of 5,000 blocks. It also
  timed out in the baseline (3,368 blocks), so the baseline has no full
  window for it to compare with.
- immutable-js-2006@1 in `pl1i` (3,885 blocks) and `pl1i-ptlb` (4,297);
  it completed in the baseline.

## Results

**Multi-sweep comparison** (2026-12-14, Slurm job 16101380, 20 s):
`sweep_compare.py` from the cluster scratch copy ([[slurm-cluster#Keeping
the cluster clone in step]]; the local tree then, with uncommitted
`compare_view.html` changes) on the baseline and the five sweeps, output
in `gem5-scratch/runs/compare/20261214-limit-studies/` on the cluster
(`compare.html`, `compare_geomean.csv`, the slice, edge and process
CSVs). Agentic without the replay infra (the default).

IPC, geometric mean of the per-checkpoint ratios to the baseline
(provisional; nothing excluded, so the two checkpoints whose windows
differ, below, are in):

| suite | n | base IPC | inf. BTB+TLB | perfect L1I | perfect L1I+TLB | perfect L2 | perfect L1D |
|---|---|---|---|---|---|---|---|
| SPEC | 190 | 2.245 | ×1.008 | ×1.010 | ×1.016 | ×1.325 | ×1.454 |
| agentic | 132 | 1.331 | ×1.082 | ×1.136 | ×1.195 | ×1.588 | ×1.543 |

**Equal windows only** (2026-12-14, Slurm job 16101652, 10 s): the same
comparison with `--drop-unequal`, which leaves out immutable-js-2006@1
and jekyll-8167@3 (**Unequal windows**, below), output in
`gem5-scratch/runs/compare/20261214-limit-studies-equal/`. It is the
version to read from now on. SPEC is unchanged (both are agentic);
agentic, 130 checkpoints:

| suite | n | base IPC | inf. BTB+TLB | perfect L1I | perfect L1I+TLB | perfect L2 | perfect L1D |
|---|---|---|---|---|---|---|---|
| agentic | 130 | 1.404 | ×1.079 | ×1.105 | ×1.154 | ×1.534 | ×1.504 |

Two checkpoints move the agentic numbers this much because they are
extreme: jekyll-8167@3 runs at an IPC of about 0.008 in the baseline,
which pulls the base geomean from 1.404 down to 1.331. The perfect-L1I
gains fall by about 3 points without immutable-js-2006@1, whose short
`pl1i` windows were its most favourable stretch.

**Context-switch page** (2026-12-14, Slurm job 16102036, 13 min,
[[switch-study]]): `switch_study.py --inline --sets noinfra` from the
scratch copy on the same six sweeps, output in
`gem5-scratch/runs/switch/20261214-limit-studies/switch.html` (64 MB,
one self-contained file). It also wrote each sweep's
`summary/switch_study.json` cache. Of the 132 agentic checkpoints, the
study measures 130. fmt-3750@4 and rubocop-13560@4 are left out in every
sweep, and caddy-4774@4 (`pl1i-ptlb`, `pl2`, `pl1d`) and caddy-4774@2
(`pl2`, `pl1d`) in some: `run_study` returns nothing for a run that
records no switch before its first block. The page aggregates only over
checkpoints measured in every sweep shown. It still holds
jekyll-8167@3 and immutable-js-2006@1, whose windows differ: untick them
in its checkpoint list. Not read yet.

Not yet read: the other metrics, the top-down breakdown, slice
categories and per-checkpoint spread.

Caveats:
- **Unequal windows:** immutable-js-2006@1 (777M in `pl1i`, 859M in
  `pl1i-ptlb`, 1B elsewhere) and jekyll-8167@3 (674M in the baseline,
  990M with the infinite BTB+TLB, 1B elsewhere) compare different
  stretches of execution.
- **Slice categories:** every summary and the comparison report agentic
  runs without slice categories (or no-infra values), compared on their
  whole window; the tool suggests rerunning `sweep_summary.py` on every
  sweep.

## Conclusions

None yet.

## Decisions

- One option set per sweep, all against the cluster baseline, full
  checkpoint set (choices made in the launching session; reasons not
  recorded).

## Open

- Read the rest of the comparison (other metrics, top-down, slices).
- Rerun `sweep_summary.py` on the six sweeps for the missing slice
  categories, then the comparison.
- Rerun jekyll-8167@3 and immutable-js-2006@1 with a longer
  `TIME_LIMIT` (`high_latency` past a day). Until then they are left out
  (`--drop-unequal`).
- The missing slice categories the summary job reports.

## Checks and one-offs

- **time-limit failures**: the `failed` markers of the five sweeps,
  read 2026-12-14; their text is "time limit: <n> of 5000 blocks".
