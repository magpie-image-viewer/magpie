"""THROWAWAY research spike (branch spike-dpraw): disparity between the A and B green planes of Dual Pixel RAW zones.

Stage 1 of the analysis: reads the zone cache of dp_cache.py and the per-frame tables, and writes
<outdir>/disp.npz with, per frame f and zone z:
  d[v, f, z, 0|1|2] (v = LPW variant)   horizontal shift (raw px) from G1, G2 and G1+G2 combined
  pk[v, f, z, 0|1|2]  peak normalised cross-correlation
  cv[v, f, z]        curvature of the combined peak (2*y0 - y-1 - y1, correlation units per lag^2)
  edge[v, f, z]       1 when the combined peak sits at the end of the lag range (the shift is a lower bound)
  blk[f, 2, 2]     optical-black means used (track AB, A) x (G1, G2)
Convention: d is the lag L (raw px, positive = to the right in the sensor frame) that maximises the correlation of A(x)
with B(x + L), B = AB - A. Each plane is high-passed (minus a 33 plane-px running mean along the row) and the score is
the zero-mean normalised correlation over the 144 x 144 plane-px core of the tile, so the same pixels are used at every
ISO and no edge or texture is picked inside a window.

Usage: dp_disp.py <labels.csv> <cachedir> <outdir>
"""

import csv
import os
import sys

import numpy as np

HPW = 33  # running-mean width (plane px) subtracted along the row
LAG = 16  # largest lag, plane px (32 raw px)
PAD = 16  # plane-px margin in the cached window
CORE = 144  # plane-px width of the tile
LPW = (1, 7)  # variants: 0 = high-pass only, 1 = 7 x 7 plane-px box smoothing, then the high-pass


def hp_rows(x):
    """row-wise high-pass: x minus its running mean of width HPW along the last axis (edge-replicated)"""
    h = HPW // 2
    p = np.concatenate([np.repeat(x[..., :1], h, -1), x, np.repeat(x[..., -1:], h, -1)], -1)
    c = np.cumsum(p, -1)
    c = np.concatenate([np.zeros_like(c[..., :1]), c], -1)
    m = (c[..., HPW:] - c[..., :-HPW]) / HPW
    return x - m


def box_smooth(x, w, axis):
    """running mean of width w (odd) along axis, edge-replicated; w = 1 returns x"""
    if w <= 1:
        return x
    h = w // 2
    x = np.moveaxis(x, axis, -1)
    p = np.concatenate([np.repeat(x[..., :1], h, -1), x, np.repeat(x[..., -1:], h, -1)], -1)
    c = np.cumsum(p, -1)
    c = np.concatenate([np.zeros_like(c[..., :1]), c], -1)
    return np.moveaxis((c[..., w:] - c[..., :-w]) / w, -1, axis)


def disparity(A, B, lpw=1):
    """shift between A and B planes. A, B: float [Z, 2, 144, 176] (zone, G1/G2, rows, padded columns). lpw: width
    (plane px) of a box smoothing in both directions applied before the high-pass (1 = none).
    Returns d [Z,3] raw px, pk [Z,3], curv [Z], edge [Z]."""
    Ah = hp_rows(box_smooth(box_smooth(A, lpw, -1), lpw, -2))
    Bh = hp_rows(box_smooth(box_smooth(B, lpw, -1), lpw, -2))
    a = Ah[..., PAD : PAD + CORE]
    aa = (a * a).sum((-1, -2))  # [Z,2]
    lags = np.arange(-LAG, LAG + 1)
    num = np.zeros(A.shape[:2] + (len(lags),))
    bb = np.zeros_like(num)
    for k, L in enumerate(lags):
        b = Bh[..., PAD + L : PAD + L + CORE]
        num[..., k] = (a * b).sum((-1, -2))
        bb[..., k] = (b * b).sum((-1, -2))
    ncc = [num[:, 0] / np.sqrt(aa[:, :1] * bb[:, 0] + 1e-9), num[:, 1] / np.sqrt(aa[:, 1:] * bb[:, 1] + 1e-9)]
    ncc.append(num.sum(1) / np.sqrt(aa.sum(1, keepdims=True) * bb.sum(1) + 1e-9))
    Z = A.shape[0]
    d = np.zeros((Z, 3))
    pk = np.zeros((Z, 3))
    cv = np.zeros(Z)
    edge = np.zeros(Z)
    for j, y in enumerate(ncc):
        k = np.argmax(y, 1)
        ki = np.clip(k, 1, len(lags) - 2)
        ym, y0, yp = y[np.arange(Z), ki - 1], y[np.arange(Z), ki], y[np.arange(Z), ki + 1]
        den = ym - 2 * y0 + yp
        dl = np.where(np.abs(den) > 1e-12, 0.5 * (ym - yp) / np.where(den == 0, 1, den), 0.0)
        dl = np.where((k == 0) | (k == len(lags) - 1), 0.0, np.clip(dl, -1, 1))
        d[:, j] = 2.0 * (lags[k] + dl)  # raw px
        pk[:, j] = y[np.arange(Z), k]
        if j == 2:
            cv = -den
            edge = ((k == 0) | (k == len(lags) - 1)).astype(float)
    return d, pk, cv, edge


def main():
    lab, cache, out = sys.argv[1:4]
    os.makedirs(out, exist_ok=True)
    rows = [r for r in csv.DictReader(open(lab))]
    names = []
    for r in rows:
        n = os.path.basename(r["path"])[:-4]
        if os.path.exists(os.path.join(cache, n + ".npy")):
            names.append((n, r))
    F = len(names)
    Z = 35
    NV = len(LPW)
    D = np.zeros((NV, F, Z, 3))
    PK = np.zeros((NV, F, Z, 3))
    CV = np.zeros((NV, F, Z))
    ED = np.zeros((NV, F, Z))
    BLK = np.zeros((F, 2, 2))
    SH = np.zeros(
        (F, Z)
    )  # sharpness of the A+B image per tile: mean squared second difference (rows and columns), G1 and G2
    FLAT = np.zeros((F, 2))  # B/A mean ratio in the flat zones (G1, G2), black from the optical-black strip
    key = []
    for i, (n, r) in enumerate(names):
        z = np.load(os.path.join(cache, n + ".npy")).astype(np.float64)  # [Z,2,2,144,176]
        ob = np.load(os.path.join(cache, n + "_ob.npy"))  # [track, phase]
        blk = np.array([[ob[0, 1], ob[0, 2]], [ob[1, 1], ob[1, 2]]])
        BLK[i] = blk
        AB = z[:, :, 0] - blk[0][None, :, None, None]
        A = z[:, :, 1] - blk[1][None, :, None, None]
        B = AB - A
        for v, w in enumerate(LPW):
            d, pk, cv, ed = disparity(A, B, w)
            D[v, i], PK[v, i], CV[v, i], ED[v, i] = d, pk, cv, ed
        core = slice(PAD, PAD + CORE)
        sd = hp_rows(AB)[..., core].std((-1, -2))[:, 0]
        flat = sd <= np.percentile(sd, 25)
        FLAT[i] = [B[flat, p][..., core].mean() / A[flat, p][..., core].mean() for p in (0, 1)]
        ddx = AB[..., :, 2:] - 2 * AB[..., :, 1:-1] + AB[..., :, :-2]
        ddy = AB[..., 2:, :] - 2 * AB[..., 1:-1, :] + AB[..., :-2, :]
        SH[i] = (ddx[..., PAD - 1 : PAD - 1 + CORE] ** 2).mean((-1, -2, -3)) + (
            ddy[..., :, PAD : PAD + CORE] ** 2
        ).mean((-1, -2, -3))
        key.append(r["path"])
        if i % 20 == 0:
            print(i, F, flush=True)
    np.savez(os.path.join(out, "disp.npz"), d=D, pk=PK, cv=CV, edge=ED, blk=BLK, flat=FLAT, sh=SH, path=np.array(key))


if __name__ == "__main__":
    main()
