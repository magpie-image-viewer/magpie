#!/usr/bin/env python3
"""Compare field/fastbox.py (and fastsharp.py when present) with focus_abs / sharp on real frames.

usage: check_fastbox.py MANIFEST.csv [--n N] [-j 4] [--detail]

For each manifest frame with a single AF box: the crop decoded as frame.analyse does
(sharp.region, tjdec.decode_gray), then focus_abs.measure vs fastbox.measure (every fa_* key)
and, with --detail, tile_values, outline_points (all arrays) and noise_sigma one by one.
Prints the number of frames with identical values and the largest differences per key.
"""
import argparse, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
from core import af_bird                                   # noqa: E402
from field import fastbox, focus_abs as fa, sharp, tjdec   # noqa: E402
try:
    from field import fastsharp                            # noqa: E402
except ImportError:
    fastsharp = None

def crop_of(p, ab):
    _, jpg = af_bird.read_cr3(p)
    W, H, _ = tjdec.header(jpg)
    b = tuple(float(v) for v in ab.split(','))
    b = (max(0, b[0]), max(0, b[1]), min(W, b[2]), min(H, b[3]))
    R, bb = sharp.region(b, W, H)
    return tjdec.decode_gray(jpg, R), (bb[0] - R[0], bb[1] - R[1], bb[2] - R[0], bb[3] - R[1])


def one(args):
    p, ab, iso, detail = args
    crop, box = crop_of(p, ab)
    out = dict(path=p)
    ref, got = fa.measure(crop, box, iso), fastbox.measure(crop, box, iso)
    for k in ref:
        out['ref_' + k], out['got_' + k] = ref[k], got[k]
    if fastsharp is not None:
        mr, mg = sharp.measures(crop, box), fastsharp.measures(crop, box)
        for k in mr:
            out['ref_' + k], out['got_' + k] = mr[k], mg[k]
    if detail:
        y = np.asarray(crop, np.float32)
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
        if x1 - x0 >= 32 and y1 - y0 >= 32:
            b = (x0, y0, x1, y1)
            out['tv_same'] = fa.tile_values(y, b) == fastbox.tile_values(y, b)
            sn = fa.noise_sigma(y)
            P, Q = fa.outline_points(y, b, sn), fastbox.outline_points(y, b, sn)
            out['ob_same'] = (P is None and Q is None) or (P is not None and Q is not None and
                                                           all(np.array_equal(P[k], Q[k]) for k in P))
            h1, h2 = fa.hf_snr(y[y0:y1, x0:x1], sn), fastbox.hf_snr(y[y0:y1, x0:x1], sn)
            out['hf_same'] = h1 == h2 or (np.isnan(h1) and np.isnan(h2))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('manifest'); ap.add_argument('--n', type=int, default=0); ap.add_argument('-j', type=int, default=4)
    ap.add_argument('--detail', action='store_true'); ap.add_argument('--out', default='')
    a = ap.parse_args()
    print('fastbox:', fastbox.available, fastbox.reason)
    d = pd.read_csv(a.manifest)
    d = d[d.af_box.notna()]
    if a.n:
        d = d.iloc[np.linspace(0, len(d) - 1, a.n).astype(int)]
    with ProcessPoolExecutor(a.j) as pool:
        rows = list(pool.map(one, zip(d.path, d.af_box, d.iso.astype(float), [a.detail] * len(d)), chunksize=4))
    df = pd.DataFrame(rows)
    if a.out:
        df.to_csv(a.out, index=False)
    print(f'{len(df)} frames')
    for c in [c[4:] for c in df.columns if c.startswith('ref_')]:
        r, g = df['ref_' + c], df['got_' + c]
        if r.dtype == object or g.dtype == object:
            same = (r.astype(str) == g.astype(str))
            print(f'  {c:14s} identical {same.sum()}/{len(df)}')
            continue
        r, g = r.astype(float), g.astype(float)
        both_nan = r.isna() & g.isna()
        same = (r == g) | both_nan
        rel = ((r - g).abs() / r.abs().clip(lower=1e-12)).where(~both_nan, 0)
        print(f'  {c:14s} identical {same.sum()}/{len(df)}  max rel diff {rel.max():.3g}  '
              f'nan mismatch {(r.isna() != g.isna()).sum()}')
    for c in ('tv_same', 'ob_same', 'hf_same'):
        if c in df:
            print(f'  {c}: {int(df[c].sum())}/{df[c].notna().sum()}')


if __name__ == '__main__':
    main()
