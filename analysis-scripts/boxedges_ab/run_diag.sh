#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): the AF-box Box Edges columns of every diag frame (explicit paths from the folder, a missing
# folder or an empty list is an error) under one arm. usage: run_diag.sh <A|B> OUT.json
arm=$1
out=$2
here=$(cd "$(dirname "$0")" && pwd)
d=/home/yaro/r52-raws/testsets/diag-2026-10
files=$(ls "$d"/*.CR3)
[ -n "$files" ] || { echo "no diag frames in $d" >&2; exit 1; }
# shellcheck disable=SC2086
exec bash "$here/run.sh" "$arm" analysis-scripts/boxedges_ab/probe_box.py $files --json "$out"
