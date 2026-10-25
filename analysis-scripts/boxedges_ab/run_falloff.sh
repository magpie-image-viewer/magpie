#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): the briefed falloff_card.py stage per arm. usage: run_falloff.sh
here=$(cd "$(dirname "$0")" && pwd)
p=/home/yaro/personal-repos/r52-viewer/magpie-data/sparrow-boxedges-ab
s=/home/yaro/personal-repos/r52-viewer/magpie-data/sparrow-stackcard/stacks.csv
bash "$here/run.sh" A analysis-scripts/stackcard/falloff_card.py --scores $p/card_A/scores --stacks $s --out $p/falloff_A > $p/falloff_A.log 2>&1
echo A $?
bash "$here/run.sh" B analysis-scripts/stackcard/falloff_card.py --scores $p/card_B/scores --stacks $s --out $p/falloff_B > $p/falloff_B.log 2>&1
echo B $?
