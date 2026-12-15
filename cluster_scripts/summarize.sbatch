#!/bin/bash
# End of a cluster sweep, once every run job has ended (submit_sweep.sh
# submits it with --dependency=afterany on them):
#   1. update_mem_peaks.py --finalize: merge the runs' measurements into
#      MEM_PEAKS; for jobs that left no run (killed for memory or time,
#      node failure), record Slurm's state as a lower bound and mark the
#      run failed;
#   2. progress.log: one line per run, done or failed with its reason;
#   3. sweep_summary.py, and sweep_compare.py against BASELINE, with PY_PLOT
#      (matplotlib) for the PDF figures when it is set.
# Can also be run by hand from the repository root, e.g. after a resume:
#   bash cluster_scripts/summarize.sbatch BASE
set -uo pipefail
BASE=$1
. cluster_scripts/lib.sh
load_conf || exit 1
clean_env
# shellcheck disable=SC1091
. "$BASE/sweep.env"

"$PY" cluster_scripts/update_mem_peaks.py --finalize "$BASE"

done_n=0 failed_n=0
for d in "$BASE"/agentic/*@* "$BASE"/spec/*@*; do
    [ -d "$d" ] || continue
    run=${d#"$BASE"/}
    if [ -e "$d/done" ]; then
        echo "done $run"; done_n=$((done_n + 1))
    else
        echo "FAILED $run: $(head -1 "$d/failed" 2>/dev/null || echo 'no marker')"
        failed_n=$((failed_n + 1))
    fi
done > "$BASE/progress.log"
echo "$done_n done, $failed_n failed (progress.log)"
echo "finished $(date -Is)" >> "$BASE/sweep.conf"

py=$PY pdf=""
if [ -n "${PY_PLOT:-}" ] && "$PY_PLOT" -c "import matplotlib" 2>/dev/null; then
    py=$PY_PLOT pdf=--pdf
fi
"$py" analysis_scripts/tasktrace/sweep_summary.py "$BASE" $pdf
if [ -n "$BASELINE" ]; then
    "$py" analysis_scripts/tasktrace/sweep_compare.py "$BASELINE" "$BASE" $pdf
fi
