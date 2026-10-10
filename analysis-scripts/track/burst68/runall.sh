#!/bin/sh
# THROWAWAY: run every burst-68 variant, one process each. Usage: sh runall.sh
# env: B68_SCRATCH B68_MODELS MAGPIE_SHARPLIB MAGPIE_CANON_CRXFAST, and P = a python with the viewer's requirements
P=${P:-python}
D=$(dirname "$0")
for c in m_fast m_exact s_exact s_fast n_fast n_exact m_fast_960 m_exact_960; do timeout 900 $P $D/run_variant.py $c 2>&1 | tail -2; done
timeout 600 $P $D/run_variant.py m_fast --nomerge 2>&1 | tail -1
for t in classic crawl landmark pdiff; do timeout 600 $P $D/run_variant.py m_fast --tracker $t 2>&1 | tail -2; done
echo ALLDONE
