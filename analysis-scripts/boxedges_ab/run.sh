#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): run a python script under one arm of the Box Edges A/B.
# usage: run.sh <A|B|MAIN> script.py args...
#   A     the spike build with MAGPIE_ES_LEGACY_OFFSET0=1 (offset-0 tiles, pre-a93b1e7)
#   B     the spike build, default (16 pooled grids, current behaviour)
#   MAIN  the main sharplib build (bit-identity reference)
arm=$1
shift
source /home/yaro/personal-repos/r52-viewer/magpie-data/agent-env.sh
here=$(cd "$(dirname "$0")/../.." && pwd)
cd "$here" || exit 1
case $arm in
A)
    export MAGPIE_SHARPLIB=/home/yaro/personal-repos/r52-viewer/magpie-data/sparrow-boxedges-ab/build
    export MAGPIE_ES_LEGACY_OFFSET0=1
    ;;
B)
    export MAGPIE_SHARPLIB=/home/yaro/personal-repos/r52-viewer/magpie-data/sparrow-boxedges-ab/build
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
