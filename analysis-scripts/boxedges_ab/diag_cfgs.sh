#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab round 2): the diag frames' AF-box columns under every configuration (cfg_one.sh ... diag).
# usage: MAGPIE_DATA=<data root> MAGPIE_RAWS=<raws root> diag_cfgs.sh OUT_ROOT
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
out=$1
here=$(cd "$(dirname "$0")" && pwd)
mapfile -t names < <(bash "$here/gen_configs.sh" | cut -d'|' -f1)
for n in "${names[@]}"; do
    mkdir -p "$out/$n"
    bash "$here/cfg_one.sh" "$n" diag "$out" > "$out/$n/diag.out" 2>&1 || echo "diag failed: $n" >&2
done
echo diag done
