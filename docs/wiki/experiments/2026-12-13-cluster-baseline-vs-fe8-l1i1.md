---
type: experiment
status: current
updated: 2026-12-13
sources:
  - runs/sweep/20261213-compare-cluster-185624-vs-fe8-l1i1
  - runs/sweep/20261127-1529-fe8-l1i1-trace
  - runs/sweep/20261127-1529-spec4-fe8-l1i1-trace
  - analysis_scripts/tasktrace/sweep_compare.py
tags: [baseline, cluster, sweep, comparison]
---

# First cluster baseline against the local fe8-l1i1 baseline

**Result (provisional):** on the 53 checkpoints both have, the first
full cluster sweep (`20261212-185624`, [[slurm-cluster]]) has a **26%
higher IPC** geomean than the local fe8-l1i1 baseline, in both suites
(SPEC 1.581 → ×1.266, agentic 1.044 → ×1.258), with **about 45% fewer
memory-order violations** per kilo-instruction. The two differ in more
than one thing, so this is the size of the combined change, not the
effect of any one of them.

## What differs

| | local fe8-l1i1 (A) | cluster base (B) |
|---|---|---|
| sweeps | `20261127-1529-fe8-l1i1-trace` + `20261127-1529-spec4-fe8-l1i1-trace` (commit `ef8052fc14`) | `20261212-185624` on the cluster (commit `033bf7c772`) |
| gem5 | before the v26 merge | v26 ([[2026-12-09-v26-merge-check]]), V2 resync ([[2026-12-11-neoverse-v2-v26-resync]]) |
| L1D load-to-use | 6 cycles | 4 ([[2026-12-11-load-to-use-latency]]) |
| front end | `--front-end-width 8 --l1i-cycles 1` | the same, now the default |
| warm-up | 20M | 50M |
| detailed window | 1B agentic, 400M SPEC | the same |
| checkpoints | originals | v26-upgraded mirrors |

Nine of A's SPEC windows are shorter than 400M (765.roms_r 24.6M,
736.ocio_r and 749.fotonik3d_r about 125M, the others 200–290M); B's
are all 400M. Those nine compare different stretches of execution. In
A, 21 of the 26 SPEC runs were killed for going over the local sweep's
memory cap (4–6 GB, `failed` "out of memory", `progress.log`): twelve
after their window was complete, these nine during it (765.roms_r after
7 minutes). Nothing was killed in B.

## Method

The cluster runs are named `<name>@<cpt>`, the local ones by task only,
one checkpoint each. The **pairing** one-off kept the cluster run of the
checkpoint the local store holds (`/home/snapshots/gem5-ckpts`: 27
agentic, 26 SPEC) and renamed it to the bare task name, in both
`sweep.view.json` and `sweep_processes.csv`. A is the agentic and SPEC
fe8-l1i1 summaries joined. Then `sweep_compare.py A B`; all 53 pair.
Agentic values leave out the replay infra (the default).

## Results

Aggregates over checkpoints (`compare_geomean.csv`; IPC is a geomean,
the rest arithmetic means), B as a ratio of A:

| metric | SPEC A | SPEC B/A | agentic A | agentic B/A |
|---|---|---|---|---|
| IPC | 1.581 | 1.266 | 1.044 | 1.258 |
| memory-order violations PKI | 1.601 | 0.522 | 3.263 | 0.552 |
| branch MPKI | 2.50 | 0.921 | 4.85 | 0.937 |
| BTB-miss mispredicts PKI | 0.171 | 0.688 | 0.890 | 0.897 |
| L1I MPKI | 0.502 | 0.825 | 2.32 | 0.955 |
| ITLB MPKI | 3.34 | 1.021 | 27.4 | 0.849 |
| L1D MPKI | 25.8 | 0.924 | 15.0 | 1.015 |
| L2 MPKI | 7.17 | 1.004 | 7.79 | 1.021 |
| DTLB MPKI | 4.76 | 1.024 | 7.50 | 1.034 |

Read with care: the load-to-use change from 8 to 4 cycles gave SPEC +7% in a
10M check, so most of the 26% comes from the rest (v26 and the V2 resync,
the longer warm-up), not separated here. The fewer memory-order violations match what the shorter load-to-use
did in its own check (fewer loads issue ahead of an older store to the
same address). The fewer BTB-miss mispredicts
agree with the v26 BTB duplicate fix ([[btb]]).

## Checks and one-offs

- **pairing**: cluster `summary/sweep.view.json` and
  `sweep_processes.csv` filtered to the 53 local checkpoints and
  renamed; the local SPEC and agentic summaries concatenated (same
  view format, version 4, 113 metrics).
