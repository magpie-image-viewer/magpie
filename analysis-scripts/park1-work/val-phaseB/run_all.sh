#!/bin/sh
# Validator's phase-B re-derivation (FIELD-PARK1-PHASEB-VALIDATION.md). Run from this folder.
# Reads park_blind/ (never writes), park/*key*.csv, field/park1/frames.csv; raws only in v_offbyone.py.
set -e
python3 v_inventory.py    > v_inventory.txt
python3 v_stage2check.py  > v_stage2check.txt
python3 v_primary.py --sim > v_primary.txt   # --sim: simulated power of the permutation test
python3 v_secondary.py    > v_secondary.txt
python3 v_calib.py        > v_calib.txt
python3 v_sens.py         > v_sens.txt
python3 v_posthoc.py      > v_posthoc.txt
python3 v_extra.py        > v_extra.txt
python3 v_loro.py         > v_loro.txt
python3 v_neighbours.py   > v_neighbours.txt
python3 v_s1rater.py      > v_s1rater.txt
python3 v_gaps.py         > v_gaps.txt
python3 v_blur.py         > v_blur.txt 2>/dev/null
python3 v_offbyone.py 7   > v_offbyone.txt   # decodes 84 full-size JPEGs from the raws (8 threads)
python3 v_provenance.py   > v_provenance.txt  # agent session transcripts in $MAGPIE_TRANSCRIPTS (read-only)
