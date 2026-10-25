#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab round 2): interleaved timing of the configurations of gen_configs.sh. Repetitions outer,
# configurations inner, so drift hits every configuration alike. Each run re-reads 4 evenly spaced card stacks and 4 old stacks, 3 frames
# each (24 frames, two measure_crop calls per frame); the per-call ms come from MAGPIE_ES_LOG into the JSON that cfg_tables.py --timing reads.
# Run it on a quiet machine, one process at a time. usage: MAGPIE_DATA=<data root> time_cfgs.sh OUT_DIR [REPS=3]
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
out=$1
reps=${2:-3}
here=$(cd "$(dirname "$0")" && pwd)
mapfile -t names < <(bash "$here/gen_configs.sh" | cut -d'|' -f1)
for r in $(seq 1 "$reps"); do
    for n in "${names[@]}"; do
        for k in card old; do
            bash "$here/cfg_one.sh" "$n" "$k" "$out/rep$r" --sample 4 --fps 3 > /dev/null 2>&1 || echo "timing run failed: rep$r $n $k" >&2
        done
    done
    echo "rep $r done $(date +%T)"
done
