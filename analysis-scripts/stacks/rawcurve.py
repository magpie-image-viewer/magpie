#!/usr/bin/env python3
# THROWAWAY spike (stack-eval): prototype code, not part of the runtime.
"""RAW band-pass sharpness per frame (the basis of the agent labels; these are agent labels, not human ratings).

For every frame of frames_scored.csv: rawpy (LibRaw) reads the Bayer mosaic (raw_image_visible), the black
level of each channel is subtracted, the two green sites of every 2 x 2 block are averaged into a half-resolution
green plane. The region of interest is the frame's own AF box (column box, in the coordinates of the full-size
image; moved to the visible raw area by the crop margin difference, then halved). Inside the ROI:

  d    = G_sigma1 - G_sigma2 of the green plane (sigma 1.0 and 2.0 half-resolution px, separable Gaussian, edge
         replicated; the plane is read with a 12 px margin around the ROI so the ROI has no border effect)
  cell energies = mean d^2 per 16 x 16 px cell of the ROI; the lowest 10 % of cells are the flat reference
  noise variance = (1.4826 * MAD of d in those cells)^2
  e_raw  = mean(d^2 in the ROI) / (mean green level in the ROI)^2
  e      = max(0, mean(d^2) - noise variance) / (mean green level)^2     (contrast-normalised, noise-corrected)

The box of a tripod stack is expected to be constant; the per-frame box is used anyway and `box_moves` in the
stack summary of eval_stacks.py says whether it moved.

usage: rawcurve.py --scored frames_scored.csv --root SET=FOLDER [--root ...] --out curves.csv [-j 12]
The raw files are opened read only.
"""
import argparse, os, sys
import numpy as np
import pandas as pd

SIG = (1.0, 2.0)        # sigma of the two Gaussians, half-resolution px
CELL = 16               # flat-reference cell size, half-resolution px
FLAT_Q = 0.10           # share of lowest-energy cells used as the flat reference
MARGIN = 12             # read margin around the ROI, half-resolution px (6 sigma of the wide Gaussian)


def gauss(a, s):
    """separable Gaussian blur of the 2-D float32 array a, sigma s px, radius 4 s, edge replicated"""
    r = int(np.ceil(4 * s))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k = (k / k.sum()).astype(np.float32)
    for ax in (0, 1):
        p = np.pad(a, [(r, r) if i == ax else (0, 0) for i in range(2)], mode='edge')
        n = a.shape[ax]
        out = np.zeros_like(a)
        for i, w in enumerate(k):
            out += w * (p[i:i + n] if ax == 0 else p[:, i:i + n])
        a = out
    return a


def green_plane(raw, x0, y0, x1, y1):
    """half-resolution green of the visible raw region [x0, x1) x [y0, y1) (even origin), black subtracted;
    raw = an open rawpy handle. Returns float32 array and the region origin."""
    import rawpy  # noqa: F401
    vis = raw.raw_image_visible
    col = raw.raw_colors_visible
    bl = np.asarray(raw.black_level_per_channel, np.float32)
    H, W = vis.shape
    x0, y0 = max(0, x0) & ~1, max(0, y0) & ~1
    x1, y1 = min(W, x1) & ~1, min(H, y1) & ~1
    v = vis[y0:y1, x0:x1].astype(np.float32) - bl[col[y0:y1, x0:x1]]
    c = col[y0:y1, x0:x1]
    g = np.where((c == 1) | (c == 3), v, 0.0)
    # the two green sites of each 2 x 2 block (RGGB-like: colours 1 and 3 are the greens of RGBG)
    G = (g[0::2, 0::2] + g[0::2, 1::2] + g[1::2, 0::2] + g[1::2, 1::2]) * 0.5
    return G, x0, y0


def band_energy(path, box, crop_shift):
    """(e, e_raw, noise_var, level) of one frame; box = (x0, y0, x1, y1) in full-size image px"""
    import rawpy
    with rawpy.imread(path) as raw:
        sz = raw.sizes
        dx = sz.crop_left_margin - sz.left_margin
        dy = sz.crop_top_margin - sz.top_margin
        bx0, by0, bx1, by1 = [int(round(v)) for v in box]
        rx0, ry0, rx1, ry1 = bx0 + dx, by0 + dy, bx1 + dx, by1 + dy
        m = 2 * MARGIN
        G, ox, oy = green_plane(raw, rx0 - m, ry0 - m, rx1 + m, ry1 + m)
    # ROI in half-resolution coordinates of G
    hx0, hy0 = (rx0 - ox) // 2, (ry0 - oy) // 2
    hx1, hy1 = (rx1 - ox) // 2, (ry1 - oy) // 2
    hx0, hy0 = max(0, hx0), max(0, hy0)
    hx1, hy1 = min(G.shape[1], hx1), min(G.shape[0], hy1)
    d = gauss(G, SIG[0]) - gauss(G, SIG[1])
    dr = d[hy0:hy1, hx0:hx1]
    lev = float(G[hy0:hy1, hx0:hx1].mean())
    if dr.size < CELL * CELL or lev <= 0:
        return np.nan, np.nan, np.nan, lev
    ch, cw = dr.shape[0] // CELL, dr.shape[1] // CELL
    cells = dr[:ch * CELL, :cw * CELL].reshape(ch, CELL, cw, CELL).transpose(0, 2, 1, 3).reshape(ch * cw, CELL * CELL)
    ce = (cells ** 2).mean(1)
    lo = np.argsort(ce)[:max(1, int(round(FLAT_Q * len(ce))))]
    flat = cells[lo].ravel()
    nv = (1.4826 * np.median(np.abs(flat - np.median(flat)))) ** 2
    en = float((dr ** 2).mean())
    return max(0.0, en - nv) / lev ** 2, en / lev ** 2, float(nv), lev


def _work(a):
    path, box = a
    try:
        return band_energy(path, box, None)
    except Exception as e:
        print('error', path, type(e).__name__, e, file=sys.stderr)
        return (np.nan, np.nan, np.nan, np.nan)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scored', required=True)
    ap.add_argument('--root', action='append', required=True, help='SET=FOLDER holding the raw files (or links)')
    ap.add_argument('--out', required=True)
    ap.add_argument('-j', type=int, default=12)
    a = ap.parse_args()
    roots = dict(s.split('=', 1) for s in a.root)
    d = pd.read_csv(a.scored)
    d = d[d['set'].isin(roots)].reset_index(drop=True)
    jobs = [(os.path.join(roots[r['set']], r['file']), [float(v) for v in str(r['box']).split(',')])
            for _, r in d.iterrows()]
    from multiprocessing import Pool
    with Pool(a.j) as p:
        res = p.map(_work, jobs, chunksize=2)
    res = np.array(res)
    o = d[['set', 'stack', 'idx', 'file', 'box']].copy()
    o['e'], o['e_raw'], o['noise_var'], o['level'] = res.T
    o.to_csv(a.out, index=False)
    print(len(o), 'frames ->', a.out)


if __name__ == '__main__':
    main()
