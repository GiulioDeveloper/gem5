---
type: concept
status: current
updated: 2026-12-09
sources:
  - "[[legacy-log/garfield/infinite-btb]]"
  - "[[legacy-log/research-log/agentic/2026-10-16-infinite-btb]]"
  - src/cpu/pred/simple_btb.cc
  - "upstream gem5 #3044 (commit 0691bd766f)"
tags: [btb, front-end, branch-prediction]
---

# The BTB in this core

**Baseline:** `NeoverseV2_BTB`, a `SimpleBTB` of 12K entries, 6-way, 18-bit
tags, LRU (`configs/garfield/arm/neoverse_v2.py`). In the
[[decoupled-front-end]] it both detects branches and supplies targets, so
its misses are expensive. Agentic windows have 1.13 BTB-miss mispredicts per
1000 instructions against 0.005 for SPEC ([[2026-10-14-baseline-sweep]]),
and removing capacity and aliasing misses is worth about +3% IPC
([[btb-tlb-limits]]).

## Facts about gem5's BTB that matter

- **Entries are installed only for taken branches** (`updateBTB`, at commit
  or at squash). A never-taken conditional branch stays out, and BAC falls
  through it, which is correct.
- **No process separation.** `tid` in `SimpleBTB`'s key is the SMT slot
  (always 0), not a process; all address spaces share and alias entries.
  The [[infinite-btb-model]] keys by ASID.
- **Branches to PC+4** (kernel Spectre-BHB loop `b`, some `br`) are never
  inserted: falling through is the right target.
- **Wrong-path inserts:** with `updateBTBAtSquash=True` a branch that
  resolves taken on a wrong path is inserted too (31% of the inserts in one
  2M-instruction gin window).
- **`SimpleBTB` evictions** were never counted upstream. Fixed on this fork
  (`simple_btb.cc`): the check must look at the set *before*
  `AssociativeCache::findVictim`, which invalidates the victim it returns. A
  short gin window evicts on about 28% of BTB updates. Runs before
  2026-10-16 read 0 evictions.
- **Duplicate entries (fixed by the v26 merge).** Until 2026-12-09
  `SimpleBTB::update` allocated a victim even when the branch sat in
  another way, so a target update could leave a duplicate and push out
  another branch. We had left it, as fixing it alters baseline results.
  Upstream gem5 fixed it (#3044, "Incorrect eviction in SimpleBTB"; its
  author saw over 30% more misses on some benchmarks), and the merge of
  upstream `rbdev` (gem5 v26) brings the fix in: an update now refreshes
  the entry that holds the branch and allocates only on a miss.

> [!conflict] BTB results before 2026-12-09 used the duplicating BTB
> Every BTB number on this wiki until the v26 merge, including the
> baseline figures above, the [[btb-tlb-limits]] gains and the
> [[btb-miss-trace]] results, was measured with duplicate entries. With
> the fix the same 12K entries hold more distinct branches, so BTB misses
> should fall and the gain from an unbounded BTB should shrink. On one
> 10M gin-2121 window it cut evictions by 37–43% and BTB-miss
> mispredicts by 14–17%, and the infinite BTB+TLB gain from +12.7% to
> +10.7% ([[2026-12-09-v26-merge-check]]); the suite is not rerun.

## Measuring BTB misses

Use **`branchPred.mispredictDueToBTBMiss_0`** (the sweep's
`btb_mispred_pki`, `trace_analysis.py`'s `btb_mpki`): mispredicts caused by
a missed taken branch. In decoupled mode `btb.misses` is 0
([[btb-miss-stat-zero-decoupled]]). Also useful: `branchPred.BTBMispredicted`
(taken branches that missed, at update), and `bac.noHistByType` (every
fetched branch without a prediction, wrong path and repeats included; its
unconditional types are the costly misses).

To see the misses one by one, use the [[btb-miss-trace]]
(`--btb-miss-trace`): every committed taken branch without a BTB entry,
with its commit tick (matched exactly to the [[pc-trace]]) and whether the
BTB never had it or evicted it, and when and by which branch.
`btb_miss_origin.py` classifies the misses by where the branch was taken
before (this thread, its previous slice, other threads, never).
