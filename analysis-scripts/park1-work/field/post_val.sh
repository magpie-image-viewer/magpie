#!/bin/bash
MAGPIE_REPO="${MAGPIE_REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}"
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
MAGPIE_SCRATCH="${MAGPIE_SCRATCH:-${TMPDIR:-/tmp}}"
cd "${MAGPIE_REPO}"
V=${MAGPIE_SCRATCH}/field/val
SSD=${MAGPIE_DATA}
for b in batch12 batch13 batch14 batch11 batch10 batch15 batch7 batch4 batch5 batch6; do
  python3 af_field.py $SSD/$b --out $V/$b --no-sheets --no-plots > /dev/null 2>$V/$b.post.err || tail -3 $V/$b.post.err &
done
wait
python3 analysis-scripts/fieldlib/validate_screen.py $V batch10 batch11 batch12 batch13 batch14 batch15 batch7 batch4 batch5 batch6 2>&1 | grep -v Warning > $V/validation_all.txt
