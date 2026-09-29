#!/bin/bash
# Re-read the Servo settings and lens focus distance from every raw (independent of af_bird.py)
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
MAGPIE_SCRATCH="${MAGPIE_SCRATCH:-${TMPDIR:-/tmp}}"
SSD=${MAGPIE_DATA}
OUT=${MAGPIE_SCRATCH}/wobble
for b in batch7 batch10 batch11 batch12 batch13 batch14 batch15; do
  exiftool -fast -T -FileName -SubSecDateTimeOriginal -ServoAFCharacteristics -AFTrackingSensitivity \
    -AFAccelDecelTracking -FNumber -FocusDistanceLower -FocusDistanceUpper -ImageWidth -ImageHeight \
    -Quality -Model "$SSD/$b" > "$OUT/exif_$b.tsv" 2>"$OUT/exif_$b.err" &
done
wait
echo done
