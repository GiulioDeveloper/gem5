---
type: howto
status: current
updated: 2026-12-14
sources:
  - src/cpu/o3/probe/btb_miss_trace.cc
  - src/cpu/pred/bpred_unit.cc
  - src/cpu/pred/simple_btb.cc
  - src/cpu/o3/bac.cc
  - analysis_scripts/tasktrace/btb_miss_origin.py
  - analysis_scripts/tasktrace/btb_miss_origin.cc
  - analysis_scripts/tasktrace/btb_miss_origin_report.py
  - "[[pc-trace]]"
tags: [btb, trace, front-end, context-switch]
---

# BTB miss trace: every costly BTB miss, matched to the PC trace

**What it is:** `--btb-miss-trace` makes the branch predictor write one
line per **committed taken branch that had no BTB entry when it was
predicted**. With the [[decoupled-front-end]] that is a taken branch the
front end did not detect, the miss that costs a mispredict
([[btb#Measuring BTB misses]]). Each line carries the branch's **commit
tick**, which is the tick the [[pc-trace]] (v3) gives the same instruction,
so a record matches exactly one line of the PC trace. It also carries what
the BTB knew about the address at the miss: never inserted, or evicted
(when, and by which branch). `btb_miss_origin.py` does the matching and
classifies every miss by where the branch was seen before: in this thread's
slice, its previous slice, an earlier one, another thread, or never. That
links BTB misses to the [[2026-12-03-switch-state-retention|switch
footprint study]]. Changes no timing (no-perturbation check).

> [!conflict] Results before 2026-12-09 come from the duplicating BTB
> The results below (first look, suite) were measured before the v26
> merge, when `SimpleBTB` could hold duplicates of a branch
> ([[btb#Facts about gem5's BTB that matter]]). A duplicate takes a way
> and pushes out another branch, which this trace records as an
> eviction, so the "evicted" share and the miss rate are likely
> inflated. Not remeasured yet.

## Running it

```sh
PC_TRACE=1 run_scripts/tasktrace/o3-window.sh TASK SETTLE WARMUP DETAILED INTERVAL --btb-miss-trace
python3 analysis_scripts/tasktrace/btb_miss_origin.py <run>     # → <run>/btb_miss_origin/ (with report.html)
python3 analysis_scripts/tasktrace/btb_miss_origin_report.py --suite <run>... -o page.html
```

`--btb-miss-trace [FILE]` (`sim_opts.py`) adds a `BTBMissTrace` probe
listener to the O3 core; the file goes to the output directory, default
`btb_miss.tsv.gz` (gzipped by gem5 when the name ends in `.gz`). Any
launcher that passes extra arguments to `virt_run.py` takes it, so a sweep
gets it through its extra arguments. The join needs a PC trace with commit
ticks (`PC_TRACE=1`, v3) from the **same run**.

Size: about 7.4K records and 160 KB gzipped per 2.2M instructions on a
cold gin-2121 window; it scales with BTB-miss mispredicts, about 1 per
1,000 instructions on agentic windows ([[btb]]).

## Format

```
#	btb_miss_trace	v1
#	columns	commit_tick	miss_tick	sn	pc	type	target	mispred	status	inserts	insert_tick	evict_tick	evictor
208644866280	208644862950	3	fffffbfffddf6490	DirectCond	fffffbfffddf6488	1	cold	0	-	-	-
```

One line per record, in commit order. Ticks are absolute, addresses hex
without `0x` (as the PC trace), `-` where there is no value.

| column | meaning |
|---|---|
| `commit_tick` | tick the branch committed: the PC trace's commit tick of the same instruction |
| `miss_tick` | tick the miss was found: in decoupled mode when fetch predecoded the branch and BAC made a not-taken placeholder (`bac.cc`), otherwise the BPU's BTB lookup |
| `sn` | the O3 sequence number |
| `pc`, `type`, `target` | the branch, its `BranchType`, its actual target |
| `mispred` | 1 if it was squashed as a mispredict (always, in decoupled mode) |
| `status` | the BTB's history of the address at `miss_tick`: `cold` never inserted, `evicted` replaced by another branch's insertion, `flushed` removed by `memInvalidate`, `resident` in the BTB again (inserted after BAC's search passed it) |
| `inserts`, `insert_tick` | times the address was inserted, and the last time |
| `evict_tick`, `evictor` | when its last entry was replaced, and the branch whose insertion replaced it |

## How it works

The trace is a probe listener, `BTBMissTrace`
(`src/cpu/o3/probe/btb_miss_trace.cc`), so gem5's own files carry only
probe points (about 50 lines):

| probe point | on | notified |
|---|---|---|
| `Commit` | O3 CPU (upstream) | each committed instruction |
| `BTBMiss` | `BranchPredictor` | a branch history made without a BTB hit: in `predict()`, or the decoupled front end's placeholder (`bac.cc`, one line) |
| `CommitBranch` | `BranchPredictor` | `commitBranch()`, before the predictors are updated |
| `Update` | `BranchTargetBuffer` (`SimpleBTB` notifies) | an entry written: thread, PC, entry handle |
| `Invalidate` | `BranchTargetBuffer` | `memInvalidate()` |

- **The miss** is noted where it is found: the listener keeps the tick and
  the BTB's history of the address, by the branch's history record.
- **The commit tick** comes from the CPU's `Commit` probe (the tick the
  Exec trace prints). The predictor learns of commits a cycle later, or
  later still after a squash, so its own tick does not match the PC trace.
- **The record** is written at `CommitBranch`, for every taken branch
  without a BTB hit: exactly the `mispredictDueToBTBMiss` count in
  decoupled mode (stat check).
- **The BTB history**, from `Update` and `Invalidate`: the full address
  held by each entry (the entry keeps a partial tag), and per address its
  insertions and its last eviction. An insertion that replaces an entry
  holding another address, a tag alias included, is that address's
  eviction; replacing a duplicate of the same address is not. BTBs that do
  not notify `Update` (`InfiniteBTB`) are not supported: their misses
  read `cold`.

## Other BTBs and upstream merges

**Why probes:** gem5's own files carry only probe points and their
`notify` calls, about 50 lines; the logic is in new files
(`src/cpu/o3/probe/`) that upstream never touches, so an upstream merge can
conflict only on those few lines. The probe points are general (a BTB miss,
a committed branch, an entry written, a flush), so they could be offered
upstream, which would remove even that.

**What a new BTB gets for free:** `BTBMiss` and `CommitBranch` are on the
predictor, so which branches miss, when, and their commit ticks are
recorded for any BTB. The `resident` test uses `valid()`, which every BTB
has. `Update` and `Invalidate` are declared on the base
`BranchTargetBuffer`, so any BTB has them, but each one must call them: one
`notify` where it writes an entry, one where it flushes.

**Where the eviction inference holds:** the listener reads "entry E now
holds X, it held Y" as "X evicted Y". That is right for a one-level BTB
with fixed slots, whatever its size, associativity or replacement policy.
It is wrong for:
- a multi-level BTB, where moving an entry between levels would look like
  an eviction. gem5 v26's `MultiLevelBTB` fires neither `Update` nor
  `Invalidate`, so the listener refuses it (`fatal`) rather than report
  every miss as cold;
- a BTB with several branches per entry (region or block based), where an
  entry handle no longer names one branch;
- a BTB that drops entries other than by overwriting them (on a context
  switch or an ASID change): those removals are not seen.

**`Update` on a hit:** since the v26 merge `SimpleBTB::update` refreshes
the entry that already holds a branch instead of allocating another. It
still fires `Update`; the listener ignores an update of an entry to the
address it already holds, so `inserts` and `insert_tick` keep counting
insertions only.

**The fix when one comes:** an `Evict` probe point on the base class, where
the BTB itself reports the branch it removed and why (replaced, moved to
another level, invalidated). The listener would use it where a BTB notifies
it and keep the inference otherwise: about 10 lines in the base class and
the listener, a few in each BTB that notifies it. Not added yet: its fields
depend on that BTB's design.

## The join: `btb_miss_origin.py`

A C++ pass (`btb_miss_origin.cc`, built with g++ on first use) reads the PC
trace and the miss trace together. A record matches the instruction with
the same commit tick and PC; both are in commit order, so the match is
exact. For each miss it reports, from the committed stream before it:

- `seen`: `none` (never executed), `executed` (executed, never taken: a
  taken-only BTB cannot have held it), `taken`. Keyed by address space:
  user code by process and PC, kernel code by PC. Taken = the next
  instruction is not PC + 4 and not an exception entry, the rule of
  [[pc-trace#Footprint, hit rates and branches]].
- `self`: when this thread last took it: this slice, its previous slice,
  an earlier one, or never (only other threads did); `last_by`: whether
  the latest taker was this thread or another; `ago`: instructions since.
- `sdist`: distinct taken-branch PCs committed since this PC was last
  taken (LRU stack distance on the BTB's own key, the PC alone). Below the
  BTB's 12K entries, a fully associative LRU BTB filled with committed
  taken branches would have held it, so the miss is conflict or wrong-path
  pollution, not capacity.
- For evicted entries: the slice running at the eviction tick (who
  evicted it, relative to the missing thread), and whether the evicting
  branch committed within 10K cycles (`--window`) after it. The BTB is
  updated when a taken branch resolves (`updateBTBAtSquash`), so a branch
  on the correct path commits soon after; one that does not was on a wrong
  path.

The pass also covers every taken branch and the switch-out side:

- **Every committed taken branch**, missed or not, gets the same class as
  a miss (this slice, how many of the thread's slices ago, only other
  threads, executed never taken, never executed), so the misses can be read
  against all taken branches.
- **The thread's last N slices**: at each switch-in, the distinct taken
  branches the thread took in its last 1, 2, 4 … 64 slices. Together with
  the misses taken 1 to N slices ago, this sets coverage against size.
- **Before switch-out**: for a miss on a branch the thread took in an
  earlier slice, `out_dist` is the instruction count from that last take
  to that slice's switch-out. Per slice, the distinct taken branches in the
  last 1K, 2K … 16M instructions before its switch-out.

Output in `<run>/btb_miss_origin/`:
- `misses.tsv`: every record, matched or not. `self_age` is this thread's
  slices since it last took the branch (0 = this slice); `out_dist` is
  given for `self_age` ≥ 1, -1 otherwise.
- `slices.tsv`: one row per slice. `rec_u` and `rec_k` hold the last-N
  slice sizes, for user and kernel code; `tail_u` and `tail_k` hold the
  sizes before switch-out (16 values, the last one the whole slice).
- `taken.tsv`: per slice, user or kernel code, the committed taken
  branches by class (12 counts). The rows are positions after switch-in
  (`s`), positions before switch-out (`e`), branch type (`t`, from the
  mnemonic) and stack distance (`d`).
- `misses.csv`: the matched misses in the stats window, with group,
  process and the evictor's group.
- `summary.md`: tables per group, grouped as in `switch_footprint.py` with
  the replay driver apart, including the last-N-slices size and coverage.

The stats window comes from `analysis/blocks.csv` as in
`switch_footprint.py`; without it every slice counts.

## First look: rubocop-13560, 100M instructions (2026-12-07)

One window, not a result: rubocop-13560 cpt.0, settle 1, 20M warm-up, 100M
detailed, `--front-end-width 8 --l1i-cycles 1` (the traced fe8-l1i1
baseline's options; rubocop window). Misses in slices inside the stats
window, replay driver left out: 136,616 (1.38 per 1,000 instructions).

| group | misses | per 1K | never executed | executed, never taken | taken before | evicted (BTB) |
|---|---|---|---|---|---|---|
| OpenCode | 116,602 | 1.30 | 17% | 2% | 81% | 82% |
| OpenCode's git | 18,009 | 1.97 | 46% | 4% | 50% | 51% |
| kernel threads and idle | 1,692 | 11.5 | 1% | 0% | 99% | 100% |

- **Most misses are on branches already taken**: 81% of OpenCode's.
  The BTB agrees: 82% of its misses are on evicted entries, and its
  `cold` share (18%) matches the never-taken shares (17% + 2%).
- **Mostly from older slices**: of OpenCode's misses on branches taken
  before, the thread last took the branch in the same slice for 14%, the
  previous slice for 18%, an earlier slice for 66%, and only other threads
  had taken it for 2%. This matches the switch footprint study: what
  comes back is spread over the thread's history.
- **Mostly capacity**: 42% have a stack distance below 12K (a fully
  associative LRU BTB of the same size would have held them); the other
  58% need more than the BTB's capacity.
- **Who evicted them**: for OpenCode's evicted entries, the thread
  itself (63%), another OpenCode thread (24%), OpenCode's git (9%). About
  26% of all evicting branches did not commit within 10K cycles, so they
  were probably on a wrong path (a heuristic).
- **Not concentrated after switch-in**: 9% of OpenCode's misses fall in
  the first 16K instructions of a slice.

## Across the suite (2026-12-08)

The 27 agentic tasks of the traced fe8-l1i1 baseline, 1B instructions each:
`runs/sweep/20261207-1424-fe8-l1i1-btbmiss`, with the suite page in its
`summary/btb_miss_origin.html`. 88% of the misses outside the replay driver
are on branches taken before, and 63% of those are beyond a 12K LRU's reach.
Results: [[2026-12-03-switch-state-retention#BTB misses across the 27
agentic tasks (2026-12-08)]].

## On the cluster (2026-12-14)

The trace and the join work on the cluster ([[slurm-cluster]]):
`PC_TRACE=1 EXTRA=--btb-miss-trace` with `submit_sweep.sh`. The cluster
run job does not run the join, so it runs afterwards as its own jobs, with
`--vmlinux` naming the cluster's kernel: the default is the local
checkpoint path, where `nm` fails. All 132 agentic checkpoints of the
cluster baseline: [[2026-12-14-cluster-btb-trace]].

## The interactive page

`btb_miss_origin.py` also writes `<run>/btb_miss_origin/report.html`, an
interactive page in the style of the switch footprint report (it reuses
that page's style and chart code). `btb_miss_origin_report.py
<run>/btb_miss_origin` rebuilds it; `--suite <run>... -o page.html` makes
one page over several runs with a task selector (all tasks pooled, every
miss once, or one task). Pickers: task, group, user and kernel code
together or apart, misses or all taken branches, counts or shares, light
and dark. A table sits under every chart.

- **Tiles**: misses and their rate, per 1,000 taken branches, taken
  before, evicted and cold entries, and in the first 16K instructions of a
  slice.
- **Misses by position after switch-in**: misses per 1,000 instructions
  committed at each position (instructions since switch-in, log buckets),
  colored by where the branch was taken before: by this thread how many of
  its slices ago (this slice, 1, 2, 3–4 … 65+, with the "slices ago"
  colors of the switch footprint page), only by other threads, never
  taken, never executed.
- **Misses by position before switch-out**: the same, by instructions
  left before the slice's switch-out.
- **Misses by branch type**: the same colors.
- **The misses / all taken switch**: the two position charts and branch
  type show either the misses or all committed taken branches. Their
  tables give the misses per 1,000 taken branches.
- **The thread's last N slices, at switch-in**: per N (1 to 64), the mean
  distinct taken branches (user and kernel code) against the BTB's size,
  with the share of the misses taken 1 to N slices ago under each column.
  This is the most a restore of those slices' branches could cover. The
  table adds the median.

The stack distance, evictor and timing breakdowns are still in
`misses.tsv`, `taken.tsv` and `summary.md`, not on the page.



- The BTB is warmed only on O3: the atomic settle trains no BTB, so a
  branch taken only during the settle is `cold` with `seen=taken`. The
  summary counts these (*cold but taken before*).
- `self` and `seen` see committed instructions only; a branch inserted by a
  wrong-path execution can be `evicted` with `seen` other than `taken`.
- The evicting slice is the one committing at the eviction tick; the
  eviction itself happens at the evicting branch's resolution, a little
  earlier than its commit.
- `sdist` is per PC without address space, like `SimpleBTB` (no ASID,
  [[btb]]); `seen`, `self` are per address space.

## Checks and one-offs

- **probe check**: gin-2121 cpt.0, O3 20M warm-up + 5M with
  `--front-end-width 8 --l1i-cycles 1`, once with the direct hooks the
  trace first had in `bpred_unit.cc`, `simple_btb.cc` and `commit.cc`,
  once with the probe listener: the trace (69,562 lines), `stats.txt`
  (host stats aside) and the task trace byte-identical.
- **no-perturbation check**: gin-2121 cpt.0, O3 1 + 200K + 2M with the PC
  trace, with and without the trace: `stats.txt` (host stats aside) and PC
  trace identical.
- **stat check**: same window: 7,006 records with `mispred` = 1 in the stats
  window = `mispredictDueToBTBMiss_0::total` 7,006; every record has a commit tick.
- **match check**: same window: 7,427 of 7,427 records matched, none skipped.
- **rubocop window**: the run above: 138,188 mispredicting records in its
  500 stats blocks = the stat summed; 158,930 of 158,930 matched; join 10 s.
- **self check**: brute-force Python recount of `self` over its first 40M
  lines: identical for all 47,921 misses (all four classes present).
- **report render**: the rubocop page and a two-run suite page drawn in
  headless Firefox, light and dark; the suite pools 144,043 = 136,616 + 7,427.
- **suite checks**: the 27-task sweep: stats and PC traces identical to
  the baseline sweep, record counts equal to the stat in every run, all
  27.9M records matched ([[2026-12-03-switch-state-retention#Checks and
  one-offs]]).
- **taken-class check**: the extended pass (all taken branches, last N
  slices, tails, `out_dist`) on the rubocop window: `misses.tsv`'s first
  21 columns and `slices.tsv`'s first 7 identical to the previous pass. A
  brute-force Python recount over the first 20M lines matched on every
  item: per-slice taken counts by class, position and type (712 cells),
  `rec` and `tail` of 43 slices, and `out_dist` of 1,232 misses. The
  `e` totals equal the `s` totals.
- **origin check**: a brute-force Python recount over the same PC trace:
  `seen`, `last_by`, `ago`, `sdist` identical for all 7,427 misses.
