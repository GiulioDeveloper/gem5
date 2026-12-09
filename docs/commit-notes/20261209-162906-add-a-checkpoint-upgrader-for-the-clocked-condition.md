# util: Add a checkpoint upgrader for the clocked ConditionalPredictor

- **Date:** 2026-12-09 16:29   ·   **Branch:** v26-qemu-virt-restore

## Goal
Let pre-v26 checkpoints that carry a conditional branch predictor
restore on v26. #2817 (d55f46336f) made ConditionalPredictor a
ClockedObject, which restores a power state; the QPoints checkpoints
have an empty `...branchPred.conditionalBranchPred` section, so the
restore stopped with "Can't unserialize
'...conditionalBranchPred:currState'". Upstream added no upgrader.

## Summary of changes
New upgrader `cond-bpred-clocked`: every `*.conditionalBranchPred`
section without a power state gets the default one (`currState=0`,
`prvEvalTick=0`), plus its `power_state` child section. No predictor
contents are in these checkpoints, so nothing the simulation uses
changes. The build reads the tag list from `util/cpt_upgraders/`, so
rebuild before upgrading.

Upgrade with `util/cpt_upgrader.py` (`-r` for a tree), which also
applies `arm-sme2`. The SPEC checkpoints have no predictor section and
only need `arm-sme2`. Pre-v26 binaries still restore upgraded
checkpoints; they only warn about the unknown tags.

Validated: upgraded copies of all 27 QPoints and 26 SPEC checkpoints
restore and run a short O3 window, with the same guest state as before
v26.

## Files changed
- `util/cpt_upgraders/cond-bpred-clocked.py` — the new upgrader.
