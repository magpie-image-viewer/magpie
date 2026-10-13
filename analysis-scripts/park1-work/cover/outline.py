#!/usr/bin/env python3
"""Blur of the box's MAJOR edges (bird outline, markings): cover_feat.edge_blur's
fine/coarse gradient-ratio estimator restricted to high-amplitude step edges.
Edge amplitude A = gc * sqrt(2 pi (sb^2 + SC^2)) (grey levels); weak edges, where
correlated high-ISO noise fakes sharpness, are dropped by A >= max(A_MIN, 8 sn).
Thin lines (grass blades) give fine/coarse ratios no step edge can reach and are
dropped by r <= R_STEP; their weight share is reported as ob<A>_line.
Output: ob_<A>_{n,med,q25,sharp,soft} per A_MIN in (30, 50, 80); outline_feat.csv."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from field import tjdec, sharp, focus_abs as F
from cover_feat import dgrad, SF, SC

RAW = f'{PATHS.RAWS}/shoots/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
AMINS = (30, 50, 80)
# fine/coarse ratio of an ideal step with sb -> 0 is sqrt(SC^2 + .25^2)/sqrt(SF^2 + .25^2) ~ 2.0; larger ratios come
# from thin lines and fine texture (two opposite edges cancel at the coarse scale), not from step edges
R_STEP = 2.1


def points(y, box, sn):
    x0, y0, x1, y1 = box
    fx, fy = dgrad(y, SF)
    cx, cy = dgrad(y, SC)
    gf, gc = np.hypot(fx, fy), np.hypot(cx, cy)
    jxx, jyy, jxy = F._gblur(cx * cx, 3), F._gblur(cy * cy, 3), F._gblur(cx * cy, 3)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-9)
    ang = (np.round(np.arctan2(cy, cx) / (np.pi / 4)) % 4).astype(int)
    H, W = y.shape
    nms = np.zeros_like(gc, bool)
    for a, (dy, dx) in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        p = np.pad(gc, 1, mode='edge')
        nms |= (
            (ang == a)
            & (gc >= p[1 + dy : 1 + dy + H, 1 + dx : 1 + dx + W])
            & (gc >= p[1 - dy : 1 - dy + H, 1 - dx : 1 - dx + W])
        )
    nx, ny = cx / (gc + 1e-9), cy / (gc + 1e-9)
    yy, xx = np.mgrid[0:H, 0:W]
    gfm = gf.copy()
    for t in (-3, -2, -1, 1, 2, 3):
        gfm = np.maximum(
            gfm,
            gf[
                np.clip(np.round(yy + t * ny).astype(int), 0, H - 1),
                np.clip(np.round(xx + t * nx).astype(int), 0, W - 1),
            ],
        )
    nf2 = 2 * sn**2 / (4 * np.pi * SF**4)
    gfc = np.sqrt(np.maximum(gfm**2 - nf2, 0))
    ib = np.zeros_like(gc, bool)
    ib[y0:y1, x0:x1] = True
    e = ib & nms & (coh >= 0.5)
    r = np.clip(gfc[e] / (gc[e] + 1e-9), 1.0005, None)
    sb = np.sqrt(np.clip((SC**2 - r**2 * SF**2) / (r**2 - 1), 0.25, 100))
    A = gc[e] * np.sqrt(2 * np.pi * (sb**2 + SC**2))
    ey, ex = np.nonzero(e)
    return sb, A, gc[e], ey, ex, r


def feats(sb, A, w, sn, r):
    o = {}
    step = r <= R_STEP
    for am in AMINS:
        k = (A >= max(am, 8 * sn)) & step
        o[f'ob{am}_line'] = float(w[(A >= max(am, 8 * sn)) & ~step].sum() / max(w[A >= max(am, 8 * sn)].sum(), 1e-9))
        n = int(k.sum())
        o[f'ob{am}_n'] = n
        if n < 20:
            o.update({f'ob{am}_med': np.nan, f'ob{am}_q25': np.nan, f'ob{am}_sharp': np.nan, f'ob{am}_soft': np.nan})
            continue
        s, ww = sb[k], w[k]
        idx = np.argsort(s)
        cw = np.cumsum(ww[idx]) / ww.sum()
        o[f'ob{am}_med'] = float(s[idx][np.searchsorted(cw, 0.5)])
        o[f'ob{am}_q25'] = float(s[idx][np.searchsorted(cw, 0.25)])
        o[f'ob{am}_sharp'] = float(ww[s < 2.0].sum() / ww.sum())
        o[f'ob{am}_soft'] = float(ww[s > 3.5].sum() / ww.sum())
    return o


def job(r):
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
        W, H, _ = tjdec.header(jpg)
        R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
        y = tjdec.decode_gray(jpg, R).astype(np.float32)
        box = tuple(int(round(v)) for v in (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
        sn = F.noise_sigma(y)
        sb, A, w, _, _, rr = points(y, box, sn)
        return dict(key=r['key'], **feats(sb, A, w, sn, rr))
    except Exception as e:
        return dict(key=r['key'], err=repr(e))


def main():
    d = pd.read_csv(os.path.join(HERE, 'coverage_feat.csv')).drop(columns=['err'], errors='ignore')
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        m = pd.DataFrame(list(ex.map(job, d.to_dict('records'), chunksize=2)))
    d = d.merge(m, on='key')
    d.to_csv(os.path.join(HERE, 'outline_feat.csv'), index=False)
    print('errors', d.err.notna().sum() if 'err' in d else 0)


if __name__ == '__main__':
    main()
