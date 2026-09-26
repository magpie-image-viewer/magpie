#!/bin/bash
# H3: AF / exposure tags not read by af_field, for every park1 CR3 (12 parallel exiftool processes over the caller's part_NN lists).
# Output: park/h3/exif_h3.tsv (dir/file, LensDriveWhenAFImpossible, AutoISO, BaseISO, MeasuredEV, MeasuredEV2, ExposureCompensation,
#         CameraISO, MeteringMode, TargetExposureTime, CanonExposureMode, AFAssistBeam, EyeDetection, SubjectToDetect)
: "${R52_RAWS:?set R52_RAWS (see analysis-scripts/_r52paths.py)}"
R52_SCRATCH="${R52_SCRATCH:-${TMPDIR:-/tmp}}"
cd "${R52_RAWS}/park1"
P=${R52_SCRATCH}/park
for f in $P/part_??; do
  exiftool -fast -T -q -Directory -FileName -LensDriveWhenAFImpossible -AutoISO -BaseISO -MeasuredEV -MeasuredEV2 \
    -ExposureCompensation -CameraISO -MeteringMode -TargetExposureTime -CanonExposureMode -AFAssistBeam -EyeDetection \
    -SubjectToDetect -@ $f > $P/h3/$(basename $f).tsv 2>/dev/null &
done
wait
cat $P/h3/part_??.tsv > $P/h3/exif_h3.tsv
wc -l $P/h3/exif_h3.tsv
