"""Screen reference for head<->body flicker and single-box share, perched vs in flight (FIELD-PARK1-BOX.md §2.3).

usage: python3 bx_screen_flicker.py > screen_flicker.txt
Reads cr3/batch{10..15}/bird_frames.csv (af_bird.py output). Head box = square single box (af_field rule).
Perched = t_ms < 0 (pre-capture stills before the drawn takeoff); flight = t_ms > 0 with the box on the bird (af_on_bird).
Pairs = consecutive stills of one takeoff (file order), both single-box, gap <= 45 ms.
Rates per takeoff (flips / pair-seconds); medians over takeoffs with >= 0.2 s of pairs; pooled rate = sum / sum.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

R = f'{PATHS.REPO}/cr3/'
out = []
for b in ['batch10', 'batch11', 'batch12', 'batch13', 'batch14', 'batch15']:
    f = pd.read_csv(R + b + '/bird_frames.csv', low_memory=False)
    f = f[(f.status == 'ok') & f.takeoff.notna()].copy()
    f['single'] = f.af_mode == 'single'
    bx = f.af_boxes.astype(str).str.split(',', expand=True).iloc[:, :4].apply(pd.to_numeric, errors='coerce')
    w, h = bx[2] - bx[0], bx[3] - bx[1]
    f['head'] = f.single & ((w - h).abs() <= 0.02 * np.maximum(w, h))
    f = f.sort_values(['takeoff', 't_ms'])
    p = f.groupby('takeoff').shift(1)
    ok = (f.t_ms - p.t_ms <= 45) & f.single & p.single.astype(bool)
    f['pair'] = ok
    f['flip'] = ok & (f['head'] != p['head'].astype(bool))
    f['ph'] = np.where(f.t_ms < 0, 'perched', np.where((f.t_ms > 0) & (f.af_on_bird == 1), 'flight_on', 'other'))
    for ph in ['perched', 'flight_on']:
        g = f[f.ph == ph]
        tk = g.groupby('takeoff').agg(
            pairs=('pair', 'sum'),
            flips=('flip', 'sum'),
            n=('file', 'size'),
            single=('single', 'mean'),
            head=('head', 'sum'),
            sing=('single', 'sum'),
        )
        tk = tk[tk.pairs >= 6]
        rate = tk.flips / (tk.pairs / 30)
        out.append(
            dict(
                batch=b,
                phase=ph,
                takeoffs=len(tk),
                pooled=tk.flips.sum() / (tk.pairs.sum() / 30),
                median=rate.median(),
                p_single=g.single.mean(),
                head_share=g['head'].sum() / max(1, g.single.sum()),
                flip_per_pair=tk.flips.sum() / tk.pairs.sum(),
            )
        )
o = pd.DataFrame(out)
print(o.round(3).to_string(index=False))
for ph in ['perched', 'flight_on']:
    g = o[o.phase == ph]
    print(
        ph,
        'range pooled flips/s %.2f-%.2f; head share %.2f-%.2f'
        % (g.pooled.min(), g.pooled.max(), g.head_share.min(), g.head_share.max()),
    )
