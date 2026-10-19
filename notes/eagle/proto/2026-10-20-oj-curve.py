#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study: one fixed Canon tone curve, pooled, label free.
"""Fits ONE monotone curve from absolute linear luma to the camera JPEG's grey, pooled over every frame below ISO 1600 that
2026-10-20-oj-score.py kept (pair crops and card sweeps). No pick is read. The curve is a lookup table (xp = log2 luma, fp =
grey) used as the 'Pc' input of 2026-10-20-oj-arms.py: grey = interp(log2 y, xp, fp), rounded. Like the Exposure Tone, it reads
the absolute luma (1.0 = white level after WB), so it is anchored to the camera's exposure; unlike the Exposure Tone (a two-
parameter log-logistic fit of the same data in 5aq) it keeps the curve's exact shape (toe, shoulder).

Per frame: 4 x 4 block means of y_shr and of the JPEG grey (the camera's blocks of the same pixels; registration 0.02 px).
Pooled: 96 equal-count bins in log2 y, the median grey per bin, made monotone (running max). Also reports the rms of the
per-block residual and of the Exposure Tone against this curve, and the Picture Style of the frames is not read here (5aq:
Fine Detail on 99.6 % of the owner's files; every low-ISO pair frame is Fine Detail).
usage: oj-curve.py --scores scores.json --npz-dir DIR --out curve.json"""

import argparse
import json
import os

import numpy as np


def block_means(a, b=4):
    h, w = (a.shape[0] // b) * b, (a.shape[1] // b) * b
    return a[:h, :w].reshape(h // b, b, w // b, b).mean((1, 3)).ravel()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz-dir', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--bins', type=int, default=96)
    a = ap.parse_args()
    cache = json.load(open(a.scores))
    X, Y, n = [], [], 0
    for e in cache.values():
        for fr in e['frames']:
            nm = fr.get('npz') if fr else None
            if not nm:
                continue
            z = np.load(os.path.join(a.npz_dir, nm))
            y = block_means(np.asarray(z['y_shr'], np.float64))
            j = block_means(np.asarray(z['jpg'], np.float64))
            ok = y > 1e-5
            X.append(
                np.log2(y[ok])[::4]
            )  # every 4th block keeps the pool small; blocks of one frame are correlated anyway
            Y.append(j[ok][::4])
            n += 1
    X, Y = np.concatenate(X), np.concatenate(Y)
    o = np.argsort(X)
    X, Y = X[o], Y[o]
    edges = np.linspace(0, len(X), a.bins + 1).astype(int)
    xp = np.array([np.median(X[i:j]) for i, j in zip(edges[:-1], edges[1:])])
    fp = np.maximum.accumulate(np.array([np.median(Y[i:j]) for i, j in zip(edges[:-1], edges[1:])]))
    xp = np.maximum.accumulate(xp) + np.arange(len(xp)) * 1e-9
    res = Y - np.interp(X, xp, fp)
    v = (2.0**X / 0.1058) ** 1.10
    et = 275 * v / (v + 1)
    print(
        f'{n} frames, {len(X)} blocks; rms residual to the pooled curve {np.sqrt(np.mean(res**2)):.2f} grey; '
        f'Exposure Tone vs the curve rms {np.sqrt(np.mean((et - np.interp(X, xp, fp)) ** 2)):.2f} grey'
    )
    for q in (-10, -8, -6, -4, -3, -2, -1, 0):
        vv = (2.0**q / 0.1058) ** 1.10
        print(f'  log2 y {q:+d}: curve {np.interp(q, xp, fp):6.1f}  Exposure Tone {275 * vv / (vv + 1):6.1f}')
    json.dump(dict(xp=xp.tolist(), fp=fp.tolist(), frames=n), open(a.out, 'w'), indent=1)


if __name__ == '__main__':
    main()
