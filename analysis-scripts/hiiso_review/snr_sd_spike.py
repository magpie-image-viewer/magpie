"""Spike for maths-audit finding 2 (magpie, 2026-11-11): how wrong is the Detail SNR noise SD on real targets?
Hypothesis: field/emptytarget.py's noise-only SD, kappa sigma^2 sqrt(nb) / N with sigma^2 = a m_mean + b, is too small on a target that
holds dark and bright parts, because the noise variance follows the local level. The exact noise-only SD of a band sum replaces
sigma^4 sum w^4 by sum w^4 (a m(x) + b)^2, m(x) the local level (8 x 8 plane-px box mean of (G1 + G2) / 2 above black). The ratio
r = sqrt(sum w^4 (a m + b)^2 / ((a m_mean + b)^2 sum w^4)) is what tdm, tdf and the Empty Target bounds are over-stated by.
Decision it feeds: whether to store the three window moments and correct the SD (moves GATE_V and CACHE_V).
Data: every Pair Rating crop of sets H, C, P, read through field.pairscore.score_burst at the checkout given (read-only on the RAWs).
No labels are used; this measures a formula, not agreement. Kill rule (set before the run): the fix is not worth a cache bump when
the median r is below 1.05 AND fewer than 2 % of the frames with z_f >= 3 fall below 3 after the correction.
Usage: snr_sd_spike.py REPO OUT_DIR. Throwaway."""

import json, math, os, sys
import numpy as np

REPO, OUT = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(REPO, '.claude', 'skills', 'magpie-harness', 'scripts'))
import _mh

_mh.load_env()
_mh.use_tree(REPO)
import validate as V
import mh_truth as T
from field import pairscore, emptytarget as E, rawgate, rawfeat

# self-test of the ratio on the synthetic blob of mathcheck.py (simulated fine-band SD over the formula was 1.47 at ISO 12800)
yy, xx = np.mgrid[0:240, 0:240]
L = 300 + 3700 * np.exp(-((xx - 120) ** 2 + (yy - 120) ** 2) / (2 * 30.0**2))
w4 = np.outer(E._tukey(240, E.TUKEY_ALPHA), E._tukey(240, E.TUKEY_ALPHA)) ** 4
a, b = 34.8, 8827.0
print(
    'self-test, blob at ISO 12800: predicted ratio %.2f (simulated 1.47)'
    % math.sqrt((w4 * (a * L + b) ** 2).sum() / ((a * L.mean() + b) ** 2 * w4.sum())),
    flush=True,
)

cap = {'last': None}
rows = []
ctx = {}
om = E.measure


def measure(win, ph, origin, black, mask=None):
    td = om(win, ph, origin, black, mask=mask)
    cap['last'] = None
    try:
        if td and mask is None:
            offs = rawfeat.plane_offsets(ph, origin)
            H2, W2 = win.shape[0] // 2, win.shape[1] // 2
            (r1, c1), (r2, c2) = offs[1], offs[2]
            G1 = np.asarray(win[r1 : 2 * H2 : 2, c1 : 2 * W2 : 2], float) - float(black[1])
            G2 = np.asarray(win[r2 : 2 * H2 : 2, c2 : 2 * W2 : 2], float) - float(black[2])
            lvl = np.maximum(E._box_blur(0.5 * (G1 + G2), 8), 0.0)
            q = np.outer(E._tukey(H2, E.TUKEY_ALPHA), E._tukey(W2, E.TUKEY_ALPHA)) ** 4
            cap['last'] = (
                float(q.sum()),
                float((q * lvl).sum()),
                float((q * lvl * lvl).sum()),
                float(td['m']),
                float(lvl.min()),
                float(lvl.max()),
            )
    except Exception:
        pass
    return td


E.measure = measure
od = rawgate.detail_snr_of


def detail_snr_of(row, a=None, b=None):
    out = od(row, a, b)
    if a is not None and b is not None and cap['last'] is not None:
        s0, s1, s2, m, lo, hi = cap['last']
        r = math.sqrt((a * a * s2 + 2 * a * b * s1 + b * b * s0) / ((a * max(m, 0.0) + b) ** 2 * s0))
        rows.append(dict(ctx, r=r, tdm=out[0], tdf=out[1], a=a, b=b, m=m, lo=lo, hi=hi))
        cap['last'] = None
    return out


rawgate.detail_snr_of = detail_snr_of
d = _mh.data_dir()
sets = {p.split('=')[0]: V.read_picks(os.path.join(d, p.split('=')[1]), p.split('=')[0]) for p in T.PICKS}
roots = []
for k in 'HCP':
    tok = os.environ.get(f'MAGPIE_ROOTS_{k}', '').split()
    roots += [tok[i + 1] for i in range(len(tok) - 1) if tok[i] == '--root']
for sname, groups in sets.items():
    for (key, crop), g in groups.items():
        names = g['names']
        paths = [V.find(roots, key, n, sname) for n in names]
        if any(p is None for p in paths):
            print('MISSING', sname, key, flush=True)
            continue
        iso = None
        try:
            iso = pairscore.frame_row(paths[0])[0].get('iso')
        except Exception:
            pass
        ctx.clear()
        ctx.update(set=sname, burst=key, iso=iso)
        pairscore.score_burst(paths, crop, [g['reg'][n] for n in names], [True] * len(names))
        print('scored', sname, key, len(rows), flush=True)
json.dump(rows, open(os.path.join(OUT, 'rows.json'), 'w'))
R = np.array([x['r'] for x in rows])
zf = np.array([10.0 ** x['tdf'] if x['tdf'] == x['tdf'] else np.nan for x in rows])
print(
    f'\nframes {len(rows)}; ratio r: median {np.median(R):.3f}, q75 {np.quantile(R, 0.75):.3f}, q90 {np.quantile(R, 0.9):.3f}, q99 {np.quantile(R, 0.99):.3f}, max {R.max():.3f}'
)


def band(x):
    return x['set'] + ' ' + ('<1600' if x['iso'] < 1600 else '1600-5000' if x['iso'] <= 5000 else '>=6400')


for k in sorted({band(x) for x in rows}):
    s = np.array([band(x) == k for x in rows])
    det = s & (zf >= 3)
    lost = det & (zf / R < 3)
    print(
        f'  {k:14} n {int(s.sum()):4d}  r median {np.median(R[s]):.3f} q90 {np.quantile(R[s], 0.9):.3f} max {R[s].max():.3f}   z_f >= 3: {int(det.sum()):4d}, below 3 after the correction: {int(lost.sum()):3d}'
    )
det = zf >= 3
print(
    f'all: z_f >= 3 on {int(det.sum())}, below 3 after the correction {int((det & (zf / R < 3)).sum())} ({100 * (det & (zf / R < 3)).sum() / max(1, det.sum()):.1f} %)'
)
print('SPIKE_DONE')
