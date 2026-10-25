#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): score the clean old u_geo stacks under one arm. usage: run_old.sh <A|B> OUT_DIR
# Needs MAGPIE_DATA, MAGPIE_ROOTS_H and MAGPIE_ROOTS_C from agent-env.sh, sourced by the caller.
arm=$1
out=$2
here=$(cd "$(dirname "$0")" && pwd)
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
data=$MAGPIE_DATA
: "${MAGPIE_ROOTS_H:?source agent-env.sh}"
geo=$data/eagle-pushpull/ugeo.json
pick=$(bash "$here/run.sh" "$arm" analysis-scripts/boxedges_ab/pick_clean.py "$geo")
exec bash "$here/run.sh" "$arm" analysis-scripts/stackfalloff/score_stacks.py --geo "$geo" \
    --set H=$data/pairs-hiiso-state4/picks.csv --set C=$data/pairs-card1017-state/picks.csv \
    $MAGPIE_ROOTS_H $MAGPIE_ROOTS_C \
    --out "$out" --pick "$pick"
