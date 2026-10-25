#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): score the clean old u_geo stacks under one arm. usage: run_old.sh <A|B> OUT_DIR
arm=$1
out=$2
here=$(cd "$(dirname "$0")" && pwd)
data=/home/yaro/personal-repos/r52-viewer/magpie-data
geo=$data/eagle-pushpull/ugeo.json
pick=$(bash "$here/run.sh" "$arm" analysis-scripts/boxedges_ab/pick_clean.py "$geo")
exec bash "$here/run.sh" "$arm" analysis-scripts/stackfalloff/score_stacks.py --geo "$geo" \
    --set H=$data/pairs-hiiso-state4/picks.csv --set C=$data/pairs-card1017-state/picks.csv \
    --root H=/home/yaro/r52-raws/shoots/2026-October-14-highiso \
    --root C=/home/yaro/r52-raws/shoots/2026-October-16-card/100EOSR5 --root C=/home/yaro/r52-raws/shoots/2026-October-16-card/101EOSR5 \
    --out "$out" --pick "$pick"
