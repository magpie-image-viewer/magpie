#!/bin/sh
# Exposure EXIF on every 60th batch 7 CR3 and every 50th batch 15 JPEG (read-only): ISO, AutoISO, BaseISO, MeasuredEV.
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
cd "$(dirname "$0")" || exit 1
SSD=${MAGPIE_DATA}
ls $SSD/batch7 | awk 'NR%60==0' | sed "s|^|$SSD/batch7/|" > b7_sample.lst
ls $SSD/batch15 | awk 'NR%50==0' | sed "s|^|$SSD/batch15/|" > b15_sample.lst
for b in b7 b15; do
  exiftool -q -T -FileName -ISO -AutoISO -BaseISO -MeasuredEV -MeasuredEV2 -ExposureTime -FNumber -@ ${b}_sample.lst > exp_$b.tsv
  echo "$b: n $(wc -l < exp_$b.tsv); ISO $(cut -f2 exp_$b.tsv | sort | uniq -c | tr -s ' ' | tr '\n' ';'); AutoISO $(cut -f3 exp_$b.tsv | sort -u | tr '\n' ' ')"
  awk -F'\t' '{s+=$5; n++} END {printf "   MeasuredEV mean %.2f\n", s/n}' exp_$b.tsv
done
