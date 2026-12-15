#!/bin/bash
# One run of a cluster sweep: a detailed window of one checkpoint, on the
# node's local disk, copied into the sweep when done. Submitted by
# submit_sweep.sh (which sets --mem, --time, --signal=B:USR1@600 and -D to
# the repository root); the sweep's settings come from BASE/sweep.env.
#
# usage: sbatch ... cluster_scripts/run_one.sbatch BASE SUITE NAME CPT
#        cluster_scripts/run_one.sbatch --print BASE SUITE NAME CPT
#   --print   only print the gem5 command line (no Slurm needed)
#
# Steps: clean the environment; make LOCAL_ROOT/<job id> (mode 700; refuse
# tmpfs or too little space; first delete this user's directories of jobs
# Slurm no longer knows); run gem5 there, sampling its peak memory;
# check that every stats block was dumped, compress the stats
# (COMPRESS_STATS=1), run the per-run analyses; write `done` or `failed`
# and cluster.rec (peak memory and speed, for update_mem_peaks.py); copy
# to BASE/SUITE/NAME@CPT.partial, check the copy, rename it to
# BASE/SUITE/NAME@CPT, delete the local directory.
# On USR1 (10 minutes before the time limit) gem5 is stopped, and the run
# is marked failed and copied out as it is.
#
# The gem5 command lines repeat run_scripts/tasktrace/o3-window.sh
# (agentic) and spec-window.sh (SPEC) with the checkpoint given: keep them
# in step (compare with --print).
set -uo pipefail
PRINT=0
[ "${1:-}" = --print ] && { PRINT=1; shift; }
BASE=$1 SUITE=$2 NAME=$3 CPT=$4
. cluster_scripts/lib.sh
load_conf || exit 1
clean_env
# shellcheck disable=SC1091
. "$BASE/sweep.env"
KEY=$SUITE/$NAME@$CPT
FINAL=$BASE/$SUITE/$NAME@$CPT
CPTDIR=$(cpt_dir "$SUITE" "$NAME" "$CPT")
JOB=${SLURM_JOB_ID:-print}
W=$LOCAL_ROOT/$JOB

if [ "$SUITE" = agentic ]; then
    DET=$AGENTIC_DET
    VMLINUX=$AGENTIC_CKPTS/kernel/arm64-linux-kernel-6.8.12-1.0.0
    CONFIG=(configs/garfield/arm/virt_run.py
        --restore-dir "$CPTDIR"
        --disk-img "$AGENTIC_CKPTS/images/rpoint-ubuntu-24.04-v21.img"
        --kernel "$VMLINUX"
        --bootloader "$AGENTIC_CKPTS/bootloader/boot_v2_qemu_virt.arm64"
        --release kvm-host --progress-interval 10kHz)
else
    DET=$SPEC_DET
    VMLINUX=$SPEC_CKPTS/restore_resources/arm64-linux-kernel-6.8.12-1.0.0
    # fs_run.py obtains the kernel and bootloader as gem5 resources, which
    # hashes each under a lock file beside it. In the shared folder, every
    # SPEC job queued on that lock (about 10 a minute, against a 15-minute
    # timeout), and a cancelled job left it behind, blocking the rest. Each
    # job gets its own folder of links instead (made below).
    export GEM5_RESOURCE_DIR=$W/resources
    CONFIG=(configs/garfield/arm/fs_run.py
        --restore-dir "$CPTDIR" --benchmark "$NAME" --inv "${CPT%%.*}"
        --disk-img "$SPEC_CKPTS/restore_resources/spec_shared_root.img")
fi
# shellcheck disable=SC2206
WINDOW=(--settle-insts "$SETTLE" --warmup-insts "$WARM"
    --detailed-insts "$DET" --stats-interval-insts "$IVL" --task-trace $EXTRA)
G5OPTS=(--outdir="$W" "--stats-file=stats.txt?desc=False")

if [ $PRINT = 1 ]; then
    PC=""
    [ "$PC_TRACE" = 1 ] && PC="--debug-flags=<pc trace> --debug-file=exec.fifo "
    echo "$GEM5 ${G5OPTS[*]} $PC${CONFIG[*]} ${WINDOW[*]}"
    exit 0
fi

log() { echo "[$(date +%T)] $*"; }
[ -d "$CPTDIR" ] || { log "no checkpoint $CPTDIR"; exit 1; }

# --- Local work directory ---------------------------------------------
mkdir -p "$LOCAL_ROOT" || exit 1
fstype=$(findmnt -n -o FSTYPE -T "$LOCAL_ROOT")
if [ "$fstype" = tmpfs ]; then
    log "$LOCAL_ROOT is tmpfs on $(hostname): refusing (it would count as memory)"
    exit 1
fi
# Leftovers of this user's jobs that died without cleaning up. squeue says
# "Invalid job id" for a job Slurm no longer knows; on any other error the
# directory is kept.
for d in "$LOCAL_ROOT"/*/; do
    [ -d "$d" ] || continue
    id=$(basename "$d")
    [[ $id =~ ^[0-9]+$ ]] && [ "$id" != "$JOB" ] || continue
    out=$(squeue -h -j "$id" -o %i 2>&1); rc=$?
    if [[ $out == *"Invalid job id"* ]] || { [ $rc = 0 ] && [ -z "$out" ]; }; then
        log "deleting stale $d"
        rm -rf "$d"
    fi
done
free=$(df -P -BG "$LOCAL_ROOT" | awk 'NR == 2 {print $4 + 0}')
if [ "$free" -lt "$LOCAL_MIN_FREE_GB" ]; then
    log "only ${free} GB free in $LOCAL_ROOT on $(hostname) (need $LOCAL_MIN_FREE_GB)"
    exit 1
fi
rm -rf "$W"
mkdir -m 700 "$W" || exit 1
if [ "$SUITE" != agentic ]; then
    mkdir "$GEM5_RESOURCE_DIR" || exit 1
    for f in arm64-linux-kernel-6.8.12-1.0.0 arm64-bootloader-foundation-2.0.0; do
        ln -s "$SPEC_CKPTS/restore_resources/$f" "$GEM5_RESOURCE_DIR/$f" || exit 1
    done
fi
rm -rf "$FINAL.partial"

{
    echo "key $KEY"
    echo "job $JOB"
    echo "node $(hostname)"
    echo "start $(date -Is)"
    echo "mem_mb ${SLURM_MEM_PER_NODE:-?}"
    echo "time_limit $(squeue -h -j "$JOB" -o %l 2>/dev/null)"
    echo "checkpoint $CPTDIR"
    echo "workdir $W"
} > "$W/slurm.info"
log "$KEY on $(hostname) in $W"

# --- gem5 -------------------------------------------------------------
TIMED_OUT=0 GPID=""
on_usr1() {
    TIMED_OUT=1
    log "time limit near: stopping gem5"
    [ -n "$GPID" ] && kill -TERM "$GPID" 2>/dev/null
}
trap on_usr1 USR1

PC_TRACE_G5=()
if [ "$PC_TRACE" = 1 ]; then
    . run_scripts/tasktrace/pc-trace-lib.sh
    PY=$PY pc_trace_start "$W" "$VMLINUX" || { log "PC trace setup failed"; exit 1; }
fi
"$GEM5" "${G5OPTS[@]}" "${PC_TRACE_G5[@]}" "${CONFIG[@]}" "${WINDOW[@]}" \
    > "$W/run.log" 2>&1 &
GPID=$!
# Peak memory: VmHWM is a high-water mark, so sampling it every 10 s loses
# at most the growth of gem5's last 10 s. Sleep in the background so the
# USR1 trap runs at once.
PEAK=0
while kill -0 "$GPID" 2>/dev/null; do
    hwm=$(awk '/^VmHWM:/ {print int($2 / 1024)}' "/proc/$GPID/status" 2>/dev/null)
    [ -n "$hwm" ] && [ "$hwm" -gt "$PEAK" ] && PEAK=$hwm
    sleep 10 & wait $!
done
wait "$GPID"; STATUS=$?
GPID=""
if [ "$PC_TRACE" = 1 ]; then
    pc_trace_finish >> "$W/run.log" 2>&1 || log "PC trace reducer failed"
fi
log "gem5 exited with $STATUS, peak ${PEAK} MB"

# --- Check, compress, analyse ------------------------------------------
NEED=$((DET / IVL)) BLOCKS=0
[ -f "$W/intervals.csv" ] && BLOCKS=$(($(wc -l < "$W/intervals.csv") - 1))
if [ $TIMED_OUT = 1 ]; then
    echo "time limit: $BLOCKS of $NEED blocks" > "$W/failed"
elif [ "$BLOCKS" -lt "$NEED" ]; then
    echo "$BLOCKS of $NEED blocks (gem5 exit $STATUS)" > "$W/failed"
else
    if [ "$COMPRESS_STATS" = 1 ] && [ -f "$W/stats.txt" ]; then
        "$PY" analysis_scripts/tasktrace/stats_table.py "$W/stats.txt" \
            >> "$W/analysis.log" 2>&1 || log "stats compression failed"
    fi
    for t in trace_analysis trace_view window_view; do
        "$PY" analysis_scripts/tasktrace/$t.py "$W" >> "$W/analysis.log" 2>&1 \
            || echo "$t failed" >> "$W/failed"
    done
    [ -f "$W/failed" ] || touch "$W/done"
fi
STATE=done
[ -f "$W/failed" ] && STATE="failed: $(head -1 "$W/failed")"
log "$STATE"

# Speed for the next time limit: minutes per billion instructions over
# what was simulated (settle + warm-up + the blocks dumped; a run stopped
# before its first block counts as half its warm-up, which overstates the
# rate, so the next limit errs long).
DONE=$((SETTLE + WARM + BLOCKS * IVL))
[ "$BLOCKS" = 0 ] && DONE=$(((SETTLE + WARM) / 2))
[ "$DONE" -gt 0 ] || DONE=1
RATE=$(awk -v s="$SECONDS" -v n="$DONE" 'BEGIN {printf "%.2f", s / 60 / (n / 1e9)}')
REC_STATE=done
[ $TIMED_OUT = 1 ] && REC_STATE=timeout
[ -f "$W/failed" ] && [ $TIMED_OUT = 0 ] && REC_STATE=failed
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$KEY" "$PEAK" "$RATE" \
    "$(date +%F)" "$JOB" "$(hostname)" "$(basename "$BASE")" "$REC_STATE" \
    > "$W/cluster.rec"
echo "end $(date -Is)" >> "$W/slurm.info"

# --- Copy out ----------------------------------------------------------
rm -rf "$W/resources"
listing() { (cd "$1" && find . -type f -printf '%P %s\n' | sort); }
mkdir -p "$FINAL.partial"
if cp -a "$W/." "$FINAL.partial/" &&
   [ "$(listing "$W")" = "$(listing "$FINAL.partial")" ]; then
    rm -rf "$FINAL"
    mv "$FINAL.partial" "$FINAL"
    rm -rf "$W"
    log "copied to $FINAL"
else
    log "copy to $FINAL failed: the run is still in $W on $(hostname)"
    exit 1
fi
[ "$STATE" = done ]
