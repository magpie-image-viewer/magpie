#!/bin/bash
R52_REPO="${R52_REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}"
: "${R52_DATA:?set R52_DATA (see analysis-scripts/_r52paths.py)}"
R52_SCRATCH="${R52_SCRATCH:-${TMPDIR:-/tmp}}"
cd "${R52_REPO}"
V=${R52_SCRATCH}/field/val
SSD=${R52_DATA}
for b in batch12 batch13 batch14 batch11 batch10 batch15 batch7 batch4 batch5 batch6; do
  python3 af_field.py $SSD/$b --out $V/$b --no-sheets --no-plots > /dev/null 2>$V/$b.post.err || tail -3 $V/$b.post.err &
done
wait
python3 analysis-scripts/fieldlib/validate_screen.py $V batch10 batch11 batch12 batch13 batch14 batch15 batch7 batch4 batch5 batch6 2>&1 | grep -v Warning > $V/validation_all.txt
