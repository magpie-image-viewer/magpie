"""Diff validator's per-takeoff primary outcomes vs analyst's prim15.csv (numeric compare)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv

mine = {r['flight']: r for r in csv.DictReader(open('prim_val15.csv'))}
an = {r['flight']: r for r in csv.DictReader(open(f'{PATHS.REPO}/analysis-scripts/an15/prim15.csv'))}
diff = 0
for k in mine:
    a, m = an[k], mine[k]
    if (
        int(float(a['held'])) != int(m['held'])
        or float(a['t_clear']) != float(m['t_clear'])
        or a['file_clear'] != m['file_clear']
        or int(float(a['TS'])) != int(m['TS'])
        or int(a['scen']) != int(m['scen'])
    ):
        diff += 1
        print(k, a['held'], m['held'], a['t_clear'], m['t_clear'], a['file_clear'], m['file_clear'])
print('flights differing (held, t_clear, file_clear, TS, scen):', diff, 'of', len(mine))
