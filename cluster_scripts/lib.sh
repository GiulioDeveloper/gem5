# Shared by the cluster sweep scripts; sourced from the repository root.
#   load_conf        read and check cluster_scripts/cluster.conf
#   clean_env        drop the login shell's conda and ~/local settings
#   list_runs        "suite name cpt" for every checkpoint, per CPTS/ONLY
#   cpt_dir          checkpoint directory of a run
#   mem_mb, time_min Slurm request of a run, from MEM_PEAKS
# Run keys are "<suite>/<name>@<cpt>": agentic cpt.<i> -> <i>, SPEC
# <inv>/cpt.<bench>.<inv>.<sp> -> <inv>.<sp>.

export LC_ALL=C   # checkpoint order (CPTS=first) as `ls` sorts it in C

load_conf() {
    REPO=$(pwd)
    CLUSTER_CONF=${CLUSTER_CONF:-$REPO/cluster_scripts/cluster.conf}
    if [ ! -f "$CLUSTER_CONF" ]; then
        echo "no $CLUSTER_CONF: copy cluster_scripts/cluster.conf.example" \
             "and fill it in" >&2
        return 1
    fi
    # shellcheck disable=SC1090
    . "$CLUSTER_CONF"
    local v
    for v in RUN_USER USER_ROOT LOCAL_ROOT MEM_PEAKS SWEEP_ROOT \
             AGENTIC_CKPTS SPEC_CKPTS PARTITION TIME_AGENTIC TIME_SPEC \
             DEFAULT_MEM_GB PY GEM5; do
        if [ -z "${!v:-}" ]; then
            echo "$CLUSTER_CONF: $v is not set" >&2
            return 1
        fi
    done
    MEM_MARGIN=${MEM_MARGIN:-1.5}
    MEM_EXTRA_MB=${MEM_EXTRA_MB:-1024}
    TIME_MARGIN=${TIME_MARGIN:-1.5}
    TIME_MIN=${TIME_MIN:-60}
    LOCAL_MIN_FREE_GB=${LOCAL_MIN_FREE_GB:-50}
    PARTITION_MAX_MIN=${PARTITION_MAX_MIN:-1440}
    PARTITION_LONG=${PARTITION_LONG:-$PARTITION}
    export REPO RUN_USER USER_ROOT LOCAL_ROOT MEM_PEAKS SWEEP_ROOT \
        AGENTIC_CKPTS SPEC_CKPTS PARTITION TIME_AGENTIC TIME_SPEC \
        DEFAULT_MEM_GB PY PY_PLOT GEM5 MEM_MARGIN MEM_EXTRA_MB TIME_MARGIN \
        TIME_MIN LOCAL_MIN_FREE_GB PARTITION_MAX_MIN PARTITION_LONG
}

# The login shell's settings leak into jobs (sbatch copies the submitting
# environment): a conda Python would be picked up, and ~/local headers and
# libraries could be mixed into gem5's. Jobs run with the system tools only.
clean_env() {
    export PATH=/usr/local/bin:/usr/bin:/bin
    unset C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH LD_LIBRARY_PATH \
        PYTHONHOME PYTHONPATH CONDA_PREFIX CONDA_DEFAULT_ENV CONDA_SHLVL \
        CONDA_EXE CONDA_PYTHON_EXE
}

# Checkpoint ids of one task, in `ls` order.
cpt_ids() {
    local suite=$1 name=$2 c b
    if [ "$suite" = agentic ]; then
        for c in "$AGENTIC_CKPTS/checkpoints/agentic-$name"/cpt.*; do
            [ -d "$c" ] && echo "${c##*/cpt.}"
        done
    else
        for c in "$SPEC_CKPTS/ckpts/$name"/*/cpt.*; do
            [ -d "$c" ] || continue
            b=${c##*/cpt.$name.}     # <inv>.<sp>
            echo "$b"
        done
    fi
}

cpt_dir() {
    local suite=$1 name=$2 cpt=$3
    if [ "$suite" = agentic ]; then
        echo "$AGENTIC_CKPTS/checkpoints/agentic-$name/cpt.$cpt"
    else
        echo "$SPEC_CKPTS/ckpts/$name/${cpt%%.*}/cpt.$name.$cpt"
    fi
}

# Every run of the sweep: "suite name cpt" lines. CPTS is all, first, or
# a list of checkpoint ids; ONLY limits to names, or to name@cpt.
list_runs() {
    local d suite name ids id o keep
    {
        for d in "$SPEC_CKPTS"/ckpts/*/; do
            echo "spec $(basename "$d")"
        done
        for d in "$AGENTIC_CKPTS"/checkpoints/agentic-*/; do
            name=$(basename "$d"); echo "agentic ${name#agentic-}"
        done
    } | while read -r suite name; do
        ids=$(cpt_ids "$suite" "$name")
        case ${CPTS:-all} in
            all) ;;
            first) ids=$(echo "$ids" | head -1) ;;
            *) ids=$(for id in $ids; do
                         for o in $CPTS; do [ "$id" = "$o" ] && echo "$id"; done
                     done) ;;
        esac
        for id in $ids; do
            if [ -n "${ONLY:-}" ]; then
                keep=0
                for o in $ONLY; do
                    [ "$o" = "$name" ] || [ "$o" = "$name@$id" ] && keep=1
                done
                [ $keep = 1 ] || continue
            fi
            echo "$suite $name $id"
        done
    done
}

# Memory request (MB) and time limit (minutes) of a run, from MEM_PEAKS
# (cluster_scripts/update_mem_peaks.py). Memory: the run's measured peak,
# else the largest of its task's other checkpoints, times MEM_MARGIN plus
# MEM_EXTRA_MB, in whole GB; DEFAULT_MEM_GB when the task was never
# measured. Time: minutes per billion simulated instructions (the largest
# measured, the same fallback) times the run's instructions, times
# TIME_MARGIN, at least TIME_MIN; TIME_AGENTIC / TIME_SPEC when never
# measured.
#   mem_mb SUITE NAME CPT;  time_min SUITE NAME CPT INSTS
peaks_lookup() {   # col SUITE NAME CPT -> exact value, else task max, else ""
    [ -f "$MEM_PEAKS" ] || return 0
    awk -F'\t' -v col="$1" -v key="$2/$3@$4" -v task="$2/$3@" '
        /^#/ || $1 == "key" {next}
        $1 == key && $col + 0 > 0 {exact = $col}   # 0: not measured
        index($1, task) == 1 && $col + 0 > best {best = $col + 0}
        END {if (exact != "") print exact; else if (best > 0) print best}
    ' "$MEM_PEAKS"
}

mem_mb() {
    local peak
    peak=$(peaks_lookup 2 "$1" "$2" "$3")
    if [ -z "$peak" ]; then
        echo $((DEFAULT_MEM_GB * 1024))
        return
    fi
    awk -v p="$peak" -v m="$MEM_MARGIN" -v e="$MEM_EXTRA_MB" \
        'BEGIN {mb = p * m + e; gb = int(mb / 1024); if (gb * 1024 < mb) gb++;
                print gb * 1024}'
}

time_min() {
    local rate def
    rate=$(peaks_lookup 3 "$1" "$2" "$3")
    if [ -z "$rate" ]; then
        if [ "$1" = agentic ]; then def=$TIME_AGENTIC; else def=$TIME_SPEC; fi
        echo "$def"
        return
    fi
    awk -v r="$rate" -v n="$4" -v m="$TIME_MARGIN" -v lo="$TIME_MIN" \
        'BEGIN {t = int(r * n / 1e9 * m) + 1; if (t < lo) t = lo; print t}'
}
