---
type: howto
status: current
updated: 2026-12-15
sources:
  - cluster_scripts/README.md
  - cluster_scripts/submit_sweep.sh
  - cluster_scripts/run_one.sbatch
  - cluster_scripts/update_mem_peaks.py
tags: [cluster, slurm, sweep, infrastructure]
---

# Running on the SAFARI Slurm cluster

**What it is:** our setup for running gem5 sweeps on the SAFARI Slurm
cluster (`kratos`) instead of on one host, and the design of
`cluster_scripts/`. The cluster's own
usage rules (nodes, partitions, memory, paths) are summarized in
`cluster_scripts/README.md`; this page holds what is specific to us. It
is the cluster counterpart of [[sweeps]].

## Our setup

- **Account:** `rahbera` (Rahul's; Giulio works under it). `ssh kratos` is
  an alias in `~/.ssh/config` for the login node `safari-proxy.ethz.ch`,
  not a compute node: compute nodes are reached only through Slurm.
- **Checkpoints:** `CKPTS=/mnt/galactica/rahbera/tracezoo/gem5` (the
  `/mnt/galactica` form of `/home/rahbera/tracezoo/gem5`, which jobs must
  use). Same layout and the same 53 checkpoints (27 agentic, 26 SPEC) as
  `/home/snapshots/gem5-ckpts` here (listing comparison), so the launchers
  in `run_scripts/` need no change. 756 GB, with other suites
  (`benchbase`, `dcperf`, `renaissance`, `dacapo`) alongside.
- **Personal space:** `/mnt/galactica/rahbera` (NFS from `galactica`,
  shared by every node).

- **v26-upgraded checkpoints:**
  `/mnt/galactica/rahbera/tracezoo/gem5/rpoint_ckpts_v26_patched`, a
  mirror of `rpoint_ckpts` built 2026-12-10 with
  `util/cpt-upgrade-shadow.sh` ([[checkpoints#Upgrading without touching
  the originals]]). All 233 checkpoints of its five suites (agentic 132,
  dacapo 62, benchbase 24, renaissance 9, dcperf 6) carry `arm-sme2` and
  `cond-bpred-clocked`; every other file is a symlink to `rpoint_ckpts`,
  which is untouched (23 MB in all). `tracezoo` is shared, so the
  originals stay pre-v26. SPEC: `fs_ckpts_v26_patched`, the same way
  (2026-12-11, a 20-minute job): all 190 checkpoints carry `arm-sme2`
  (the only upgrade they need: it pads the vector-register arrays for
  SME2; they have no predictor section), originals untouched, 1.6 GB.
  The cluster scripts take the two roots from their config
  (`AGENTIC_CKPTS`, `SPEC_CKPTS`); the local launchers are unchanged.

## Cluster facts we checked (2026-12-10)

- **Partitions** (`sinfo -s`): `cpu_part` (default; 18 nodes:
  `kratos[0-1,3,5-16,18-19]`, `safari-nexus1`) and `low_latency` stop jobs
  at **1 day**; `high_latency` (9 nodes, `kratos[0-1,3,5-10]`), `bio_part`
  and `gpu_part` have no limit. All 18 CPU nodes were allocated at the
  time.

  > [!conflict] Time limit of the default partition
  > The cluster guide lists a 1-day limit only for `low_latency`, which
  > suggests `cpu_part` inherits none. `sinfo` gives `cpu_part` a 1-day
  > limit. `sinfo` is authoritative: a `TIME_LIMIT` over a day needs
  > `PARTITION=high_latency`.

- **One compute node** (`kratos5`, `scontrol show node`): 48 CPUs (2
  sockets, 2 threads per core), 186,000 MB of memory, `TmpDisk=0`.
- **Slurm's `TmpFS` is `/tmp`.** On the login node `/tmp` is RAM-backed
  tmpfs (92 GB), and local disks are mounted at `/mnt/local` and
  `/mnt/local2` (1.8 TB). The user checked from an interactive shell that
  compute nodes have `/mnt/local`.

## Building gem5 on the cluster

Built 2026-12-10 (job 15754013, `kratos18`, 32 cores, 22 min): the clone
`/mnt/galactica/rahbera/giulio/gem5` on `gfdev` at b5861f3a42,
`build/ARM/gem5.opt` linked against the system `libpython3.14`.

- **SCons** is a system package on the login node only; compute nodes
  lack it. It is installed as plain files with the system Python:
  `/usr/bin/python3 -m pip install --target
  /mnt/galactica/rahbera/giulio/tools/scons scons`, and run as
  `PYTHONPATH=<that dir> /usr/bin/python3 -m SCons`.
- **Which Python runs SCons is the Python gem5 embeds:** the build reads
  `python3-config` of that interpreter and links its `libpython`.
  `sbatch` copies the submitting shell's environment, and the account's
  `.bashrc` activates conda (Python 3.12 in `/home/rahbera/miniconda3`)
  and adds `~/local` to the compiler and library paths. A first build
  picked up conda's Python that way. The job therefore resets `PATH` and
  unsets `C_INCLUDE_PATH`, `CPLUS_INCLUDE_PATH`, `LIBRARY_PATH`,
  `LD_LIBRARY_PATH`, `PYTHONHOME` and the conda variables. Runs must use
  the same clean environment.
- The compute nodes have the system Python headers (3.10, 3.12, 3.14;
  checked on `kratos18`), gcc 15.2, zlib, zstd and m4.
- Left out by configure: tcmalloc (only `libtcmalloc_minimal.so.4` is
  installed, no dev symlink; about 12% of speed), `protoc` (protobuf
  traces, unused), Capstone, libpng, HDF5.

```sh
sbatch -J gem5-build -p low_latency -c 32 --mem=64G -t 04:00:00 \
    -D /mnt/galactica/rahbera/giulio/gem5 \
    -o /mnt/galactica/rahbera/giulio/logs/build-%j.out \
    --wrap '
export PATH=/usr/local/bin:/usr/bin:/bin
unset C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH LD_LIBRARY_PATH PYTHONHOME CONDA_PREFIX CONDA_DEFAULT_ENV
export PYTHONPATH=/mnt/galactica/rahbera/giulio/tools/scons
/usr/bin/python3 -m SCons build/ARM/gem5.opt -j"$SLURM_CPUS_PER_TASK" < /dev/null'
```

## Keeping the cluster clone in step

The **local clone is the source of truth** (user's choice, 2026-12-14).
Nothing is edited on the cluster. There are two copies there:

- **The clone**, `/mnt/galactica/rahbera/giulio/gem5`: git only. It
  moves by `git pull` of committed work, and the sweeps whose results go
  in the wiki run from it, so their `sweep.conf` commit is the code they
  ran.
- **The scratch copy**, `/mnt/galactica/rahbera/giulio/gem5-scratch`:
  not a git repository. Local files are copied into it with rsync, no
  commit needed, and small experiments and analysis scripts run from
  it. Its sweeps land in its own `runs/sweep/` and are throwaway, like
  the local session scratchpad.

Copying the local tree (tracked files plus new untracked ones that
`.gitignore` does not exclude; `build/`, `runs/` and `cluster.conf` are
never sent):

```sh
git ls-files -z --cached --others --exclude-standard \
  | rsync -a --from0 --files-from=- ./ \
      kratos:/mnt/galactica/rahbera/giulio/gem5-scratch/
```

Add `-n --itemize-changes` for a dry run. Files deleted locally stay in
the copy.

**What gets pushed** (user's rule, 2026-12-15): quick experiments,
tests and one-off analyses run from the scratch copy, and only commits
with actual work in them (code, or a study's results) are pushed. A
sweep launch or a small wiki update is not a commit of its own: it goes
in with the next piece of work. The cluster commits up to 2026-12-13 were
squashed into one on 2026-12-15; the old commits, which the sweeps of
2026-12-12 and 2026-12-13 record in their `sweep.conf` (`316ee8fa4f`,
`033bf7c772`), are kept under the tag `archive/gfdev-pre-squash-20261215`.

Set up 2026-12-14 as below (`JOB_PREFIX=scratch`, `build` a link).
One-off analyses run from it as their own Slurm job, never on the login
node (user's rule), with a `#!/bin/bash` script that sources
`cluster_scripts/lib.sh`, `load_conf` and `clean_env`, its output and the
script itself in a folder under `gem5-scratch/runs/`. Not `sbatch
--wrap`: it runs under `/bin/sh`, which cannot read `lib.sh` ("Bad
substitution", **scratch compare job**).

Why it works: `submit_sweep.sh` takes the repository from its own path,
and jobs run there (`-D`), so scripts run from the scratch copy use the
scratch copy's configs, scripts and `runs/`. Setting it up once:

- copy the clone's `cluster_scripts/cluster.conf` into it (untracked,
  so rsync never sends it), with another `JOB_PREFIX` (e.g. `scratch`)
  so `squeue` tells its jobs from the clone's;
- `build` a link to the clone's `build/`, for Python-only experiments.
  An experiment that changes C++ needs the scratch copy's own `build/`
  (the build job, **Building gem5 on the cluster**, with `-D` the scratch
  copy) after removing the link: building through it would overwrite the
  clone's binary.

Rules:
- **Don't copy into the scratch copy while one of its sweeps is
  queued.** Each job reads `configs/` and the scripts when it starts, so
  the sweep would mix two versions. The clone is not affected.
- **What a sweep records:** `sweep.conf` holds the commit, `-dirty` if
  the tree differs. Scratch sweeps, not being in git, record no usable
  commit: a result worth keeping is rerun from the clone after the
  commit.
- `MEM_PEAKS` is shared by both copies, which is intended: the peaks
  are per checkpoint.

## Storage design

Runs write to the compute node's local disk, which is faster for the
write-heavy gem5 output, and move to `/mnt/galactica` when done.

1. **Work directory:** `LOCAL_ROOT/<job id>`, here
   `/mnt/local/rahbera2/giulio/<job id>` (`LOCAL_ROOT` in the clone's
   `cluster.conf`; was `/mnt/local/rahbera/giulio` until the **nexus
   folder owner** problem, below). The job creates the parent folders if
   they are missing and its own directory with mode 700 (`/mnt/local` is
   world-writable on every node checked).
   It fails at once if `/mnt/local` is tmpfs or short of space.
2. **In the job:** simulate, analyse and compress the stats there.
3. **At the end of each job,** not of the sweep: copy the run into the
   sweep's `runs/sweep/<stamp>/{spec,agentic}/<name>/` on `/mnt/galactica`,
   check the copy, then delete the local directory. Each job may land on a
   different node, and node-local storage can be evicted at any time.
4. **Near the time limit** (`--signal=B:USR1@600`): copy out what exists
   and mark the run `failed`, so a timed-out run keeps its log.
5. **Stale directories:** a job killed outright (SIGKILL, node crash)
   leaves its directory behind. Each job starts by deleting its own old
   directories under `LOCAL_ROOT` whose job ids `squeue`
   no longer lists.
6. **Summary:** a job that depends on every run job runs
   `sweep_summary.py` (and `sweep_compare.py`) on the copies on
   `/mnt/galactica`.

Never write run output to `/tmp`: if it is tmpfs on the compute nodes
too, it counts as memory, and a job over its memory can take the node
down.

## Cluster sweeps (`cluster_scripts/`)

Written 2026-12-11, tested locally and then on the cluster with one
agentic and one SPEC checkpoint (**first cluster test**, below); no full
sweep yet at the time. **First full sweep** `20261212-182142`, launched
2026-12-12 at commit `316ee8fa4f`: all 322 checkpoints, default model,
50M warm-up + 1B (agentic) / 400M (SPEC), 12 h limit, memory from the
pilot (6–36 GB); cancelled minutes later by the user to rename the
jobs (**cancelled first sweep**, below), its folder deleted. Relaunched
as `20261212-183122`, then cancelled again: its SPEC runs were stuck on
gem5's resource lock (**SPEC resource lock**, below). Launched clean
after the fix as `20261212-185624`: 321 of 322 done the next morning
(jekyll-8167@3 reached the 12 h limit, at IPC 0.008 for hours);
compared with the local baseline in
[[2026-12-13-cluster-baseline-vs-fe8-l1i1]]. Five limit-study sweeps
(`20261213-1954-*`) followed against it, launched 2026-12-13
([[2026-12-13-cluster-limit-studies]]). A traced baseline (PC trace and
BTB miss trace, agentic only) followed on 2026-12-14
([[2026-12-14-cluster-btb-trace]]); tracing showed no visible cost on
the cluster. Usage and the per-file table are in
`cluster_scripts/README.md`.
The scripts are independent of the local sweep scripts (user's choice):
they reuse only the analysis scripts and `pc-trace-lib.sh`.

- **A run is one checkpoint**, `BASE/<suite>/<name>@<cpt>/` (agentic
  `cpt.<i>` is `<i>`; SPEC `<inv>/cpt.<bench>.<inv>.<sp>` is `<inv>.<sp>`).
  One directory level per run, so `sweep_summary.py` and
  `sweep_compare.py` read cluster sweeps unchanged, one row per
  checkpoint. `CPTS=all` is the default (322 runs: 132 agentic, 190
  SPEC); `CPTS=first` is the first checkpoint in `ls` order, which on
  every task but fastlane-20958 is the one the local sweeps used (the
  local store holds only `cpt.1` of it).
- **One job per run, not job arrays,** so each gets its own `--mem` and
  `--time`; no per-user limit (`sacctmgr`: none; `MaxArraySize` 1001) and
  no concurrency cap (user's choice).
- **Memory and time from a cluster-only file**, `MEM_PEAKS`
  (`/mnt/galactica/rahbera/giulio/mem_peaks.tsv`, untracked; user's
  choice), separate from `run_scripts/tasktrace/mem_peaks.tsv`. One row per
  checkpoint: largest peak (VmHWM sampled every 10 s) and slowest
  minutes per billion simulated instructions. Request: peak x1.5 +1 GB (x1.15 until the pilot; to revisit after the
  first full sweep),
  else the task's largest, else 32 GB. Only `update_mem_peaks.py` writes
  the file (locked, renamed into place); jobs leave a `cluster.rec` in
  their run. Slurm kills for memory become lower bounds (1.5x the
  request) through `sacct`, read by the summary job.
- **One fixed time limit**, `TIME_LIMIT` = 12 h for every run (user's
  choice, 2026-12-12, for simplicity; it replaced a per-run estimate from
  the measured speed). 4 h was first chosen, then raised: the **time
  projection** puts 14 agentic runs past it (slowest ripgrep-2209@0,
  about 380 min). A run that reaches the limit is stopped, copied out
  and marked `failed`; raise `TIME_LIMIT` and resume. The speeds are
  still recorded in `mem_peaks.tsv`, but the pilot's include start-up
  and overstate a full window's time.
- **Longer windows than the local sweeps** (user's choice, 2026-12-12):
  50M warm-up, 1B detailed agentic, 400M SPEC (local `sweep.sh`: 20M,
  400M, 200M).
- **Job names** `<JOB_PREFIX>:<name>@<cpt>` and `<JOB_PREFIX>:summary`,
  `JOB_PREFIX` = `agentic` by default (user's choice, 2026-12-12; they
  were `<RUN_USER>:...`). The account is shared, so `squeue -u rahbera`
  lists other people's jobs too: filter on the prefix.
- **Per-job resource folder for SPEC:** `fs_run.py` obtains the kernel
  and bootloader as gem5 resources, which takes a lock file beside each
  one and hashes it. Each SPEC job therefore points `GEM5_RESOURCE_DIR`
  at its own `resources/` folder of links to the shared files, deleted
  before the copy-out (**SPEC resource lock**).
- **Stats compressed by default** (`COMPRESS_STATS=1`, unlike
  `sweep.sh`; user's choice): a 400M window's `stats.txt` is about
  640 MB, about 75x larger than `stats.tsv.zst` ([[run-output-compression]]),
  and the runs land on shared storage. `COMPRESS_STATS=0` keeps
  `stats.txt`. A resume must use the setting the sweep was submitted with.
- **Why memory requests must be upper bounds:** the cluster runs
  `TaskPlugin=task/affinity` without the cgroup plugin, so job memory is
  polled, not contained, and with no `OverMemoryKill` Slurm does not
  stop a job over its request either (**memory enforcement**, below): an
  overrun takes memory promised to other jobs, and the cluster guide warns
  that it can take the node down.
- **Combining a task's checkpoints:** not done yet; when it is, with equal
  weights. There are no SimPoint weights for these SPEC checkpoints: the
  only SPEC CPU 2026 weights found (`tracezoo/champsim/version2/spec26/
  weights_manifest.csv`) are for the ChampSim traces, at other offsets
  (721.gcc_r: 41B, 51B, 113B... against 33.5B, 87B, 124B, 134.5B).

## Checks and one-offs

- **local end-to-end run**: `run_one.sbatch` without Slurm on an upgraded
  copy of gin-2121 cpt.0, 1M warm-up + 1M detailed, work area on ext4:
  restore, peak 2251 MB, 5 blocks, compression, analyses, `done`, copy
  out, work area removed; the tmpfs guard refused the scratchpad.
- **local time-limit run**: the same with 200M detailed and `USR1` after
  75 s: gem5 stopped, `failed` "time limit: 48 of 1000 blocks", partial
  run copied out, `timeout` record.
- **merge and sizing**: `update_mem_peaks.py` over both runs (merging
  twice changes nothing), a stand-in `sacct` reporting `OUT_OF_MEMORY`
  and `TIMEOUT`: 48 GB and 1.5x-limit lower bounds, `failed` markers,
  leftover `.partial` removed; requests 4 GB (measured), 57 GB (after
  the out-of-memory), 32 GB / 12 h (never measured), and a 316-minute
  run sent to the long partition when over the limit.
- **dry run**: `submit_sweep.sh --dry-run` on the local store; gem5
  command lines equal to `o3-window.sh` / `spec-window.sh`.
- **first cluster test** (2026-12-11, sweep `20261211-152131`, before
  compression was the default): gin-2121@0 and 721.gcc_r@0.3, 1M warm-up
  + 2M detailed, on the v26 mirrors. Both jobs and the summary job
  `COMPLETED` (1m31s on kratos18, 1m21s on kratos14); gem5 exit 0, IPC
  0.777 and 1.125, 10 blocks each; `done`, all analyses, copied out with
  no `.partial` left; `/mnt/local/rahbera/giulio/` empty on both nodes
  afterwards; summary with both `@` runs; `mem_peaks.tsv` 2264 and
  2027 MB; resuming the same folder submits nothing. The speeds recorded
  (450–506 min per billion instructions) are mostly start-up, and the
  peaks are from a 2M window: the test rows are to be deleted from
  `mem_peaks.tsv` before the first full sweep (the file was already gone
  when the pilot started).
- **memory pilot** (2026-12-11, sweep `20261211-pilot-mem20m`, user's
  choice): every checkpoint (132 agentic, 190 SPEC) with a 20M
  detailed window, `COMPRESS_STATS=1`, all at 32 GB, to measure each
  checkpoint's peak before the full sweep. Margin set to 1.5 because the
  local history shows no task rising more than about 30% over its first
  measurement (nushell is 22 GB from the restore on). Its recorded
  speeds include start-up, so full-sweep time limits will be generous.
- **nexus folder owner** (2026-12-11, memory pilot): 196 of the 322
  pilot jobs failed within a second on `safari-nexus1` with only
  "mkdir: Permission denied" in their log: there `/mnt/local/rahbera`
  already exists, owned by uid 513015 (not the account's 1042), mode
  700. Slurm kept placing jobs on the node (256 cores, 1.5 TB) as they
  failed. Fix chosen by the user: `LOCAL_ROOT=/mnt/local/rahbera2/giulio`
  on every node. The jobs that ran elsewhere were unaffected.
- **node check** (2026-12-11): kratos7, kratos10 and safari-nexus1
  run Ubuntu 26.04.1, glibc 2.43, with the system `libpython3.14` the
  build links to, like kratos14/16/18 where runs completed: the binary
  built on `kratos18` runs on every node type in `cpu_part`.
- **cancelled first sweep** (2026-12-12, `20261212-182142`): `scancel`
  of the summary job, then of the 322 run jobs from `jobs.tsv`. 22 of
  them (core-11870 to fmt-3901) were left `PENDING`, reason "launch
  failed requeued held", and needed a second `scancel`. The cancelled
  jobs' node-local folders were left: `run_one.sbatch` traps only
  `USR1`, and the next job on each node deletes folders of job ids Slurm
  no longer knows, before its free-space check.
- **SPEC resource lock** (2026-12-12, sweeps `20261212-183122` and
  `20261212-184555`): with `GEM5_RESOURCE_DIR` on the shared
  `fs_ckpts/spec26/restore_resources` (the v26 mirror's
  `restore_resources` is a link to it), the SPEC jobs queued on
  `<resource>.lock.lock`, at about 10 jobs a minute against the
  900 s timeout, and every `scancel` of a sweep left a stale lock that
  blocked the next one. Some node's clock runs about 11 minutes slow, so
  lock timestamps mislead. Fix: the per-job resource folder; a local
  `obtain_resource` test through links resolves both files and leaves no
  lock.
- **time projection** (2026-12-12): each pilot run's detailed speed from
  the `hostSeconds` and `simInsts` of its 100 stats blocks (start-up
  excluded), scaled to 1.05B (agentic) and 450M (SPEC) instructions.
  Agentic: median 151 min, p90 230, max 380 (ripgrep-2209@0); 14 runs
  over 230 min. SPEC: median 55, max 189 (709.cactus_r@0.1). Leaves out
  restore, compression, analyses and node differences.
- **scratch compare job** (2026-12-14): the first analysis job from
  the scratch copy. With `sbatch --wrap` it failed in 3 s ("Bad
  substitution": `/bin/sh`). As a bash script with `--export=ALL,<var>`
  it was started, then held: "user env retrieval failed requeued held";
  cancelled. The same script with the output folder as an argument and
  no `--export` ran (job 16101380, 20 s, `safari-nexus1`).
- **memory enforcement**: `scontrol show config`: `JobAcctGatherParams`
  empty (no `OverMemoryKill`), `ProctrackType=proctrack/pgid`, no cgroup
  plugin, `SelectTypeParameters=CR_CORE_MEMORY`. Slurm uses `--mem` for
  placement only and never kills a job over it, so the `OUT_OF_MEMORY`
  path in `update_mem_peaks.py` is unlikely to fire here; the sampled
  peak still reaches `mem_peaks.tsv`. A job self-limit was proposed and
  declined for now (user's choice).

## Open

- The first full sweep (322 runs) ended with one run at the 12 h limit
  (jekyll-8167@3, again in the infinite BTB+TLB sweep; immutable-js-2006@1
  in the perfect-L1I sweeps). Still to do: compare each checkpoint's 20M peak with its full-window peak and
  revisit the 1.5 margin.
- A job that cannot create its node-local folder dies with a bare shell
  error and no `failed` marker (**nexus folder owner**): it should write
  one naming the path and node.
- Report the `safari-nexus1:/mnt/local/rahbera` owner (uid 513015) to
  Rahul or the admins.
- tcmalloc for the cluster build.
- After `scancel`, check `squeue` again: jobs caught at launch can be
  requeued held and survive the first cancel (**cancelled first sweep**).
- A status script (`squeue` plus the `done` markers until then), and the
  equal-weight combination of a task's checkpoints.
