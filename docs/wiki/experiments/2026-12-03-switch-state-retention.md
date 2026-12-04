---
type: experiment
status: draft
updated: 2026-12-03
sources:
  - runs/sweep/20261127-1529-fe8-l1i1-trace
  - "[[2026-12-01-switch-causes]]"
  - "[[2026-10-26-rubocop-instruction-footprint]]"
  - "[[pc-trace]]"
  - src/cpu/pred/simple_btb.cc
  - analysis_scripts/tasktrace/switch_footprint.py
  - runs/sweep/20261127-1529-fe8-l1i1-trace/agentic/rubocop-13560/switch_footprint/
tags: [context-switch, front-end, btb, icache, itlb, ras, design]
---

# Saving and restoring front-end state across context switches (design)

**Status: design, nothing run yet beyond a first look.** The study asks
whether a core could recover performance if, on top of the architectural
state, it saved a thread's front-end microarchitectural state (L1I lines,
BTB entries, direction-predictor state, RAS, iTLB entries) when the thread
leaves the core and restored it when the thread returns. It has three
phases with a go/no-go decision after each: an offline model on the
existing PC traces, an oracle save/restore in gem5, then realistic
mechanisms. A first look at existing data shows that returning threads are
common and their slices short, and that a per-thread "private" model is the
wrong counterfactual: it hides the constructive sharing of kernel code and
of code shared between OpenCode's threads.

## Question

For a thread that returns to the core after a switch:

1. **What comes back?** What share of the front-end footprint of the slice
   (lines, taken branches, conditional branches, pages, return addresses)
   was used in the thread's earlier slices (*reuse*), and how much of it is
   still resident in each structure when the thread comes back
   (*survival*)? Restoring can only win *reuse − survival*.
2. **When is it used?** How reuse builds up over the first 1K / 10K / 100K
   instructions after switch-in, and how large a snapshot (the M most
   recently used entries at switch-out) captures most of it. This sets the
   size of the snapshot and how fast a restore must finish.
3. **What is it worth?** The misses, then the cycles, that a zero-cost
   restore removes, by structure, switch kind and cause
   ([[2026-12-01-switch-causes]]), and whether a realistic mechanism keeps
   enough of it to pay for its storage and bandwidth.

Spawn and exec switches are out of scope: a new process has no earlier
slice to restore. Keeping code warm across invocations of the same binary
(git, docker) is a separate question ([[2026-10-26-rubocop-instruction-footprint]]).

## Setup (planned)

- **Runs:** the traced fe8-l1i1 baseline,
  `runs/sweep/20261127-1529-fe8-l1i1-trace` (27 agentic tasks × 1B
  detailed instructions, O3, PC trace v3 with commit ticks). The replay
  infra (`process_views.entity` group `driver`) is excluded, as in
  [[2026-12-01-switch-causes]], and reported separately.
- **Snapshot key:** both the thread (pid) and the address space (tgid).
  OpenCode's threads share code, so a per-process snapshot may capture most
  of the benefit with fewer snapshots.
- **User and kernel code apart:** kernel code is shared by every thread and
  partly rewarmed by the switch path itself; a snapshot of user state only
  is the cheaper design point.

### Phase 1: offline model on the PC traces (no new simulation)

A new pass over each `pc_trace.zst` (separate from `pc_footprint`, so that
pass stays stable). It replays the committed stream through simple models
of each structure and runs **three policies on the same stream**:

| policy | at switch-in | what it gives |
|---|---|---|
| baseline | nothing | misses as the shared stream sees them |
| flush | the incoming thread's entries are invalidated | sensitivity: how much warm state matters at all |
| oracle restore (M) | the thread's M most recently used entries from its last switch-out are made most recently used | the gain from a zero-cost restore of a snapshot of size M |

Models: L1I as LRU over 64-byte lines (64K, and 8-way set-associative to
match [[neoverse-v2]]); BTB over taken branches (12K entries, 6-way, as
`NeoverseV2_BTB`); iTLB over 4 KiB pages (48 entries, then the 2,048-entry
L2 TLB); RAS as a 31-entry stack replayed from calls and returns. M swept
over 64, 256, 1K entries and the whole structure.

Outputs per switch-in: misses in the first 1K / 10K / 100K instructions and
in the whole slice under each policy; the share of restored entries used
before eviction (how much restore bandwidth is wasted); slice length and
the instructions the thread was away. Aggregated per group, switch kind and
cause.

The direction predictor (TAGE-SC-L) cannot be modelled credibly offline
and goes to phase 2.

**Gate:** if oracle restore removes less than ~10% of the front-end misses
of returning slices with infra excluded, or those misses are a small share
of all misses, stop or narrow to the structures that do show a gap.

### Phase 2: oracle save/restore in gem5

A zero-cost save/restore at `__switch_to`, where the [[task-tracer]]
already hooks: copy a structure's state out per pid at switch-out and back
at switch-in. Per structure (BTB, TAGE-SC-L tables and histories, RAS,
iTLB, L1I) and all together, against the baseline and a flush-at-switch
configuration. The L1I needs a design choice: install the saved lines
instantly (oracle) or issue them as prefetches (timed).

Same 27 checkpoints, 1B windows, paired per checkpoint
([[comparing-configurations]]). Metrics: cycles of non-infra instructions,
and cycles in the first N instructions after each switch-in from the commit
ticks ([[pc-trace#Commit ticks]]), by kind and cause.

**Gate:** if the oracle for all structures gains less than ~1–2% of
non-infra cycles, the idea is not worth a realistic design on this
workload.

### Phase 3: realistic mechanisms

Snapshot size and format, where it lives (memory, L2, a dedicated buffer),
restore bandwidth and latency, restore at the switch or lazily at the
return to user, and the cost against the alternatives: a larger BTB or L2,
ASID-tagged predictors, partitioning, and the prefetchers already present
(FDP may already rebuild L1I state quickly after a switch,
[[fdp-value]]).

Prior work to read first (recalled, not checked; to be added to
`docs/raw/`): branch-predictor state retention across switches (the Branch
Retention Buffer, Vougioukas et al., HPCA 2019), cache restoration for
partitioned virtualized systems (Daly and Cain, HPCA 2012), and temporal
instruction streaming (TIFS, PIF), which records and replays a thread's
instruction stream.

## First look (2026-12-03, from existing outputs)

**Slices and time away** (switch-in events of the 27 `tasktrace.jsonl`,
instructions; slice and gap tally):

| incoming group | switch-ins | returning | slice p10 / p50 / p90 | away p10 / p50 / p90 |
|---|---|---|---|---|
| OpenCode | 9,506 | 97% | 3.0K / 22K / 4.1M | 3.0K / 73K / 13.7M |
| other user | 4,735 | 86% | 5.3K / 69K / 7.4M | 4.3K / 363K / 76M |
| kernel threads | 4,441 | 97% | 2.9K / 4.2K / 32K | 12K / 10.5M / 39M |
| infra (by name) | 25,262 | 97% | 4.2K / 8.1K / 308K | 4.3K / 104K / 3.8M |

- Almost every switch-in is a returning thread. OpenCode's median slice is
  22K instructions after a median absence of 73K: short enough that the
  state it left could still be partly resident, and short enough that a
  cold start is a large share of the slice.
- **Slice lengths are heavily skewed; the mean is not typical.** Per
  outgoing slice (slice and gap tally):

  | group | slices | median | mean | instruction-weighted median | slices < 100K | their share of instructions |
  |---|---|---|---|---|---|---|
  | OpenCode | 9,355 | 22K | 1.2M | 8.3M | 66% | 1.1% |
  | other user | 4,726 | 69K | 2.2M | 14M | 53% | 0.5% |
  | kernel threads | 4,440 | 4.2K | 14K | 55K | 98% | 78% |
  | infra (by name) | 25,396 | 8.1K | 218K | 3.3M | 70% | 4.0% |

  The sweep comparison's *time between switches* is a mean per slice
  category ([[metric-definitions]]), which is why slices read as ~1–2M
  instructions there. Most switches start a short slice, but most
  instructions run in slices of several million. So a restore helps many
  switches and few instructions: phase 1 must report its gain both per
  switch and as a share of all non-infra cycles, and the gate uses the
  latter.

**Private vs shared LRU misses** (the per-thread columns of each run's
`footprint/threads.csv`, instruction-weighted; private = the thread's
stream alone, shared = the interleaved stream; private-vs-shared tally):

| group | instructions | L1I 64K shared / private MPKI | L2 2M shared / private MPKI |
|---|---|---|---|
| OpenCode | 11.6G | 5.23 / 5.18 | 0.43 / 0.26 |
| other user | 10.6G | 4.11 / 4.07 | 0.23 / 0.33 |
| all | 27.9G | 4.65 / 4.54 | 0.41 / 0.47 |

- At 64K the shared stream adds only ~1% misses for user threads: the L1I
  is mostly refilled within a slice anyway, so a full restore would gain
  little there unless it is timely.
- At 2M, OpenCode loses 40% of its instruction-line misses to other
  threads, while the other groups *gain* from sharing (private is worse):
  the private view counts the kernel code and the code shared between
  threads of one process as cold for each thread. So private − shared is
  not an upper bound on what a restore gains; phase 1 needs the
  restore-on-switch-in policy above, applied to the shared stream.
- Caveats: fully associative LRU, instruction lines only, no prefetch and
  no wrong path; settle and warm-up included; infra grouped by process name
  here, not by `process_views.entity`. A first look, not a result.

## Modelling facts and confounders

- **gem5's BTB has no ASID**: `SimpleBTB` tags entries by PC and hardware
  thread id only (`src/cpu/pred/simple_btb.cc`), so on a process switch the
  incoming process can hit the previous process's entries at the same
  virtual address. Real cores tag by ASID/VMID, or flush the predictors on
  a process switch as a Spectre-v2 mitigation; a flush-on-process-switch
  baseline is the realistic one for a hardened system, and it makes restore
  more attractive. Which one the Neoverse V2 does is not checked.
- The replay infra takes part in 66% of all switches
  ([[2026-12-01-switch-causes]]); it is a replay artefact and is excluded.
- The single vCPU inflates switch counts against a multi-core deployment
  ([[task-tracer#Known limits]]); on many cores, migration would add a
  second use for the same snapshot.
- The offline models have no prefetchers and no wrong path; phase 2 checks
  them.
- Code is counted by virtual address ([[pc-trace#Footprint, hit rates and branches]]).

## Results

### Footprint before and after a switch, rubocop-13560 (2026-12-03)

Measured from the trace, with no structure model: for each slice of a
thread, the code and branches it touches, user and kernel apart, as they
accumulate from the switch-in; for a *returning* slice (the thread ran
before, no exec in between), the share already used in the thread's
previous slice (**prev**), only in an earlier one (**older**), or never
(**new**). Tool: `analysis_scripts/tasktrace/switch_footprint.py`
([[run-and-analysis-scripts]]); output
`runs/sweep/20261127-1529-fe8-l1i1-trace/agentic/rubocop-13560/switch_footprint/`
(`summary.md` has every table, including lines and branches by type for
each group; `report.html` shows them as interactive charts). One task, slices in the stats window, replay driver left out.

| group | returning slices | median length | median away | median CPI, first 1K / 16K / whole slice |
|---|---|---|---|---|
| OpenCode | 481 | 75K | 201K | 2.36 / 2.78 / 1.20 |
| OpenCode's git | 13 | 1.5M | 9.1M | 6.45 / 3.46 / 1.37 |
| other user | 25 | 15K | 256K | 6.18 / 2.21 / 2.84 |
| kernel threads and idle | 187 | 4.2K | 11.6M | 6.27 / 2.47 / 3.11 |

OpenCode's returning slices, distinct instructions first touched within
the first N instructions (mean per slice) and their history:

| first N | user | prev | older | new | kernel | prev | older | new |
|---|---|---|---|---|---|---|---|---|
| 1K | 48 | 53% | 44% | 3% | 913 | 92% | 8% | 0% |
| 16K | 2.5K | 32% | 63% | 5% | 2.9K | 77% | 20% | 2% |
| 256K | 9.0K | 22% | 72% | 7% | 4.2K | 68% | 29% | 3% |
| whole slice | 19K | 25% | 66% | 10% | 6.4K | 62% | 35% | 3% |

Of the user instructions an OpenCode slice reuses from the thread's
previous slice, the share last used within the last N instructions before
that slice's switch-out: 2% (4K), 15% (16K), 31% (64K), 41% (256K), 57%
(1M).

- **Almost nothing is new when OpenCode comes back**: 90–97% of the user
  code it touches, and 97% or more of the kernel code, the thread had
  already run. Lines and branches of every type show the same split
  (taken conditional branches: 23–30% prev, 65–66% older).
- **But most of it comes from older slices, not the previous one**: only
  25–53% of the user code was in the slice just before. A thread's
  working set is spread over its history; a snapshot of the last slice
  would cover a minority of what comes back.
- **How many slices ago** (age: the thread's own slices since it last used
  the item; 1 = the previous slice). OpenCode, user instructions:

  | first N | 1 | 2 | 3–4 | 5–8 | 9–16 | 17–32 | 33–64 | 65+ | never |
  |---|---|---|---|---|---|---|---|---|---|
  | 16K | 32% | 27% | 12% | 10% | 5% | 5% | 2% | 2% | 5% |
  | whole slice | 25% | 18% | 12% | 12% | 8% | 7% | 5% | 3% | 10% |

  Cumulatively, the last 2 / 4 / 8 / 16 slices hold 59 / 71 / 81 / 86% of
  what the first 16K instructions touch (43 / 55 / 67 / 75% over the whole
  slice). Lines and taken branches split the same way; taken indirect
  jumps and returns are more recent (51% and 44% from the previous slice at
  16K). Kernel code is 77% from the previous slice at 16K. The reuse is
  spread over the thread's recent slices rather than concentrated in the
  last one.
- **And not from the end of the previous slice**: what returns from that
  slice was mostly used well before its switch-out (31% within the last
  64K instructions). An MRU snapshot of the last N instructions captures
  little of it.
- **The first 1K instructions are almost all kernel** (913 of ~960
  distinct), the same return path every time (92% prev). The cold cost
  shows later: OpenCode's median CPI over its first 16K instructions
  (2.78) is worse than over the first 1K (2.36) and 2.3× its
  whole-slice CPI (1.20). These are commit-tick cycles of the real O3
  run; which structure causes them is not known from this pass.
- Caveats: one task; history is per thread, so code another OpenCode
  thread ran meanwhile counts as old but may still be warm (and kernel
  code is shared by every thread); "used before" says nothing about
  whether it is still resident. A branch right before an exception entry
  is not marked taken at that execution (13,409 such cases in the trace).

### Across the 27 agentic tasks (2026-12-03)

`switch_footprint.py` on every run of the traced sweep (27.94G
instructions, 43,971 slices; per run `<run>/switch_footprint/`), and one
page over all of them, `runs/sweep/20261127-1529-fe8-l1i1-trace/summary/switch_footprint.html`
(task selector: all tasks pooled, every slice counting once, or one task).
Returning slices in the stats windows, replay driver left out.

| group | returning slices | median slice | median away | median CPI, first 16K / whole |
|---|---|---|---|---|
| all but the driver | 15,571 | 13K | 232K | 2.45 / 1.42 |
| OpenCode | 9,085 | 22K | 73K | 2.83 / 1.13 |
| OpenCode's git | 558 | 425K | 1.19M | 2.44 / 1.44 |
| tools | 1,348 | 325K | 320K | 1.13 / 0.84 |
| other user | 374 | 13K | 28M | 2.45 / 6.35 |
| kernel threads and idle | 4,206 | 4.3K | 10.6M | 2.31 / 3.28 |

Distinct user instructions by how many of the thread's slices ago they were
last used (pooled):

| group | first N | 1 | 2 | 3–4 | 5–8 | 9–16 | 17–32 | 33–64 | 65+ | never |
|---|---|---|---|---|---|---|---|---|---|---|
| OpenCode | 16K | 36% | 28% | 11% | 8% | 6% | 3% | 3% | 1% | 4% |
| OpenCode | whole | 23% | 17% | 12% | 11% | 10% | 7% | 6% | 3% | 11% |
| tools | 16K | 83% | 10% | 2% | 1% | 0% | 0% | 0% | 0% | 3% |
| tools | whole | 64% | 12% | 5% | 3% | 1% | 0% | 1% | 0% | 13% |
| all but the driver | 16K | 44% | 25% | 10% | 6% | 5% | 3% | 3% | 1% | 4% |

- **Rubocop is typical for OpenCode.** Over the 17 tasks with 200 or more
  returning OpenCode slices, the first 16K instructions take 25–51% of
  their user code from the previous slice, 79–95% from the last 8 slices,
  and 2–6% is new. Tasks with a handful of OpenCode slices vary widely.
- **Tools look different**: long slices (median 325K), and 83% of the code
  of their first 16K instructions comes from the previous slice. A tool
  process runs a few long slices of its own code, while OpenCode's threads
  hand the CPU back and forth and cycle through a larger working set.
- **Kernel code** comes 82% from the previous slice in the first 16K, in
  every group.
- **Cold start**: the median CPI over the first 16K instructions after
  switch-in is 1.7× the whole-slice median overall, 2.5× for OpenCode.
- Caveats as above; pooled numbers weigh tasks by their slices.

## Conclusions

None yet.

## Decisions

- 2026-12-03: three phases with a gate after each; offline model first, on
  the existing traced sweep, so no new simulation is needed to decide
  whether to go on.
- 2026-12-03: the counterfactual is a restore at switch-in applied to the
  shared stream, not the per-thread private stream (first look).
- 2026-12-03: snapshots keyed by both pid and tgid; user and kernel code
  reported apart; infra excluded; spawn and exec out of scope.
- 2026-12-03: before any model, measure on the trace what comes back
  after a switch (user's choice): per thread, prev / older / new by first
  touch, on one task (rubocop-13560) first.

## Open

- Add a per-process
  (tgid) history next to the per-thread one, so code another OpenCode
  thread ran counts as shared.

- Phase 1 pass: write it, check it (baseline policy against the
  `pc_footprint` shared misses; flush and full restore on a hand-made
  stream), run it on the 27 traces.
- Does the Neoverse V2 tag its BTB and predictors by ASID, or flush on a
  process switch? Decides the realistic baseline.
- Read the prior work above into `docs/raw/`.

## Checks and one-offs

- **switch-footprint check**: a brute-force Python recount over the first
  20M lines of the rubocop trace: per-slice instruction, line and branch
  classes identical in all 973 cells of 43 slices; *before* totals equal
  each slice's footprint and *rdist* totals its prev count; 642 cycle
  checkpoints equal to the commit-tick differences; taken ≤ executed.

- **slice and gap tally**: a Python script (not kept) over the switch
  events of the 27 `tasktrace.jsonl`; per incoming pid, instructions since
  its last switch-out and until its next switch-out; groups by process name.
- **private-vs-shared tally**: a Python script (not kept) over the 27
  `footprint/threads.csv`; per-thread MPKI weighted by the thread's
  instructions, kernel threads apart.
