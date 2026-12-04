---
type: presentation
status: current
updated: 2026-12-02
sources:
  - https://claude.ai/artifact/Wnb9w4ZuKxTQPKojt8AuWZ
  - "[[2026-12-01-kernel-mode-breakdown]]"
  - runs/sweep/20261127-1529-fe8-l1i1-trace
tags: [presentations, context-switch, kernel]
---

# Deck: Kernel Mode and Context Switches (2026-12-01)

An instruction-level look at kernel mode and context switches in the 27
agentic tasks, from the PC traces of the fe8-l1i1 baseline. Link:
https://claude.ai/artifact/Wnb9w4ZuKxTQPKojt8AuWZ (private; share it from
its Share menu). Built from [[2026-12-01-switch-causes]] and
[[2026-12-01-kernel-mode-breakdown]]. More slides to
come.

## Slides (current version)

| # | title | content |
|---|---|---|
| 1 | Kernel Mode and Context Switches | cover; provisional |
| 2 | Context Switches per Task | stacked bars per task (sorted by total), hue = kind (thread, returning, spawn, exec, end, kernel thread), shade = cause (voluntary, yield, exit, time slice, wake: task, wake: IRQ); the legend is a kind × cause matrix of suite totals (14,630 switches, infra excluded) |
| 3 | Kernel Mode per Task | stacked bars of the kernel's share of cycles per task (sorted), by system call, page fault, interrupt, switch path, kernel thread; table of suite totals (% instructions, % cycles, IPC, cycles per entry); infra and idle excluded; kernel 14.5% of instructions, 17.6% of cycles |
| 4 | System Calls by Caller | stacked bars of the system-call share of cycles per task by caller group (OpenCode, its git snapshots, tool processes, other); group shares and top caller × call table: git snapshots 46.8%, tools 38.1%, OpenCode 13.8% |
| 5 | Who Is Switched Out and Who Is Switched In | mirrored bars per thread (18 rows): times switched out (left) and in (right), coloured by group; group-to-group matrix (outgoing row, incoming column); 14,630 switches, infra excluded |

## Observations on the slides

- Slide 2: thread switches 54%, kernel threads 31%, process switches 15%;
  interrupts directly cause 7% (965), wakeups by another task 19% (2,762).

- Slide 3: system calls (11.7% of cycles) and page faults (4.1%) are
  almost all kernel time; the top tasks walk the file system (babel) or
  call futex ~300K times (preact, lombok).

- Slide 4: OpenCode's own git snapshots make almost half of system-call
  time (newfstatat, getdents64, openat; babel and fastlane); javac and
  chrome futex calls are the tool share (lombok, gson, preact).

- Slide 5: OpenCode's threads are the outgoing side of 58% of switches
  (JITWorker 3,418, main thread 3,256); 7,084 (48%) go from one OpenCode
  thread to another. rcu_preempt is the busiest kernel thread (1,742
  out). Per thread, in and out counts are nearly equal by construction.

## Notes

- Slide 3's interrupt cost per entry (56K cycles) is unchecked
  ([[2026-12-01-kernel-mode-breakdown]]).

- Built with no rendered preview (no Playwright on the host); the rotated
  task labels are placed by hand.
- Chart data and geometry: the per-task switch counts of
  [[2026-12-01-switch-causes]]; colours: one
  hue per kind, mixed with the slide background from 26% (voluntary) to
  the full hue (wake: task), darkened ×0.7 for wake: IRQ.
