#!/bin/bash
# Submit a detailed-window sweep to Slurm: one job per checkpoint
# (run_one.sbatch), each with its own --mem and --time, then a summary job
# that waits for all of them (summarize.sbatch). The cluster counterpart of
# run_scripts/tasktrace/sweep.sh, with the same settings and output layout,
# except that a run is one checkpoint: BASE/<suite>/<name>@<cpt>/.
# Run it on the login node, from anywhere; it only submits.
#
# usage: cluster_scripts/submit_sweep.sh [--dry-run] [BASE]
#   BASE       output folder (default $SWEEP_ROOT/<timestamp>). An existing
#              cluster sweep resumes: runs marked `done` are skipped, the
#              others are submitted again; its settings must match.
#   --dry-run  print the runs with their memory and time, the sbatch
#              command and gem5 command line of the first agentic and SPEC
#              run, and submit nothing
#   env SETTLE=1 WARM=20000000 IVL=200000
#       SPEC_DET=200000000 AGENTIC_DET=400000000
#       CPTS=all            all | first | "0 2" (checkpoint ids; SPEC ids
#                           are <inv>.<simpoint>)
#       ONLY="jq-2598 gin-2121@2 721.gcc_r"   limit to these
#       EXTRA="--disable-fdp"   flags for every run (virt_run.py/fs_run.py)
#       BASELINE=<sweep>    also compare with this sweep at the end
#       COMPRESS_STATS=1    stats.txt -> stats.tsv.zst in each run (on by
#                           default here, unlike sweep.sh; 0 keeps stats.txt)
#       PC_TRACE=1          also record each run's pc_trace.zst
# Site settings (paths, partition, defaults): cluster_scripts/cluster.conf.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
DRY=0
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
. cluster_scripts/lib.sh
load_conf || exit 1

BASE=$(realpath -m "${1:-$SWEEP_ROOT/$(date +%Y%m%d-%H%M%S)}")
SETTLE=${SETTLE:-1} WARM=${WARM:-20000000} IVL=${IVL:-200000}
SPEC_DET=${SPEC_DET:-200000000} AGENTIC_DET=${AGENTIC_DET:-400000000}
EXTRA=${EXTRA:-} COMPRESS_STATS=${COMPRESS_STATS:-1} PC_TRACE=${PC_TRACE:-0}
CPTS=${CPTS:-all} ONLY=${ONLY:-} BASELINE=${BASELINE:-}
export CPTS ONLY

die() { echo "$*" >&2; exit 1; }
[ -x "$GEM5" ] || die "no gem5 binary $GEM5 (build it on the cluster first)"
[ -d "$AGENTIC_CKPTS/checkpoints" ] || die "no $AGENTIC_CKPTS/checkpoints"
[ -d "$SPEC_CKPTS/ckpts" ] || die "no $SPEC_CKPTS/ckpts"
[ $DRY = 1 ] || command -v sbatch > /dev/null || die "no sbatch here"
[ -z "$BASELINE" ] || [ -f "$BASELINE/sweep.conf" ] || die "no sweep $BASELINE"

# The settings every job reads. A resumed sweep must have the same.
ENV_TEXT=$(printf 'SETTLE=%q\nWARM=%q\nIVL=%q\nSPEC_DET=%q\nAGENTIC_DET=%q\nEXTRA=%q\nCOMPRESS_STATS=%q\nPC_TRACE=%q\nBASELINE=%q\n' \
    "$SETTLE" "$WARM" "$IVL" "$SPEC_DET" "$AGENTIC_DET" "$EXTRA" \
    "$COMPRESS_STATS" "$PC_TRACE" "$BASELINE")
RESUME=0
if [ -e "$BASE" ]; then
    [ -f "$BASE/sweep.env" ] || die "$BASE exists and is not a cluster sweep"
    if [ "$(cat "$BASE/sweep.env")" != "$ENV_TEXT" ]; then
        echo "$BASE was submitted with other settings:" >&2
        diff <(cat "$BASE/sweep.env") <(echo "$ENV_TEXT") >&2
        exit 1
    fi
    RESUME=1
fi

to_min() {   # minutes, or [D-]HH:MM:SS -> minutes
    case $1 in
        *:*) awk -v t="$1" 'BEGIN {d = 0; if (split(t, a, "-") == 2) {d = a[1]; t = a[2]}
                 n = split(t, b, ":"); m = (n == 3) ? b[1] * 60 + b[2] : b[1];
                 print d * 1440 + m}' ;;
        *) echo "$1" ;;
    esac
}

# Bring the measurements of earlier sweeps in before sizing the jobs.
if [ $DRY = 0 ]; then
    prev=()
    for d in "$SWEEP_ROOT"/*/; do [ -f "$d/sweep.env" ] && prev+=("$d"); done
    [ ${#prev[@]} -gt 0 ] && "$PY" cluster_scripts/update_mem_peaks.py "${prev[@]}"
fi

mapfile -t ALL < <(list_runs)
[ ${#ALL[@]} -gt 0 ] || die "no checkpoints match CPTS=$CPTS ONLY=$ONLY"
TODO=()
for r in "${ALL[@]}"; do
    read -r suite name cpt <<< "$r"
    [ -e "$BASE/$suite/$name@$cpt/done" ] || TODO+=("$r")
done
echo "$((${#ALL[@]} - ${#TODO[@]})) of ${#ALL[@]} runs already done in $BASE"
[ ${#TODO[@]} -gt 0 ] || { echo "nothing to submit"; exit 0; }

CPUS=1
[ "$PC_TRACE" = 1 ] && CPUS=2   # gem5 and the PC trace reducer
sbatch_cmd() {   # suite name cpt mem_mb time partition
    echo sbatch --parsable -J "$RUN_USER:$2@$3" -p "$6" \
        -c "$CPUS" --mem="${4}M" --time="$5" --signal=B:USR1@600 \
        -D "$REPO" -o "$BASE/slurm/%j-$1-$2@$3.out" \
        cluster_scripts/run_one.sbatch "$BASE" "$1" "$2" "$3"
}

if [ $DRY = 1 ]; then
    printf '%-40s %8s %10s  %s\n' run mem_GB time partition
fi
PLAN=()
for r in "${TODO[@]}"; do
    read -r suite name cpt <<< "$r"
    if [ "$suite" = agentic ]; then det=$AGENTIC_DET; else det=$SPEC_DET; fi
    insts=$((SETTLE + WARM + det))
    mem=$(mem_mb "$suite" "$name" "$cpt")
    t=$(time_min "$suite" "$name" "$cpt" "$insts")
    part=$PARTITION   # runs longer than its limit go to the long partition
    [ "$(to_min "$t")" -gt "$PARTITION_MAX_MIN" ] && part=$PARTITION_LONG
    PLAN+=("$suite $name $cpt $mem $t $insts $part")
    [ $DRY = 1 ] && printf '%-40s %8s %10s  %s\n' "$suite/$name@$cpt" $((mem / 1024)) "$t" "$part"
done

if [ $DRY = 1 ]; then
    echo
    echo "${#TODO[@]} runs to submit, then the summary job."
    if [ $RESUME = 0 ]; then   # run_one --print reads the settings file
        tmp=$(mktemp -d); echo "$ENV_TEXT" > "$tmp/sweep.env"; pbase=$tmp
    else
        pbase=$BASE
    fi
    for s in agentic spec; do
        for p in "${PLAN[@]}"; do
            read -r suite name cpt mem t _ part <<< "$p"
            [ "$suite" = "$s" ] || continue
            echo; echo "first $s run:"
            sbatch_cmd "$suite" "$name" "$cpt" "$mem" "$t" "$part"
            bash cluster_scripts/run_one.sbatch --print "$pbase" "$suite" "$name" "$cpt"
            break
        done
    done
    [ $RESUME = 0 ] && rm -rf "$tmp"
    exit 0
fi

mkdir -p "$BASE/slurm"
if [ $RESUME = 0 ]; then
    echo "$ENV_TEXT" > "$BASE/sweep.env"
    printf 'key\tjob\tsubmitted\tmem_mb\ttime_min\tinsts\n' > "$BASE/jobs.tsv"
    cat > "$BASE/sweep.conf" <<EOF
started $(date -Is)
commit $(git rev-parse --short HEAD)$(git diff --quiet HEAD || echo -dirty)
SETTLE=$SETTLE WARM=$WARM IVL=$IVL SPEC_DET=$SPEC_DET AGENTIC_DET=$AGENTIC_DET
extra $EXTRA
compress_stats $COMPRESS_STATS
pc_trace $PC_TRACE
runs ${#ALL[@]}
cluster_run_user $RUN_USER
cluster_cpts $CPTS
cluster_only $ONLY
cluster_agentic_ckpts $AGENTIC_CKPTS
cluster_spec_ckpts $SPEC_CKPTS
cluster_gem5 $GEM5 $(stat -c '%s bytes, modified %y' "$GEM5")
EOF
else
    echo "resumed $(date -Is) with ${#TODO[@]} runs" >> "$BASE/sweep.conf"
fi

IDS=()
for p in "${PLAN[@]}"; do
    read -r suite name cpt mem t insts part <<< "$p"
    if ! id=$($(sbatch_cmd "$suite" "$name" "$cpt" "$mem" "$t" "$part")); then
        echo "sbatch failed for $suite/$name@$cpt; stopping (submitted ${#IDS[@]})" >&2
        break
    fi
    IDS+=("$id")
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$suite/$name@$cpt" "$id" "$(date -Is)" \
        "$mem" "$(to_min "$t")" "$insts" >> "$BASE/jobs.tsv"
done
echo "submitted ${#IDS[@]} runs into $BASE"
[ ${#IDS[@]} -gt 0 ] || exit 1

dep=$(IFS=:; echo "${IDS[*]}")
sid=$(sbatch --parsable -J "$RUN_USER:summary" -p "$PARTITION" -c 1 \
    --mem=32G --time=06:00:00 --dependency="afterany:$dep" \
    -D "$REPO" -o "$BASE/slurm/%j-summary.out" \
    cluster_scripts/summarize.sbatch "$BASE") || die "summary job not submitted"
printf 'summary\t%s\t%s\t\t\t\n' "$sid" "$(date -Is)" >> "$BASE/jobs.tsv"
echo "summary job $sid runs when they have all ended"
echo "watch: squeue -u $USER; ls $BASE/*/*/done | wc -l"
