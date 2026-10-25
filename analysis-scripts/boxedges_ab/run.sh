#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): run a python script under one arm of the Box Edges A/B.
# usage: run.sh <A|B|MAIN> script.py args...
#   A     the spike build with MAGPIE_ES_LEGACY_OFFSET0=1 (offset-0 tiles, pre-a93b1e7)
#   B     the spike build, default (16 pooled grids, current behaviour)
#   MAIN  the main sharplib build (bit-identity reference)
arm=$1
shift
# needs MAGPIE_DATA (the data root holding agent-env.sh); MAGPIE_SPIKE_BUILD = the spike sharplib build (default $MAGPIE_DATA/sparrow-boxedges-ab/build)
: "${MAGPIE_DATA:?set MAGPIE_DATA (the data root with agent-env.sh)}"
source "$MAGPIE_DATA/agent-env.sh"
build=${MAGPIE_SPIKE_BUILD:-$MAGPIE_DATA/sparrow-boxedges-ab/build}
here=$(cd "$(dirname "$0")/../.." && pwd)
cd "$here" || exit 1
case $arm in
A)
    export MAGPIE_SHARPLIB=$build
    export MAGPIE_ES_LEGACY_OFFSET0=1
    ;;
B)
    export MAGPIE_SHARPLIB=$build
    unset MAGPIE_ES_LEGACY_OFFSET0
    ;;
MAIN)
    unset MAGPIE_ES_LEGACY_OFFSET0
    ;;
*)
    echo "arm must be A, B or MAIN" >&2
    exit 2
    ;;
esac
exec taskset -c 0-3 "$MAGPIE_PY" "$@"
