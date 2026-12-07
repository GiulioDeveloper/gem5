---
type: experiment
status: open
updated: 2026-12-02
sources:
  - src/mem/cache/base.cc
  - src/mem/cache/base.hh
  - src/mem/cache/cache.cc
  - src/mem/cache/cache_blk.hh
  - analysis_scripts/tasktrace/window_view.py
  - analysis_scripts/tasktrace/window_view.html
  - runs/pf-effectiveness/
tags: [prefetcher, l1d, l2, data-prefetch, viewer, agentic, spec]
---

# L1D prefetch effectiveness over time

How much of the L1D's demand traffic the data prefetchers (stride + SMS,
[[neoverse-v2]]) serve, block by block (200K instructions), and how many
prefetched lines go to waste. Status: first run done 2026-12-01
(rubocop-13560, L2 prefetcher off, one 400M window): 35% of L1D demand
accesses hit a prefetched line, almost all of them SMS's; stride's
prefetches are mostly late; extra is under 1% of accesses. One window, one
task.

## Question

For every L1D demand access (load or store), was the line there because a
prefetch brought it in? Plotted per stats block as a stacked bar on the
window page ([[viewers]]), next to the schedule, to see when the
prefetchers help and when they waste lines. First step of a wider study
of the data prefetchers (L1D stride and SMS, L2 BOP): their value, accuracy
and timeliness.

## Definitions

Per stats block, over the L1D's demand accesses (`demandHits +
demandMisses`):

| part | counts | stat |
|---|---|---|
| **covered** | hits on a line a prefetch of the L1D brought in, *every* hit while the line stays | `l1d.demandHitsOnPrefetched::total` |
| **uncovered** | hits on a line a demand brought in, and misses | `demandHits + demandMisses - covered` |
| **extra** | prefetched lines evicted or invalidated without a demand hit | `l1d.prefetchesEvictedUnused::total` |

Covered + uncovered = 100%. Extra is a count of *lines*, put over the same
accesses and stacked on top, so the bar can pass 100%. Extra is counted
when the line leaves, which can be blocks after the prefetch was issued.

Also as separate metrics (group *Prefetch* on the window page): uncovered
split into hit and miss, and **late**: misses that joined a prefetch of the
L1D still in flight (`l1d.demandMshrHitsOnPrefetch::total`), part of
uncovered.

All three counters are per requester, so `::board.cache_hierarchy.l1dcaches.prefetcher.prefetchersN`
gives each prefetcher's share (N = 0 stride, 1 SMS); `::total` sums them.
They exist in every cache, so the same works for BOP at the L2.

## Setup

**Counters** (`BaseCache::CacheStats`, 2026-12-01, uncommitted):

- A block has a new flag, `filledByPrefetch`, set when a fill serves an
  MSHR a prefetch of this cache allocated (`from_pref` in
  `Cache::serviceMSHRTargets`, also in `NoncoherentCache`), including one
  a demand joined while it was in flight. Only invalidation clears it.
  gem5's own *prefetched* bit is cleared on the first hit, and is not set
  at all when a demand joined the prefetch, so it cannot count every hit.
- `demandHitsOnPrefetched[srcRequestorId]`: in `BaseCache::access`, on a
  demand hit (`pkt->isDemand()`) to a flagged block, next to
  `incHitCount`. The block's `srcRequestorId` is the requester of the fill,
  the prefetcher.
- `demandMshrHitsOnPrefetch[id]`: where a demand coalesces into an MSHR
  whose first target came from the prefetcher.
- `prefetchesEvictedUnused[srcRequestorId]`: in `invalidateBlock`, next to
  the prefetcher's `prefetchUnused()`, so it counts the same events as
  `pfUnused`. gem5's `MultiPrefetcher` passes each of those to every
  sub-prefetcher ([[#Decisions]]), so `pfUnused` cannot split them per
  prefetcher; the new counter can.

**Window page:** `window_view.py` gains the metrics (`pf_l1d_*`) and a
stack description (`pf_stacks`); `window_view.html` generalises the
top-down stacked panel to any stack, and draws the prefetch stack with a
dotted line at 100%. Runs without the counters show neither.

**Smoke:** `runs/pf-effectiveness/smoke.sh`: jq-2598, 2M + 10M, baseline
configuration, then two checks (`prefetchesEvictedUnused` equals
`prefetchers0.pfUnused`; covered is at least gem5's first-hit `pfUseful`)
and the window page.

## Results

### rubocop-13560, BOP off (2026-12-01)

`runs/pf-effectiveness/rubocop-nol2pf.sh`: `o3-window.sh` with 1 settle +
100M warm-up + 400M detailed, 200K blocks, `--disable-l2-prefetch`
(`config.ini`: L2 `prefetcher=Null`, L1D stride+SMS). 40 min wall time.
Output `runs/pf-effectiveness/rubocop-nol2pf/` (page
`analysis/window.html`, totals `check_counters.txt`); diff of the tree in
`src-rubocop-nol2pf.diff`.

**Counter checks pass:** `prefetchesEvictedUnused` = `pfUnused` (926,127);
covered hits (45.8M) ≥ gem5's first hits (0.99M).

Shares of the 131.0M L1D demand accesses, window value and spread over the
2000 blocks:

| part | window | p5 | median | p95 | max |
|---|---|---|---|---|---|
| covered | 35.0% | 11.2% | 34.4% | 67.6% | 86.0% |
| uncovered | 65.0% | 32.4% | 65.6% | 88.9% | 100% |
| of it: hit, not prefetched | 59.0% | 26.0% | 57.9% | 85.6% | 99.9% |
| of it: miss | 6.0% | 0.5% | 5.1% | 17.2% | 59.4% |
| late (part of miss) | 1.5% | 0.0% | 0.6% | 6.8% | 9.8% |
| extra (lines, per access) | 0.7% | 0.1% | 0.5% | 2.5% | 9.5% |

Per prefetcher (window totals):

| | issued | covered hits | late | evicted unused |
|---|---|---|---|---|
| stride (`prefetchers0`) | 1.65M | 3.9M | 1.11M | 0.11M |
| SMS (`prefetchers1`) | 1.94M | 41.9M | 0.83M | 0.81M |

IPC 0.929 (`run.log`, WFI included). The BOP-on baseline of the same
window, `runs/sweep/fetch-source/fdip-on-400M/agentic/rubocop-13560`
(older build, commit 619ab733cc), has 0.957: about 3% lower without BOP,
by `run.log` IPC ([[numcycles-excludes-wfi]] for why that IPC can mislead).

**Reading (interpretation, not verified):**
- SMS brings in the lines behind nearly all covered hits, and they are hit
  many times each: 45.8M covered hits come from at most 0.99M first hits
  plus the late lines. Covered therefore measures where the L1D's hits
  come from more than how many misses prefetching removed; a hot line
  prefetched once counts on every later hit. A no-prefetch run of the same
  window would say how many of these hits a demand fetch would have made
  anyway.
- Stride is mostly late: 1.11M demands joined one of its 1.65M prefetches
  in flight (counts of accesses, so an upper bound on its late lines).
- SMS wastes more: 0.81M of its 1.94M prefetches (42%) left unused,
  against 7% for stride. As a share of accesses it is still small (0.7%).

### rubocop-13560, L1D prefetchers off, BOP on (2026-12-01)

`runs/pf-effectiveness/rubocop-nol1dpf.sh`: same window,
`--disable-l1d-prefetch` (`config.ini`: L1D `prefetcher=Null`, L2 BOP
on). Compared with the baseline with everything on,
`runs/sweep/fetch-source/fdip-on-400M/agentic/rubocop-13560` (older build,
commit 619ab733cc; plain gem5 stats only). Window totals, IPC over
`numCycles` (WFI left out):

| configuration | IPC | L1D demand misses | of accesses | new misses | in flight | data AMAT (cycles) |
|---|---|---|---|---|---|---|
| all on (baseline) | 0.956 | 6.29M | 4.8% | 2.25M | 4.04M | 13.4 |
| L1D prefetchers off, BOP on | 0.898 | 11.46M | 8.8% | 3.99M | 7.47M | 18.6 |
| L1D prefetchers on, BOP off | 0.928 | 7.93M | 6.1% | 2.60M | 5.33M | 19.4 |

- **The L1D prefetchers remove 45% of the L1D's demand misses** with BOP on
  (11.46M to 6.29M, 3.9% of all accesses) and are worth +6.5% IPC.
- **BOP is worth +3.0% IPC** with the L1D prefetchers on; it changes the
  L1D misses less (7.93M to 6.29M) but data AMAT more (19.4 to 13.4).
- **Covered overstates the misses removed about ninefold** (rough: the two
  numbers come from different configurations): covered was 35% of
  accesses with BOP off, while the L1D prefetchers remove misses on about
  4% of accesses. Most hits on prefetched lines would have been hits
  anyway after one demand miss.
- Block-by-block comparison across runs is not meaningful: the block
  boundaries and the guest's schedule drift between configurations.

### BOP at the L2 (same run, 2026-12-01)

The window page also stacks the L2 (`pf_l2_*`, `PF_CACHES` in
`window_view.py`), over the L2's demand accesses: the L1s' requests,
including their prefetch misses, which gem5 sends as reads. In
`rubocop-nol1dpf` (BOP on, L1D prefetchers off), 7.60M L2 demand
accesses:

| part | window |
|---|---|
| covered (hit on a BOP line) | 15.3% |
| uncovered | 84.7% (hit 35.4%, miss 49.2%) |
| late (joined a BOP prefetch in flight, part of miss) | 15.3% |
| extra (BOP lines evicted unused) | 10.2% |

Checks pass: `prefetchesEvictedUnused` = BOP's `pfUnused` (774,076);
covered hits (1.165M) ≥ `pfUseful` (0.724M). BOP issued 2.67M prefetches;
29% left unused. Covered and late being equal over the window is a
coincidence: they differ in 1994 of 2000 blocks (correlation -0.19).
Nearly every L2 in-flight hit (1,165,407 of 1,165,416) joins a BOP
prefetch, as the L1s already merge their own requests to a line.

> [!conflict] Flagged blocks with a non-prefetcher source
> About 900 of the L2's covered hits (writebacks 754, the L1I
> prefetchers 105, the core 38) are on blocks with the prefetch flag whose
> `srcRequestorId` is not BOP. Some path keeps the flag while the block's
> source changes; not found yet. 0.08% of the total, so `::total` is
> usable, but per-requester values for those requesters are not.

### SPEC 710.omnetpp_r, everything on (2026-12-02)

`runs/pf-effectiveness/omnetpp-allon.sh`: `spec-window.sh`, 1 settle + 20M
warm-up + 400M detailed (the SPEC 400M sweep window), 200K blocks, default
prefetchers (L1D stride+SMS, L2 BOP, FDP). Chosen because omnetpp is
memory-bound (perfect L1D +72%, [[2026-11-12-spec-400m-sweeps]]) yet ran
10.8% faster with every prefetcher off
([[2026-11-13-no-prefetch-cache-hierarchy]], another configuration).
The shared `fs_ckpts/spec26/restore_resources` is not writable for this
user and gem5 locks the kernel file there, so the run restores through a
symlink mirror, `runs/pf-effectiveness/ckpts-mirror/` (`CKPTS`).
IPC 0.949 (`run.log`). Checks pass (`prefetchesEvictedUnused` =
`pfUnused` = 28,616,346).

| | L1D (202.3M accesses) | L2 (65.8M accesses) |
|---|---|---|
| covered | 16.4% (p5 11.9%, median 13.4%, p95 50.9%) | 13.3% |
| uncovered: hit | 59.5% | 84.4% |
| uncovered: miss | 24.0% | 2.3% |
| late (part of miss) | 0.6% | 0.25% |
| extra | **14.1%** | 0.6% |

Per prefetcher (window totals):

| | issued | covered hits | late | evicted unused |
|---|---|---|---|---|
| stride | 0.42M | 0.35M | 0.04M | 0.14M |
| SMS | 34.4M | 32.9M | 1.17M | **28.5M (83%)** |
| BOP (L2) | 0.82M | 8.75M | 0.17M | 0.40M (49%) |

**Reading (interpretation, not verified):**
- SMS floods the L1D: 34.4M prefetches in 400M instructions (86 per
  1000), 83% evicted unused, which is extra 14% of accesses against 0.7%
  in rubocop. That waste is a likely reason omnetpp ran faster without
  prefetchers: unused lines push out useful ones and take L1D MSHRs and L2
  bandwidth. Not tested here; a run with SMS off would test it.
- The L1D misses 24% of its demand accesses even so; the L2 serves almost
  all of them (L2 hit rate about 98%).
- The L2's demand accesses include the L1D's prefetch misses (sent as
  reads), most of them SMS's, so the L2 stack is largely BOP covering SMS
  prefetches.
- Covered at the L1D is bimodal over time: a median block near 13%, a
  tail of blocks near 50% (p95 50.9%).

## Conclusions

None yet.

## Decisions

- **Every hit counts as covered** (2026-12-01, the user's definition): a
  hit on a prefetched line is covered for as long as the line stays, not
  only its first hit, so covered answers "how much of the L1D's hit rate
  comes from prefetching". The usual coverage metric (misses removed, over
  the misses without prefetching) counts each line once; it can be computed
  from a no-prefetch run, not from this stack.
- **Misses that catch a prefetch in flight are uncovered**, shown apart as
  *late*. The line is still counted as prefetched for its later hits.
- **New counters in the cache, not the prefetcher**: the cache sees every
  hit and eviction and knows which requester filled the block; the
  prefetcher's `pfUseful` and `pfUnused` count first hits only, and
  `pfUnused` is wrong per sub-prefetcher under `MultiPrefetcher`.

## Open

- omnetpp with SMS off (`--l1d-prefetchers stride`) and with every
  prefetcher off on this build, to test whether SMS's waste explains its
  no-prefetch speed-up.
- The smoke (`smoke.sh`) was never run; the rubocop and omnetpp runs have
  passed the same checks instead.
- Split the stack per prefetcher (stride, SMS) on the page.
- Find the path that leaves the prefetch flag on L2 blocks from writebacks ([[#BOP at the L2 (same run, 2026-12-01)]]).
- Add the `pf_l1d_*` metrics to `docs/tools/metric_definitions.py` and the
  sweep summary.
