---
type: overview
status: current
updated: 2026-12-03
sources:
  - "[[2026-10-16-btb-tlb-limit-study]]"
  - "[[legacy-log/research-log/agentic/2026-10-08-task-tracer]]"
tags: [agentic, open-questions]
---

# Open questions

Each entry: the question, where it came from, and the experiment that would
answer it; the current thesis they bear on is in [[overview]]. Move an entry to its experiment page when work starts; strike it
here when answered, with a link.

## Front end and limits

- **What do compulsory BTB misses cost?** Pass-1/pass-2 oracle: dump
  `(space, PC, encoding)` of every branch, preload in a second run.
  ([[infinite-btb-model]], [[btb-tlb-limits]])
- **How much of the infinite-TLB gain goes through FDP?** Sweep
  `--disable-fdp --infinite-tlb` against `--disable-fdp`.
  ([[infinite-l2-tlb]], [[fdp-inflates-itlb-misses]])
- **Why does 714.cpython_r lose 3.4% with the infinite BTB?**
  ([[2026-10-16-btb-tlb-limit-study]])
- **Is carbon-2752's −0.9% with the infinite BTB only a work-mix effect?**
  The clocked replay lays the window out differently after ~180M. A
  PC-matched comparison of the main OpenCode thread would settle it.
  ([[2026-10-16-btb-tlb-limit-study]], [[pc-trace]])
- **Where does the rest of the agentic IPC gap come from?** Top-down
  counters now exist ([[top-down-accounting]]). On five 30M windows Level 1
  front-end bound is ~50% for SPEC int and agentic alike; the differences
  are in resteers, idle cycles and serialization
  ([[2026-11-03-top-down-validation]]). Needs the sweep, and Level 2/3.
  ([[agentic-front-end-bound]])
- **Is fetch waiting on L1I hits a model artifact?** Fetch sits in
  `icacheWaitResponse` 22-31% of cycles even with ~0 L1I misses, which
  inflates front-end latency for every workload.
  ([[2026-11-03-top-down-validation]])
- **What makes jq-2598 serialise?** Rename in `SerializeStall` 9.5% of
  cycles. ([[2026-11-03-top-down-validation]])
- **What do L1D misses cost?** Agentic +43% with a perfect L1D, tracking
  exposed L2-miss latency, not MPKI. SPEC gains as much (+47%,
  [[2026-11-12-spec-400m-sweeps]]). Open: why cpython slows 1.7% with it, an
  MLP-during-miss counter, and whether the low overlap is dependences or
  the IQ. ([[2026-11-06-perfect-l1d]], [[2026-11-12-miss-count-vs-miss-cost]])
- **What realistic structures get close to the ceilings?** Larger or
  ASID-tagged BTBs, a modelled L2 TLB latency, better instruction
  prefetching for JIT and short-lived code.
- **How should back-end bound be split into memory and core?** The paper's
  "few issued" test counts work overlapped with a miss as core, and the
  code scales the split into slots, which the paper does not
  ([[top-down-accounting#Known problems]]). Candidate: attribute each
  back-end stall of rename to the oldest entry of the resource that stalled
  it. Kernels still to write: divide chain plus independent DRAM chase,
  machine clears, L1I misses ([[2026-11-13-top-down-microbenchmarks]]).

- **Would saving and restoring front-end state across context switches
  pay?** L1I lines, BTB, direction predictor, RAS and iTLB, per thread or
  per process; offline model on the PC traces first, then an oracle in
  gem5 ([[2026-12-03-switch-state-retention]]). Also: does the Neoverse V2
  tag its predictors by ASID or flush them on a process switch?

## Workload and measurement

- How much of the switch-block IPC headroom (+6.9%, +3.7% left with a
  perfect L1I+TLB) is switch cost and how much work mix? Split it by
  switch kind and by who is switched in.
  ([[2026-12-14-switch-headroom]])

- **Investigate the long-run guest hang** ([[guest-trng-hvc-stall]]):
  the TRNG-HVC explanation is a hypothesis from one checkpoint. Confirm it
  (the SMCCC function ID, why the stub loops, other checkpoints and their
  hang times), then fix it: make gem5 answer (or refuse) the SMCCC TRNG
  call at EL2, or change the guest. Also check
  which sweep windows, if any, crossed a reseed deadline (a task trace that
  ends early).
- **PC-trace metrics of the 15G rubocop runs**: footprint and branches done
  ([[2026-10-26-rubocop-instruction-footprint]]); still PC repeat distance; and whether OpenCode's lower MPKI in
  slow configurations is polling ([[2026-10-23-rubocop-15g-cache-btb-tlb]]).
- **Branch targets** ([[2026-11-17-branch-targets]]): the 15G rubocop
  numbers; targets live within a window (what a finite BTB or indirect
  predictor holds); target columns in `report.html`.
- **JIT code versions** ([[2026-11-12-jit-code-versions]]): how much JIT
  rewriting changes OpenCode's footprint and branch counts (a v2 trace of
  the long rubocop run); where the guest's `CTR_EL0 = 0xb444c004` (IDC =
  DIC = 1, not gem5's value) comes from, and whether the guest should see
  gem5's, which would make Bun run `ic ivau` per line.
- **Per-phase comparison of configurations** (tool calls, rounds) instead
  of a fixed instruction count, since the work mix shifts
  ([[comparing-configurations]]).

- **How representative is one window per task?** Use the other 4 dumps of
  each task; see how the ceilings vary. ([[agentic-ipc-variability]])
- **Agentic numbers without the replay driver's polling.** Report the sweep
  metrics with the `run.sh` tree excluded; check whether the live capture
  polled at the same rate. ([[replay-polling-in-measurement]])
- **Switch cost per cause, suite-wide**, from the existing sweep traces.
  ([[switch-cost-is-around-the-switch]], [[2026-10-14-event-windows]])
- **Tool-call phases across many calls** on the current build (only one
  call per checkpoint so far, before the L2 TLB fix).
  ([[tool-call-runup-is-cold]])
- **Effect of the single vCPU** on switch counts and costs.
- **How much does the harness itself cost, and does the runtime matter?**
  Compare harnesses (OpenCode on Bun, a Node.js harness, a native Rust
  harness, a Python one) on the same tasks by instructions and cycles per
  agent step, not by IPC; first with `perf` on real Arm hardware, before
  capturing checkpoints. OpenCode's direct JIT share is ~7% of
  instructions and ~8.5% of switches ([[2026-10-22-opencode-thread-breakdown]]).

## Tooling

- Planned (user, 2026-12-14; not started): make the task tracer count the
  whole direct switch path, not only `__schedule` → `__switch_to`. That
  means the incoming task's `finish_task_switch` and the return out of
  `__schedule` and its caller (about a quarter of the path's
  instructions, per the PC traces). Then report it per switch, so the
  direct cost is known in every sweep, not only those with a PC trace.
  ([[task-tracer#Known limits]], [[2026-12-01-kernel-mode-breakdown]])

- Shrink the context-switch page for the 322-checkpoint cluster sweeps
  (about 35 MB a sweep now). ([[switch-study]])

- `window_view.py`'s "BTB misses" row reads `btb.misses`, always 0 in
  decoupled mode: switch it to `mispredictDueToBTBMiss` or drop it?
  ([[btb-miss-stat-zero-decoupled]])
- `trace_analysis.py`'s `blocks.csv` has walk requests only; add completed
  walks. ([[walk-requests-vs-completed]])
- Record command lines of pre-existing processes in the tracer snapshot
  (`mm->arg_start..arg_end`) and the task running at the restore.
  ([[task-tracer#Known limits]])
