"""Validator: screen head<->body flicker (batches 10-15, af_bird ground truth) with the exact-square rule vs the 2 % rule."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

R = f'{PATHS.REPO}/cr3/'
rows = []
for bt in ['batch10', 'batch11', 'batch12', 'batch13', 'batch14', 'batch15']:
    f = pd.read_csv(R + bt + '/bird_frames.csv', low_memory=False)
    f = f[(f.status == 'ok') & f.takeoff.notna()].copy()
    f['single'] = f.af_mode == 'single'
    bx = f.af_boxes.astype(str).str.split(',', expand=True).iloc[:, :4].apply(pd.to_numeric, errors='coerce')
    w, h = bx[2] - bx[0], bx[3] - bx[1]
    f['sq_exact'] = f.single & ((w - h).abs() <= 1)
    f['sq2'] = f.single & ((w - h).abs() <= 0.02 * np.maximum(w, h))
    f = f.sort_values(['takeoff', 't_ms'])
    p = f.groupby('takeoff').shift(1)
    ok = (f.t_ms - p.t_ms <= 45) & f.single & p.single.astype(bool)
    fl = f[(f.t_ms > 0) & (f.af_on_bird == 1) & ok]
    pp = p.loc[fl.index]
    e = (fl.sq_exact != pp.sq_exact.astype(bool)).sum()
    t2 = (fl.sq2 != pp.sq2.astype(bool)).sum()
    near = (f.single & f.sq2 & ~f.sq_exact).sum()
    rows.append(
        dict(
            batch=bt,
            pairs=len(fl),
            flips_exact_per_s=e / (len(fl) / 30),
            flips_2pct_per_s=t2 / (len(fl) / 30),
            near_square_nonexact=int(near),
            single=int(f.single.sum()),
        )
    )
print(pd.DataFrame(rows).round(2).to_string(index=False))
