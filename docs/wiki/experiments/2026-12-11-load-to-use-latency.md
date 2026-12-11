---
type: experiment
status: current
updated: 2026-12-11
sources:
  - configs/garfield/arm/neoverse_v2.py
  - src/cpu/o3/inst_queue.cc
  - src/mem/cache/base.cc
tags: [validation, microbenchmark, load-latency, l1d, neoverse-v2, config]
---

# Load-to-use latency of the Neoverse V2 model

**Result:** in our Neoverse V2 model, a load that hits the L1D delivers
to a dependent instruction after **`MemRead` opLat + 4 cycles**,
exactly, for both integer and FP/SIMD loads. With v26's `MemRead` of
4 ([[2026-12-11-neoverse-v2-v26-resync]]) that is **8 cycles**, against
about 4 cited for the real core. The load functional unit's latency
and the L1D's hit latency add up, so the core-side delay is counted
twice. **`FloatMemRead` has no effect on Arm:** no Arm instruction uses
that op class, so FP and SIMD loads are `MemRead` too. Even
`MemRead` = 1 gives 5 cycles, not 4.

**Recalibrated the same day** to the 4 cycles the user measured on a
real Neoverse V2: `MemRead` 1 and L1D tag/data latency 3 (response
latency stays 4). The kernel now gives 4.00 cycles for integer and FP
loads. IPC rises 7% (geomean) on six SPEC windows; see
[[#Recalibration to 4 cycles]].

## Why the two latencies add

- The O3 issue queue holds a load for its FU latency
  (`InstructionQueue::scheduleReadyInsts`, `src/cpu/o3/inst_queue.cc`:
  an `FUCompletion` event `op_latency − 1` cycles out). Only then does
  IEW run `executeLoad` and send the request to the L1D.
- The L1D then charges its hit latency, `max(tag_latency,
  data_latency)` = 4 with `sequential_access` off
  (`BaseCache::calculateAccessLatency`, `src/mem/cache/base.cc`).
  `response_latency` applies only to misses.
- Upstream's `MemRead` 4 and `FloatMemRead` 6 equal the real core's
  load-to-use for integer and FP loads, which suggests they were meant
  as the whole latency. In gem5 they come on top of the cache's.
- Our AMAT starts when the L1 accepts the request, so it does not
  include the FU part ([[metric-definitions]]).

## Setup

- Code: `gfdev` at `576f27831e`, `build/ARM/gem5.opt`. The machine is
  `configs/garfield/arm/se_run.py` (SE mode, default options). A
  scratch wrapper sets `MemRead` and `FloatMemRead` on the core's FU
  instances before instantiation; the tracked config was not edited.
- Kernel: a dependent chain over a random cycle of 256 64-byte lines
  (16 KiB, L1D-resident, 4 pages), unrolled 16 per loop. Static
  binary, `aarch64-linux-gnu-gcc -O2`, with three modes:
  - `int`: `ldr x, [x]`;
  - `fp`: `ldr d0, [x]; fmov x, d0`;
  - `fmov`: `fmov d0, x; fmov x, d0`, to measure the transfer.
- Each run is done at 20K and 40K loop iterations. Cycles per step =
  Δ `numCycles` / 320K steps, which cancels setup and warm-up.

## Results

| kernel | `MemRead` | `FloatMemRead` | cycles per step |
|---|---|---|---|
| int | 1 | 6 | 5.00 |
| int | 2 | 6 | 6.00 |
| int | 3 | 6 | 7.00 |
| int | 4 | 6 | 8.00 |
| fp | 4 | 1, 2, 3, 4, 6 | 12.00 (identical cycle counts) |
| fmov round trip | 4 | 6 | 8.00 |

- The integer steps are integers to the third decimal: load-to-use =
  `MemRead` + 4, with nothing else from the pipeline.
- The FP and fmov kernels issue their loads as `MemRead` and both fmov
  directions as `FloatMisc` (opLat 4) (`issuedInstType`). The fmov
  round trip is 2 × 4. FP load-to-use = 12 − 4 = 8 = `MemRead` + 4,
  the same as integer.
- A dependent FU op costs exactly its opLat on the chain.

## Comparison with a real x86 core

The same kernel, ported to x86-64 (`mov (r),r`; `movq (r),xmm0; movq
xmm0,r`; `movq r,xmm0; movq xmm0,r`), on the workstation's Intel Core
i9-14900. User-mode `cycles` from `perf stat`, pinned to one P-core
(Raptor Cove) or one E-core (Gracemont), best of 5, Δ between 10M and
20M iterations (160M steps) ([[#Checks and one-offs|host chase]]):

| kernel | gem5 Neoverse V2 | i9-14900 P-core | i9-14900 E-core |
|---|---|---|---|
| int load-to-use | 8 | 5.00 | 3.00 |
| FP load + move to GPR | 12 | 8.00 | 10.00 |
| GPR→FP→GPR round trip | 8 | 4.00 | 10.00 |

- Both real cores sit well under the model's 8, and the x86 cores
  are not Neoverse V2: this shows only that a 4–5 cycle L1 hit is
  normal for a current high-end core, not what V2 does.
- The FP rows can't be split into load and move from these kernels
  alone. Assuming the two move directions cost the same, the FP load
  is about 6 on the P-core and 5 on the E-core, above the integer
  load, as on the real V2 (about 6 against 4).

## Recalibration to 4 cycles

`configs/garfield/arm/neoverse_v2.py`: `MemRead` 4 → 1, L1D
`tag_latency` and `data_latency` 4 → 3. The real V2 figure of 4 cycles
was measured by the user. Checked:

- **Kernel**: int 4.00, FP chain 8.00 (= 4 + 4 for `fmov`), fmov 8.00
  cycles per step. `config.ini` shows the new values.
- **SPEC windows** ([[#Checks and one-offs|spec ltu4]]): 6 benchmarks,
  5M warm-up and 10M detailed instructions from each first checkpoint,
  the old latencies against the new. The committed branch counts match
  to 0.01%, so both ran the same code.

| benchmark | IPC old | IPC new | change | memory-order violations |
|---|---|---|---|---|
| 706.stockfish_r | 1.671 | 1.731 | +3.6% | 4896 → 1395 |
| 707.ntest_r | 2.045 | 2.263 | +10.7% | 1138 → 665 |
| 708.sqlite_r | 1.106 | 1.162 | +5.1% | 6566 → 4904 |
| 709.cactus_r | 0.648 | 0.643 | −0.8% | 42 → 36 |
| 710.omnetpp_r | 0.899 | 1.058 | +17.7% | 2515 → 2253 |
| 721.gcc_r | 1.474 | 1.599 | +8.5% | 3710 → 2118 |
| geomean | | | **+7.3%** | |

- **Agentic window** ([[#Checks and one-offs|agentic ltu4]]):
  gin-2121, 10M detailed instructions after the sweeps' 20M warm-up,
  against the resync validation runs of
  [[2026-12-11-neoverse-v2-v26-resync]].
  - `fe8-l1i1-pl1d` ran the same code (47 of 50 blocks match): IPC
    1.804 → 2.189, **+21.3%**. With a perfect L1D every load pays the
    hit latency, so this is close to the upper bound.
  - base (+16.7%) and `fe8-l1i1` (+3.7%) ran different guest code from
    the first block: the window is timing-dependent, and no
    instruction offset realigns it. These numbers mix the latency
    change with a different window. The few blocks that do match rise
    10–14%.
- cactus is DRAM-bound (memory bound 0.50); its small drop comes with a
  higher L1D miss rate (21.6 → 23.3%), plausibly prefetch timing.
- Memory-order violations fall by up to 70%: with shorter load
  latency, fewer loads issue ahead of an older store to the same
  address.

## Conclusions

- The model's L1D load-to-use is now 4 cycles, matching the real V2
  for integer loads. It was 8 between the v26 resync and the
  recalibration, and 6 before the resync.
- Results from before 2026-12-11 (latency 6) and from the resync
  baselines (latency 8) are not comparable with new runs.
- **Store-to-load forwarding now costs 1 cycle**: a forwarded load
  pays only `MemRead`, since it never reaches the cache. That is
  almost certainly too fast. Fixing it needs a measurement on the real
  core and a forwarding latency in the LSQ, which gem5 does not have.
- Misses also got 4 cycles faster (`MemRead` and the tag lookup sit in
  front of the L2). The L2 and L3 latencies were not recalibrated.
- `FloatMemRead` is dead configuration on Arm. A slower FP load (about
  6 on the real core) can only be modelled with an ISA or O3 change;
  FP loads are 4 cycles in the model.

## Checks and one-offs

- **override check**: `config.ini` shows the set latencies on all 3
  load FUs (IQs 6–8) in each run.
- **op-class check**: no `FloatMemReadOp` anywhere in `src/arch/arm`
  (108 `MemReadOp`); it is used only by RISC-V.
- **host chase**: the x86 port of the kernel (same 16 KiB random cycle,
  16 steps per iteration, `gcc -O2`, disassembly checked), run with
  `taskset` + `perf stat -e cpu_core/cycles/u` (CPU 2) or
  `cpu_atom/cycles/u` (CPU 20). All results within 0.004 of an
  integer.
- **spec ltu4**: `fs_run.py` restores of the v26-upgraded copies of
  each benchmark's `0` checkpoint, `--warmup-insts 5000000
  --detailed-insts 10000000`, default options. The old variant runs
  through a wrapper that sets `MemRead` 4 and L1D tag/data 4 before
  instantiation (verified in `config.ini`).
- **agentic ltu4**: `o3-window.sh gin-2121 1 20000000 10000000 200000`
  for base, `fe8-l1i1` and `fe8-l1i1-pl1d`, then `trace_analysis`,
  `trace_view` and `window_view`. Same-code blocks are those whose
  branch and L1I MPKI agree within 10–15%.
