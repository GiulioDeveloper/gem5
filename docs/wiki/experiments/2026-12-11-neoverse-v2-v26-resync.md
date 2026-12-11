---
type: experiment
status: current
updated: 2026-12-11
sources:
  - configs/garfield/arm/neoverse_v2.py
  - configs/common/cores/arm/neoverse_v2.py
tags: [validation, upstream-merge, neoverse-v2, config]
---

# Resyncing the Neoverse V2 model with gem5 v26

**Result:** `configs/garfield/arm/neoverse_v2.py` now starts from gem5
v26's stock model, with our local changes re-applied ([[neoverse-v2]]).
On one 10M gin-2121 window, the configurations whose guest schedule
did not change gain 2–5% IPC. Every perfect-cache and front-end flag
keeps the direction and roughly the size of its effect. Machine clears
fall and the memory-bound share rises. All configurations ran, and
the agentic and SPEC checkpoints restore with the v26 model's new
ITTAGE indirect predictor. One task, one window: a first check, not a
measurement across the suite.

## What changed

The copy was made on 2026-06-27 from upstream `360b14ca7f`. Upstream's
changes since then were merged into it with a three-way merge
(`git merge-file`, with the 2026-06-27 upstream file as the base).
Upstream v26 brings:
- functional-unit latencies, mostly lower: complex-int `IntAlu` 3 → 1,
  `IntMult` 4 → 2, most SIMD/FP ops;
- load FU `MemRead` 2 → 4 (`FloatMemRead` 6, unused on Arm), store
  `MemWrite` 2 → 1. In gem5 this comes on top of the L1D hit, so
  load-to-use went from 6 to 8 cycles. Recalibrated later the same day
  to `MemRead` 1 + L1D 3 = 4 cycles, so the IPCs on this page are not
  the current baseline ([[2026-12-11-load-to-use-latency]]);
- FUs for the reduction, BF16, crypto, `SimdDiv` and `FloatMultAcc` op
  classes, replacing the ones we had added;
- ITTAGE as the indirect predictor (was `SimpleIndirectPredictor`);
- `LeastLoaded` IQ insertion (was `FirstMatch`);
- 16 L1I/L1D MSHRs: our copy set `mshrs` twice, and the second value,
  12, was the one in effect (upstream #3544).

Kept from our copy: LRU in the L1s, BOP in the L2, the L3, the
limit-study BTB and L2 TLB, the L2 TLB wiring, and FUs for
`SimdPredAlu` and `Bf16Cvt`, which upstream's FP pool lacks (an op
class with no FU stalls O3 forever). The "predates v26" warning is
gone.

## Setup

The 14 configurations of [[2026-12-09-v26-merge-check]] were run on the
same window (gin-2121, settle 1, 20M warm-up, 10M measured in 200K
blocks), on the same merged `gem5.opt`. Only the config file differs.
Each is compared with that page's merged-build run.

## Results

**Same schedule:** 10 of 14 configurations ran the same in-window
context switches as before (schedule check):

| config | IPC old model → v26 model |
|---|---|
| base | 1.053 → 1.082 (+2.8%) |
| fe8-l1i1 | 1.127 → 1.163 (+3.2%) |
| fe8-l1i1-nofdp | 1.175 → 1.239 (+5.4%) |
| fe8-l1i1-pl1d | 1.747 → 1.804 (+3.3%) |
| fe8-l1i1-pl1d-pl1i | 1.935 → 2.040 (+5.4%) |
| fe8-l1i1-pl2-nofdp | 1.672 → 1.720 (+2.9%) |
| fe8-l1i1-inftlb | 1.170 → 1.207 (+3.2%) |
| fe8-l1i1-infbtb-inftlb | 1.248 → 1.305 (+4.6%) |
| infbtb | 1.140 → 1.165 (+2.2%) |

`fe8-l1i1-btbmiss` equals `fe8-l1i1`. `fe8`, `fe8-pl1i1` and
`fe8-l1i1-ptlb` ran different threads in the window, and
`fe8-l1i1-pl2` diverges after 8 shared switches, so those four are not
comparable.

**Miss rates, same-schedule configs:**
- Page walks per kilo-instruction fall 16–27%.
- With FDP on, L1I MPKI falls 8–16%; with FDP off it does not move.
- Branch MPKI falls 2–7%. This is likely the new indirect predictor,
  but that was not isolated.
- BTB MPKI and L1D MPKI barely move.
- L2 MPKI rises 3–22%, except with perfect L1s, where the L2 sees
  almost no misses.

**Top-down:**
- In four same-schedule configurations (base, fe8-l1i1, pl1d-pl1i,
  infbtb), machine clears fall by 23–32%.
- The memory-bound share rises by 15–20%, and by about 50% with
  perfect L1s, in line with the longer load FU latency.
- Core-bound, fetch-latency and fetch-bandwidth shares move by 5% or
  less.
- Why the clears fall is not established; `LeastLoaded` issue and the
  changed load latency are candidates.

**Flag effects** (against `fe8-l1i1` of the same model):

| flag | old → v26 |
|---|---|
| perfect L1D | +55.0% → +55.1% |
| perfect L1D + L1I | +71.7% → +75.4% |
| perfect L2 without FDP | +48.3% → +47.8% |
| infinite TLB | +3.8% → +3.8% |
| infinite BTB + TLB | +10.7% → +12.2% |
| no FDP | +4.3% → +6.5% |

## Conclusions

- The resynced model runs every switch we use, and its flag effects
  match the old model's.
- Results on the old model are not comparable with new runs. Both the
  v26 merge and this resync move baselines: rerun baselines before
  comparing.

## Checks and one-offs

- **schedule check**: the in-window switch sequence (previous and next
  task names) of each configuration compared with the old model's run:
  identical in 10 of 14.
- **SPEC restore check**: four upgraded SPEC checkpoints (706–709),
  1M warm-up + 1M detailed through `fs_run.py`: all exit 0. Their
  `config.ini` shows ITTAGE, `LeastLoaded`, 16 L1 MSHRs and the
  `SimdPredAlu`/`Bf16Cvt` FUs.
