#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab): the old-stack tables and the two diag probes. usage: run_rest.sh
here=$(cd "$(dirname "$0")" && pwd)
: "${MAGPIE_DATA:?set MAGPIE_DATA}"
data=$MAGPIE_DATA
p=$data/sparrow-boxedges-ab
bash "$here/run.sh" A analysis-scripts/boxedges_ab/ab_tables.py old --a $p/old_A --b $p/old_B --geo $data/eagle-pushpull/ugeo.json > $p/old_tables.md 2> $p/old_tables.err
echo old $?
bash "$here/run_diag.sh" A $p/diag_A.json > $p/diag_A.log 2>&1 &
bash "$here/run_diag.sh" B $p/diag_B.json > $p/diag_B.log 2>&1 &
wait
echo diag done
