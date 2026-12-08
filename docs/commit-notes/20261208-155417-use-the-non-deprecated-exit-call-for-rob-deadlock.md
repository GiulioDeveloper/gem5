# cpu-o3: Use the non-deprecated exit call for ROB deadlock

- **Date:** 2026-12-08 15:54   ·   **Branch:** merge/v26

## Goal
Replace the call deprecated in gem5 v26 (exitSimLoopNow) with its v26
equivalent, removing the build's only deprecation warning.

## Summary of changes
The ROB-head deadlock detector in Commit now exits with
`exitSimulationLoopClassicNow` instead of `exitSimLoopNow`. The
arguments and scheduling are the same. The classic variant is the
right one because `exit_event.py` maps the "O3 ROB-head deadlock"
cause string through the classic exit-event handler.

## Files changed
- `src/cpu/o3/commit.cc` — exitSimLoopNow → exitSimulationLoopClassicNow.
