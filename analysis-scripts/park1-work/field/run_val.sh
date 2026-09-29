#!/bin/bash
MAGPIE_REPO="${MAGPIE_REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}"
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
MAGPIE_SCRATCH="${MAGPIE_SCRATCH:-${TMPDIR:-/tmp}}"
cd "${MAGPIE_REPO}"
SSD=${MAGPIE_DATA}
V=${MAGPIE_SCRATCH}/field/val
for b in batch14 batch13 batch11 batch10 batch15 batch7 batch4 batch5 batch6; do
  echo "== $b $(date +%T)"
  python3 af_field.py $SSD/$b --out $V/$b -j 16 --no-sheets --no-plots > $V/$b.log 2> $V/$b.err
  tail -2 $V/$b.err
done
echo done $(date +%T)
