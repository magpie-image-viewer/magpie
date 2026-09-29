#!/bin/sh
# Batch 15 analysis, in dependency order. Run from any directory; outputs land next to the scripts.
# Inputs: <repo>/cr3/batch15|batch7|batch14 (bird_frames.csv, bird_cache.json) and the
# raw JPEGs on the SSD (read only, for exif_full.tsv and file sizes).
set -e
MAGPIE_REPO="${MAGPIE_REPO:-$(cd "$(dirname "$0")/../.." && pwd)}"
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
D=$(cd "$(dirname "$0")" && pwd)
R=${MAGPIE_REPO}
SSD=${MAGPIE_DATA}
if [ ! -s "$D/exif_full.tsv" ]; then
  (cd $SSD/batch15 && exiftool -fast -T -FileName -SubSecDateTimeOriginal -ShutterMode -FocusMode -ServoAFCharacteristics \
    -AFTrackingSensitivity -AFAccelDecelTracking -FNumber -ExposureTime -ISO -AFAreaMode -SubjectToDetect -EyeDetection \
    -WholeAreaTracking -ContinuousDrive -CanonImageSize -Quality -AFImageWidth -AFImageHeight -ImageWidth -ImageHeight \
    -FileSize# -FocalLength -LensModel -SubjectSwitching -AIServoFirstImage -AIServoSecondImage -ext JPG . > "$D/exif_full.tsv")
fi
cd "$D"
python3 inv15.py > inv15.txt
python3 qc15.py > qc15.txt
python3 primary15.py > primary15.txt          # writes prim15.csv
python3 robust15.py > robust15.txt 2>/dev/null
python3 secondary15.py > secondary15.txt      # writes sec15.csv
python3 twigB15.py > twigB15.txt
python3 twigBsens15.py > twigBsens15.txt
python3 b7cmp15.py > b7cmp15.txt 2>/dev/null  # writes b7cmp15.csv
python3 sens15.py > sens15.txt
python3 geom15.py > geom15.txt
python3 jpg15.py > jpg15.txt
python3 mde15.py > mde15.txt
python3 pertype15.py > pertype15.txt
python3 lagsplit15.py > lagsplit15.txt
python3 f18_15.py > f18_15.txt
( cd $R
  echo "### python3 core/af_compare.py cr3/batch15/bird_frames.csv"; python3 core/af_compare.py cr3/batch15/bird_frames.csv; echo
  echo "### python3 core/af_compare.py cr3/batch15/bird_frames.csv --from R52_4107   (flights 5-84)"; python3 core/af_compare.py cr3/batch15/bird_frames.csv --from R52_4107; echo
  echo "### python3 core/af_compare.py cr3/batch7/bird_frames.csv --from R52_2339"; python3 core/af_compare.py cr3/batch7/bird_frames.csv --from R52_2339 ) > afcompare15.txt 2>&1
for b in batch7 batch13 batch14 batch15; do python3 -c "
import os,statistics as st
p='$SSD/$b'
s=[os.path.getsize(os.path.join(p,f)) for f in os.listdir(p) if f.upper().endswith(('.CR3','.JPG'))]
print('$b', len(s), 'files; median MB %.2f, mean %.2f, total GB %.1f'%(st.median(s)/1e6, st.mean(s)/1e6, sum(s)/1e9))
"; done > jpg15_sizes.txt
echo done
