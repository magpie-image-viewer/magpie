#!/bin/sh
# Validator scripts for batch 15 (AF-BATCH15-VALIDATION.md). Reads cr3/batch7, cr3/batch14, cr3/batch15 and (read-only)
# a few raws on the SSD (v8_lum.py, v9_jpeg.py file sizes). Writes *.txt / *.csv next to the scripts.
cd "$(dirname "$0")" || exit 1
for s in v1_inventory v2_primary v2b_diff v3_attack v4_outcomes v5_leads v6_batch7 v7_cross v8_lum v9_jpeg v9b_strip \
         v10_power v11_misc v12_flag v13_frozen v14_b7b15 v15_b7first v16_nexttest v17_dist v18_trend v19_clusters; do
  python3 $s.py > $s.txt 2>&1 || echo "FAILED: $s"
done
sh v8b_exposure.sh > v8b_exposure.txt 2>&1
