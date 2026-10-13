#!/usr/bin/env python3
"""Candidate "wrong part sharp" features for the AF box.

Idea: the AF box is Canon's estimate of the subject's extent, so the bird covers much
of it. Estimate the blur of every major edge in the box (edges that are strong at a
coarse scale: the bird's outline and blobs; thin grass blades are weak there), then ask
how much of the box's edge content is sharp vs soft.

Blur per edge point: ratio of Gaussian-derivative gradient peaks at a fine and a coarse
scale. For a step edge blurred by sb, the peak |grad| at scale s is A / sqrt(2 pi (sb^2 + s^2)),
so r = g_f / g_c = sqrt(sb^2 + SC^2) / sqrt(sb^2 + SF^2)  ->  sb^2 = (SC^2 - r^2 SF^2) / (r^2 - 1).
Contrast-free, and noise-robust enough with SF = 2 (noise bias removed in quadrature).
Ridge share: of the fine sharp-edge pixels (focus_abs selection), the share with an
opposite-sign gradient partner 2-9 px along the normal = thin line (grass, twig, stem).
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
SF, SC = 2.0, 4.0
SHARP_SB, SOFT_SB = 2.0, 3.5
CELL = 32


def dgrad(y, s):
    b = F._gblur(y, s)
    return F._grads(b)


def edge_blur(y, box, sn):
    """-> dict of box-level blur features + per-cell blur grid"""
    x0, y0, x1, y1 = box
    fx, fy = dgrad(y, SF)
    cx, cy = dgrad(y, SC)
    gf, gc = np.hypot(fx, fy), np.hypot(cx, cy)
    # coarse coherence
    jxx, jyy, jxy = F._gblur(cx * cx, 3), F._gblur(cy * cy, 3), F._gblur(cx * cy, 3)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-9)
    # non-max suppression of gc along the gradient direction (4 directions)
    ang = (np.round(np.arctan2(cy, cx) / (np.pi / 4)) % 4).astype(int)
    H, W = y.shape
    nms = np.zeros_like(gc, bool)
    for a, (dy, dx) in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        p = np.pad(gc, 1, mode='edge')
        f1 = p[1 + dy : 1 + dy + H, 1 + dx : 1 + dx + W]
        f2 = p[1 - dy : 1 - dy + H, 1 - dx : 1 - dx + W]
        nms |= (ang == a) & (gc >= f1) & (gc >= f2)
    # fine peak near the coarse centre: max of gf over +-3 px along the normal
    nx, ny = cx / (gc + 1e-9), cy / (gc + 1e-9)
    yy, xx = np.mgrid[0:H, 0:W]
    gfm = gf.copy()
    for t in (-3, -2, -1, 1, 2, 3):
        sx = np.clip(np.round(xx + t * nx).astype(int), 0, W - 1)
        sy = np.clip(np.round(yy + t * ny).astype(int), 0, H - 1)
        gfm = np.maximum(gfm, gf[sy, sx])
    # noise: white-noise gradient magnitude^2 at scale s ~ sn^2 / (4 pi s^4) (x2 for the max over 7)
    nf2 = 2 * sn**2 / (4 * np.pi * SF**4)
    nc = sn / np.sqrt(4 * np.pi * SC**4)
    gfc = np.sqrt(np.maximum(gfm**2 - nf2, 0))
    ib = np.zeros_like(gc, bool)
    ib[y0:y1, x0:x1] = True
    thr = max(8 * nc, 0.8)  # coarse edge must stand well above noise (A >~ 8 grey levels)
    e = ib & nms & (coh >= 0.5) & (gc >= thr)
    r = gfc[e] / gc[e]
    r = np.clip(r, 1.0005, None)
    sb2 = (SC**2 - r**2 * SF**2) / (r**2 - 1)
    sb = np.sqrt(np.clip(sb2, 0.25, 100))
    w = gc[e]
    out = dict(n_edge=int(e.sum()))
    if e.sum() < 20:
        return out, None
    o = np.argsort(sb)
    cw = np.cumsum(w[o]) / w.sum()
    out['maj_blur'] = float(sb[o][np.searchsorted(cw, 0.5)])
    out['maj_blur25'] = float(sb[o][np.searchsorted(cw, 0.25)])
    out['sharp_w'] = float(w[sb < SHARP_SB].sum() / w.sum())
    out['soft_w'] = float(w[sb > SOFT_SB].sum() / w.sum())
    # cells: weighted median blur per cell with >= 6 edge points
    ey, ex = np.nonzero(e)
    ci, cj = (ey - y0) // CELL, (ex - x0) // CELL
    nci, ncj = (y1 - y0 + CELL - 1) // CELL, (x1 - x0 + CELL - 1) // CELL
    grid = np.full((nci, ncj), np.nan)
    for i in range(nci):
        for j in range(ncj):
            m = (ci == i) & (cj == j)
            if m.sum() >= 6:
                grid[i, j] = np.median(sb[m])
    fin = np.isfinite(grid)
    out['cells'] = int(nci * ncj)
    out['cells_edge'] = int(fin.sum())
    out['cells_sharp'] = float((grid[fin] < SHARP_SB).sum() / (nci * ncj))
    out['cells_soft'] = float((grid[fin] > SOFT_SB).sum() / (nci * ncj))
    return out, grid


def ridge_share(y, box):
    """share of fine sharp-edge pixels (focus_abs selection) that sit on a thin line"""
    x0, y0, x1, y1 = box
    gx, gy = F._grads(y)
    m = np.hypot(gx, gy)
    jxx, jyy, jxy = F._gblur(gx * gx, 1.5), F._gblur(gy * gy, 1.5), F._gblur(gx * gy, 1.5)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-6)
    rng = sharp.local_range(y)
    cand = np.zeros_like(m, bool)
    cand[y0:y1, x0:x1] = True
    cand &= (coh >= F.COH) & (rng >= F.FLOOR)
    if cand.sum() < 100:
        return dict(ridge=np.nan, n_sel=int(cand.sum()))
    sel = cand & (m >= np.quantile(m[cand], 0.9)) & (m / np.maximum(rng, 1) >= 0.22)
    sy_, sx_ = np.nonzero(sel)
    if len(sy_) < 20:
        return dict(ridge=np.nan, n_sel=int(len(sy_)))
    H, W = y.shape
    ux, uy = gx[sel] / (m[sel] + 1e-9), gy[sel] / (m[sel] + 1e-9)
    part = np.zeros(len(sy_), bool)
    for t in range(2, 10):
        for sgn in (1, -1):
            px = np.clip(np.round(sx_ + sgn * t * ux).astype(int), 0, W - 1)
            py = np.clip(np.round(sy_ + sgn * t * uy).astype(int), 0, H - 1)
            dot = gx[py, px] * ux + gy[py, px] * uy
            part |= dot < -0.5 * m[sel]  # strong gradient pointing the other way: the far side of a line
    return dict(ridge=float(part.mean()), n_sel=int(len(sy_)))


def job(r):
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
        W, H, _ = tjdec.header(jpg)
        R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
        y = tjdec.decode_gray(jpg, R).astype(np.float32)
        box = tuple(int(round(v)) for v in (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
        sn = F.noise_sigma(y)
        o, _ = edge_blur(y, box, sn)
        o.update(ridge_share(y, box))
        return dict(key=r['key'], sn2=sn, **o)
    except Exception as e:
        return dict(key=r['key'], err=repr(e))


def main():
    d = pd.read_csv(f'{PATHS.RAWS}/park1-work/anchor/focus_abs_rated.csv')
    # plus burst 6464-6484 (unrated, known story)
    fa = pd.read_csv(f'{PATHS.RAWS}/park1-work/focus_abs/park1_focus_abs.csv')
    b = fa[(fa.dir == '100EOSR5') & fa.file.between('R52_6464.CR3', 'R52_6484.CR3')].copy()
    bb = b.af_boxes.str.split(',', expand=True).astype(float)
    b['bx0'], b['by0'], b['bx1'], b['by1'] = bb[0], bb[1], bb[2], bb[3]
    b['key'] = 'burst:' + b.file
    b['rating'] = ''
    b['round'] = 0
    b = b.rename(columns={'fa_p': 'p_oof'})
    rows = pd.concat(
        [
            d,
            b[
                [
                    'key',
                    'dir',
                    'file',
                    'iso',
                    'rating',
                    'round',
                    'bx0',
                    'by0',
                    'bx1',
                    'by1',
                    'fa_tile75',
                    'fa_tiles',
                    'fa_hf',
                    'p_oof',
                ]
            ],
        ],
        ignore_index=True,
    )
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        m = pd.DataFrame(list(ex.map(job, rows.to_dict('records'), chunksize=2)))
    rows = rows.merge(m, on='key')
    rows.to_csv(os.path.join(HERE, 'cover_feat.csv'), index=False)
    print('errors', rows.err.notna().sum() if 'err' in rows else 0)


if __name__ == '__main__':
    main()
