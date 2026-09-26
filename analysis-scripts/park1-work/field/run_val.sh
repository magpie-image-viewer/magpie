#!/bin/bash
R52_REPO="${R52_REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}"
: "${R52_DATA:?set R52_DATA (see analysis-scripts/_r52paths.py)}"
R52_SCRATCH="${R52_SCRATCH:-${TMPDIR:-/tmp}}"
cd "${R52_REPO}"
SSD=${R52_DATA}
V=${R52_SCRATCH}/field/val
for b in batch14 batch13 batch11 batch10 batch15 batch7 batch4 batch5 batch6; do
  echo "== $b $(date +%T)"
  python3 af_field.py $SSD/$b --out $V/$b -j 16 --no-sheets --no-plots > $V/$b.log 2> $V/$b.err
  tail -2 $V/$b.err
done
echo done $(date +%T)
