#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab round 2): run cfg_run.py for one configuration of gen_configs.sh.
# usage: MAGPIE_DATA=<data root> cfg_one.sh NAME card|old|diag OUT_ROOT [cfg_run.py args, e.g. --sample 10]
# Reads MAGPIE_DATA (agent-env.sh, MAGPIE_ROOTS_H / _C, the template score files of round 1 in $MAGPIE_SPIKE/{card,old}_B/scores);
# MAGPIE_SPIKE defaults to $MAGPIE_DATA/sparrow-boxedges-ab, MAGPIE_SPIKE_BUILD to $MAGPIE_SPIKE/build (the sharplib spike build).
name=$1
kind=$2
outroot=$3
shift 3
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
source "$MAGPIE_DATA/agent-env.sh"
spike=${MAGPIE_SPIKE:-$MAGPIE_DATA/sparrow-boxedges-ab}
here=$(cd "$(dirname "$0")" && pwd)
line=$(bash "$here/gen_configs.sh" | grep "^$name|")
[ -n "$line" ] || { echo "unknown configuration $name" >&2; exit 2; }
settings=${line#*|}
export MAGPIE_SHARPLIB=${MAGPIE_SPIKE_BUILD:-$spike/build}
mkdir -p "$outroot/$name"
export MAGPIE_ES_LOG=$outroot/$name/$kind.log
cd "$here/../.." || exit 1
if [ "$kind" = diag ]; then
    # the AF-box columns of every diag frame (explicit paths; a missing folder or an empty list is an error), checks only
    d=${MAGPIE_RAWS:?set MAGPIE_RAWS}/testsets/diag-2026-10
    files=$(ls "$d"/*.CR3) || exit 1
    [ -n "$files" ] || { echo "no diag frames in $d" >&2; exit 1; }
    # shellcheck disable=SC2086
    exec env $settings taskset -c 0-3 "$MAGPIE_PY" analysis-scripts/boxedges_ab/probe_box.py $files --json "$outroot/$name/diag.json"
fi
if [ "$kind" = card ]; then
    # shellcheck disable=SC2086
    exec env $settings taskset -c 0-3 "$MAGPIE_PY" analysis-scripts/boxedges_ab/cfg_run.py --kind card \
        --template "$spike/card_B/scores" --out "$outroot/$name/card/scores" "$@"
fi
geo=$MAGPIE_DATA/eagle-pushpull/ugeo.json
# shellcheck disable=SC2086
exec env $settings taskset -c 0-3 "$MAGPIE_PY" analysis-scripts/boxedges_ab/cfg_run.py --kind old \
    --template "$spike/old_B/scores" --out "$outroot/$name/old/scores" --geo "$geo" \
    --set H="$MAGPIE_DATA/pairs-hiiso-state4/picks.csv" --set C="$MAGPIE_DATA/pairs-card1017-state/picks.csv" \
    $MAGPIE_ROOTS_H $MAGPIE_ROOTS_C "$@"
