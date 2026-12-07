---
type: entity
status: current
updated: 2026-12-07
sources:
  - src/mem/cache/prefetch/pythia.hh
  - src/mem/cache/prefetch/pythia.cc
  - src/mem/cache/prefetch/Prefetcher.py
  - configs/garfield/arm/cache_hierarchy.py
  - runs/sweep/l2-pythia/
tags: [prefetcher, l2, reinforcement-learning]
---

# Pythia prefetcher (`PythiaPrefetcher`)

A gem5 port of Pythia (Bera et al., MICRO 2021), the reinforcement-learning
data prefetcher, written from the authors' DPC4 ChampSim module
(`CMU-SAFARI/ChampSim`, `prefetcher/pythia`, local copy in
`/home/ademiri/ChampSim`). It is a `QueuedPrefetcher`; its defaults are the
DPC4 configuration. Selected with `--l2-prefetchers` ([[neoverse-v2]]);
used in [[2026-12-07-l2-prefetcher-study]].

Since 2026-12-07 the code is the version of rahulbera/gem5#2 (commit
`9195045ba5`), which follows the ChampSim module more closely. The
earlier port, with which [[2026-11-11-l2-pythia]] ran, is described under
[[#Earlier port (2026-11-11 to 2026-12-07)]].

## What it does

On every observed access (data reads, hits and misses):

1. **Reward.** If the block is in the 256-entry FIFO tracker of earlier
   actions, that action is rewarded: +20 if its prefetch had already
   filled, +12 if not.
2. **State.** A 64-entry LRU page table keeps the last block offset and
   delta of each page. The state is the PC and the last delta on the page.
3. **Action.** A SARSA agent picks one of 15 block deltas (`1, 3, 4, 5, 10,
   11, 12, 22, 23, 30, 32, -1, -3, -6`, or 0 for no prefetch), at random
   with probability 0.0018. The score of an action is the larger of two
   tile-coded Q-tables (PC; PC with delta), each 3 tilings of 128 tiles.
4. **Degree.** A delta that keeps being prefetched on the page gets degree
   2, 4, then 6. Only the first block is tracked.
5. **Penalties.** A delta that leaves the page: -12. No prefetch: -4. A
   prefetch that leaves the tracker undemanded: -8.
6. **Training.** When an action leaves the tracker, the Q-tables are
   updated with it and the one that left before it.

## Differences from the ChampSim module

- **No memory-bandwidth signal.** ChampSim's `get_dram_bw()` (a 16-level
  DRAM utilisation bucket) has no gem5 counterpart. The port always takes
  the low-bandwidth path, so the separate high-bandwidth rewards (an
  incorrect prefetch costs -14 instead of -8) are not modelled.
- **Only the two shipped features** (PC and PC+delta) exist, not the 20
  the module can select from.
- **Accesses with no PC** reward earlier prefetches but neither train nor
  trigger one; counted in `accessesWithoutPC`.

As in the module, which acts on loads and prefetches only:

- **Reads for ownership and page-table walks are ignored**
  (`ignoredAccesses`): they neither reward nor train.
- **Prefetches from an upper level are observed with a PC of 0**, tagged
  with a PC or not, since ChampSim's prefetch requests carry none
  (`upperLevelPrefetches`). They are recognised by their request's task ID
  (`context_switch_task_id::Prefetcher`).
- **Any fill of a tracked block** marks its action as filled, a demand's
  or another prefetcher's included, and an action whose block is already
  present is rewarded when the block is accessed.
- **Queueing is gem5's**: a 32-entry queue, squashed on a demand for the
  same block, issued only when the cache has no demand miss to send.
  ChampSim pushes into a 16-entry queue.
- The tables are not checkpointed: every restore starts untrained.

## Required settings (set on the class)

- `prefetch_on_access = True`: the timely reward comes from a demand that
  *hits* the prefetched block, so hits must be observed.
- `on_inst = False`, `on_write = False`.

Addresses are physical and prefetches never leave the page, so no MMU is
needed.

## Stats (`l2caches.prefetcher.prefetchers<N>.*` under a `MultiPrefetcher`)

`actionsChosen::{p1,…,n6,none}`, `actionsExplored`, `alreadyTracked`,
`extraDegreePrefetches`, `outcomes::{noPrefetch, incorrect,
correctUntimely, correctTimely, outOfPage}`, `trainings`,
`pageTableMisses`, `accessesWithoutPC`, `ignoredAccesses`,
`upperLevelPrefetches`, plus the usual queued-prefetcher
stats (`pfIssued`, `pfUseful`, `accuracy`, …).

## Earlier port (2026-11-11 to 2026-12-07)

The first port, written on this fork and never committed, differed from
the current code as below. Its tree diffs are kept with the runs,
`runs/sweep/l2-pythia/src*.diff`.

- It observed reads for ownership like loads, and upper-level prefetches
  with their PC when tagged.
- A **reward fix** (2026-11-19), on by default: `skip_present` sent no
  prefetch for a block already in the cache or an MSHR and gave it
  `reward_already_present` (-4); `own_fills_only` counted only Pythia's own
  fills as filled. `--l2-prefetchers pythia-dpc4` turned both off. It
  raised Pythia's accuracy from about 9% to 35% next to BOP, but its IPC
  gain fell from +2.0% to +1.3% ([[2026-11-11-l2-pythia#Reward fix]]).
- The current code has neither switch; its rewards are the module's, as
  `pythia-dpc4` had them.

## Pitfalls met while building the earlier port

**A fill does not say it was a prefetch.** On a miss the cache sends a new
packet with a plain read command (`Cache::createMissPacket`) that shares the
original request. The fill seen by `notifyFill` is that packet's response,
so `pkt->cmd.isHWPrefetch()` is false even for a prefetch's fill; the
request's `requestorId` still identifies the prefetcher. The first version
of `own_fills_only` tested the command and recorded no timely reward at all.
The current code does not look at who filled the block.

> [!conflict] BOP's fill test
> gem5's `BOP::notifyFill` (`src/mem/cache/prefetch/bop.cc`) keeps a fill
> only if `pkt->cmd.isHWPrefetch()`. By the above, at a cache that forwards
> its prefetch misses this may never hold, so BOP's right-way RR inserts
> would never happen. Not verified; BOP is the baseline, so it is left
> unchanged.

`Random::random<uint32_t>(0, UINT32_MAX)` is a modulo by zero (the range
`max - min + 1` wraps), which the compiler turns into an illegal
instruction. Draw a wider type.
