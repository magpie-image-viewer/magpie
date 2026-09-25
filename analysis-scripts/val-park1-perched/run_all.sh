#!/bin/sh
# Validator's re-derivation of FIELD-PARK1-PERCHED.md §6-§10 (read-only on all inputs). ~2 min.
set -e
cd "$(dirname "$0")"
for s in v_provenance v_prov2 v_q3grad v_q3conc v_session1 v_analyst_order v_prereg v_rules v_passb_rules v_leaks \
         v_e1e2 v_e3 v_rescue_geom v_e3_reclass v_rerate v_ctests v_c1 v_c1b v_c1c v_c1d v_c1ref v_c1time v_extra v_e2box v_downscale; do
  python3 $s.py > $s.txt 2>&1 || { echo "FAILED $s"; exit 1; }
  echo "ok $s"
done
