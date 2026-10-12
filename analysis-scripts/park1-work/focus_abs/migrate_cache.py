#!/usr/bin/env python3
"""Move the park1 frame cache (field/park1/cache.json) from CACHE_V f3 to f4 without
re-decoding 7,389 CR3s: f4 rows are f3 rows plus the focus_abs features, which
rate_park1.py already computed with the same field/focus_abs.measure on the same
AF-box crop (park1_focus_abs.csv). p and band are recomputed from the features with
the current coefficients. A copy of the f3 file goes to the SSD first."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, os, shutil, sys
import numpy as np, pandas as pd

sys.path.insert(0, PATHS.REPO)
import af_field
from field import focus_abs

CACHE = f'{PATHS.REPO}/field/park1/cache.json'
BACKUP = f'{PATHS.DATA}/cache_backup/park1_cache_f3.json'
CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'park1_focus_abs.csv')
RAW = f'{PATHS.RAWS}/shoots/park1'

assert af_field.CACHE_V == 'f4'
if not os.path.exists(BACKUP):
    shutil.copy2(CACHE, BACKUP)
c = json.load(open(CACHE))
fa = pd.read_csv(CSV)
fa['path'] = RAW + '/' + fa.dir + '/' + fa.file
fa = fa.set_index('path')
out, n_fa, n_miss = {}, 0, 0
for k, r in c.items():
    v, rest = k.split(':', 1)
    if v != 'f3':
        out[k] = r
        continue
    path = rest.rsplit(':', 2)[0]
    if r.get('af_mode') == 'single' and 'error' not in r:
        if path not in fa.index:
            n_miss += 1
            continue  # no features: leave it out, the viewer recomputes it
        f = fa.loc[path]
        t75, tiles, hf, sn = (
            float(f[x]) if pd.notna(f[x]) else float('nan') for x in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_sn')
        )
        tiles = 0 if not np.isfinite(tiles) else int(tiles)
        p, band = focus_abs.classify(t75, tiles, hf, float(r.get('iso') or 'nan'))
        r.update(fa_tile75=t75, fa_tiles=tiles, fa_sn=sn, fa_hf=hf, fa_p=p, fa_band=band)
        n_fa += 1
    out['f4:' + rest] = r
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
print(
    f'{len(out)} rows written as f4, {n_fa} with focus_abs features, {n_miss} single-box rows without features dropped'
)
