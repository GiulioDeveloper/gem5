---
type: entity
status: current
updated: 2026-12-07
sources:
  - src/mem/cache/prefetch/mlop.hh
  - src/mem/cache/prefetch/mlop.cc
  - src/mem/cache/prefetch/Prefetcher.py
  - "https://github.com/CMU-SAFARI/Pythia (prefetcher/mlop.cc, inc/mlop.h, config/mlop.ini, commit 2626efe006)"
tags: [prefetcher, l2, offset, mlop]
---

# MLOP prefetcher (`MLOPPrefetcher`)

The Multi-Lookahead Offset Prefetcher (Shakerinava, Bakhshalipour,
Lotfi-Kamran, Sarbazi-Azad, DPC3 2019). It is an offset prefetcher like
BOP, the baseline of [[neoverse-v2]], but it selects offsets for several
lookahead levels instead of one best offset, so it can prefetch both near
and far. Selected with `--l2-prefetchers mlop`; one of the prefetchers of
[[2026-12-07-l2-prefetcher-study]].

Ported from the authors' DPC3 code as shipped in CMU-SAFARI/Pythia
(commit `2626efe006`), with that repository's L2 configuration
(`config/mlop.ini`).

## How it works

- **Access Map Table** (16,384 zones, 16 ways, LRU). A zone is a 4 KB
  page. Each block of a zone is *not seen*, *accessed* or *prefetched*, and
  the zone keeps the offsets of its last 15 accesses. A block evicted from
  the L2 goes back to *not seen*, and a zone with no block left is freed.
- **Scoring.** A trigger access is a miss, or the first demand hit on a
  prefetched block. On a trigger to offset `o` of a zone, every accessed
  block `i` of the zone gives offset `o − i` a point at level 0. Then the
  latest access of the zone is hidden and the zone is scored again, giving
  level 1, and so on up to level 15. An offset that scores at level `d`
  would have covered the access had it been issued `d` accesses earlier.
- **Rounds.** Every 500 trigger updates, from level 15 down to level 0,
  each level keeps its best-scoring offsets (all those tied at the
  maximum) that a farther level has not already kept:
  - best score ≥ 75% of the round (375): prefetch into the L2;
  - 30% to 75%: prefetch into the next level (the L3), when it is on;
  - below 30%: none.
  The scores then reset.
- **Prefetching.** On every load (hits included), each L2 offset
  prefetches its block in the zone, unless the block is outside the page,
  already accessed, or already prefetched. Prefetched blocks are marked.
- Only loads are observed. Reads for ownership, page-table walks and
  upper-level prefetches are ignored, as in the authors' code, which
  acts on loads only.

## Differences from the authors' code

- **Next-level fills need the L3.** With it they pass through the L2
  into the L3 ([[2026-12-07-l2-prefetcher-study#Next-level prefetches]];
  `issuedNextLevel`). A block prefetched into the L3 may later be
  prefetched into the L2, not the reverse, as in the authors' code.
  Without the L3 these offsets are selected, so a nearer level cannot
  pick them, but not issued. Most selected offsets are of this kind
  (smoke).
- **No throttling on full queues.** The authors skip a prefetch when the
  prefetch queue is full or the MSHRs are nearly full. Here gem5's queue
  drops its oldest entry instead (`pfRemovedFull`).
- **Exact zone tags.** The authors key the table with a folded hash of
  the zone number, which can alias. Here the set index is that fold, and
  the tag is the full zone number.
- **Table size.** The authors size the table at 32 zones per 64 cache
  blocks of the cache they serve: 2,048 for ChampSim's 256 KB L2. Here
  that rule gives 16,384 for our 2 MB L2 (`access_map_table_entries`).
- Like Pythia and SPP + PPF, `cache_snoop` is off: a prefetch to a block
  already in the L2 counts in `pfIssued` and is then dropped by the cache.

## Stats (`l2caches.prefetcher.prefetchers.*`)

`triggers`, `repeatedTriggers` (a trigger to a block already accessed,
not scored), `rounds`, `levelsSelected` (per level, the rounds in which it
kept offsets), `offsetsSelected`, `offsetsNextLevel`, `issuedNextLevel`, `skippedAccessed`,
`skippedPrefetched`, `outsideZone`, `ignoredAccesses`, plus the queued
prefetcher's (`pfIssued`, `pfUseful`, ...).

## Checks and one-offs

- **smoke**: jq-2598, 2M + 10M, L1D prefetchers off. Clean; 4.9K issued,
  41% useful; over 35 rounds, 29 offsets kept for the L2, 244 for the next level.
