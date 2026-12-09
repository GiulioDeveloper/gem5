# misc: Merge gem5 v26.0 from stable into rbdev

- **Date:** 2026-12-08 15:53   ·   **Branch:** merge/v26

## Goal
Bring gem5 v26.0 (origin/stable, synced from upstream) into rbdev. Where
upstream fixed a bug that rbdev had also fixed, upstream's fix is kept.
Upstream timing changes are taken. Garfield's own Neoverse V2 config is
left unchanged.

## Summary of changes
A real merge (not a rebase). 16 files conflicted. The rest merged
cleanly, including rbdev's perf-opt changes and the Garfield O3
extensions.

Easy resolutions:
- `SConstruct`: upstream's ParseFlags/-isystem handling, then rbdev's
  rpath loop over the `-L` flags.
- `src/base/stats/SConsopts`: rbdev's GEM5_ENABLE_HDF5 gate around
  upstream's HDF5 >= 1.10 checks.
- `loop_predictor.hh` and `fdp.cc`: upstream's versions. Upstream fixed
  the same bugs (loopPredUsed init, FDP wraparound #3318).
- `bpred_unit.hh`, `bac.cc`: rbdev's PooledNew and BTBFindFirstBranch on
  top of upstream's includes.
- `exit_event.py`: both cases kept, rbdev's ROB-head deadlock exit and
  upstream's GPU kernel exits.
- `lsq_unit.hh/.cc`: upstream's #2841 layout. rbdev's MRN alias
  verification and perf-opt hoisting are reapplied.

Vetted resolutions:
- `lsq.hh/.cc`: upstream's structure and fixes (#3022, #3280, #3148).
  rbdev's const-reference `req()`/`mainReq()`, single-allocation
  `addReq` and the `mrnProducerWroteBack` LSQ hook are reapplied.
- `iew.cc`: rbdev's MRN writeback hook moves into upstream's #3243
  dest-reg loop, which now skips misc registers. Misc registers are
  woken at commit, with no MRN hook, because MRN producers are never
  misc registers.
- `inst_queue.cc/.hh`: rbdev's ghost placement is folded into
  upstream's insertion policies (#3115). Resident ghosts do not count
  towards LeastLoaded load. A ghost still goes to the first capable IQ
  when all of them are full. A ghost placed with no capable FU gets
  `setNoCapableFU()`.
- `simple_btb.cc`: upstream's #3044 update fix (update a hit in place,
  insert only on a miss) with rbdev's tagMirror/probe fast path. The
  mirror word is written on insertion only.
- `physical.cc`: rbdev's exact sparse restore (madvise DONTNEED, or an
  explicit zero for a shared backstore) now runs only when upstream's
  `System.is_sparse_restore` is set, and uses upstream's memcmp zero
  test. The default stays False. The Garfield configs turn it on in a
  follow-up commit.

`performance-opt-log.md` lists a MultiLevelBTB fast path under "Left
for later".

Validation: build/ARM_v26/gem5.opt builds with no errors. With the
follow-up config fixes, the five perf-opt test checkpoints restore and
run. They need the v26 arm-sme2 checkpoint upgrade; shadow copies were
used. IPC rises 0.2-3.2% over the pre-merge binary. SE hello runs with
ghost, MRN aliasing and VP enabled. A 16GiB sparse restore peaks at
1.76GB RSS.

## Files changed
- Upstream gem5 v26.0: about 1700 files from origin/stable, merged
  cleanly.
- `SConstruct`, `src/base/stats/SConsopts`: build config conflicts
  resolved as above.
- `src/cpu/pred/loop_predictor.hh`, `src/mem/cache/prefetch/fdp.cc`:
  upstream's versions, which have the same fixes.
- `src/cpu/pred/bpred_unit.hh`, `src/cpu/o3/bac.cc`: perf-opt
  additions on top of upstream.
- `src/python/gem5/simulate/exit_event.py`: both sides' exit causes.
- `src/cpu/o3/lsq.hh`, `lsq.cc`, `lsq_unit.hh`, `lsq_unit.cc`:
  upstream's LSQ refactor, plus rbdev's MRN and perf-opt edits.
- `src/cpu/o3/iew.cc`: MRN hook inside the #3243 writeback loop.
- `src/cpu/o3/inst_queue.hh`, `inst_queue.cc`: ghosts under
  upstream's IQ insertion policies.
- `src/cpu/pred/simple_btb.cc`: #3044 update fix plus the tag mirror.
- `src/mem/physical.cc`: exact sparse restore behind
  is_sparse_restore.
- `docs/perf-opt/performance-opt-log.md`: MultiLevelBTB fast path
  added to "Left for later".
