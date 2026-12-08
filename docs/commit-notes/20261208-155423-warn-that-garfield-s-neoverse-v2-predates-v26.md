# configs: Warn that Garfield's Neoverse V2 predates v26

- **Date:** 2026-12-08 15:54   ·   **Branch:** merge/v26

## Goal
Garfield keeps its own copy of the Neoverse V2 core config and
deliberately did not take gem5 v26's retuned stock model. Say so at
every run, so results are not mistaken for the stock v26 model.

## Summary of changes
Importing `configs/garfield/arm/neoverse_v2.py` now prints a warning
that the config is a pre-v26 copy. It lists where v26's stock model
differs: functional-unit latencies (and new op classes), ITTAGE
indirect prediction, LeastLoaded IQ insertion and L1 MSHRs. The
header comment records the same decision. The model itself is
unchanged.

## Files changed
- `configs/garfield/arm/neoverse_v2.py` — import-time warning and a
  header note; no model changes.
