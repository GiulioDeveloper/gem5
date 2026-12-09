---
type: gem5
status: current
updated: 2026-12-09
sources:
  - "CLAUDE.md at commit 24f434b18f"
  - build-gem5.sh
  - "CLAUDE.md on upstream rbdev at 618a307ad2 (perf-opt recipe)"
  - docs/perf-opt/performance-opt-log.md
  - util/perf-opt/build.sh
tags: [gem5, build]
---

# Building gem5

Part of [[gem5-overview]].

gem5 builds with **SCons**. The build config name picks the ISA(s) and the
Ruby coherence protocol **at compile time**. There is no ISA or protocol
switching at run time. For this fork's work the build is
`scons build/ARM/gem5.opt -j$(nproc)`: the Neoverse V2 model and the
[[task-tracer]] are Arm.

```sh
scons build/ARM/gem5.opt -j$(nproc)     # what the agentic work uses
scons build/ALL/gem5.opt -j$(nproc)     # all ISAs
scons build/RISCV/gem5.debug            # RISC-V, debug build
```

- `build/<CONFIG>/` is the build directory. `<CONFIG>` must match a file in
  `build_opts/`, for example `ALL`, `X86`, `ARM`, `RISCV`, `NULL`,
  `X86_MESI_Two_Level` or `ARM_MOESI_hammer`. Each such file is a KConfig
  **defconfig** that sets `USE_*_ISA`, `RUBY`, `PROTOCOL` and so on.
- **Variants** (the binary's suffix):
  - `.opt`: `-O3` with debug symbols and `TRACING_ON=1`, so DPRINTF works.
    This is the default for development and tests.
  - `.debug`: `-O0 -ggdb3`, asserts and tracing on. Use it under gdb.
  - `.fast`: `-O3`, `NDEBUG`, tracing off. Fastest, but no DPRINTF and no
    asserts.
- **Reconfiguring.** Use KConfig instead of editing `build_opts/`:
  `scons setconfig build/X86 RUBY=y PROTOCOL=MESI_Two_Level`, or
  `scons menuconfig build/X86`. See `KCONFIG.md`. The values land in
  `env['CONF']`. C++ sees them through `#include "config/foo.hh"`, and
  config scripts through `m5.defines.buildEnv`.
- **IDE support:** `scons build/X86/compile_commands.json`.
- **Out-of-tree sources:** `EXTRAS=/path1:/path2` adds external directories,
  each with its own `SConscript` and `Kconfig`.

## Faster builds for runs (perf-opt recipe)

Upstream `rbdev` (merged into `gfdev` in December 2026) adds a recipe for
faster simulation binaries, from its perf-opt campaign
(`docs/perf-opt/performance-opt-log.md`). Measured upstream on SPEC CPU
2026 checkpoints on the O3 Neoverse V2 model, with stats bit-identical
except `numMiscRegReads`, which `.opt`'s asserts inflate:

| Use | Binary | Speed vs `gem5.opt` |
|---|---|---|
| Debugging (`--debug-flags`, asserts) | `gem5.opt` | 1× |
| Development and experiments | `gem5.fast` + LTO + tcmalloc + memset flag | 1.55× |
| Bulk runs | the same + PGO | 1.83× |

The agentic work here still runs `gem5.opt`, so the speedups are not yet
checked on this fork. `util/perf-opt/build.sh` pins g++-12 and the system
Python and SCons, keeps conda off `PATH`, configures a new build dir from
`build_opts/ARM` and runs the two-pass link:

```sh
MS='-mmemset-strategy=vector_loop:2048:noalign,libcall:-1:noalign'
# Development: build/ARM_rel/gem5.fast
CCFLAGS_EXTRA="-O3 $MS" LINKFLAGS_EXTRA="$MS" \
    util/perf-opt/build.sh ARM_rel fast --with-lto --linker=bfd
# Bulk runs, in their own dir: instrument, train, rebuild with the profile.
CCFLAGS_EXTRA="-O3 $MS -fprofile-generate" LINKFLAGS_EXTRA="$MS -fprofile-generate" \
    util/perf-opt/build.sh ARM_pgo fast --with-lto --linker=bfd
util/perf-opt/run_suite.sh build/ARM_pgo/gem5.fast pgo-train train   # writes .gcda into build/ARM_pgo
CCFLAGS_EXTRA="-O3 $MS -fprofile-use -fprofile-partial-training -Wno-missing-profile" \
    LINKFLAGS_EXTRA="$MS -fprofile-use -fprofile-partial-training" \
    util/perf-opt/build.sh ARM_pgo fast --with-lto --linker=bfd
```

- **Dependencies:** `libgoogle-perftools-dev` (tcmalloc, about +22% on
  its own), g++-12, and the system `python3-dev` and `scons`.
- **Flags are not sticky.** SCons does not remember `CCFLAGS_EXTRA` or
  `LINKFLAGS_EXTRA`: pass the same values on every build of a dir, or it
  rebuilds everything, and keep one build dir per recipe. LTO generates
  code at link time, so code-generation flags go in `LINKFLAGS_EXTRA` too.
- **PGO:** train on checkpoints like those of the planned runs, and
  retrain per compiler version and after large source changes.
  `-fprofile-partial-training` drops the profile only for the functions
  that changed.
- **Never mix binaries built with different flags in one experiment.**
  Upstream found that `-march=x86-64-v3`, and a smaller O3 `MaxWidth` or
  `MaxThreads`, change timing results (open issue, "Diagnostics" in the
  perf-opt log). Keep the generic x86-64 target. The same holds across a
  sweep: switching a study from `gem5.opt` to these binaries midway needs
  a stats comparison first.
- **Fast relinks:** `--linker=mold` relinks in about 80 s, with the same
  stats and a slightly larger `.text`.
- **Upstream's cluster (kratos2)** builds with `build-p2.sh` from its
  gem5-infra repo, the same recipe plus an rpath for compute nodes that
  lack tcmalloc and protobuf.

## Note: `build-gem5.sh`

A bare `scons` works on the current hosts. `build-gem5.sh` is left over
from hosts that built with an Anaconda base env active, which clashed with
the system libraries (embedded Python, protobuf, HDF5). It falls back to
plain `scons` when there is no Anaconda. `util/perf-opt/build.sh` avoids
the clash the other way, by keeping conda off `PATH`. The full story is in
CLAUDE.md at commit 99aeb0d7f6, if it is ever needed again.
