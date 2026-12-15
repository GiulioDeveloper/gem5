---
type: meta
status: current
updated: 2026-12-14
---

# Published outputs

Registry of the human-facing outputs built from the wiki (procedure:
[[SCHEMA#Publish (human-facing material)]]). Each output is an HTML page in
`docs/wiki/_publish/<name>.html`. Never edit an output directly. Change the
wiki, then rebuild. Outputs stay local and are published as an artifact
only when they need to be shared; `url` is then the artifact link,
otherwise `local only`. On 2026-12-14 all seven earlier artifacts were
deleted, so their old links no longer work.

`docs/tools/wiki_lint.py` parses the table below. Keep one row per output,
with the sources as wikilinks separated by commas, and `built` as an ISO
date.

| name | audience | sources | url | built | commit |
|---|---|---|---|---|---|
| tracer-guide | users of the tracer (running, analysing, viewing, sweeping) | [[running-a-traced-window]], [[checkpoints]], [[task-tracer]], [[trace-format]], [[trace-analysis]], [[stats-blocks]], [[viewers]], [[sweeps]], [[run-and-analysis-scripts]], [[window-placement]], [[aggregating-metrics]], [[validation-checks]], [[instruction-counts]], [[context-switch-classification]], [[run-output-compression]] | local only | 2026-11-12 | 68192bbe68, with the uncommitted 2026-11-09 edits to [[sweeps]] |
| tracer-design | collaborators (why and how it works, validation, findings so far) | [[task-tracer]], [[trace-format]], [[trace-analysis]], [[checkpoints]], [[validation-checks]], [[instruction-counts]], [[context-switch-classification]], [[gem5-tracing-under-kaslr]], [[functional-translation-perturbs]], [[replay-polling-in-measurement]], [[switch-cost-is-around-the-switch]], [[opencode-harness]] | local only | 2026-11-02 | committed together with this row |
| long-runs-guide | users running and analysing multi-billion-instruction runs (launch, compaction, stall split, checks, comparisons, per-process views) | [[long-runs]], [[pc-trace]], [[stats-blocks]], [[run-and-analysis-scripts]], [[guest-trng-hvc-stall]], [[comparing-configurations]], [[aggregating-metrics]], [[2026-10-23-rubocop-15g-cache-btb-tlb]], [[run-output-compression]] | local only | 2026-11-12 | 68192bbe68 |
| top-down-guide | anyone reading or changing the top-down numbers (names, exact formulas, reasons, pitfalls, known problems) | [[top-down-accounting]], [[2026-11-03-top-down-validation]], [[2026-11-13-top-down-microbenchmarks]] | local only | 2026-11-13 | the commit after 387f75040f that adds the front-end fix |
| metric-definitions | anyone reading the sweep comparison or window view (what each metric is, which gem5 stats and formula, what it leaves out, pitfalls) | [[metric-definitions]] | local only | 2026-11-16 | 9ff7bdd38c plus the uncommitted cache-hierarchy changes of 2026-11-16 |
| btb-miss-trace-guide | collaborators and users of the BTB miss trace (method, probe points, join, checks, first results, other BTBs and upstream) | [[btb-miss-trace]], [[btb]], [[2026-12-03-switch-state-retention]] | local only | 2026-12-08 | committed together with this row |
| cluster-sweeps-guide | users of the Slurm cluster scripts (setup, submitting and resuming sweeps, what a job does, output layout, memory and time sizing, failures) | [[slurm-cluster]], [[sweeps]], [[checkpoints]] | local only | 2026-12-11 | the commit after 9a2e382952 that adds the cluster sweep scripts |

Slide decks are not in this table: the user edits them in place, so they
are not rebuilt. They are registered in `presentations/`, one page each:
[[2026-11-10-cache-hierarchy-headroom]].

A published output is a private artifact: share it from the page's Share
menu. Rebuild by editing `docs/wiki/_publish/<name>.html` from the current
source pages; if the output is published, republish the same file path,
which keeps the URL.
`metric-definitions` is the exception: its wiki page and its HTML are both
written by `python3 docs/tools/metric_definitions.py <commit> <date>` from
the content in that script; edit the script, run it, publish the HTML.
