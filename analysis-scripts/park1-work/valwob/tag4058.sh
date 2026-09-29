#!/bin/bash
# Read Canon_0x4058 (undocumented; word 1 = float32 focus distance in mm, as field/meta.py reads it) and the bracket tags
# for every raw of batches 7, 10-15. Read-only on the SSD. -> tag4058_<batch>.json
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
SSD=${MAGPIE_DATA}
OUT=$(dirname "$0")
run() { nice exiftool -j -q -u -fast -Canon_0x4058# -FocusDistanceLower# -FocusDistanceUpper# -SubSecDateTimeOriginal "$SSD/$1" > "$OUT/tag4058_$1.json"; }
export -f run; export SSD OUT
printf '%s\n' batch7 batch10 batch11 batch12 batch13 batch14 batch15 | xargs -P 3 -I{} bash -c 'run {}'
