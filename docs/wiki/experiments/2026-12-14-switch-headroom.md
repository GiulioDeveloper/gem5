---
type: experiment
status: open
updated: 2026-12-14
sources:
  - runs/sweep/20261118-1717-fe8-l1i1
  - runs/sweep/20261118-1717-fe8-l1i1-infbtb-inftlb
  - runs/sweep/20261118-1717-fe8-l1i1-pl1i-ptlb
tags: [context-switch, headroom, kernel, front-end, frames]
---

# Context-switch and kernel headroom (2026-12-14)

First reading from the new [[switch-study]] page, on three local 1B
sweeps with infra excluded. Leaving out just the blocks that hold a
context switch raises IPC by 6.9% at fe8-l1i1, keeping 94% of the
instructions. With one block before and one after also left out, the
gain is +10.0% at 87% kept. Infinite BTB+TLB cuts that headroom to
+7.4%, and perfect L1I+TLB to +5.5%. So part of the switch cost is
front-end state, and part is not. Leaving out the blocks over 50% kernel
mode gains only +1.6%. These are ideal, work-mix-confounded bounds from
one window per checkpoint, not measured savings.

## Question

How much could we gain, ideally, from removing the cost of context
switches (and, separately, of kernel-heavy stretches)? Which metrics
carry the gain, and does a configuration that fixes front-end misses
shrink it?

## Setup

- **Sweeps:**
  - `20261118-1717-fe8-l1i1` (A);
  - `20261118-1717-fe8-l1i1-infbtb-inftlb` (B);
  - `20261118-1717-fe8-l1i1-pl1i-ptlb` (C).
  All have the 27 agentic checkpoints, 1B-instruction windows and
  200K-instruction blocks.
- **Method:** [[switch-study]]. Each checkpoint is normalised to its own
  full window in its own sweep. The aggregate is the geometric mean of
  the IPC ratios over the 27 checkpoints, all present in every sweep.
- **Measured:** every slice but the replay infra's and idle, except
  where noted.

## Results

IPC change against the full window (geometric mean of per-checkpoint
ratios), with the mean share of instructions kept in brackets:

| left out | A fe8-l1i1 | B inf. BTB+TLB | C perfect L1I+TLB |
|---|---|---|---|
| switch blocks only | +6.9% (94%) | +5.0% (94%) | +3.7% (94%) |
| 1 before, 1 after, switch block | +10.0% (87%) | +7.4% (87%) | +5.5% (87%) |
| 0 before, 3 after, switch block | +10.3% (84%) | +7.8% (84%) | +5.8% (84%) |
| 3 before, 0 after, switch block | +9.2% (84%) | +6.8% (84%) | +5.1% (84%) |
| blocks over 50% kernel | +1.6% (90%) | +1.6% (90%) | +1.1% (90%) |
| blocks over 20% kernel | +3.2% (74%) | +3.2% (74%) | +2.9% (74%) |

Harness slices only, 1 before and 1 after with the switch block: +11.0%
(85%) in A, +7.4% in B, +5.8% in C, over the 22 checkpoints with enough
harness instructions in every sweep.

### Frames (k = 3, infra excluded)

IPC per block relative to the switch block (offsets −3..3), geometric mean
over the 27 checkpoints of the per-checkpoint frame means:

| frames | −3 | −2 | −1 | 0 | +1 | +2 | +3 |
|---|---|---|---|---|---|---|---|
| A, every frame | 1.62 | 1.56 | 1.41 | 1.00 | 1.39 | 1.62 | 1.70 |
| A, unique | 1.86 | 1.90 | 1.78 | 1.00 | 1.64 | 1.87 | 1.97 |
| C perfect L1I+TLB, every frame | 1.38 | 1.33 | 1.25 | 1.00 | 1.21 | 1.34 | 1.38 |
| C perfect L1I+TLB, unique | 1.51 | 1.50 | 1.43 | 1.00 | 1.32 | 1.44 | 1.46 |

At A, unique frames, relative to block 0 (arithmetic means of ratios,
which lean high when block 0 is small): L1I MPKI 0.28, 0.27, 0.32, 1,
0.36, 0.28, 0.25; iTLB MPKI 0.35, 0.31, 0.37, 1, 0.41, 0.31, 0.28; BTB-miss
mispredicts 0.23, 0.20, 0.25, 1, 0.36, 0.26, 0.23.

Cache hierarchy at A, unique frames, k = 3, relative to block 0
(arithmetic means of per-frame ratios, so values lean high when block 0
is small):

| metric | −3 | −2 | −1 | 0 | +1 | +2 | +3 |
|---|---|---|---|---|---|---|---|
| instruction AMAT | 0.44 | 0.44 | 0.47 | 1 | 0.50 | 0.44 | 0.42 |
| data AMAT | 0.82 | 0.79 | 0.78 | 1 | 0.90 | 0.85 | 0.81 |
| instruction accesses served by the L2 | 0.36 | 0.33 | 0.36 | 1 | 0.48 | 0.39 | 0.35 |
| instruction accesses served by memory | 0.16 | 0.14 | 0.23 | 1 | 0.24 | 0.16 | 0.14 |
| data accesses served by memory | 0.61 | 0.55 | 0.53 | 1 | 0.66 | 0.60 | 0.51 |
| L2 hit rate, instruction | 1.34 | 1.35 | 1.32 | 1 | 1.42 | 1.45 | 1.45 |
| L2 hit rate, data | 1.45 | 1.47 | 1.44 | 1 | 1.21 | 1.30 | 1.42 |
| L1D blocked cycles | 1.90 | 1.61 | 1.39 | 1 | 1.69 | 1.85 | 2.00 |

## Conclusions

*Interpretation, not verified:*
- **The switch block carries most of it.** It gives two thirds of the
  gain at (1, 1). Blocks after the switch add a little more than blocks
  before it (+10.3% vs +9.2% at three blocks each side).
- **Front-end state explains roughly half.** Perfect L1I+TLB removes
  about half of the switch-block gain (+3.7% left of +6.9%). The rest is
  something else, for example kernel work at the switch, data-side
  misses, or work mix.
- **Kernel-heavy blocks are cheap in comparison.** This is not saying
  kernel work is cheap: the kernel-heavy blocks run at an IPC close to
  the rest.

- **The switch block is the trough.** It runs at about half the IPC of
  unique frames' other blocks. The block after it recovers less than the
  block before it (1.64× vs 1.78×). By two blocks after, IPC is back to
  the level before the switch. Front-end misses peak in block 0, 3–4×
  their level two blocks away, and stay higher in the block after. With
  a perfect L1I+TLB the dip is shallower (unique: 1.32–1.51×), so part of
  it is front-end misses.

- **The switch block is a cache-miss spike, mostly on the instruction
  side.** Instruction AMAT is about 2.2× its level in the neighbouring
  blocks. Instruction fetches served by memory are 4–7×, and the L2 hit
  rate is lowest there on both sides. The data side moves less (AMAT
  about 1.2×, memory-served data accesses about 1.7×), and the L1D is
  blocked less in the switch block than around it.

Both readings are open to the work-mix caveat: the blocks left out are
different work, not the same work made slower. The switch block also
holds the kernel's switch path and often the trap that led to it.

## Decisions

- 2026-12-14: a page of its own (`switch.html`), not a section of the
  comparison page (user's request).
- 2026-12-14: the switch block is left out by default, with a toggle
  (user's request). Before and after are independent, up to 8 blocks.
- 2026-12-14: each checkpoint is normalised to its own full window. The
  aggregate is the geometric mean (IPC) or arithmetic mean (other
  metrics) of the ratios, checkpoints weighted equally (user's choice).
- 2026-12-14: the tool filter chooses which slices are measured (a slice
  category or a tool program), not which switches leave blocks out
  (user's choice).
- 2026-12-14: kernel headroom leaves out only the blocks over the
  threshold, none around them (user's choice).
- 2026-12-14: Frames (user's request): a frame is k blocks either side of
  a switch block, metrics relative to block 0. Ratios are taken per frame
  and then averaged (user's choice, over pooling per offset). Switch kinds
  can be filtered, and *unique* frames hold no other switch block. The
  page's measured slices apply, and k goes up to 8 (user's choices). A
  block counts only with a quarter of its instructions in the measured
  set (my choice, against wild ratios).

## Open

- Split the switch-block gain by switch kind (thread, process, kernel
  thread) and by who is switched in.
- Separate the work-mix effect from the switch cost, for example by
  comparing the same process's blocks near and far from switches.
- Run the page on the cluster sweeps (322 checkpoints). The page size
  needs reducing first ([[switch-study]]).
- Split the switch block's direct cost (the switch path and the trap
  before it) from the indirect cost. The task trace counts only
  `__schedule` → `__switch_to`. A tracer update to count the full direct
  path is planned (not started).
