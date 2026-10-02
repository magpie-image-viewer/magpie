import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, json, os

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
import numpy as np, pandas as pd
from field import burst as B
from validate_screen import load

V = f'{PATHS.RAWS}/park1-work/field/val'
res = []
for b in sys.argv[1:]:
    cache = json.load(open(f'{V}/{b}/cache.json'))
    df = pd.DataFrame([r for r in cache.values() if 'error' not in r])
    fr = B.group(df)
    B.box_geometry(fr)
    B.box_behaviour(fr)
    gt = load(V, [b])[['file', 'gt_af_frozen', 'gt_t_ms', 'gt_status', 'gt_af_overlap', 'takeoff']]
    fr = fr.merge(gt, on='file', how='left')
    # features vs anchor
    feats = []
    for bid, g in fr.groupby('burst'):
        anchor = None
        run = 0
        prev = None
        for i, r in g.iterrows():
            if r.af_mode != 'single':
                anchor, run, prev = None, 0, None
                continue
            if prev is not None and r.af_boxes == prev.af_boxes and r.dt_ms <= 100:
                run += 1
            else:
                anchor, run = r, 0
            prev = r
            if run == 0:
                continue
            A = np.asarray(anchor.gdesc, float).reshape(22, 32)
            C = np.asarray(r.gdesc, float).reshape(22, 32)
            x0, y0, x1, y1 = map(float, r.af_boxes.split(','))
            cw, ch = r.img_w / 32, r.img_h / 22
            m = np.ones((22, 32), bool)
            m[max(0, int(y0 // ch) - 1) : int(y1 // ch) + 2, max(0, int(x0 // cw) - 1) : int(x1 // cw) + 2] = False
            dd = np.abs(C - A)
            c, mad = B._content_change(anchor.get('bdesc'), r.get('bdesc'))
            feats.append(
                dict(
                    idx=i,
                    run=run,
                    out_mad=dd[m].mean(),
                    out_frac=(dd[m] > 6).mean(),
                    out_max=dd[m].max(),
                    box_mad=mad,
                    box_corr=c,
                )
            )
    F = pd.DataFrame(feats).set_index('idx')
    s = fr.join(F, how='inner')
    s = s[s.gt_status == 'ok']
    s['gtf'] = s.gt_af_frozen.fillna(0) == 1
    s['batch'] = b
    res.append(s)
s = pd.concat(res)
print(
    s.groupby('gtf')[['run', 'out_mad', 'out_frac', 'out_max', 'box_mad']]
    .describe(percentiles=[0.1, 0.5, 0.9])
    .T.round(3)
    .to_string()
)


def ev(name, pred):
    tp, fp, fn = int((pred & s.gtf).sum()), int((pred & ~s.gtf).sum()), int((~pred & s.gtf).sum())
    print(f'{name:60s} TP {tp:4d} FP {fp:4d} FN {fn:4d} prec {tp / max(tp + fp, 1):.2f} rec {tp / max(tp + fn, 1):.2f}')


ev('box identical (run>=1)', s.run >= 1)
ev('run>=2', s.run >= 2)
for fr_ in (0.01, 0.02, 0.04):
    for fmax in (0.5, 0.8):
        ev(f'run>=2 & {fr_} < out_frac < {fmax}', (s.run >= 2) & (s.out_frac > fr_) & (s.out_frac < fmax))
        ev(f'run>=1 & {fr_} < out_frac < {fmax}', (s.run >= 1) & (s.out_frac > fr_) & (s.out_frac < fmax))
ev('run>=2 & out_max > 20', (s.run >= 2) & (s.out_max > 20))
ev('run>=2 & (box_mad>8 | out_frac>0.02)', (s.run >= 2) & ((s.box_mad > 8) | (s.out_frac > 0.02)))
s.to_pickle(f'{PATHS.RAWS}/park1-work/field/freeze_feats.pkl')
