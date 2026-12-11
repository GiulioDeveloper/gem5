#!/usr/bin/env python3
"""Merge cluster runs' measurements into the cluster's memory/speed file.

The file (MEM_PEAKS in cluster.conf, not tracked in git) has one row per
checkpoint, key "<suite>/<name>@<cpt>": the largest peak memory (MB) any
run of it reached and the slowest speed seen (minutes per billion
simulated instructions), with the date, job, node and sweep of the last
record merged and that record's state. Values only go up, so merging the
same sweep twice changes nothing. submit_sweep.sh sizes each job's --mem
and --time from it (cluster_scripts/lib.sh).

Sources, per sweep BASE:
- each run's cluster.rec, written by run_one.sbatch at the end of the run;
- with --finalize (the summary job), Slurm's record of every job in
  BASE/jobs.tsv whose run left no cluster.rec: a job killed for memory
  (OUT_OF_MEMORY) records 1.5x its request as a lower bound on the peak,
  a job killed at its time limit records 1.5x its limit as a lower bound
  on the time, and every such run gets BASE/<suite>/<name>@<cpt>/failed
  with the job's state. Leftover <run>.partial copies (a job that died
  while copying) are removed, so the summary does not read them.

Only this script writes the file: under a lock, through a temporary file
renamed over it. Jobs never write it themselves (many nodes appending to
one file on NFS is not safe).

usage: update_mem_peaks.py [--peaks FILE] [--finalize] BASE [BASE ...]
"""

import argparse
import fcntl
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

COLS = ["key", "peak_mb", "min_per_ginst", "date", "job", "node", "sweep",
        "state"]
HEADER = (
    "# Peak gem5 memory and speed per checkpoint on this cluster, merged by\n"
    "# cluster_scripts/update_mem_peaks.py from the cluster sweeps' runs.\n"
    "# peak_mb: the largest peak (VmHWM) of any run; min_per_ginst: the\n"
    "# slowest minutes per billion simulated instructions. Both only go up.\n"
    "# state: of the last record merged (done, failed, timeout, oom; oom and\n"
    "# timeout give lower bounds). Used by submit_sweep.sh for --mem/--time.\n"
)


def read_peaks(path):
    rows = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if not line or line.startswith("#") or line.startswith("key\t"):
                continue
            f = line.split("\t")
            f += [""] * (len(COLS) - len(f))
            rows[f[0]] = dict(zip(COLS, f))
    return rows


def write_peaks(path, rows):
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp, "w") as out:
        out.write(HEADER)
        out.write("\t".join(COLS) + "\n")
        for key in sorted(rows):
            out.write("\t".join(str(rows[key].get(c, "")) for c in COLS) + "\n")
    os.replace(tmp, path)


def merge(rows, rec):
    """Fold one record (dict with COLS) into rows; returns True if changed."""
    def job_no(r):
        try:
            return int(str(r["job"]).split("_")[0])
        except ValueError:
            return 0

    old = rows.get(rec["key"])
    new = dict(rec)
    if old:
        # The values only go up; the rest describes the newest job merged
        # (Slurm job ids increase), so merging the same runs again is a
        # no-op whatever the order.
        if job_no(old) > job_no(rec):
            new = dict(old)
        for c in ("peak_mb", "min_per_ginst"):
            new[c] = max(float(old[c] or 0), float(rec[c] or 0))
    for c in ("peak_mb",):
        new[c] = int(float(new[c] or 0))
    new["min_per_ginst"] = f"{float(new['min_per_ginst'] or 0):.2f}"
    if old and all(str(old[c]) == str(new[c]) for c in COLS):
        return False
    rows[rec["key"]] = new
    return True


def run_records(base):
    for f in sorted(base.glob("*/*/cluster.rec")):
        if f.parent.name.endswith(".partial"):
            continue
        fields = f.read_text().strip().split("\t")
        if len(fields) >= len(COLS):
            yield dict(zip(COLS, fields))


def sacct_states(jobs):
    """{job id: (state, elapsed s)} from sacct, for the given job ids."""
    out = {}
    for i in range(0, len(jobs), 200):
        chunk = jobs[i:i + 200]
        try:
            res = subprocess.run(
                ["sacct", "-n", "-P", "-X", "-o", "JobID,State,ElapsedRaw",
                 "-j", ",".join(chunk)],
                capture_output=True, text=True, check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"sacct failed: {e}", file=sys.stderr)
            return out
        for line in res.stdout.splitlines():
            job, state, elapsed = (line.split("|") + ["", "", ""])[:3]
            out[job] = (state.split()[0] if state else "", elapsed)
    return out


def finalize(base, rows):
    """Records and failed markers for jobs that left no cluster.rec;
    returns the number of rows changed."""
    changed = 0
    for p in base.glob("*/*.partial"):
        print(f"removing leftover copy {p}")
        subprocess.run(["rm", "-rf", str(p)], check=False)
    jobs_tsv = base / "jobs.tsv"
    if not jobs_tsv.exists():
        return changed
    # key, job, submitted, mem_mb, time_min, insts (last line per key wins)
    sub = {}
    for line in jobs_tsv.read_text().splitlines():
        f = line.split("\t")
        if len(f) >= 6 and "@" in f[0]:   # runs only (not the summary job)
            sub[f[0]] = f
    missing = {k: f for k, f in sub.items()
               if not (base / k / "cluster.rec").exists()}
    if not missing:
        return changed
    states = sacct_states([f[1] for f in missing.values()])
    for key, f in sorted(missing.items()):
        job, mem_mb, time_min, insts = f[1], f[3], f[4], f[5]
        state, _ = states.get(job, ("UNKNOWN", ""))
        if state in ("PENDING", "RUNNING", "REQUEUED", "SUSPENDED"):
            continue
        rundir = base / key
        rundir.mkdir(parents=True, exist_ok=True)
        if not (rundir / "done").exists():
            (rundir / "failed").write_text(
                f"job {job} ended {state} without writing its run\n")
        rec = {"key": key, "peak_mb": 0, "min_per_ginst": 0,
               "date": date.today().isoformat(), "job": job, "node": "",
               "sweep": base.name, "state": state.lower()}
        if state == "OUT_OF_MEMORY":
            rec["peak_mb"] = int(1.5 * float(mem_mb))
            rec["state"] = "oom"
        elif state == "TIMEOUT":
            rec["min_per_ginst"] = 1.5 * float(time_min) / (float(insts) / 1e9)
            rec["state"] = "timeout"
        else:
            continue
        print(f"{key}: job {job} {state}")
        changed += merge(rows, rec)
    return changed


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("bases", nargs="+", type=Path, metavar="BASE")
    ap.add_argument("--peaks", type=Path,
                    default=os.environ.get("MEM_PEAKS"),
                    help="the file to update (default: $MEM_PEAKS)")
    ap.add_argument("--finalize", action="store_true",
                    help="also read Slurm's record of jobs that left no "
                         "cluster.rec (the summary job)")
    args = ap.parse_args()
    if not args.peaks:
        ap.error("no --peaks and MEM_PEAKS is not set")
    args.peaks.parent.mkdir(parents=True, exist_ok=True)
    with open(args.peaks.with_name(args.peaks.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = read_peaks(args.peaks)
        n = 0
        for base in args.bases:
            if not base.is_dir():
                print(f"no sweep {base}", file=sys.stderr)
                continue
            for rec in run_records(base):
                n += merge(rows, rec)
            if args.finalize:
                n += finalize(base, rows)
        if n or not args.peaks.exists():
            write_peaks(args.peaks, rows)
        print(f"{args.peaks}: {len(rows)} checkpoints, {n} updated")


if __name__ == "__main__":
    main()
