#!/bin/bash
# Upgrade gem5 checkpoints without touching the originals: build a mirror
# of SRC at DST in which every file and directory is a symlink to the
# original, except each checkpoint's m5.cpt, which is copied and then
# upgraded with util/cpt_upgrader.py. The large files (*.pmem, disk
# images) are shared, so the mirror takes almost no space.
#
# usage: util/cpt-upgrade-shadow.sh SRC DST
#   SRC   a checkpoint tree (any depth; a checkpoint is a directory holding
#         m5.cpt)
#   DST   the mirror to build; must not exist yet
#   env PY=python3   interpreter for cpt_upgrader.py
#       UPG=<path>   cpt_upgrader.py to use (default: the one next to
#                    this script)
#
# Rerunning on an existing DST is refused: delete it first. The
# upgrader's own .bak copies are not made (-N): SRC is the backup.
set -euo pipefail
SRC=$(realpath "$1")
DST=$2
PY=${PY:-python3}
UPG=${UPG:-$(realpath "$(dirname "$0")/cpt_upgrader.py")}
[ -d "$SRC" ] || { echo "no such directory: $SRC" >&2; exit 1; }
[ -e "$DST" ] && { echo "$DST exists; delete it first" >&2; exit 1; }
mkdir -p "$DST"
DST=$(realpath "$DST")

# mirror DIR: recreate DIR under DST. Directories on the path to a
# checkpoint are real directories; everything else is a symlink.
mirror() {
    local rel=$1 src=$SRC/$1 dst=$DST/$1 e name
    mkdir -p "$dst"
    for e in "$src"/* "$src"/.[!.]*; do
        [ -e "$e" ] || [ -L "$e" ] || continue
        name=$(basename "$e")
        if [ -d "$e" ] && [ ! -L "$e" ] && \
           find "$e" -name m5.cpt -print -quit | grep -q .; then
            mirror "${rel:+$rel/}$name"
        elif [ "$name" = m5.cpt ]; then
            cp -p "$e" "$dst/m5.cpt"
        else
            ln -s "$e" "$dst/$name"
        fi
    done
}
mirror ""

n=$(find "$DST" -name m5.cpt -type f | wc -l)
echo "mirrored $n checkpoints from $SRC into $DST; upgrading"
"$PY" "$UPG" -r -N "$DST"
echo "done: $n checkpoints upgraded in $DST"
