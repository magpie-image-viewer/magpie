#!/usr/bin/env python3
"""Move the park1 frame cache (field/park1/cache.json) from CACHE_V f4 to f5 without
re-decoding the CR3s: f5 rows are f4 rows plus focus_abs.outline_blur (fa_ob,
fa_obn), which ob_park1.py computed with the same function on the same AF-box crop
(park1_ob.csv). p and band are recomputed with the current classify. A copy of the
f4 file goes to the SSD first."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, os, shutil, sys
import numpy as np, pandas as pd

sys.path.insert(0, PATHS.REPO)
import af_field
from field import focus_abs

CACHE = f'{PATHS.REPO}/field/park1/cache.json'
BACKUP = f'{PATHS.DATA}/cache_backup/park1_cache_f4.json'
CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'park1_ob.csv')
RAW = f'{PATHS.RAWS}/shoots/park1'

assert af_field.CACHE_V == 'f5'
if not os.path.exists(BACKUP):
    shutil.copy2(CACHE, BACKUP)
c = json.load(open(CACHE))
ob = pd.read_csv(CSV)
ob['path'] = RAW + '/' + ob.dir + '/' + ob.file
ob = ob.drop_duplicates('path', keep='last').set_index('path')
nan = float('nan')
num = lambda v: nan if v is None else float(v)
out, n_ob, n_miss, bands = {}, 0, 0, {}
for k, r in c.items():
    v, rest = k.split(':', 1)
    if v != 'f4':
        out[k] = r
        continue
    path = rest.rsplit(':', 2)[0]
    if r.get('af_mode') == 'single' and 'error' not in r and r.get('fa_hf') is not None:
        if path not in ob.index or not str(ob.loc[path, 'fa_obn']).lstrip('-').isdigit():
            n_miss += 1
            continue  # no outline feature: leave it out, the viewer recomputes it
        f = ob.loc[path]
        o, n = (float(f.fa_ob) if pd.notna(f.fa_ob) else nan), int(f.fa_obn)
        tiles = r.get('fa_tiles') or 0
        p, band = focus_abs.classify(num(r.get('fa_tile75')), int(tiles), num(r.get('fa_hf')), num(r.get('iso')), o, n)
        r.update(fa_ob=o, fa_obn=n, fa_p=p, fa_band=band)
        bands[band] = bands.get(band, 0) + 1
        n_ob += 1
    out['f5:' + rest] = r
tmp = CACHE + '.tmp'
with open(tmp, 'w') as fh:
    json.dump(
        {
            k: {kk: (None if isinstance(vv, float) and not np.isfinite(vv) else vv) for kk, vv in r.items()}
            for k, r in out.items()
        },
        fh,
    )
os.replace(tmp, CACHE)
print(f'{len(out)} rows written as f5, {n_ob} with outline blur, {n_miss} single-box rows without it dropped')
print('bands:', bands)
