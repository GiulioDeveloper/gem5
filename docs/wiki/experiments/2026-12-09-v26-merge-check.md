---
type: experiment
status: current
updated: 2026-12-09
sources:
  - runs/sweep/20261118-1717-fe8-l1i1
  - runs/sweep/20261104-1115-base
  - runs/sweep/20261105-1143-fe8
  - runs/sweep/20261109-1619-fe8-pl1i1
  - runs/sweep/20261110-0949-fe8-l1i1-nofdp
  - runs/sweep/20261016-172546-infbtb
  - runs/sweep/20261207-1424-fe8-l1i1-btbmiss
  - util/cpt_upgraders/cond-bpred-clocked.py
  - src/dev/arm/RealView.py
tags: [validation, upstream-merge, btb, perfect-caches, front-end]
---

# Checking the perfect-cache and front-end flags after the gem5 v26 merge

**Result:** after merging upstream `rbdev` (gem5 v26, perf-opt) into
`gfdev`, every perfect-cache and front-end flag runs, the summary
pipeline gives the same numbers as the raw stats, and the flag effects
match the old runs wherever the guest ran the same threads. Two things
shifted. The BTB duplicate fix ([[btb#Facts about gem5's BTB that
matter]]) cuts BTB evictions by 37–43% and BTB-miss mispredicts by
14–17%, and leaves the infinite BTB unchanged. IPC rises 5–8%,
mostly through a smaller back-end-bound share. One task, one 10M
window: a first check, not a measurement of the shift across the suite.

Restoring the agentic checkpoints on v26 first needed two fixes,
described in [[checkpoints#Restore requirements]]: the `QEMU_Virt`
platform ported to v26's PCI host, and the checkpoints upgraded
(`arm-sme2`, plus a new `cond-bpred-clocked` upgrader). Upgraded in
place, all 27 agentic and 26 SPEC checkpoints restore to the same guest
state as before (all-checkpoint restore check); none needs regenerating.

## Setup

gin-2121, the sweeps' window (settle 1, 20M warm-up, 200K blocks) with
10M measured instructions, on the merged `gem5.opt`. Fourteen
configurations, each compared with the first 50 blocks (the same 10M)
of the sweep that ran it before: `base`, `fe8`, `fe8-l1i1`, and on
`fe8-l1i1` `nofdp`, `pl1d`, `pl1d-pl1i`, `pl2`, `pl2-nofdp`, `ptlb`,
`inftlb`, `infbtb-inftlb` and `btbmiss` (BTB miss trace and PC trace);
plus `fe8-pl1i1` and `infbtb` against their own older sweeps. Old and
new went through the same per-run analysis and `sweep_summary` /
`sweep_compare`.

## Results

**Windows diverge.** A short window is sensitive to the guest's
schedule: every run switches identically up to about 16M instructions,
then the threads run in a different order, so the measured 10M holds a
different thread mix. Configurations whose in-window switch sequence is
unchanged are comparable; the others are not.

| config | switches in window, old → new | same schedule | IPC old → new |
|---|---|---|---|
| fe8 | 10 → 10 | yes | 1.020 → 1.078 (+5.6%) |
| fe8-l1i1-pl2 | 10 → 10 | yes | 1.609 → 1.737 (+7.9%) |
| fe8-l1i1-pl2-nofdp | 10 → 10 | yes | 1.558 → 1.672 (+7.3%) |
| fe8-l1i1-pl1d-pl1i | 8 → 8 | yes | 1.803 → 1.935 (+7.3%) |
| infbtb | 10 → 10 | yes | 1.088 → 1.140 (+4.8%) |
| fe8-l1i1-infbtb-inftlb | 8 → 8 | yes | 1.177 → 1.248 (+6.0%) |
| fe8-l1i1-nofdp | 10 → 0 | no | 1.042 → 1.175 |
| fe8-l1i1-ptlb | 10 → 4 | no | 1.074 → 1.173 |
| base | 2 → 10 | no | 1.083 → 1.053 |

The large moves of `nofdp` (BTB-miss mispredicts −60% against the new
baseline, DTLB +44%) and `ptlb`, and the old `base` that disagrees with
the rest of its family, all come with a changed schedule: different
code, not a model change.

**BTB duplicate fix**, same-schedule windows:

| config | BTB evictions | BTB-miss mispredicts |
|---|---|---|
| fe8 | 47,099 → 29,811 (−37%) | 19,208 → 16,592 (−14%) |
| fe8-l1i1-pl2 | 48,287 → 30,194 (−37%) | 18,426 → 15,702 (−15%) |
| fe8-l1i1-pl2-nofdp | 52,854 → 30,078 (−43%) | 19,416 → 16,092 (−17%) |
| infbtb | 0 → 0 | 849 → 857 |

BTB updates move by −3% to −6%. The infinite BTB, which never held
duplicates, gains the least IPC.

**Where the IPC comes from:** top-down `backendBound` falls (fe8 0.247 →
0.215, pl2 0.184 → 0.123), front-end and bad-speculation shares rise
slightly. Which v26 change does this is not established. The retiring
share rises less than IPC (fe8 0.145 → 0.148 against +5.6%); not
reconciled.

**Flag effects** (against `fe8-l1i1` of the same build): perfect L2
+54.1% → +54.1%, perfect L2 without FDP +49.2% → +48.3%, perfect L1D+L1I
+72.6% → +71.7%, infinite TLB +3.3% → +3.8%, infinite BTB+TLB +12.7% →
+10.7% (smaller, as the finite BTB improved). `btbmiss` equals
`fe8-l1i1` exactly on both builds: the trace still does not perturb.

**Summaries:** no stat the analysis scripts or [[metric-definitions]]
read disappeared (stat-name check). `sweep.csv` matches the raw stats
(summary check). The BTB miss trace still equals the stat and joins the
PC trace completely (trace check). `rename.IQFullEvents` is non-zero in
every old window and zero in every new one: still a stat, now never
counted; not investigated, no summary reads it.

## Conclusions

- The merged build is usable for the perfect-cache and front-end
  studies, and the summary pipeline is unaffected.
- Results across the merge are not comparable: rerun baselines before
  comparing a new configuration with an old sweep. The BTB-dependent
  findings carry conflict notes until the suite is rerun.
- 10M windows are too short to compare configurations whose timing
  differs much; use the sweeps' 1B windows for numbers.

## Checks and one-offs

- **stat-name check**: the non-zero stat names of the 14 old and 14 new
  windows compared, and every stat the analysis scripts and the metric
  definitions read looked up: none missing; the differences are
  distribution buckets, the renamed PCI bus and new predictor stats.
- **summary check**: IPC, BTB-miss mispredicts and L1I/L1D/L2 MPKI from
  `sweep_summary` against sums of the raw stats, all 28 windows: within
  0.05% (rounding).
- **trace check**: BTB miss records in the window 15,903, equal to
  `mispredictDueToBTBMiss`; all 66,369 records matched to the PC trace;
  evicted/cold 95.1/4.9% (old window 95.7/4.3%).
- **all-checkpoint restore check**: upgraded copies of all 53 checkpoints
  (27 agentic, 26 SPEC), 1M warm-up + 1M fe8-l1i1 each: all ran; KASLR
  slide and task snapshot equal to the 2026-11-18 fe8-l1i1 sweep's run in
  every case; the first switches are the same threads in the same order,
  in 5 tasks at a slightly different instruction count (timing).
