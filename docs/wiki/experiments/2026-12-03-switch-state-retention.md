---
type: experiment
status: draft
updated: 2026-12-09
sources:
  - runs/sweep/20261127-1529-fe8-l1i1-trace
  - "[[2026-12-01-switch-causes]]"
  - "[[2026-10-26-rubocop-instruction-footprint]]"
  - "[[pc-trace]]"
  - src/cpu/pred/simple_btb.cc
  - analysis_scripts/tasktrace/switch_footprint.py
  - "[[btb-miss-trace]]"
  - runs/sweep/20261207-1424-fe8-l1i1-btbmiss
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

> [!conflict] BTB results here predate the BTB duplicate fix
> The BTB miss figures on this page (from [[btb-miss-trace]]) were
> measured before the v26 merge (2026-12-09), when `SimpleBTB` could hold
> duplicate entries ([[btb#Facts about gem5's BTB that matter]]). The miss
> rate and the share of misses on branches seen before are likely
> inflated. Not remeasured yet.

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

### BTB misses by where the branch was taken before (2026-12-07)

New tool, [[btb-miss-trace]]: gem5 records every committed taken branch
that missed in the BTB, matched exactly to the PC trace. First look, one
100M-instruction rubocop window (not the traced sweep): 81% of OpenCode's
BTB misses are on branches already taken. Of those, the thread last took
the branch in its previous slice for 18% and in an earlier slice for 66%;
42% would have hit in a fully associative LRU BTB of the same size. Only
9% of the misses fall in the first 16K instructions after a switch-in.
Numbers and caveats: [[btb-miss-trace#First look: rubocop-13560, 100M
instructions (2026-12-07)]].

### BTB misses across the 27 agentic tasks (2026-12-08)

`runs/sweep/20261207-1424-fe8-l1i1-btbmiss`: the traced fe8-l1i1 baseline
(27 tasks, settle 1, 20M warm-up, 1B detailed, `--front-end-width 8
--l1i-cycles 1`) rerun with `--btb-miss-trace`. Stats and PC traces are
identical to the baseline's (*suite no-perturbation*); every record matched
the PC trace and the in-window records equal `mispredictDueToBTBMiss` in
every run (*suite stat check*). Pooled over the 27 windows (27.0G
instructions), replay driver left out: 18.2M misses, 0.90 per 1,000
instructions (*suite tally*). Interactive page:
`summary/btb_miss_origin.html` in the sweep.

| group | misses | per 1K | taken before | this slice | previous slice | older slice | only other threads | stack dist. < 12K | < 24K | < 48K |
|---|---|---|---|---|---|---|---|---|---|---|
| OpenCode | 11.95M | 1.06 | 91% | 16% | 16% | 66% | 3% | 30% | 54% | 76% |
| OpenCode's git | 1.76M | 0.82 | 67% | 12% | 13% | 9% | 66% | 35% | 62% | 84% |
| tools | 3.77M | 0.56 | 90% | 57% | 23% | 15% | 5% | 61% | 85% | 94% |
| other user | 0.37M | 2.65 | 77% | 4% | 32% | 53% | 11% | 34% | 54% | 69% |
| kernel threads and idle | 0.36M | 5.93 | 96% | 0% | 61% | 35% | 5% | 28% | 68% | 88% |
| all but the driver | 18.20M | 0.90 | 88% | 24% | 18% | 50% | 8% | 37% | 61% | 81% |

The slice columns and the stack distances are shares of the misses on
branches taken before. 10% of the misses are on branches never executed
before in the trace, 1% on branches executed but never taken.

- **Almost every miss is a branch taken before**: 88% (OpenCode 91%). The
  BTB agrees: 89% of the misses are on evicted entries, 11% cold.
- **Mostly from far back**: for OpenCode, the thread last took the branch
  in an older slice than its previous one for 66% of these misses. Keeping
  or restoring the last slice's state would reach at most the 16% from the
  previous slice. Tools are the exception: 57% of their misses come from
  the same slice.
- **Mostly beyond the BTB's reach**: 37% of these misses have a stack
  distance below 12K, so a fully associative LRU BTB of the same size
  would have held them. 61% are within 24K and 81% within 48K (OpenCode
  30%, 54%, 76%). The other 63% are capacity misses at 12K entries. The
  37% within reach are conflict misses, replacement misses or wrong-path
  pollution; these runs cannot split them.
- **Switch-in is not where the misses are**: the miss rate in the first
  1K instructions of a slice is 12 to 29 per 1,000 instructions against
  about 1 later. But the first 16K instructions hold 1% of OpenCode's
  instructions and 9% of its misses. Short-lived processes (other user
  processes 32%) and kernel threads (88%) are the exception.
- **Evictions follow instruction share**: by group, the slice running
  at the eviction matches the instruction share: OpenCode 59% of the
  evictions against 53% of the instructions, OpenCode's git 7% and 7%,
  tools 19% and 18%, the replay driver 13% and 20%. A thread evicts its
  own entries more often than its share (55% against 38%; with its
  process, 74% against 59%), as expected: what evicts an entry is what
  ran since its last use, mostly the thread itself. No group evicts
  far beyond its share.
- **Wrong path**: 23% of the evicting branches did not commit within 10K
  cycles. The share is the same whichever thread evicted. 18% of the
  evicting branches are kernel code. 31% of the evictions happened in the
  slice of the miss (OpenCode 24%, tools 63%).
- **Spread across tasks**: the miss rate without the driver ranges from
  0.03 to 1.72 per 1,000 instructions. Tool-heavy windows (json-4237,
  immutable-js-2006, fmt-3901, lombok-3479, gson-2134) have 54% to 77% of
  their misses within 12K. In axios-5892 and bat-2835 the replay driver
  ran most of the window, so their non-driver misses are few (48K and 37K).

Provisional. For this BTB and these windows, the misses would be
avoidable through capacity (a larger or second-level BTB, or prefilling
from older history) more than through switch-time save and restore.

#### Coverage against size, and the switch-out side (2026-12-08)

The pass now also classes every committed taken branch and records, at
each switch-in, the distinct taken branches the thread took in its last N
slices ([[btb-miss-trace]]). The same sweep
was rejoined; the new outputs were checked against a brute-force recount
(*taken-class check* on [[btb-miss-trace]]). Pooled, OpenCode:

| last N slices | 1 | 2 | 4 | 8 | 16 | 32 | 64 |
|---|---|---|---|---|---|---|---|
| distinct taken branches, mean | 2.2K | 3.7K | 5.8K | 8.8K | 13.0K | 18.1K | 23.8K |
| median per switch-in | 0.7K | 1.7K | 3.0K | 6.5K | 10.9K | 14.1K | 17.6K |
| misses last taken 1 to N slices ago | 14% | 26% | 37% | 48% | 59% | 65% | 71% |

User and kernel code together; the BTB holds 12K. All groups but the
driver: 1.8K, 2.8K, 4.2K, 6.1K, 8.5K, 11.5K, 14.7K, covering 16% to 58%.
Tools: 2.8K to 8.7K, covering 21% to 34% (most of their misses are from
the same slice).

- **Coverage costs capacity**: the last 4 slices hold 5.8K distinct
  taken branches on average (median 3.0K), half the BTB, for at most 37%
  of OpenCode's misses. Past 8 slices the set outgrows the BTB (13K at 16)
  while the coverage gains shrink. An upper bound only: how much of a set
  is still resident, and what it would displace, needs the replay model.
- **All taken branches**: 98% of the committed taken branches were
  already taken earlier in the same slice, and miss 1.5 per 1,000. The
  others are a branch's first take in a slice, so they count the distinct
  branches the slice takes back from earlier ones. Those miss far more
  often the older they are: 24% when last taken 1 slice ago, 48% at 2,
  61% at 3–4, 66% to 69% beyond (OpenCode; all groups alike).
- **Before switch-out**: the miss rate rises in the last 16K instructions
  before a switch-out (OpenCode 6 to 16 per 1,000 instructions, against
  about 1 overall). That stretch is mostly kernel code, the path into the
  scheduler. It holds 0.9% of the instructions.
- **Where the returning branches were last taken**: for OpenCode's misses
  on branches from an earlier slice, the last take was within the last 16K
  instructions before that slice's switch-out for 13%, within 128K for
  34%, within 1M for 67%. In those spans a slice commits on average 0.6K,
  1.1K and 1.7K distinct taken branches (a mean over slices, short ones
  included). The end of a slice is not where the returning branches
  concentrate.

Provisional, as above.

## Conclusions

None yet.

The paper's motivation deck, [[2026-12-07-paper-motivation]], builds on
the slice-age results above.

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

- Split the BTB misses within a 12K LRU's reach (37%) into set conflicts,
  replacement and wrong-path pollution: replay the committed taken
  branches through a 12K 6-way LRU model with `SimpleBTB`'s indexing and
  compare.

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

- **suite no-perturbation**: the 27 runs of the BTB miss sweep against the
  baseline sweep: every non-host column of `stats.tsv` and the whole PC
  trace identical.
- **suite stat check**: per run, the records with `mispred` = 1 committed in
  the stats window equal `mispredictDueToBTBMiss_0::total` summed over the
  blocks (27 of 27); `btb_miss_origin.py` matched every record (27.9M).
- **suite tally**: a Python script (not kept) over the 27 `misses.csv` and
  `slices.tsv`: counts pooled per group. The expected eviction shares give
  each miss the instruction share, in the stats window, of the missing
  thread, of its process and of each group.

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
