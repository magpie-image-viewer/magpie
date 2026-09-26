#!/bin/sh
# Re-run the box pipeline in order (not bx_eye_sheets.py: it mints new random panel IDs and would orphan the labels).
set -e
: "${R52_RAWS:?set R52_RAWS (see analysis-scripts/_r52paths.py)}"
cd "${R52_RAWS}/park1-work/box"
python3 bx_load.py > load.log 2>&1
python3 bx_metrics.py > metrics.log 2>&1
python3 bx_inv.py > inv.txt 2>&1
python3 bx_detect.py > detect.txt 2>&1
python3 bx_acq.py > acq.txt 2>&1
python3 bx_fate.py > fate.txt 2>&1
python3 bx_drivers.py > drivers.txt 2>&1
python3 bx_ts.py > ts.txt 2>&1
python3 bx_focus.py > focus.txt 2>&1
python3 bx_extra.py > extra.txt 2>&1
python3 bx_screen_flicker.py > screen_flicker.txt 2>&1
echo done
