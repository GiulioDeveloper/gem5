<!-- LICENSE-PLACEHOLDER: GARFIELD-LICENSE-TBD -->

# cluster_scripts: running workloads on the SAFARI Slurm cluster

Scripts to run gem5 detailed-window sweeps on a Slurm cluster: one job
per checkpoint, each on the node's local disk, copied into the sweep when
done. The design and our setup are in the wiki,
`docs/wiki/infrastructure/slurm-cluster.md`; the cluster's own rules are
summarized below.

## Usage

Once per clone, on the cluster:

1. Build gem5 in a job on a compute node, with the system Python
   (the wiki page has the command).
2. `cp cluster_scripts/cluster.conf.example cluster_scripts/cluster.conf`
   and fill it in: `RUN_USER` (your name within the cluster account),
   the checkpoint roots, the partition. The file is ignored by git.

Then, from the login node:

```sh
cluster_scripts/submit_sweep.sh --dry-run          # what would be submitted
cluster_scripts/submit_sweep.sh                    # a new sweep, every checkpoint
CPTS=first ONLY="gin-2121 721.gcc_r" AGENTIC_DET=10000000 \
    cluster_scripts/submit_sweep.sh                # a small one
EXTRA="--disable-fdp" BASELINE=runs/sweep/<stamp> cluster_scripts/submit_sweep.sh
cluster_scripts/submit_sweep.sh runs/sweep/<stamp> # resume: resubmit what is not done
squeue -u $USER -o '%i %j %T' | grep agentic:     # watch (JOB_PREFIX)
```

The settings are those of `run_scripts/tasktrace/sweep.sh` (`SETTLE`,
`WARM`, `IVL`, `SPEC_DET`, `AGENTIC_DET`, `EXTRA`, `BASELINE`,
`COMPRESS_STATS`, `PC_TRACE`, `ONLY`), plus `CPTS`: `all` (default),
`first`, or checkpoint ids (agentic `cpt.<i>` is `<i>`, SPEC
`<inv>/cpt.<bench>.<inv>.<sp>` is `<inv>.<sp>`). `ONLY` takes names or
`name@cpt`.
`COMPRESS_STATS` is on by default here (`stats.tsv.zst` instead of
`stats.txt`, about 75x smaller); `COMPRESS_STATS=0` keeps `stats.txt`.

| file | what it does |
|---|---|
| `submit_sweep.sh [--dry-run] [BASE]` | lists the runs, sizes each job's `--mem` from the measurements file, `--time` from `TIME_LIMIT`, submits one `run_one.sbatch` per run and a `summarize.sbatch` that waits for them; writes `sweep.conf`, `sweep.env` (the settings jobs read) and `jobs.tsv` |
| `run_one.sbatch BASE SUITE NAME CPT` | one run in `LOCAL_ROOT/<job id>`: gem5 (peak memory sampled), block check, stats compression, per-run analyses, `done`/`failed`, `cluster.rec`; copied to `BASE/<suite>/<name>@<cpt>` through a checked `.partial` copy. On `USR1` (10 minutes before the limit) stops gem5 and copies out what exists. `--print` shows the gem5 command line |
| `summarize.sbatch BASE` | `update_mem_peaks.py --finalize`, `progress.log`, `sweep_summary.py` (and `sweep_compare.py` with `BASELINE`) |
| `update_mem_peaks.py BASE...` | merges the runs' peak memory and speed into `MEM_PEAKS`, the only writer of that file; with `--finalize`, also Slurm's state of jobs that left no run (out of memory, time limit) |
| `lib.sh` | config, environment reset, run list, memory lookup |
| `cluster.conf.example` | the settings, with comments |

**Memory and time.** A run asks for its checkpoint's measured peak x1.5
+1 GB, else the largest peak of the task's other checkpoints, else
`DEFAULT_MEM_GB` (32). Every run gets the same time limit, `TIME_LIMIT`
(12 h): a run that reaches it is stopped, copied out and marked `failed`;
raise `TIME_LIMIT` and resume. A job killed for memory records 1.5x its
request as a lower bound, so a resume asks for more. Windows default to
50M warm-up and 1B (agentic) / 400M (SPEC) detailed instructions, longer
than the local `sweep.sh`.

**Environment.** Jobs reset `PATH` and drop conda and `~/local` settings
inherited from the login shell: gem5 must find the system Python it was
built with.

## Cluster guidelines

A summary of the cluster's usage guidelines (the SAFARI cluster guide, a
Google Doc), without the general Slurm how-to. The scripts here follow
them.

### Nodes

- **Login nodes** (`safari-proxy.ethz.ch`, reachable from outside ETH
  without the VPN; `safari-gpu0.ethz.ch`) are for light work only:
  editing, small compiles, building containers, and submitting and
  watching jobs. Never simulate there. Any process on `safari-proxy` can
  be killed at any time. NEVER RUN BACKGROUND TASKS HERE.
- **Compute nodes** are reached only through Slurm (`srun`, `sbatch`, or
  `slurmsh <node>` for an interactive shell). **Never SSH into them.**
  - Intel Xeon: `kratos[0-20]`, `fury0`, `safari-gpu0`.
  - AMD Epyc: `kratos10`, `safari-nexus0`, `safari-nexus1`.
  - Per-node properties are in the "SAFARI Server Properties" list; `sinfo`
    shows what is up.
- **Account setup:** a new user needs a home directory and permissions from
  the maintainers, via safari-research.org/support.

### Partitions

| partition | nodes | time limit |
|---|---|---|
| `low_latency` | regular CPU nodes | 1 day; longer jobs are killed |
| `high_latency` | CPU nodes | none |
| `cpu_part` (default) | `low_latency` + `high_latency` | 1 day (per `sinfo`; the guide gives none) |
| `bio_part` | CPU nodes with ≥1 TiB of memory; open to any project | |
| `gpu_part` | GPU nodes; needs `--gres gpu:...` | |

Send runs that may last more than a day to `high_latency`
(`-p high_latency`), or they are killed at 24 h: the default `cpu_part`
also stops jobs at 1 day.

### Resources

- **Memory:** the default is 1 GB per job. Ask for what the job needs with
  `--mem`, and **overprovision when unsure**. A job that exceeds its
  memory is killed, and **can take the node down with it** until IT
  restores it.
- **Cores:** the default is one core. Ask for more with `-c` only for a
  multi-threaded job (gem5 is single-threaded).
- **Failing jobs can take down nodes. Avoid job failures**: test a job
  small before submitting many.

### Paths and storage

- **In jobs, use `/mnt/galactica/<user>/...` paths, never
  `/home/<user>/...`.** Home directories (on `galactica`) are mounted at
  `/home` on every node, but jobs must use the `/mnt/galactica` prefix to
  avoid node and I/O failures.
- **Set the job's working directory** explicitly (`-D /mnt/galactica/...`).
  Slurm otherwise uses the directory you submitted from, which you should
  avoid.
- Other shared storage: `/mnt/batty/` (per user, large data),
  `/mnt/batty-shared/` (shared files and tools), `/mnt/panzer`.
- **Node-local storage can be evicted (deleted) at any time.** Keep nothing
  there that must survive the job.

### Software

- No packages are installed globally on request. Install in user space:
  pip or conda (in the home directory, so on every node), binaries or
  libraries on `PATH` / `LD_LIBRARY_PATH`, or Podman containers (user
  space; not interchangeable with Docker, and not recommended to rely on
  heavily).
- **Compile on the kind of machine the job will run on** for good
  performance (the compute nodes are x86 Xeon or Epyc).

### Network

- Nodes with public or NAT IPs (`safari-proxy`, `safari-gpu0`) have normal
  outbound connectivity. Private nodes without NAT (e.g. `kratos[0,1,3,5-15]`)
  reach only ETH-internal hosts. Jobs should not depend on the internet.
- The ETH HTTP(S) proxy (`proxy.ethz.ch`) is deprecated and no longer
  needed.

### Tools

- VS Code and similar remote IDEs cannot connect to `safari-proxy`.
  Develop locally.
