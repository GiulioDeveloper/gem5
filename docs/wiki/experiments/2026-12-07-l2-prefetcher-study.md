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
(rahulbera/gem5#2); a first check on rubocop-13560 is done. SPP + PPF is
in (2026-12-07), with its rubocop-13560 check done. MLOP is in
(2026-12-07). The two
reference configurations (no L2 prefetcher, BOP) can run now.

## Prefetchers

| name | family | in gem5 | status |
|---|---|---|---|
| none | – | `--disable-l2-prefetch` | ready |
| BOP (baseline) | offset | `BOPPrefetcher` | ready |
| SPP + PPF ([[spp-ppf]]) | delta signature + perceptron filter | `SignaturePathPPFPrefetcher` (SPPv2 + the authors' DPC3 filter) | ready |
| Bingo | spatial footprint | no | to do |
| MLOP ([[mlop-prefetcher]]) | multi-lookahead offset | `MLOPPrefetcher` (the authors' DPC3 code) | ready |
| Pythia | reinforcement learning | `PythiaPrefetcher` ([[pythia-prefetcher]], rahulbera/gem5#2) | ready |
| Triage | temporal, metadata in the LLC | no | to do |
| Triangel | temporal, metadata in the LLC | no | to do |
| Prism | – | no | to do |

## Setup

- Each prefetcher replaces BOP at the L2 (`--l2-prefetchers <name>`,
  `L2_PREFETCHERS` in `cache_hierarchy.py`); FDP, the L1I next-line
  prefetcher and the L1D stride+SMS stack stay as in the baseline.
- **The shared L3 is on** (`--enable-l3`, the default 36 MiB, 18 ways)
  for every configuration since 2026-12-07. With it, SPP + PPF and MLOP
  also prefetch into the L3: their next-level prefetches pass through
  the L2 without allocating (see [[#Next-level prefetches]]). The first
  rubocop checks below ran without the L3.
- 27 agentic tasks, 1 settle + 100M warm-up + 400M detailed, 200K blocks:
  the windows of [[2026-11-11-l2-pythia]].
- Launcher: `runs/sweep/l2-prefetchers/launch.sh`, one smart sweep per
  configuration, into `runs/sweep/l2-prefetchers/l3/<config>` (`L3=0`
  for the earlier layout without the L3, `runs/sweep/l2-prefetchers/<config>`) (`CONFIGS="none bop"`, `SMOKE=1` for jq-2598 at 2M + 10M,
  `ONLY=<task>` for one task, which a later full sweep then skips).
  `<name>-nol1dpf` configurations also turn the L1D prefetchers off, so the
  L2's prefetch stack shows the L2 prefetcher alone.
  A configuration is added to its `STACK` table when its prefetcher lands.
- The reference configurations run on this build, not reused from
  `fetch-source/fdip-on-400M`, so every configuration has the
  per-prefetcher cache counters of [[2026-12-01-l1d-prefetch-effectiveness]].

### Next-level prefetches

PPF and MLOP send part of their prefetches to the last-level cache, not
the L2. A gem5 queued prefetcher fills only its own cache, so the
L2 prefetcher gets a second path (`next_level_fills` on
`QueuedPrefetcher`, set by the config for `spp-ppf` and `mlop` when the
L3 is on):

- The prefetcher returns those addresses in a second list
  (`calculatePrefetchByLevel`). They are issued under a requestor ID of
  their own, `<prefetcher>.nextLevel`.
- The L2 allocates their MSHR without allocating the line on fill
  (`BaseCache::allocateMissBuffer`, `keep_line`). The data passes through
  the L2's temporary block, and the mostly-inclusive L3 keeps it. A
  demand that merges into such an MSHR makes the L2 keep the line, as for
  any MSHR.
- The temporary block is not marked prefetched, so these lines never
  count in the L2's covered, late or extra. The prefetchers ignore its
  eviction.
- They count in `pfIssued`; `pfIssuedNextLevel` gives their share, and
  the L2's `HardPFReq.mshrMisses::…nextLevel` the ones sent. Their use is
  not measured at the L3 yet: the L3 sees them as ordinary reads.

**l3 smoke** check: L2 replacements with next-level prefetches stay near
the L2's own misses plus its own prefetches, not the next-level ones.

> [!conflict] No prefetched L2 lines in the first L3 runs
> The first version of this path tested `mshr->allocOnFill()` in
> `Cache::serviceMSHRTargets` to tell next-level fills apart. By then
> `extractServiceableTargets` has emptied the MSHR and cleared that flag,
> so no prefetch marked its L2 line prefetched: covered, extra and
> `pfUseful` were 0, and prefetchers that train on hits to prefetched
> lines (BOP, MLOP, PPF) were changed too. The first L3 BOP run on
> rubocop (IPC 1.121) was invalid and was discarded. The check is now
> `blk != tempBlock` (**l3 fix smoke**). The runs without the L3 predate
> the change and are not affected. Found and fixed 2026-12-07.

### Metrics (at the L2)

| metric | from |
|---|---|
| IPC | sweep comparison (WFI left out, [[numcycles-excludes-wfi]]) |
| L2 demand MPKI, misses removed against none | `l2caches.demandMisses` |
| accuracy | `pfUseful / pfIssued` of the prefetcher |
| covered, late, extra | `demandHitsOnPrefetched`, `demandMshrHitsOnPrefetch`, `prefetchesEvictedUnused` |
| memory traffic | DRAM read bytes per kilo-instruction |

## Results

### Pythia check on rubocop-13560, L1D prefetchers off (2026-12-07)

`pythia-nol1dpf` (`runs/sweep/l2-prefetchers/pythia-nol1dpf/`, page
`agentic/rubocop-13560/analysis/window.html`) against the BOP run of
[[2026-12-01-l1d-prefetch-effectiveness]] with the same setup
(`runs/pf-effectiveness/rubocop-nol1dpf`, built 2026-12-01). One window,
one task. Window totals summed over the stats blocks; covered, late and
extra as shares of L2 demand accesses; IPC as committed instructions over
`numCycles`:

| L2 prefetcher | IPC | L2 MPKI | covered | late | extra | `pfIssued` | sent to memory | `pfUseful` |
|---|---|---|---|---|---|---|---|---|
| BOP | 0.910 | 9.24 | 15.3% | 15.3% | 10.2% | 2.67M | 2.67M | 0.72M (27% of sent) |
| Pythia | 0.912 | 9.47 | 12.8% | 4.7% | 5.2% | 2.03M | 1.13M | 0.40M (35% of sent) |

**Redundant prefetches** (to a block already in the L2 or in an MSHR) are
counted differently in the two runs:

- **BOP** has `cache_snoop = True`: the prefetcher checks the cache when it
  queues a prefetch and drops a redundant one there (`pfInCache`, 0.18M),
  before `pfIssued`. Its `pfIssued` is what it sends.
- **Pythia** keeps the default `cache_snoop = False`: redundant prefetches
  are queued, counted in `pfIssued` when the cache takes them, and then
  dropped by the cache (`pfHitInCache` 0.54M, `pfHitInMSHR` 0.36M; gem5's
  derived `pfLate` adds these up, though nothing is late). 44% of Pythia's
  `pfIssued` never reaches memory. A dropped prefetch fills nothing, so
  it is neither covered, late nor extra.
- **Pythia's own reward** does not see the drop. The action stays in the
  tracker; a later demand to a block that was already present finds no
  fill and is rewarded `correctUntimely` (+12). This may be why its
  `outcomes` show more untimely than timely (0.39M against 0.21M) while
  the cache counts it late on only 4.7% of demands. A block that was in
  an MSHR is filled by the demand's miss, which marks the action filled,
  so a later demand rewards it `correctTimely`.

**Reading (one window, not verified):** the same IPC either way. Pythia
sends to memory less than half of what BOP does (1.13M against 2.67M);
of what it sends, more is used (35% against 27%). It wastes half as many
lines (extra 5.2% against 10.2%) and is far less often late (4.7% against
15.3%). It covers a little less, and L2 misses are about 2.5% higher.

> [!conflict] Pythia `pfIssued`, first reading
> The first version of this table gave Pythia 4.06M issued and 10%
> useful. That sum counted `pfIssued` twice: once at the `MultiPrefetcher`
> wrapper the L2 uses for `--l2-prefetchers` (`multi.cc`) and once at
> Pythia under it. BOP's run predates the wrapper and was not affected.
> Fixed 2026-12-07.

> [!conflict] BOP IPC
> [[2026-12-01-l1d-prefetch-effectiveness]] gives 0.898 for the BOP run;
> the sum here gives 0.910. The 0.898 is `run.log`'s region IPC (0.899),
> over all cycles. The sum divides by `numCycles`, which leaves out WFI
> ([[numcycles-excludes-wfi]]). All three runs below differ by the same
> 1.2% between the two, so this is likely the cause; not verified.

### SPP + PPF check on rubocop-13560, L1D prefetchers off (2026-12-07)

`spp-ppf-nol1dpf`, same setup and same sums as above (no L3). `sent` is
the prefetches that left the L2 (its `HardPFReq` MSHR misses).

| L2 prefetcher | IPC (sum) | IPC (`run.log`) | L2 MPKI | covered | late | extra | `pfIssued` | sent | `pfUseful` (of sent) |
|---|---|---|---|---|---|---|---|---|---|
| BOP | 0.910 | 0.899 | 9.24 | 15.3% | 15.3% | 10.2% | 2.67M | 2.67M | 0.72M (27%) |
| Pythia | 0.912 | 0.901 | 9.47 | 12.8% | 4.7% | 5.2% | 2.03M | 1.13M | 0.40M (35%) |
| SPP + PPF | 0.955 | 0.944 | 9.16 | 12.1% | 15.9% | 2.7% | 2.47M | 2.17M | 0.70M (32%) |

**Reading (one window, not verified):**
- SPP + PPF is 5% faster than BOP and Pythia. Its L2 MPKI is about BOP's,
  and it is as often late. It wastes a quarter of BOP's lines.
- **The perceptron barely filtered.** 99.5% of its 24.9M candidates scored
  above `τ_hi`; 67K were rejected and 51K fell in the next-level band.
  The weights start at 0, already above `τ_hi`, and training went mostly
  up: 1.9M prefetches demanded against 0.26M evicted unused.
- **What the prefetcher did instead.** The lookahead was deep (mean depth
  2.95; 30% of accesses reach depth 4 or more). The Prefetch Table
  dropped 18.3M candidates as already prefetched or demanded.
- **Not yet explained:** why the IPC gain is so much larger than the MPKI
  change. Less pollution, less DRAM traffic, or covering the costlier
  misses are possible; DRAM traffic and L1D miss latency would tell.

### Five-way check on rubocop-13560 with the L3, L1D prefetchers off (2026-12-07)

`runs/sweep/l2-prefetchers/l3/<config>-nol1dpf`, 400M, `--enable-l3`
(36 MiB), on the build with the prefetched-line fix (see the conflict
under [[#Next-level prefetches]]). Same sums as above. `sent` counts every
prefetch that left the L2, the next-level ones included; for MLOP,
useful of the 0.34M sent into the L2 is 47%.

| L2 prefetcher | IPC (sum) | IPC (`run.log`) | vs none | L2 MPKI | covered | late | extra | `pfIssued` | sent | next level sent | `pfUseful` (of sent) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | — | 1.132 | — | 10.79 | — | — | — | — | — | — | — |
| BOP | 1.175 | 1.160 | +2.5% | 7.58 | 23.6% | 3.5% | 10.1% | 2.53M | 2.53M | — | 1.44M (57%) |
| Pythia | 1.191 | 1.176 | +3.9% | 9.85 | 13.5% | 3.6% | 5.3% | 2.02M | 1.19M | — | 0.47M (40%) |
| SPP + PPF | 1.204 | 1.187 | +4.9% | 7.19 | 22.2% | 3.6% | 2.6% | 2.38M | 2.09M | 0.03M | 1.55M (74%) |
| MLOP | 1.166 | 1.151 | +1.7% | 10.66 | 2.4% | 1.6% | 1.3% | 1.14M | 1.02M | 0.68M | 0.16M (16%) |

**Reading (one window, not verified):**
- The L3 alone lifts IPC from 0.899-0.944 (any prefetcher, no L3) to
  1.13-1.19; the prefetchers add 2-5% on top, against 0-5% between them
  without it. The ranking holds: SPP + PPF, then Pythia, then BOP.
- With the L3, prefetches are far less often late (about 3.5% against
  15% without it) and a larger share is used (BOP 57% against 27%).
- **SPP + PPF** has the lowest L2 MPKI and wastes the least. It sends
  almost nothing to the L3: its next-level band is nearly empty, as
  without the L3.
- **MLOP** rarely reaches its L2 threshold (75% of a round): two thirds of
  what it sends goes to the L3, and it covers 2.4% of L2 accesses. It is
  the weakest here, close to no prefetching.
- **Pythia** again has a higher IPC than BOP with a higher L2 MPKI; not
  explained (as for SPP + PPF without the L3).
- L3 demand counts are not comparable across configurations: the L3 sees
  the L2's prefetches as ordinary reads.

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
- **The full sweep runs with the L3 on** (2026-12-07, the user), every
  configuration including the references; the rubocop checks so far have
  it off.
- **The L3 is the default 36 MiB** (2026-12-07, the user), though a
  single core gets far more of it than its share of a 96-core Graviton 4
  (about 0.4 MB). The results are a best case for the L3's capacity.
- **SPP + PPF and MLOP prefetch into the L3** (2026-12-07), through the
  next-level path above, as their authors' code does.

## Open

- Triage and Triangel keep their metadata in a partition of the
  last-level cache. Our L2 is private and the shared L3 is optional
  (`--enable-l3`): decide where their metadata lives and what it costs.
- Prism: settle the reference (paper, version) before implementing.
- An analysis script for the metrics table, once the reference runs exist.

## Checks and one-offs

- **l3 smoke**: jq-2598, 2M + 10M, L3 on, BOP / MLOP / SPP + PPF (L1D off).
  L2 replacements 78K / 58K / 58K; without the pass-through MLOP's would be ~77K.
- **l3 fix smoke**: jq-2598, 2M + 10M, L3 on, BOP / MLOP (L1D off), after
  the `tempBlock` fix. BOP: 24.7K hits on prefetched lines, 9.3K evicted
  unused, 37% of sent useful (all 0 before). MLOP: 27K next-level
  prefetches, not counted as prefetched L2 lines.
- **l3 timeseries**: the five rubocop runs with the L3, per stats block
  (200K insts, binned up to 10M): IPC, L2 demand MPKI, covered, late,
  extra, accuracy, prefetches sent into the L2 and to the L3, from each
  run's stats table, as one HTML page. Whole-window totals match the
  five-way table.
