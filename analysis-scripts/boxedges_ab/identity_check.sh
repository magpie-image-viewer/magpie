#!/bin/bash
# THROWAWAY spike helper: bit-identity of the spike build (default) against the main sharplib build on five diag frames, plus the
# legacy-switch output for the same frames. usage: identity_check.sh OUT_DIR
# Needs MAGPIE_DATA and MAGPIE_RAWS from agent-env.sh, sourced by the caller.
out=$1
mkdir -p "$out"
d=${MAGPIE_RAWS:?set MAGPIE_RAWS}/testsets/diag-2026-10
frames="$d/R52_0004.CR3 $d/R52_0031.CR3 $d/R52_0608.CR3 $d/R52_1262.CR3 $d/R52_2193.CR3"
here=$(cd "$(dirname "$0")" && pwd)
for arm in MAIN B A; do
    # shellcheck disable=SC2086
    bash "$here/run.sh" $arm analysis-scripts/boxedges_ab/probe_box.py $frames --json "$out/id_$arm.json" > /dev/null
done
if cmp "$out/id_MAIN.json" "$out/id_B.json"; then echo "IDENTICAL: spike default == main build on 5 frames"; else echo "DIFFERENT"; fi
if cmp -s "$out/id_B.json" "$out/id_A.json"; then echo "A == B (switch moved nothing)"; else echo "A != B (switch acts)"; fi
