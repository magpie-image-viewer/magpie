#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab round 2): run every configuration of gen_configs.sh (or the names given) on the card and
# the old stacks, card and old in parallel (two processes), cached per configuration (a .done_<kind> marker; cfg_run.py skips stack files
# that exist). usage: MAGPIE_DATA=<data root> run_cfgs.sh OUT_ROOT [NAME ...]
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
outroot=$1
shift
here=$(cd "$(dirname "$0")" && pwd)
names=("$@")
[ ${#names[@]} -gt 0 ] || mapfile -t names < <(bash "$here/gen_configs.sh" | cut -d'|' -f1)
mkdir -p "$outroot"
for n in "${names[@]}"; do
    mkdir -p "$outroot/$n"
    pids=()
    for k in card old; do
        [ -f "$outroot/$n/.done_$k" ] && continue
        (bash "$here/cfg_one.sh" "$n" "$k" "$outroot" > "$outroot/$n/$k.out" 2>&1 && touch "$outroot/$n/.done_$k") &
        pids+=($!)
    done
    for p in "${pids[@]}"; do wait "$p"; done
    echo "$n done $(date +%T)"
done
