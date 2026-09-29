#!/bin/sh
# Validator re-derivation of FIELD-PARK1-BOX.md (order matters). Blind labels (labels_*_val.csv, bob_val.csv) are inputs, not regenerated.
# keyed/ holds outputs that pair blind IDs with settings; it is not copied to the repo.
set -e
: "${MAGPIE_RAWS:?set MAGPIE_RAWS (see analysis-scripts/_paths.py)}"
cd "${MAGPIE_RAWS}/park1-work/val-box"
mkdir -p keyed
python3 v_fate.py > v_fate.txt
python3 v_ts.py > v_ts.txt
python3 v_ts_extra.py > v_ts_extra.txt
python3 v_drivers.py > v_drivers.txt
python3 v_detect.py > v_detect.txt
python3 v_square_share.py > v_square_share.txt
python3 v_flicker_rule.py > v_flicker_rule.txt
python3 v_leads.py > v_leads.txt
python3 v_focus.py > v_focus.txt
python3 v_jumps.py > v_jumps.txt
python3 v_km_sens.py > v_km_sens.txt
python3 v_guide.py > v_guide.txt
python3 v_screen_flicker.py > v_screen_flicker.txt
python3 v_power.py > v_power.txt
python3 val_agree.py > agree.txt
python3 v_bob_agree.py > v_bob_agree.txt   # reads keyed/bob_val.csv, writes the B-keyed bob_val_B.csv
echo done
