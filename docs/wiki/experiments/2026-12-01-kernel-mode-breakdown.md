---
type: experiment
status: open
updated: 2026-12-02
sources:
  - runs/sweep/20261127-1529-fe8-l1i1-trace
  - "[[pc-trace]]"
  - "[[2026-12-01-switch-causes]]"
tags: [kernel, syscall, page-fault, context-switch, trace]
---

# Kernel mode by exception: instructions and cycles from the PC trace

## Question

What does the kernel run between user instructions in the agentic tasks,
and at what cost: system calls (which), page faults, interrupts, the
context-switch path, kernel threads? Second slide of
[[2026-12-01-kernel-mode-context-switches]].

## Setup

- Runs: the traced fe8-l1i1 baseline,
  `runs/sweep/20261127-1529-fe8-l1i1-trace` (27 agentic × 1B, O3, PC
  trace v3). Window: commit tick ≥ the first stats block's `tick_start`.
  Left out: the replay infra (`process_views.entity` group `driver`) and
  the idle task (pid 0; its WFI gaps are not core cycles,
  [[numcycles-excludes-wfi]]).
- The kernel-mode pass: each instruction's cycles = its commit tick minus the
  previous instruction's. Exceptions are tracked per task (opened at the
  first kernel instruction after a user one, so the KPTI trampoline and
  `kernel_entry` count, or at an EL1 entry stub; closed after `eret`);
  an exception's instructions accumulate on it and it is classified when
  it closes: system call (by name), page fault (EL0 data/instruction
  abort, EL1 abort), interrupt (by source: timer, IPI, virtio; softirqs at
  its exit included), other. Separate categories: kernel thread, and the
  **switch path**: from the `__schedule` entry that ends in a switch to
  the marker, plus the incoming task until it has returned out of
  `__schedule` and its caller (bl/ret depth) or reached `ret_from_fork`.

First version mis-filed the trampoline and `kernel_entry` instructions
(~100–130 per exception) as unclassified, because the handler is not
known until later; fixed by classifying at `eret`. Before pid 0 was
excluded, idle WFI gaps made kernel threads 22% of cycles (bat-2835 and
axios-5892 showed 98% kernel cycles).

## Results (2026-12-01, provisional)

Totals over the 27 windows, 20.6G instructions without infra and idle:

| category | % insts | % cycles | IPC | entries | cycles per entry |
|---|---|---|---|---|---|
| user | 85.5 | 82.4 | 1.10 | | |
| system call | 10.4 | 11.7 | 0.94 | 1,150,527 | 1,975 |
| page fault | 3.5 | 4.1 | 0.90 | 230,470 | 3,491 |
| interrupt | 0.19 | 0.82 | 0.24 | 2,853 | 56,182 |
| switch path | 0.19 | 0.40 | 0.50 | 16,169 | 4,822 |
| kernel thread | 0.23 | 0.56 | 0.44 | | |
| kernel, all | 14.5 | 17.6 | 0.87 | | |

- Kernel share of cycles per task: 5.0% (fmt-3901) to 58.7%
  (babel-15649). The top three: babel walks the file system
  (`newfstatat` 27.5% of its instructions, `getdents64` 10.6%); preact-3763
  and lombok-3479 call `futex` 332K and 296K times (33% and 30% of their
  instructions).
- Top system calls by cycles, suite-wide: futex 2.8% of all cycles (823K
  calls, 848 instructions each), newfstatat 1.7%, getdents64 0.8%,
  openat 0.7%, exit_group 0.4%, execve 0.4%.
- The switch path is about 2,400 instructions and 4,800 cycles per switch
  (IPC 0.50); interrupts, mostly timer, run at IPC 0.24.
- bat-2835 and axios-5892 keep only 32M and 55M instructions without the
  infra and idle.

> [!conflict] Interrupt cost per entry
> 56K cycles and 13K instructions per interrupt is far above what a timer
> tick should cost. Not yet checked case by case: it could be real
> (softirq work: timer wheel, RCU) or an accounting artefact (exceptions
> left open across switches, or work after a preemption inside the IRQ).

## Who makes the system calls (2026-12-01)

The kernel-mode pass also kept system calls per pid (`pidsys`); each pid
went to its group as in the sweep summaries (OpenCode itself, OpenCode's
git snapshots, tool processes, other), cycles summed per group and call
(caller mapping). Share of
system-call cycles over the 27 windows: **OpenCode's git snapshots
46.8%**, tool processes 38.1%, OpenCode itself 13.8%, other 1.3%.

| caller | call | % of system-call cycles | calls | mostly in |
|---|---|---|---|---|
| git (snapshot) | newfstatat | 16.8 | 108,062 | babel-15649 (50%), fastlane-20958 (9%) |
| javac (tool) | futex | 16.5 | 482,146 | lombok-3479 (62%), gson-2134 (38%) |
| chrome (tool) | futex | 11.4 | 332,387 | preact-3763 (100%) |
| git (snapshot) | getdents64 | 6.4 | 31,632 | babel-15649, fastlane-20958 |
| git (snapshot) | openat | 5.6 | 22,486 | babel-15649, fastlane-20958 |
| git (snapshot) | exit_group | 3.3 | 139 | many tasks (~545K cycles per call) |
| opencode | madvise | 2.8 | 3,232 | carbon-2752, gin-2121 |
| opencode | sched_yield | 2.5 | 30,730 | carbon-2752, core-11870 |

babel-15649's 55% of cycles in system calls is all git; preact, lombok,
gson-2134 and immutable-js-2006 are tool processes. The same fix also
stopped the exceptions still open on the last running task at the end of
the trace from being counted twice (totals unchanged at the precision
above; system calls entered 1,150,525).

## Why exits are expensive (2026-12-02)

The exit profiler followed every task from its `do_exit` entry to its last instruction and charged each instruction to the callee
of `do_exit` and the callee below it (bl/ret depth per task), and to its
function. Over the 27 windows: 351 exits, 210 of them git (120 via
`exit_group`, 90 via `exit`).

- git `exit_group`: 457K instructions and 489K cycles per exit on average
  (median 562K cycles), IPC 0.90 over all git exits. It is volume, not
  stalls: 76% of git exit cycles (93% of instructions, IPC 1.10) is
  `mmput` → `__mmput`, tearing down the address space page by page
  (`unmap_page_range` 17.5% of cycles, `release_pages` 6.7%, memcg and
  lruvec statistics `__mod_memcg_lruvec_state` + `__lruvec_stat_mod_folio`
  + `__mod_node_page_state` + `cgroup_rstat_updated` 13.4%,
  `folio_remove_rmap_ptes` 4.9%).
- Closing files (`task_work_run` → `____fput`) is 8.7% of cycles at IPC
  0.26; the rest is many small exit steps (accounting, cgroup, signals,
  pid release, the final `__schedule`), each run once per exit at IPC
  0.04–0.3.
- Nested interrupts are 0.7% of exit cycles; an exiting git is switched
  out 1.4 times on average.
- git `exit`: 190K cycles mean, 46K median; most do not tear down an
  address space.

The cost scales with the pages the process has mapped, not with how long
it ran, so a short-lived git pays the full teardown of what it faulted in.
The kernel-mode pass's 139 `exit_group` entries (545K cycles each) and
the exit profiler's 120
git `exit_group` exits differ in the count but the total cycles agree
(75.8M); not reconciled.

## What the kernel threads do (2026-12-02)

Every instruction run while a kernel thread is current (pid 0 left out),
in the 27 windows, by thread name, function, and the indirect call a
dispatcher made: work item, softirq action, RCU callback (kernel-thread
profiler). Kernel threads run 56.0M instructions and 129.6M cycles in all
(IPC 0.43), in 3,944 runs; this count includes their switch path.

| thread | share of kthread cycles | runs | cycles per run | IPC | what it does |
|---|---|---|---|---|---|
| ksoftirqd/0 | 55% | 944 | 75K | 0.48 | RCU callbacks (`rcu_core_si`, 90% of its cycles): deferred frees |
| rcu_preempt | 23% | 2,341 | 12.8K | 0.29 | RCU grace periods (`rcu_gp_init`, `rcu_gp_fqs_loop`, `rcu_gp_cleanup`) |
| kworkers | 11% | 502 | 29K | 0.42 | work items, mostly `delayed_vfree_work` (32%) |
| jbd2/vda2-8 | 7% | 132 | 68K | 0.51 | ext4 journal commits (`__crc32c_le` 11%) |
| khugepaged | 4% | 3 | 1.7M | 0.56 | huge-page collapse (`__pi_copy_page` 63%) |

- **ksoftirqd frees memory that RCU deferred**, mostly from address-space
  and process teardown and from file deletion. RCU callbacks invoked:
  `mt_free_rcu` 28,399 (maple-tree nodes of the VMA tree),
  `vm_area_free_rcu_cb` 10,389 (VMAs), `__d_free` 3,213 and `i_callback`
  2,347 (dentries, inodes), `delayed_put_task_struct` 827,
  `delayed_put_pid` 726, `epi_rcu_free` 685, `tlb_remove_table_rcu` 598
  (page tables), `thread_stack_free_rcu` 539. Its top functions are
  slab frees (`rcu_cblist_dequeue` 17%, `slab_update_freelist` 8%,
  `__memcg_slab_free_hook` 8%). This is the deferred part of the exit
  cost above.
- **rcu_preempt drives grace periods**: about 3,700 instructions per run
  at IPC 0.29, of which the scheduler (`__schedule`, `__switch_to`,
  `pick_next_task_fair`) is about 15%. It runs most often of all kernel
  threads but costs little.
- **kworkers**: `delayed_vfree_work` 325 runs (`vfree` of thread stacks
  and other vmalloc memory, `find_unlink_vmap_area`,
  `free_vmap_area_noflush` 10% each), `blk_mq_requeue_work` 198,
  `ext4_end_io_rsv_work` 56, then vmstat, writeback and memcg-stats work.
- The work is not traced back to the process that caused it, so part of
  it may be the replay infra's (its exits and files).

## Caveats

- Cycles are commit-to-commit gaps: a stall is charged to the instruction
  that commits after it, so the first instructions of an exception carry
  the pipeline drain and refill.
- Exceptions open at the restore are unknown (0.4M instructions, under
  0.01%).

## Checks and one-offs

- **kernel-mode pass**: a Python prep step (window start, pids left out)
  and a C++ reader (not kept) over each run's `pc_trace.zst`; a JSON summary per task.
- **caller mapping**: a Python script (not kept) mapped the pass's
  `pidsys` pids to the sweep summaries' groups and summed per group and call.
- **exit profiler**: a second C++ reader (not kept) over the same PC traces;
  per exit, cycles by `do_exit` callee and function; a JSON summary per task.
- **kernel-thread profiler**: a C++ reader (not kept) over the same PC
  traces; per kernel thread, cycles by function and by dispatched indirect call.
