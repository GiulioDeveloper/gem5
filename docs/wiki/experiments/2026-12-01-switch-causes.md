---
type: experiment
status: open
updated: 2026-12-02
sources:
  - runs/sweep/20261127-1529-fe8-l1i1-trace
  - "[[pc-trace]]"
  - "[[context-switch-classification]]"
tags: [context-switch, kernel, scheduler, trace]
---

# Why context switches happen: kinds and causes from the PC trace

## Question

At instruction level, what kinds of context switch do the agentic tasks
make (thread, process spawn / exec / end / returning, kernel thread), and
why does the outgoing task leave the CPU: it blocks, yields, exits, or is
preempted, and if preempted, by the time slice, by a wakeup another task
made, or by a wakeup in an interrupt? First part of a deeper look at
kernel mode and switches (deck: [[2026-12-01-kernel-mode-context-switches]]).

## Setup

- Runs: the traced fe8-l1i1 baseline, `runs/sweep/20261127-1529-fe8-l1i1-trace`
  (27 agentic tasks × 1B detailed instructions, O3, PC trace v3,
  [[pc-trace]]). Counted: switches whose tasktrace `insts` falls in the
  stats blocks (global instructions 20M to ~1.02B).
- Method (switch-cause pass): a stack of exception contexts per task:
  push at an entry stub (`el{1t,1h,0t}_64_{sync,irq,fiq,error}`) or the
  EL2 hyp stub vectors, pop at `eret`, swap at task markers. At each
  switch: the outgoing task's context stack (entry kind, syscall, timer /
  IPI / virtio / softirq flags), the functions before the last
  `__schedule` entry, and the **need_resched setter**: the first
  `resched_curr` entry since the previous `__schedule` (the flag is per
  task and cleared at the switch; `resched_curr` returns early once it is
  set). Each record is paired with its switch event (event join) and
  counted per task by kind and cause.
- The guest kernel has `preempt_schedule` and `preempt_schedule_irq` and
  no `__cond_resched`: a fully preemptible kernel, so involuntary switches
  also happen inside the kernel (at `preempt_enable` and on IRQ return to
  EL1), not only on return to user.

### Rules

| cause | rule |
|---|---|
| exit | `do_task_dead` before `__schedule` |
| yield | `do_sched_yield` → `schedule` |
| voluntary | any other `schedule()` caller: futex wait, nanosleep, epoll, poll, read, wait4, kernel-thread sleep |
| time slice | involuntary (`do_notify_resume`, `preempt_schedule`, `preempt_schedule_irq`) and the setter is `update_curr` (scheduler tick, or accounting at enqueue / dequeue) |
| wake: IRQ | involuntary; the setter is a wakeup (`check_preempt_wakeup_fair`, `wake_up_new_task`) in hard-IRQ or softirq context |
| wake: task | involuntary; the setter is a wakeup in a system call, fault or kernel thread |

| kind | rule |
|---|---|
| thread | user → user, same tgid |
| end | process switch, the outgoing task had already exited (an `exit` event) |
| spawn | process switch, first run of a forked task |
| exec | process switch, first return to a task that exec'd in an earlier slice |
| returning | every other process switch |
| kthread | a kernel thread on either side, unless a kernel thread hands over to a user task other than the one before it: then thread or process "via kernel", as in [[context-switch-classification]] |

The cause is always why the switch's own `prev` left, so a via-kernel
switch carries the kernel thread's cause (mostly voluntary). Switches with
the replay infra (`process_views.entity` group `driver`: the run.sh tree
and the Docker daemons) on either side are left out, as the user asked.

## Results (2026-12-01, provisional)

Counts in the 27 windows, infra excluded (from the per-task counts of the
classification above):

| kind \ cause | voluntary | yield | exit | slice | wake: task | wake: IRQ | total |
|---|---|---|---|---|---|---|---|
| thread | 3,631 | 1,758 | 74 | 184 | 2,163 | 105 | 7,915 (54%) |
| returning | 809 | 35 | 0 | 128 | 300 | 127 | 1,399 (10%) |
| spawn | 194 | 0 | 0 | 3 | 2 | 0 | 199 |
| exec | 114 | 37 | 0 | 8 | 0 | 0 | 159 |
| end | 6 | 0 | 229 | 41 | 101 | 1 | 378 |
| kthread | 3,037 | 14 | 2 | 599 | 196 | 732 | 4,580 (31%) |
| total | 7,791 (53%) | 1,844 (13%) | 305 (2%) | 963 (7%) | 2,762 (19%) | 965 (7%) | 14,630 |

- **The replay infra is on one side of 66% of all in-window switches**
  (28,469 of 43,099). Without it, 98 (json-4237) to 1,240 (core-11870)
  switches per window remain.
- **Thread switches are mostly futex hand-offs and yields.** Thread /
  voluntary in futex: 3,230; thread / wake: task from futex: 2,153;
  `sched_yield`: 1,758.
- **Interrupts directly cause few switches.** Wake: IRQ is 7%, mostly
  timer expiries of sleeping tasks (hrtimer), and 732 of the 965 have a
  kernel thread on one side. The time slice ending is another 7% (589 at the
  tick, 374 at other accounting points).
- **Process spawn and exec are rare per window** (199 and 159 over 27
  tasks); `end` switches are mostly the exiting task's last switch
  (229), or a preemption while it exits, after it woke its parent (101).
- Every involuntary switch had a setter.

## Threads on each side (2026-12-02)

Every in-window switch without the infra (14,630), counted once for its
outgoing thread (`prev`) and once for its incoming one (`next`), by group
as in the sweep summaries plus the idle task (thread-side count). Slide 5
of [[2026-12-01-kernel-mode-context-switches]].

| group | switched out | switched in |
|---|---|---|
| OpenCode | 8,455 (58%) | 8,424 |
| kernel threads | 3,208 (22%) | 3,345 |
| tools | 1,402 | 1,372 |
| git snapshots | 902 | 884 |
| other user | 391 | 332 |
| idle | 272 | 273 |

- OpenCode's JITWorker threads (3,418 out) and main thread (3,256) lead;
  Bun Pool 0 and 1 have about 840 each. 7,084 switches (48%) go from one
  OpenCode thread to another; OpenCode and kernel threads trade the CPU
  1,776 times. rcu_preempt is the busiest kernel thread (1,742 out, 1,860
  in), then ksoftirqd/0 (854).
- On one CPU a thread alternates in and out, so per thread the two counts
  differ only where the other side is the infra (left out) or the thread
  was renamed at exec: a git snapshot's fork child comes in under
  OpenCode's name and leaves as git (33 out, 152 in under the old name).

## Caveats

- One 1B window per task; counts depend on where the window falls in the
  task.
- Setter detection is by PC order on one CPU; a `__schedule` that keeps
  the same task also clears the pending setter, and need_resched set by a
  path other than `resched_curr` would be missed (none found: no
  involuntary switch without a setter).
- Function sequences are linear (no call stack): the `__schedule` caller
  is the last distinct function before it.

## Next

Further slides of the deck: what the kernel runs between user
instructions (episodes by entry: syscalls, faults, IRQs), the instruction
and cycle cost of each switch kind and cause (commit ticks of the v3 trace).

## Checks and one-offs

- **switch-cause pass**: a C++ reader (not kept) over each run's
  `pc_trace.zst`, all 27 in parallel; one record per switch marker.
- **event join**: a Python script (not kept) paired the n-th record with the
  n-th `tasktrace.jsonl` switch event; same count and pids on all 27 (asserted).
- **thread-side count**: a Python script (not kept) over each run's
  `tasktrace.jsonl` switch events in the stats-block window, grouped by `process_views.entity`.
