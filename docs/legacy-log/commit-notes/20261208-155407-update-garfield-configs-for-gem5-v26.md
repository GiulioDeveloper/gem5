# configs: Update Garfield configs for gem5 v26

- **Date:** 2026-12-08 15:54   ·   **Branch:** merge/v26

## Goal
Make the Garfield run scripts work with gem5 v26, which requires a
clock frequency on every processor, and turn on v26's sparse checkpoint
restore so restores keep their low memory footprint.

## Summary of changes
- Processors take `clk_freq` in v26. `se_run.py` passes
  `args.clk_freq` to `BaseCPUProcessor`. Both `NeoverseV2RestoreProcessor`
  classes take a `clk_freq` and pass it to `SwitchableProcessor`. The
  board keeps its own `clk_freq` as before.
- `is_sparse_restore = True` on the board in `fs_run.py` and
  `virt_run.py`, and on the system in `virt_fs.py`. Without it, v26
  restores every byte of the checkpoint's memory range. A 16GiB restore
  would then take about 17GB RSS instead of 1.8GB. The restored image is
  byte-identical either way.

Validated on the merge: the five perf-opt test checkpoints, upgraded
with arm-sme2, restore and run through `fs_run.py`. `se_run.py` runs
hello.

## Files changed
- `configs/garfield/arm/se_run.py` — pass clk_freq to BaseCPUProcessor.
- `configs/garfield/arm/fs_run.py` — clk_freq on the restore processor;
  enable sparse restore.
- `configs/garfield/arm/virt_run.py` — the same as fs_run.py.
- `configs/garfield/arm/virt_fs.py` — enable sparse restore.
