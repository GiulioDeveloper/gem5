---
type: presentation
status: draft
updated: 2026-12-07
sources:
  - https://claude.ai/artifact/SALdBk9ccU5gnNqb4S7t5Q
  - "[[2026-12-03-switch-state-retention]]"
tags: [presentations, paper, context-switch, front-end, design]
---

# Deck: Paper-Motivation (2026-12-07)

The motivation section of the paper: why front-end record-and-replay
schemes designed for the cloud (Ignite) do not carry over to agentic
workloads, and what a per-process front-end metadata package must hold.
Link: https://claude.ai/artifact/SALdBk9ccU5gnNqb4S7t5Q (private; share it
from its Share menu). We are building it step by step from the notes of
the 2026-12-07 research meeting; the slides are placeholders until each
point gets its evidence.

## Slides (current version)

| # | title | content |
|---|---|---|
| 1 | Front-end state for agentic workloads | cover; draft |
| 2 | Cloud functions repeat themselves. Agent processes don’t. | claim: Ignite’s record-once-replay-forever assumes every run of a process has the same front-end footprint; agentic runs do not. Evidence placeholder |
| 3 | The last slice holds a minority of what comes back | claim: for the harness, the previous slice holds ~25% of a returning thread’s code, the last 4 ~50%. Evidence placeholder |
| 4 | BTB and branch predictor are not the whole package | claim: the per-process package should also carry the iTLB and RAS. Evidence placeholder |

## Meeting notes (2026-12-07)

- Ignite’s assumptions are meant for the cloud: record the first time and
  replay forever does not generalise to agentic. Ignite assumes
  ∀ P_x^i ≡ P_x^j; agentic is ∀ P_x^i ≢ P_x^j almost surely.
- Record the last time and replay does not work either: for the harness,
  the last slice holds 25%; the last 4 slices are needed for 50%.
- BTB+BP is almost surely not enough: add the iTLB and RAS to the
  metadata package saved for process P_x.

## Notes

- Point 2 matches [[2026-12-03-switch-state-retention]] (27 tasks, pooled,
  OpenCode, whole slice: 23% from the previous slice, 52% from the last 4).
  Over the first 16K instructions after switch-in it is 36% and 83%, and
  tools take 83% from the previous slice, so the claim holds for the
  harness only and depends on the window.
- Point 1 has no measurement yet: 90–97% of the code a returning OpenCode
  thread runs it ran before, so the argument is about which subset comes
  back, not about new code.
- Point 3 has no measurement yet: the cold-start CPI has not been split
  by structure (phase 2 of [[2026-12-03-switch-state-retention]]).
