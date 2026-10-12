#!/usr/bin/env python3
"""Extract real noise fields from park1 field frames (R5 II, RF100-500, Fine Detail / sharpness 4,
High ISO NR off: the same rendering as the screen batches) at ISO 1600, 3200, 6400 and 12800.

usage: python3 analysis-scripts/sharp2/noise_fields.py [-j N] [--per-iso 400]

Per frame: a 1/4-scale grey decode finds smooth 256 x 256 px tiles (defocused background:
2nd-98th percentile range of the 1/4-scale block < 14 grey levels, mean grey 35-215).
Each tile is decoded at full resolution with a 24 px margin, a heavy Gaussian blur
(sigma 8 px) is subtracted, and the centre 256 x 256 px residual is kept: it holds the
noise including its spatial correlation (demosaic, JPEG, sharpening), minus any smooth
background shading. Tiles with structure are rejected (std > 1.2 x the MAD-based std,
i.e. heavy tails).
Output: CACHE/noise_iso<ISO>.npy (float16, N x 256 x 256) and CACHE/noise_tiles.csv
(frame, ISO, tile position, grey mean, residual std, MAD std, lag-1 autocorrelation).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

REPO = PATHS.REPO
sys.path.insert(0, REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402

sys.path.insert(0, os.path.join(REPO, 'analysis-scripts/sharp2'))
from cands import gblur  # noqa: E402

CACHE = f'{PATHS.DATA}/_sharp2_cache'
RAWS = f'{PATHS.RAWS}/shoots/park1'
T, M = 256, 24
ISOS = (1600, 3200, 6400, 12800)


def one(a):
    path, iso, maxt = a
    try:
        jpg = af_bird.read_cr3(path)[1]
    except Exception:
        return []
    q = tjdec.decode(jpg, scale=4, gray=True).astype(np.float32)
    H, W = q.shape
    tq = T // 4
    cand = []
    for yy in range(M // 4 + 1, H - tq - M // 4 - 1, tq):
        for xx in range(M // 4 + 1, W - tq - M // 4 - 1, tq):
            b = q[yy : yy + tq, xx : xx + tq]
            lo, hi = np.percentile(b, [2, 98])
            if hi - lo < 14 and 35 <= b.mean() <= 215:
                cand.append((hi - lo, xx * 4, yy * 4))
    cand.sort()
    rng = np.random.default_rng(abs(hash(path)) % 2**32)
    if len(cand) > 3 * maxt:
        cand = [cand[i] for i in sorted(rng.choice(len(cand), 3 * maxt, replace=False))]
    out = []
    for _, x0, y0 in cand:
        g = tjdec.decode_gray(jpg, (x0 - M, y0 - M, x0 + T + M, y0 + T + M)).astype(np.float32)
        if g.shape != (T + 2 * M, T + 2 * M):
            continue
        r = (g - gblur(g, 8.0))[M : M + T, M : M + T]
        sd = float(r.std())
        mad = float(1.4826 * np.median(np.abs(r - np.median(r))))
        if mad <= 0 or sd > 1.2 * mad:
            continue
        ac = float(np.mean(r[:, 1:] * r[:, :-1]) / np.mean(r * r))
        out.append(
            dict(
                frame=os.path.basename(path),
                iso=iso,
                x0=x0,
                y0=y0,
                grey=float(g.mean()),
                std=sd,
                mad_std=mad,
                ac1=ac,
                tile=r.astype(np.float16),
            )
        )
        if len(out) >= maxt:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=max(1, os.cpu_count() - 2))
    ap.add_argument('--per-iso', type=int, default=400)
    a = ap.parse_args()
    f = pd.read_csv(os.path.join(REPO, 'field/park1/frames.csv'), low_memory=False)
    rows, tiles = [], {}
    for iso in ISOS:
        g = f[f.iso == iso].sample(frac=1, random_state=iso)
        jobs = [(os.path.join(RAWS, r.dir, r.file), iso, 3) for r in g.itertuples()][: max(60, a.per_iso // 2)]
        got = []
        with ProcessPoolExecutor(a.j) as ex:
            for res in ex.map(one, jobs, chunksize=2):
                got += res
        got = got[: a.per_iso]
        tiles[iso] = np.stack([t.pop('tile') for t in got]) if got else np.zeros((0, T, T), np.float16)
        np.save(os.path.join(CACHE, f'noise_iso{iso}.npy'), tiles[iso])
        rows += got
        print(f'ISO {iso}: {len(got)} tiles from {len(set(t["frame"] for t in got))} frames', flush=True)
    t = pd.DataFrame(rows)
    t.to_csv(os.path.join(CACHE, 'noise_tiles.csv'), index=False)
    t['gbin'] = pd.cut(t.grey, [0, 60, 100, 140, 180, 255])
    print(
        t.groupby('iso')
        .agg(
            tiles=('std', 'size'),
            frames=('frame', 'nunique'),
            std_med=('std', 'median'),
            std_q25=('std', lambda v: v.quantile(0.25)),
            std_q75=('std', lambda v: v.quantile(0.75)),
            ac1=('ac1', 'median'),
            grey=('grey', 'median'),
        )
        .round(2)
        .to_string()
    )
    print(
        t.pivot_table(index='iso', columns='gbin', values='std', aggfunc='median', observed=True).round(2).to_string()
    )


if __name__ == '__main__':
    main()
