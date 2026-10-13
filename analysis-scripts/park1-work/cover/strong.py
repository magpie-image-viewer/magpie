#!/usr/bin/env python3
""" "Wrong part sharp" probe: how much of the box's STRONG edge content is sharp.

The bird's own outline and markings are high-contrast edges; at a local range of
>= max(50, 8 * noise sigma) sensor noise cannot fake steepness, so these edges tell
whether the bird is sharp even where tile75 (top 10 % gradients per tile) is decided
by one crisp grass blade. Edge points: gradient-magnitude maxima along the gradient
direction (NMS), structure-tensor coherence >= 0.7.

Per box: n_strong, steepness quantiles (q50, q75, q90), share of edge points with
steepness >= 0.22 (sharp) and < 0.12 (soft), also restricted to the sharp points'
complement: of the strong edge LENGTH, how much is sharp. Output strong_feat.csv
(merged with cover_feat.csv columns).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from field import tjdec, sharp, focus_abs as F

RAW = f'{PATHS.RAWS}/shoots/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
S_SHARP, S_SOFT = 0.22, 0.12


def strong_edges(y, box, sn):
    x0, y0, x1, y1 = box
    gx, gy = F._grads(y)
    m = np.hypot(gx, gy)
    jxx, jyy, jxy = F._gblur(gx * gx, 1.5), F._gblur(gy * gy, 1.5), F._gblur(gx * gy, 1.5)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-6)
    r = sharp.local_range(y)
    # NMS along the quantised gradient direction
    ang = (np.round(np.arctan2(gy, gx) / (np.pi / 4)) % 4).astype(int)
    nms = np.zeros_like(m, bool)
    for k, (dy, dx) in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        a = np.roll(m, (dy, dx), (0, 1))
        b = np.roll(m, (-dy, -dx), (0, 1))
        nms |= (ang == k) & (m >= a) & (m > b)
    rmin = max(50.0, 8 * sn) if np.isfinite(sn) else 50.0
    sel = nms & (coh >= 0.7) & (r >= rmin)
    sl = (slice(y0, y1), slice(x0, x1))
    st = (m / np.maximum(r, 1))[sl][sel[sl]]
    o = dict(rmin=rmin, n_strong=int(st.size))
    if st.size < 30:
        return dict(o, sq50=np.nan, sq75=np.nan, sq90=np.nan, s_sharp=np.nan, s_soft=np.nan)
    return dict(
        o,
        sq50=float(np.median(st)),
        sq75=float(np.quantile(st, 0.75)),
        sq90=float(np.quantile(st, 0.9)),
        s_sharp=float((st >= S_SHARP).mean()),
        s_soft=float((st < S_SOFT).mean()),
    )


def job(r):
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
        W, H, _ = tjdec.header(jpg)
        R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
        y = tjdec.decode_gray(jpg, R).astype(np.float32)
        box = tuple(int(round(v)) for v in (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
        return dict(key=r['key'], **strong_edges(y, box, F.noise_sigma(y)))
    except Exception as e:
        return dict(key=r['key'], err=repr(e))


def main():
    d = pd.read_csv(os.path.join(HERE, 'cover_feat.csv'))
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        m = pd.DataFrame(list(ex.map(job, d.to_dict('records'), chunksize=2)))
    d = d.merge(m, on='key')
    d.to_csv(os.path.join(HERE, 'strong_feat.csv'), index=False)
    print('errors', d.err.notna().sum() if 'err' in d else 0)


if __name__ == '__main__':
    main()
