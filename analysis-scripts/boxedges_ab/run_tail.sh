#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): distribution-shift and diag tables. usage: run_tail.sh
here=$(cd "$(dirname "$0")" && pwd)
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
p=$MAGPIE_DATA/sparrow-boxedges-ab
bash "$here/run.sh" A analysis-scripts/boxedges_ab/dist_shift.py --card-a $p/card_A --card-b $p/card_B --old-a $p/old_A --old-b $p/old_B \
    --diag-a $p/diag_A.json --diag-b $p/diag_B.json > $p/dist_shift.md 2>&1
echo shift $?
bash "$here/run.sh" A analysis-scripts/boxedges_ab/diag_table.py $p/diag_A.json $p/diag_B.json > $p/diag_table.md 2>&1
echo diag $?
