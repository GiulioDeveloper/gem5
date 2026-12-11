---
type: entity
status: current
updated: 2026-12-11
sources:
  - configs/garfield/arm/neoverse_v2.py
  - configs/garfield/arm/cache_hierarchy.py
  - configs/garfield/arm/sim_opts.py
tags: [core, config, neoverse-v2, o3]
---

# The Neoverse V2 model

**What it is:** the gem5 O3 (`ArmO3CPU`) configuration every agentic and
SPEC run uses, `configs/garfield/arm/neoverse_v2.py`: a fork-owned copy of
upstream `configs/common/cores/arm/neoverse_v2.py` (copied 2026-06-27 for
Garfield, resynced with gem5 v26 on 2026-12-11:
[[2026-12-11-neoverse-v2-v26-resync]]), modelled on public Neoverse V2 /
Graviton4 descriptions. Local changes against upstream: LRU replacement
in the L1s (was RRIP), BOP prefetcher moved from L1D to L2, the optional
L3, FUs for `SimdPredAlu` and `Bf16Cvt` (missing upstream; an op class
with no FU stalls O3), L1 TLBs connected to the L2 TLB
([[l2-tlb-disconnected]]), fetch/decode width 8 and a 1-cycle L1I
(defaults since 2026-12-11; before, the `fe8-l1i1` flags), a 4-cycle
L1D load-to-use ([[2026-12-11-load-to-use-latency]]), and the
limit-study variants below. The config
file is authoritative; numbers in older reports that disagree with it are
wrong ([[garfield-overview]]).

## Core

| | value |
|---|---|
| clock | 3 GHz (`--clk-freq`, default) |
| fetch / decode / rename / dispatch / issue / writeback / commit width | 8 / 8 / 8 / 8 / 8 / 8 / 8 (fetch and decode count micro-ops, not instructions: [[2026-11-05-front-end-width]]; 6 / 6 before 2026-12-11, when `--front-end-width 8` became the default) |
| ROB | **320** entries |
| LQ / SQ | 175 / 80 |
| physical int / FP registers | 213 / 188 |
| issue queues | 9 (`Neoverse_V2_IQ0..8`): 4 × 22, 2 × 28, 3 × 16 entries; `LeastLoaded` insertion (since 2026-12-11; was `FirstMatch`) |
| FU latencies | gem5 v26's (since 2026-12-11), e.g. simple and complex `IntAlu` 1, `IntMult` 2, store `MemWrite` 1; see the config. Load `MemRead` is 1 (v26's 4 before the recalibration): it adds to the L1D hit, so load-to-use is 1 + 3 = 4 cycles for integer and FP loads, as on the real core. `FloatMemRead` is unused on Arm ([[2026-12-11-load-to-use-latency]]) |
| memory dependence | StoreSets (LFST 1024, SSIT 1024) |
| trap latency | 13 cycles |

## Front end

- **Decoupled front end** (`decoupledFrontEnd = True`): a BAC stage runs
  ahead of fetch filling a 32-entry FTQ with 64-byte fetch targets
  (`fetchTargetWidth`), and the BTB *detects* branches
  (`requiresBTBHit = True`). See [[decoupled-front-end]] and [[btb]].
- **Branch prediction:** TAGE-SC-L 64 KB, taken-only history, RAS 31
  entries, BTB 12K entries 6-way with 18-bit tags (`NeoverseV2_BTB`,
  `SimpleBTB`).

## Memory hierarchy

Private per core (`NeoverseV2CacheHierarchy`, a classic
`PrivateL1PrivateL2CacheHierarchy`; [[memory-system]]):

| level | size | assoc | latency (tag/data/response) | MSHRs | replacement | prefetchers |
|---|---|---|---|---|---|---|
| L1I | 64 KiB | 8 | 1/1/1 (2/2/2 before 2026-12-11; see [[2026-11-03-perfect-l1i]]) | 16 (12 before 2026-12-11) | LRU | FDP (fetch-directed, from the FTQ) + tagged (degree 2) |
| L1D | 64 KiB | 8 | 3/3/4 (4/4/4 before 2026-12-11) | 16 (12 before 2026-12-11) | LRU | Stride (degree 8) + SMS |
| L2 | 2 MiB | 8 | 11/11/11 | 96 | BRRIP | BOP (degree 1) |
| MMU cache | 8 KiB | 4 | 1/1/1 | 20 | LRU | – |
| L3 (`--enable-l3` only) | 36 MiB shared | 18 | 32/32/32 | 128 | BRRIP | – |
| memory | one DDR5-6400 DIMM (`--mem-type`, two 32-bit subchannels as two controllers, 64 B interleaved), 16 GiB | | | | | |

By default there is no L3. With `--enable-l3` the L2s share an L3
through a coherent crossbar in front of the memory bus. Its parameters
come from the CMN-700 system level cache of Graviton 4, not from the V2
core (Chips and Cheese: 36 MB, 68 cycles load-to-use against 11 for an
L2 hit): the latencies put an L2 miss that hits in the L3 at about 57
extra cycles. The 18 ways are not published: they are chosen to give
36 MiB a power-of-two number of sets. It is non-inclusive non-exclusive,
which in gem5 is `clusivity = "mostly_incl"`: it is filled on misses and
its evictions do not invalidate the L2s. The MMU cache sits in front of the L2 for page-table
walks. Values checked against a baseline sweep's `config.ini`
(2026-10-29). The indirect predictor is ITTAGE since 2026-12-11 (before,
`SimpleIndirectPredictor`, 256 sets × 2 ways). TLBs: [[tlb-hierarchy]] (48-entry L1 iTLB and dTLB, 2,048-entry
8-way shared L2 TLB, zero-latency L2 hits).

## Switches (`sim_opts.py`, shared by `virt_run.py`, `fs_run.py`, `se_run.py`)

| flag | effect |
|---|---|
| `--disable-fdp` | decoupled front end and the FDP prefetcher off (the tagged L1I prefetcher stays) |
| `--disable-l1d-prefetch`, `--disable-l2-prefetch` | detach those prefetchers |
| `--disable-l1i-prefetch` | detach the L1I next-line tagged prefetcher (2026-11-13; before, it had no switch) |
| `--disable-prefetch` | every cache prefetcher off: FDP's L1I prefetcher, the L1I tagged prefetcher, L1D Stride+SMS and L2 BOP; the decoupled front end stays on, unlike `--disable-fdp` (2026-11-13). With FDP and the tagged prefetcher both off the L1I's `prefetcher` is `Null`. See [[2026-11-13-no-prefetch-cache-hierarchy]] |
| `--infinite-btb` | [[infinite-btb-model]] instead of the 12K BTB |
| `--infinite-tlb` | [[infinite-l2-tlb]] instead of the 2K L2 TLB |
| `--perfect-tlb` | every demand TLB miss of the O3 core is served by a zero-time functional walk (`ArmMMU.perfect_tlb`), so translations always hit, cold and post-`TLBI` misses included; prefetch translations still drop on a miss; counted in `mmu.perfectWalks`; exclusive with `--infinite-tlb`. See [[2026-11-02-perfect-l2]] |
| `--cache-scale N` (1, 2, 4, 8, 16) | multiplies the L1I, L1D and L2 sizes by N (more sets; associativity and latencies unchanged); first used in [[2026-10-23-rubocop-15g-cache-btb-tlb]] |
| `--perfect-l2` (`--perfect-l2-cycles N`, default 11) | no L2 and no per-core L2 crossbar: the L1s and MMU cache sit on a membus timed like the L2 crossbar, in front of a `SimpleMemory` of N core cycles, so every L1 miss costs an L2 hit, cold misses included; replaces `--mem-type`. See [[2026-11-02-perfect-l2]] |
| `--perfect-l1i` (`--perfect-l1i-cycles N`, default the L1I hit latency: 1, 2 before 2026-12-11) | O3 fetch reads every fetch block functionally and delivers it after N cycles (`perfectICache`), so the L1I always hits, cold misses included; the caches see no instruction traffic, so data gets the whole L2; the FDP prefetcher is detached, the decoupled front end stays on; counted in `fetch.perfectICacheReads`. See [[2026-11-03-perfect-l1i]] |
| `--enable-l3` (`--l3-size`, `--l3-assoc`) | adds the shared L3 above (default 36MiB, 18 ways). Size / (64 B × ways) must be a power of two: with 18 ways use 9, 18, 36 or 72MiB, or also set `--l3-assoc`. Not scaled by `--cache-scale`; rejected with `--perfect-l2` (2026-12-07) |
| `--front-end-width N` | sets `fetchWidth` and `decodeWidth` to N micro-ops (default 8 since 2026-12-11, 6 before). gem5 cracks at fetch, so at 6 rename (8) never fills. See [[2026-11-05-front-end-width]] |
| `--l1i-cycles N` | sets the real L1I's tag, data and response latency (default 1 since 2026-12-11, 2 before). See [[2026-11-03-perfect-l1i]] |
| `--clk-freq`, `--mem-type`, `--mem-size` | clock, DRAM preset, guest RAM (must match the checkpoint) |
| `--progress-interval` | heartbeat with IPC and KIPS; always use `10kHz` on restores |

The Garfield mechanisms (`--ghost-exec`, `--use-mrn`, `--use-vp`, ...) are
still in the code, off by default ([[garfield-overview]]).
