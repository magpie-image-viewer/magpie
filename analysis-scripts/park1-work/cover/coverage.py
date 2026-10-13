#!/usr/bin/env python3
""" "How much of the AF box is sharp": sharp-detail coverage of the box's structure.

32 px cells over the box.
  structure cell: >= 20 px of coherent edge at a coarse scale (gradient of the
                  sigma-2 blurred image >= max(1.5, 3 x its flat-area level), local
                  range >= max(40, 6 sn)). Soft edges count here: a defocused bird
                  still has its outline and markings.
  sharp cell:     >= 8 px of fine coherent edge with steepness >= 0.22 and
                  |grad| >= 4 sn (focus_abs-style, absolute, no per-box quantile).
  line cell:      a sharp cell whose sharp pixels are mostly on a thin line
                  (opposite-gradient partner 2-9 px along the normal: grass, twig).
cov     = sharp cells / structure cells
cov_nl  = sharp cells that are not line cells / structure cells
Writes coverage_feat.csv (strong_feat.csv + these columns).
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
CELL = 32


def line_partner(gx, gy, m, sel):
    sy_, sx_ = np.nonzero(sel)
    H, W = m.shape
    ux, uy = gx[sel] / (m[sel] + 1e-9), gy[sel] / (m[sel] + 1e-9)
    part = np.zeros(len(sy_), bool)
    for t in range(2, 10):
        for sgn in (1, -1):
            px = np.clip(np.round(sx_ + sgn * t * ux).astype(int), 0, W - 1)
            py = np.clip(np.round(sy_ + sgn * t * uy).astype(int), 0, H - 1)
            part |= (gx[py, px] * ux + gy[py, px] * uy) < -0.5 * m[sel]
    out = np.zeros(m.shape, bool)
    out[sy_[part], sx_[part]] = True
    return out


def coverage(y, box, sn):
    x0, y0, x1, y1 = box
    gx, gy = F._grads(y)
    m = np.hypot(gx, gy)
    jxx, jyy, jxy = F._gblur(gx * gx, 1.5), F._gblur(gy * gy, 1.5), F._gblur(gx * gy, 1.5)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-6)
    rng = sharp.local_range(y)
    ys = F._gblur(y, 2.0)
    sx, sy = F._grads(ys)
    ms = np.hypot(sx, sy)
    # flat-area level of the coarse gradient: median over the flattest quarter of 16 px blocks
    H, W = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    rb = rng[:H, :W].reshape(H // 16, 16, W // 16, 16).mean((1, 3))
    mb = np.median(ms[:H, :W].reshape(H // 16, 16, W // 16, 16).transpose(0, 2, 1, 3).reshape(H // 16, W // 16, -1), -1)
    gn = float(np.median(mb[rb <= np.quantile(rb, 0.25)]))
    rmin = max(40.0, 6 * sn)
    struct = (ms >= max(1.5, 3 * gn)) & (coh >= 0.5) & (rng >= rmin)
    shp = (coh >= F.COH) & (rng >= F.FLOOR) & (m / np.maximum(rng, 1) >= 0.22) & (m >= 4 * sn)
    shp[:, :x0] = shp[:, x1:] = False
    shp[:y0] = shp[y1:] = False
    line = line_partner(gx, gy, m, shp)
    n_s = n_sh = n_nl = 0
    for ty in range(y0, y1 - CELL // 2, CELL):
        for tx in range(x0, x1 - CELL // 2, CELL):
            sl = (slice(ty, min(ty + CELL, y1)), slice(tx, min(tx + CELL, x1)))
            st = struct[sl].sum() >= 20
            ns = shp[sl].sum()
            sh = ns >= 8
            n_s += st or sh
            n_sh += sh
            n_nl += sh and line[sl].sum() < 0.6 * ns
    return dict(
        gn=gn,
        n_struct=n_s,
        n_sharpc=n_sh,
        n_nlc=n_nl,
        cov=n_sh / n_s if n_s else np.nan,
        cov_nl=n_nl / n_s if n_s else np.nan,
    )


def job(r):
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
        W, H, _ = tjdec.header(jpg)
        R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
        y = tjdec.decode_gray(jpg, R).astype(np.float32)
        box = tuple(int(round(v)) for v in (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
        return dict(key=r['key'], **coverage(y, box, F.noise_sigma(y)))
    except Exception as e:
        return dict(key=r['key'], err=repr(e))


def main():
    d = pd.read_csv(os.path.join(HERE, 'strong_feat.csv')).drop(columns=['err'], errors='ignore')
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        m = pd.DataFrame(list(ex.map(job, d.to_dict('records'), chunksize=2)))
    d = d.merge(m, on='key')
    d.to_csv(os.path.join(HERE, 'coverage_feat.csv'), index=False)
    print('errors', d.err.notna().sum() if 'err' in d else 0, d.err.dropna().head(3).tolist() if 'err' in d else '')


if __name__ == '__main__':
    main()
