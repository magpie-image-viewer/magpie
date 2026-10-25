#!/bin/bash
# THROWAWAY: run one eye_algos script with the agent env on cores 0-3: run.sh <script path> <args...>
export MAGPIE_RAWS=/home/yaro/r52-raws
export MAGPIE_CANON_CRXFAST=/home/yaro/personal-repos/r52-viewer/crxfast/build
export MAGPIE_SHARPLIB=/home/yaro/personal-repos/r52-viewer/sharplib/build
export MAGPIE_MODELS=/home/yaro/personal-repos/r52-viewer/magpie/models
export PYTHONDONTWRITEBYTECODE=1
exec taskset -c 0-3 /home/yaro/personal-repos/r52-viewer/magpie/.venv/bin/python "$@"
