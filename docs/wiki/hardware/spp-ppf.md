---
type: concept
status: current
updated: 2026-12-07
sources:
  - "Bhatia et al., Perceptron-Based Prefetch Filtering, ISCA 2019"
  - src/mem/cache/prefetch/signature_path.cc
  - src/mem/cache/prefetch/signature_path_v2.cc
  - src/mem/cache/prefetch/signature_path_ppf.cc
  - "https://github.com/CMU-SAFARI/Pythia (prefetcher/ppf_dev*, commit 2626efe006)"
tags: [prefetcher, l2, spp, ppf, perceptron]
---

# SPP + PPF (Signature Path Prefetcher with Perceptron-based Prefetch Filtering)

**What it is:** an L2 data prefetcher in two parts. SPP (Kim et al.,
MICRO 2016) predicts the next block deltas inside a page and keeps
predicting along its own predictions (lookahead). PPF (Bhatia et al.,
ISCA 2019)
sits between SPP and the prefetch queue and decides, with a hashed
perceptron trained online, which of SPP's candidates to issue. With the
filter in place, SPP is retuned to speculate much deeper than it safely
could on its own. One of the prefetchers of [[2026-12-07-l2-prefetcher-study]].
Implemented on 2026-12-07 as `SignaturePathPPFPrefetcher`
(`--l2-prefetchers spp-ppf`); see [[#Our implementation]].

## SPP, the underlying prefetcher

Trained and triggered on L2 demand accesses, physical addresses, 4 KB
pages, 64 B blocks.

- **Signature Table** (256 entries, one per recently accessed page): the
  page's last block offset and a 12-bit **signature**, a compressed
  history of its deltas: `signature = (signature << 3) XOR delta`.
- **Pattern Table** (512 entries, indexed by signature): up to 4 deltas
  that followed this signature, each with a counter `C_delta`, and a
  counter `C_sig` of how often the signature was seen.
- **Prediction:** the confidence of a delta is `C_delta / C_sig`. The
  page's new signature indexes the Pattern Table, and deltas above the
  prefetch threshold become prefetches.
- **Lookahead:** SPP then takes its most confident delta as if it had
  happened, computes the next signature from it, and looks up the table
  again, depth after depth. The path confidence falls with depth:
  `P_d = α · C_d · P_(d-1)`, where `α` is the global accuracy (useful
  prefetches / prefetches issued).
- **Throttling:** a prefetch is issued only if `P_d > T_p` (25 on a 0–100
  scale), and lookahead stops below it; `P_d > T_f` (90) fills the L2,
  otherwise the LLC.
- **Global History Register** (8 entries): carries a signature across a
  page boundary, so a stream that leaves a page keeps its pattern.

**Why add a filter.** Lowering `T_p` lets SPP look further ahead: on
603.bwaves_s, going from depth 7 to 15 raises useful prefetches about
6% but total prefetches about 17%, and IPC falls about 8% (paper,
Fig. 1). The single confidence number cannot tell the good deep
prefetches from the bad ones.

## PPF, the filter

Every prefetch SPP suggests goes through the perceptron; SPP's own `T_p`
and `T_f` are removed.

**Inference.** Nine features of the candidate each index their own table
of 5-bit weights (−16 to +15); the weights are summed:

- sum ≥ `τ_hi`: prefetch into the L2;
- `τ_lo` ≤ sum < `τ_hi`: prefetch into the LLC;
- sum < `τ_lo`: drop.

**Recording.** An issued prefetch goes into the **Prefetch Table** (1,024
entries, direct-mapped by 10 address bits, 6-bit tag) with the metadata
needed to recompute its features: PC, address, signature, PC history
hash, delta, confidence, depth (85 bits an entry). A dropped one goes
into the **Reject Table** (same shape).

**Training** (on an L2 demand access or eviction):

| event | meaning | update |
|---|---|---|
| demand hits a Prefetch Table entry | useful prefetch | weights +1, unless the sum already exceeds `θ_p` |
| a prefetched block is evicted unused | useless prefetch | weights −1, unless the sum is already below `θ_n` |
| demand hits a Reject Table entry | wrongly dropped | weights +1 |

The thresholds `θ_p` and `θ_n` stop training once a decision is
confident, so the weights can still move when behaviour changes. The
weights are found again by recomputing the features from the stored
metadata.

**Features** (chosen from 23 candidates by correlation with the outcome;
pairs correlated above 0.9 were merged). Pearson factor of each with the
prefetch outcome, from the paper's Fig. 7:

| feature | Pearson |
|---|---|
| page address XOR confidence | 0.90 |
| cache line address | 0.88 |
| page address | 0.80 |
| base (physical) address of the trigger | 0.64 |
| confidence (SPP's path confidence) | 0.59 |
| PC1 XOR PC2>>1 XOR PC3>>2 (last three PCs) | 0.51 |
| signature XOR delta | 0.48 |
| PC XOR depth | 0.43 |
| PC XOR delta | 0.10 |

The more useful features get bigger tables (4,096 entries down to 128).

**Cost.** 39.34 KB in all, of which the perceptron weights are 13.8 KB and
the Prefetch and Reject Tables 10.6 KB each. Inference is an adder tree of
nine 5-bit numbers (4 levels); training is ±1 on nine weights.

## Results in the paper

ChampSim, 1 to 8 cores, 256 KB private L2, 2 MB of LLC per core,
prefetching only at the L2 (no L1 prefetcher), SPEC CPU 2017
SimPoints (200M warm-up + 1B instructions):

- single core, memory-intensive subset: +26.95% over no prefetching;
  +3.78% over SPP, +4.61% over BOP, +4.63% over DA-AMPM;
- whole SPEC CPU 2017: +15.24%, 2.27% over SPP;
- coverage: 75.5% of L2 misses and 86.9% of LLC misses removed (54.3% and
  78.5% for DA-AMPM); average lookahead depth 3.97 against SPP's 3.28;
- 4-core memory-intensive mixes: +11.4% over SPP; 8-core: +9.65%.

These are the authors' numbers on SPEC; nothing here has been measured
on our model.

## What gem5 has

- `SignaturePathPrefetcher` is the original SPP. `SignaturePathPrefetcherV2`
  matches the SPP of this paper: 256-entry Signature Table, 512-entry
  Pattern Table, 4-bit counters, an 8-entry Global History Register, and
  the lookahead confidence scaled by the global accuracy
  (`usefulPrefetches / issuedPrefetches`, `signature_path_v2.cc`). Its
  prefetch and lookahead thresholds are both 0.25.
- No perceptron filter upstream; ours is below.

> [!conflict] SPPv2's Global History Register never matches
> `SignaturePathV2::handleSignatureTableMiss` looks for a GHR entry with
> `lastBlock + delta == current_block`. `lastBlock + delta` is the block
> the crossing lookahead step lands on, counted from the old page, so it
> is below 0 or at least 64 (`addPrefetch` records only crossing steps),
> and `current_block` is always 0..63. As far as the code shows, a new
> page is never started from the GHR. Not checked in a run; the PPF class
> below has its own GHR. SPPv2 is left unchanged.

## Our implementation

`SignaturePathPPF` (`src/mem/cache/prefetch/signature_path_ppf.{hh,cc}`,
`SignaturePathPPFPrefetcher` in `Prefetcher.py`) derives from
`SignaturePathV2` and keeps its Signature and Pattern Tables (256 and
512 entries, direct-mapped, 4-bit counters). It replaces the prediction
loop with the one in the authors' code: the code they released for DPC3,
shipped as `prefetcher/ppf_dev*` in CMU-SAFARI/Pythia (commit
`2626efe006`). The thresholds, feature hashes and table sizes come from
that code too.

| setting | value | from |
|---|---|---|
| `τ_hi` / `τ_lo` | −5 / −15 | `config/spp_ppf_dev.ini` |
| `θ_p` / `θ_n` | 90 / −80 | `POS_UPDT_THRESHOLD`, `NEG_UPDT_THRESHOLD` |
| weights | 5 bits, start at 0 (so every candidate starts above `τ_hi`) | `PERC_COUNTER_MAX` |
| Prefetch Table | 1,024 entries, 6-bit tag | `QUOTIENT_BIT`, `REMAINDER_BIT` |
| Reject Table | 1,024 entries, 8-bit tag | `*_REJ` |
| issue budget | 16 per access, divided by the distinct pages of the last 6 accesses | ChampSim's L2 prefetch queue size |
| candidates per access | at most 100 over all depths | the candidate buffer |

What it does on each L2 read (hits included; writes and instruction
fetches are not observed):

1. **Train on the demand.** A Prefetch Table hit marks the entry used
   and trains it up (unless its sum is beyond `θ`); otherwise a Reject
   Table hit trains the refused candidate up.
2. **SPP.** Update the Signature and Pattern Tables as SPPv2 does. A page
   seen for the first time is predicted from only if a page-crossing
   lookahead step predicted its first block (the GHR); otherwise it waits
   for its first delta.
3. **Lookahead.** At each depth, every Pattern Table delta with a
   non-zero confidence is a candidate. Confidence is `c_delta/c_sig` at
   depth 0 and `α · c_delta/c_sig · (previous depth's best)` after that,
   in percent. `α` is the filter's own accuracy (demanded / issued
   prefetches, 10-bit counters). The perceptron scores each candidate.
   The lookahead follows the most confident candidate with a sum ≥ `τ_lo`,
   and stops when there is none.
4. **Issue.** Candidates ≥ `τ_hi` in the page are issued unless the
   Prefetch Table already holds the block or the access has used its
   budget. They are recorded in the Prefetch Table. Candidates < `τ_hi`
   in the page are recorded in the Reject Table. A candidate outside the
   page goes to the GHR (the step and the offset it lands on).
5. **Evictions** (`notifyEvict`, lines the L2 held only): a recorded
   prefetch evicted without a demand trains down. Both tables' slots are cleared without a tag
   check, as in the authors' code.

**Differences from the authors' code:**
- **Next-level fills.** Candidates between `τ_lo` and `τ_hi` (the LLC
  fills) go to the L3 when it is on (`next_level_fills`, see
  [[2026-12-07-l2-prefetcher-study#Next-level prefetches]];
  `issuedNextLevel`), after the same budget and Prefetch Table checks.
  As in the authors' code they are not recorded in the Prefetch Table.
  Without an L3 they are not issued. Either way they lead the lookahead
  and are recorded as rejected, and are counted in `acceptedLow`.
- **SPP tables.** These are SPPv2's: a new page's first signature is its
  block offset (the authors start at 0), and the counters halve as
  SPPv2 does them. The authors' Pattern Table has 2,048 sets of 4.
- **Full queues.** Candidates are not held back when the MSHRs or the
  queue are full; gem5's queue drops its oldest entry instead
  (`pfRemovedFull`).
- **Redundant prefetches.** As with Pythia, `cache_snoop` stays off, so
  a prefetch to a block already in the L2 counts in `pfIssued` and is
  then dropped by the cache ([[2026-12-07-l2-prefetcher-study]]).

**Stats** (under `l2caches.prefetcher.prefetchers`): `candidates`,
`acceptedHigh`, `acceptedLow`, `rejected`, `issued`, `issuedNextLevel`, `redundant`,
`overBudget`, `pageCrossings`, `historySeeds`, `trainedUseful`,
`trainedUseless`, `trainedRejected`, and the `lookaheadDepth` histogram.

**Still open:**
- **Setting.** Our L2 is 2 MB, not 256 KB. The baseline keeps the L1D
  stride and SMS prefetchers on, which the paper does not have, so the
  L2 sees the L1D's prefetches as demands. The `-nol1dpf` configurations
  match the paper here.
- **Thresholds.** These were tuned on SPEC with ChampSim. They are kept
  as they are, not tuned for our model.
