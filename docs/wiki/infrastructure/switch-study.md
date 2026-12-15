---
type: howto
status: current
updated: 2026-12-14
sources:
  - analysis_scripts/tasktrace/switch_study.py
  - analysis_scripts/tasktrace/switch_view.html
tags: [sweep, context-switch, headroom, frames, viewer]
---

# Context-switch study page

`switch_study.py` builds `switch.html`, a page of its own for
context-switch questions over one or more agentic sweeps. It is separate
from the comparison page ([[sweeps]]) to keep that one clean. Its first
section, **Headroom**, shows how the metrics change when stats blocks are
left out: the blocks around context switches, or the kernel-heavy blocks.
Its second section, **Frames**, shows each metric block by block around a
switch, relative to the switch block. It works on local and cluster
sweeps alike. Study and first numbers: [[2026-12-14-switch-headroom]].

```sh
python3 analysis_scripts/tasktrace/switch_study.py A [B ...] [-o OUT] \
    [--labels A,B,...] [--max-blocks 8] [-j 8] [--force] \
    [--inline] [--sets noinfra,all,...]
```

`OUT` defaults to `<A>/switch`. It holds `switch.html` and the folder
`switch.data/`, one script per sweep and measured set. The page loads the
scripts of the shown sweeps for the chosen set when it needs them, so
keep the two together. A page opened without its folder (downloaded or
forwarded alone) shows no data. `--inline` writes one self-contained
`switch.html` instead: the values sit in JSON blocks that the page decodes
when it needs them. Inline pages are large, so `--sets` limits the
measured sets. The 12 local sweeps with only `noinfra` make 30 MB; with
four sets, 102 MB. Each sweep's per-run results are cached
in `<sweep>/summary/switch_study.json`. A run is recomputed when the cache
was written with another `--max-blocks` or format version, or with
`--force`. Reading a 27-checkpoint 1B sweep takes about 20 s with 8
workers. Only agentic runs with a task trace are read; SPEC has no
switches.

## What is computed

Per run, sweep and **measured set**, at every setting, the absolute value
of each metric:
- **Metrics** (45 since 2026-12-14):
  - IPC and the user-mode share;
  - top-down Level 1;
  - L1I, iTLB, L1D, L2 and dTLB MPKI;
  - I-cache stall cycles, branch MPKI and BTB-miss mispredicts;
  - L1I and L1D miss latency;
  - the cache hierarchy as on the comparison page ([[sweeps]]),
    instruction and data sides: AMAT and its parts, the served-from shares
    (L1, L1 in flight, L2, L2 in flight, memory, ownership) and the L2
    hit rate;
  - the L1I, L1D and L2 blocked cycles, without their MSHR, target-list
    and write-buffer parts.

  A value that comes out not a number (0/0 in a cache part) counts as
  missing.
- **Coverage:** the share of the set's instructions kept.

The sets:
- **Whole window**: every block whole, with core cycles. Infra and idle
  are included.
- **Without replay infra** (default): every slice but the replay infra's
  and the idle task's.
- **One slice category**: harness, tools, harness git, replay infra or
  other.
- **One tool program**: the processes of the tools category with that
  name.

Slices are measured as in [[sweeps]]: cycles come from their simulated
time, and a kept block's events are shared out across its slices by
instruction overlap. A set with under 1M instructions kept has no value.

**Around context switches.** A *switch block* holds at least one context
switch of any kind (all switches count, infra's included). The setting
(before b, after a, switch block s) leaves out the b blocks before each
switch block and the a blocks after it, plus the switch block itself
when s is set (the default). Blocks before a window's first switch, or
after its last, count as far from any. With s set, b = a = k − 1 is the
comparison page's edge setting k. The settings cover 0..K blocks each
side (K = 8 by default). They are computed together: each block is
grouped by its distance from the previous and the next switch block, and
2-D prefix sums over the groups give every setting.

**Kernel-heavy blocks.** At threshold x (0 to 100% in 5% steps), every
block whose committed instructions are more than x kernel mode is left
out. The kernel share is 1 − `numUserInsts` / instructions, per block and
whole, whichever set is measured. Only those blocks are dropped, none
around them; at 100% nothing is.

**Frames.** A frame is a switch block (block 0) and the k blocks before
and after it. In every frame, each block's metric is divided by the same
frame's block-0 value; the ratios are averaged over the run's frames
(geometric mean for IPC, arithmetic otherwise). The user chose
per-frame ratios over pooling per offset. Frames are computed per switch
kind: all, or the switch blocks holding a thread, process or kernel-thread
switch. A block holding a kernel thread's switch into another process
counts as both kernel-thread and process.
- **Every frame:** at k = K (offsets cut to the chosen k on the page), so
  frames within K blocks of a window's ends are left out at every k.
  Frames may overlap, and their other blocks may hold switches.
- **Unique frames:** per k, the frames with no other switch block within k
  blocks either side. Block 0 itself may hold several switches.
- **Block threshold:** a block counts for a measured set only when at
  least a quarter of its instructions are the set's (`FRAME_SHARE`, chosen
  so that a block holding a few thousand of the set's instructions does
  not give wild ratios). A frame whose block 0 has no value, or zero (no
  misses), gives no ratio.
- **Caveat:** the arithmetic mean of ratios to a small block-0 value
  leans high (MPKI ratios); read MPKI curves for their shape.

## The page

- **Header:**
  - a summary strip: switches per M instructions, the share of blocks
    holding a switch, the block size;
  - the sweep picker (the legend; A always shown);
  - the measured set, with the checkpoints that have it in brackets;
  - the checkpoint filter, collapsed. Tasks are boxed with their
    `task@checkpoint` checkpoints. It has select all, none or only the
    search matches. Every aggregate is over the selected checkpoints, so
    selecting one shows that checkpoint alone.
- **Metric picker** (collapsed, under the checkpoint filter): one
  checkbox per metric, grouped, with buttons for the default selection,
  all and none. It sets the rows of the Headroom tables and the Frames
  charts; the single-metric choices keep every metric. The default has 16
  metrics:
  - IPC;
  - top-down front-end, back-end and bad speculation;
  - L1I and iTLB MPKI, BTB-miss mispredicts, branch MPKI;
  - L1D and L2 MPKI;
  - instruction and data AMAT;
  - the L2 hit rate on each side, and the share of accesses served by
    memory on each side.
- **Normalising:** each checkpoint's value is divided by its own value
  with nothing left out, in its own sweep. The aggregate is the geometric
  mean of these ratios for IPC and their arithmetic mean otherwise, every
  checkpoint weighted equally. It is taken over the selected checkpoints
  that have the metric in every shown sweep, so all sweeps average the
  same checkpoints. The table also gives the full and kept values (same
  means) and the checkpoints used.
- **No events:** a sweep whose metric is zero in every selected checkpoint
  shows 0 and "—". Examples are L1D MPKI with a perfect L1D, L2 MPKI with
  a perfect L2 and L1I MPKI with a perfect L1I. Such a sweep no longer
  narrows the checkpoints of the other sweeps; before 2026-12-14 it
  blanked the whole row as N/A.
- **vs A** (sweeps after A): the configuration's full window against A's
  full window, with the same means. This is the configuration's own
  effect, apart from the headroom.
- **Around context switches:** before and after (0..K), and *Drop the
  switch block*. Below them:
  - a table of every metric per shown sweep, with full, kept and change
    columns, plus mean coverage;
  - a grid of one metric over every before × after pair for one sweep:
    the change, and the coverage under it. Clicking a cell picks it;
  - under the grid, that metric against the number of blocks removed (0..K),
    one line per shown sweep, plus a coverage chart. The blocks are removed
    on both sides equally, after only or before only. The chart shows the
    change against the full window or the value itself.
- **Kernel-heavy blocks:** a threshold slider, the same table, and two
  charts over the threshold: one metric's change per sweep, and coverage.
- **Per checkpoint** (collapsed): one metric per selected checkpoint, for
  either kind of setting. For each sweep it gives the full value, the
  kept value, the change and coverage. The table can be sorted.
- **Frames** (its own section): k (1..K), *Unique frames only* and the
  switch kind; one chart per picked metric. A table gives the frames per sweep over the selected
  checkpoints. Then comes one chart per metric over the offsets −k..k,
  one line per shown sweep, relative to block 0. At each offset, the
  checkpoints' frame means are averaged (geometric for IPC) over the
  checkpoints that have the offset in every shown sweep. A sweep without
  events for a metric is left out of its chart and named in the title.

The IPC change is the speedup the run would have if the left-out blocks
ran at the kept blocks' CPI. It is not a clean bound: the left-out
stretches are also different work (switch-heavy or kernel-heavy phases),
so read it with the coverage ([[metric-shift-is-not-event-effect]]).

**Size.** The data files pack every list of numbers as base64 16-bit log
codes: 0.05% relative precision from about 1e-7 to 1e7. Negatives are
stored as 0; the only ones are top-down shares of single blocks just
below zero. The 12 local sweeps of the 2026-11-18 series (27 checkpoints,
45 metrics) make 305 files, 200 MB in all and up to 2.7 MB each; showing
all 12 sweeps loads about 32 MB. A 322-checkpoint cluster sweep would be
about 32 MB per sweep and set, so show a few sweeps at a time. Building
the 12 sweeps from scratch took 6 minutes with 8 workers.

## Checks and one-offs

- **packing round trip**: the 12-sweep page (14 metrics then) unpacked as
  the page does, against the plain values. 14.4M numbers: 49 values below
  1e-6 come back at the floor and 404 negatives as 0; the rest are within
  0.025%. Repeated with 45 metrics on the baseline's infra-excluded file,
  against the cache: within 0.025%.
- **edge equivalence**: axios-5892 in `20261127-1529-fe8-l1i1-trace`, the
  whole window, infra excluded and harness slices. At (k − 1, k − 1, s)
  for k = 1, 3, 5, IPC, L1I MPKI and the kept share equal the summary's
  edge setting k to every printed digit.
