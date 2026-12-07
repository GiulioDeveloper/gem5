---
type: experiment
status: open
updated: 2026-12-07
sources:
  - configs/garfield/arm/cache_hierarchy.py
  - configs/garfield/arm/sim_opts.py
  - src/mem/cache/prefetch/
  - runs/sweep/l2-prefetchers/
tags: [prefetcher, l2, data-prefetch, agentic]
---

# L2 prefetcher study

**Question:** which L2 data prefetcher from the recent literature serves
the agentic windows best, and why? For each one: IPC, the L2 demand
misses it removes, its accuracy, how late it is, and the lines and memory
traffic it wastes. Measured against no L2 prefetcher and against the
baseline BOP ([[neoverse-v2]]).

**Status:** planned 2026-12-07 on branch `prefetchers-study`. The
prefetchers are implemented on the branch one at a time. Pythia is in
(rahulbera/gem5#2); a first check on rubocop-13560 is running. The two
reference configurations (no L2 prefetcher, BOP) can run now.

## Prefetchers

| name | family | in gem5 | status |
|---|---|---|---|
| none | – | `--disable-l2-prefetch` | ready |
| BOP (baseline) | offset | `BOPPrefetcher` | ready |
| SPP + PPF | delta signature + perceptron filter | SPP only (`SignaturePathPrefetcher`) | to do: PPF on top of SPP |
| Bingo | spatial footprint | no | to do |
| MLOP | multi-lookahead offset | no | to do |
| Pythia | reinforcement learning | `PythiaPrefetcher` ([[pythia-prefetcher]], rahulbera/gem5#2) | ready |
| Triage | temporal, metadata in the LLC | no | to do |
| Triangel | temporal, metadata in the LLC | no | to do |
| Prism | – | no | to do |

## Setup

- Each prefetcher replaces BOP at the L2 (`--l2-prefetchers <name>`,
  `L2_PREFETCHERS` in `cache_hierarchy.py`); FDP, the L1I next-line
  prefetcher and the L1D stride+SMS stack stay as in the baseline.
- 27 agentic tasks, 1 settle + 100M warm-up + 400M detailed, 200K blocks:
  the windows of [[2026-11-11-l2-pythia]].
- Launcher: `runs/sweep/l2-prefetchers/launch.sh`, one smart sweep per
  configuration (`CONFIGS="none bop"`, `SMOKE=1` for jq-2598 at 2M + 10M,
  `ONLY=<task>` for one task, which a later full sweep then skips).
  `<name>-nol1dpf` configurations also turn the L1D prefetchers off, so the
  L2's prefetch stack shows the L2 prefetcher alone.
  A configuration is added to its `STACK` table when its prefetcher lands.
- The reference configurations run on this build, not reused from
  `fetch-source/fdip-on-400M`, so every configuration has the
  per-prefetcher cache counters of [[2026-12-01-l1d-prefetch-effectiveness]].

### Metrics (at the L2)

| metric | from |
|---|---|
| IPC | sweep comparison (WFI left out, [[numcycles-excludes-wfi]]) |
| L2 demand MPKI, misses removed against none | `l2caches.demandMisses` |
| accuracy | `pfUseful / pfIssued` of the prefetcher |
| covered, late, extra | `demandHitsOnPrefetched`, `demandMshrHitsOnPrefetch`, `prefetchesEvictedUnused` |
| memory traffic | DRAM read bytes per kilo-instruction |

## Results

None yet. Running (2026-12-07): `pythia-nol1dpf` on rubocop-13560,
`runs/sweep/l2-prefetchers/pythia-nol1dpf/`, the setup of the BOP run in
[[2026-12-01-l1d-prefetch-effectiveness]] (L1D prefetchers off) with
Pythia in place of BOP.

## Conclusions

None yet.

## Decisions

- **Prefetchers to study** (2026-12-07, the user): SPP + PPF, Bingo, MLOP,
  Pythia (the user's PR), Triage, Triangel, Prism; implemented on the
  branch over time.
- **Workloads** (2026-12-07, the user): the 27 agentic tasks, 400M
  windows, as in [[2026-11-11-l2-pythia]].
- **Each prefetcher alone at the L2**, replacing BOP, so its numbers are
  its own; stacking with BOP can follow for the best ones.
- **Pythia is the version of rahulbera/gem5#2** (2026-12-07, the user),
  not the earlier port of [[2026-11-11-l2-pythia]]; the port is dropped,
  with its `pythia-dpc4` option.

## Open

- Triage and Triangel keep their metadata in a partition of the
  last-level cache. Our L2 is private and the shared L3 is optional
  (`--enable-l3`): decide where their metadata lives and what it costs.
- Prism: settle the reference (paper, version) before implementing.
- An analysis script for the metrics table, once the reference runs exist.
