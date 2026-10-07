# THROWAWAY research code (regime vote spike, 2026-10-07). Not runtime. numpy only.
"""Exploration: reader AUC (target a) inside tertiles of candidate regime variables, full data, descriptive only."""

import numpy as np

import votelib as V
import v3lib as L

D = V.load()
y = D['y_a']
dens = D['e2_ncand'] / D['box_px']
D['dens'] = dens
D['dens3'] = D['e3_points'] / D['box_px']
D['k6dens'] = D['e2k6_n'] / D['box_px']
D['bokfl'] = D['cls_bokeh'] + D['cls_featureless']
cands = [
    'snr_zone',
    'fa_sn',
    'lum_z2_log10',
    'flat_share',
    'cls_edge',
    'bokfl',
    'dens',
    'dens3',
    'k6dens',
    'ed_n_cand',
    'fa_p',
    'box_px',
]
rd = ['v1_post', 'v1_z', 'v2_post', 'n1_post', 'n4_post', 'n4_z', 'e1', 'e0p', 'e2q6', 'e3q', 'fa_p', 'fa_tile75']
print('reader ' + ' '.join(f'{r[:8]:>8s}' for r in rd))
for c in cands:
    x = D[c]
    x = np.where(np.isfinite(x), x, np.nanmedian(x))
    q = np.percentile(x, [100 / 3, 200 / 3])
    cls = np.digitize(x, q)
    print(f'--- {c} cuts {np.round(q, 3)}')
    for k in range(3):
        mk = cls == k
        pos = int(y[mk].sum())
        print(f'  t{k} n{mk.sum():4d} pos{pos:4d} ' + ' '.join(f'{L.auc(D[r][mk], y[mk]):8.3f}' for r in rd))
