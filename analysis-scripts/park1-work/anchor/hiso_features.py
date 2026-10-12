#!/usr/bin/env python3
"""Candidate noise-robust focus features on the AF box, for every frame the user
rated (round 2: bird inside the box; round 1: the head), to find what separates
sharp from blurred at high ISO.

Every variant is the old edge steepness (|grad| / local range at the strongest
gradients, sharp.py) with one change:
  es{F}          baseline, local-range floor F (25/40/60)
  es40_top{P}    top P % of gradients instead of 10 %
  es40_g{S}      grey image pre-smoothed with a Gaussian of sigma S px (denoise)
  es40_b2        on the 2x2-binned image (noise / 2; widths in binned px)
  es40_coh{C}    only pixels whose gradient direction agrees with their
                 neighbourhood (structure-tensor coherence >= C); noise has
                 none, real edges ~1
  es40_cohg      coherence 0.5 on the sigma-0.7 smoothed image
Also: sn (noise sigma, flat areas), band powers of the box spectrum and
hf_snr (high-band power over the flat noise power), ring es / box es.

Output: hiso_features.csv next to this script.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys, json
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from field import tjdec, sharp

RAW = f'{PATHS.RAWS}/shoots/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
VIEW = PATHS.SCRATCH
R1 = os.path.join(HERE, 'anchor_joined.csv')
R2 = os.path.join(HERE, 'anchor2_joined.csv')
OUT = os.path.join(HERE, 'hiso_features.csv')


def gblur(a, s):
    r = max(1, int(np.ceil(3 * s)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k /= k.sum()
    p = np.pad(a, r, mode='edge')
    t = sum(k[i] * p[:, i : i + a.shape[1]] for i in range(2 * r + 1))
    return sum(k[i] * t[i : i + a.shape[0]] for i in range(2 * r + 1))


def grads(y):
    gx = np.zeros_like(y)
    gy = np.zeros_like(y)
    gx[:, 1:-1] = 0.5 * (y[:, 2:] - y[:, :-2])
    gy[1:-1, :] = 0.5 * (y[2:, :] - y[:-2, :])
    return gx, gy


def es_of(y, inb, floor=40, top=0.10, keep=None, k_range=sharp.K_RANGE):
    """median |grad| / local range over the top share of gradients inside inb"""
    gx, gy = grads(y)
    m = np.hypot(gx, gy)
    r = sharp.local_range(y, k_range)
    sel = inb & (r >= floor)
    sel[:2] = sel[-2:] = False
    sel[:, :2] = sel[:, -2:] = False
    if keep is not None:
        sel &= keep
    v = m[sel]
    if v.size < 30 / top:
        return float('nan')
    thr = np.quantile(v, 1 - top)
    s = sel & (m >= thr)
    return float(np.median(m[s] / r[s]))


def coherence(y, s=1.5):
    gx, gy = grads(y)
    jxx, jyy, jxy = gblur(gx * gx, s), gblur(gy * gy, s), gblur(gx * gy, s)
    return np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-6)


def noise_sigma(y):
    """noise sigma from the high-pass residual in the flattest quarter of 16 px blocks"""
    h = y - gblur(y, 1.0)
    H, W = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    rb = sharp.local_range(y)[:H, :W].reshape(H // 16, 16, W // 16, 16).mean((1, 3))
    hb = h[:H, :W].reshape(H // 16, 16, W // 16, 16).std((1, 3))
    q = rb <= np.quantile(rb, 0.25)
    return float(np.median(hb[q]) / 0.62)  # residual of sigma-1 blur keeps ~62 % of white-noise sigma


def bands(yb):
    """mean power in radial bands (cycles/px) over 128 px tiles of the box"""
    t = 128
    H, W = yb.shape
    if H < t or W < t:
        return {}
    win = np.outer(np.hanning(t), np.hanning(t))
    f = np.fft.fftfreq(t)
    rad = np.hypot(f[:, None], f[None, :])
    P = np.zeros((t, t))
    n = 0
    for i in range(0, H - t + 1, t):
        for j in range(0, W - t + 1, t):
            a = yb[i : i + t, j : j + t]
            P += np.abs(np.fft.fft2((a - a.mean()) * win)) ** 2
            n += 1
    P /= n
    out = {}
    for lo, hi, name in ((0.04, 0.08, 'p_lo'), (0.08, 0.16, 'p_mid'), (0.16, 0.30, 'p_hi'), (0.30, 0.50, 'p_top')):
        out[name] = float(P[(rad >= lo) & (rad < hi)].mean())
    return out


def feats(r):
    head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
    W, H, _ = tjdec.header(jpg)
    R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
    y = tjdec.decode_gray(jpg, R).astype(np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
    rows = np.arange(y.shape[0])[:, None]
    cols = np.arange(y.shape[1])[None, :]
    inb = (rows >= y0) & (rows < y1) & (cols >= x0) & (cols < x1)
    o = dict(key=r['key'])
    for f in (25, 40, 60):
        o[f'es{f}'] = es_of(y, inb, f)
    for p in (0.05, 0.20):
        o[f'es40_top{int(p * 100):02d}'] = es_of(y, inb, 40, p)
    ys = {}
    for s in (0.7, 1.2):
        ys[s] = gblur(y, s)
        o[f'es40_g{s}'] = es_of(ys[s], inb, 40)
    yb2 = sharp._bin2(y)
    inb2 = inb[: yb2.shape[0] * 2 : 2, : yb2.shape[1] * 2 : 2]
    o['es40_b2'] = es_of(yb2, inb2, 40, k_range=11)
    coh = coherence(y)
    for c in (0.3, 0.5, 0.7):
        o[f'es40_coh{c}'] = es_of(y, inb, 40, keep=coh >= c)
    o['es40_cohg'] = es_of(ys[0.7], inb, 40, keep=coherence(ys[0.7]) >= 0.5)
    o['ring_es40'] = es_of(y, ~inb, 40)
    o['bg'] = o['ring_es40'] / o['es40'] if o['es40'] else float('nan')
    o['sn'] = noise_sigma(y)
    o.update(bands(y[y0:y1, x0:x1]))
    if 'p_hi' in o:
        noise_p = o['sn'] ** 2 * (np.hanning(128) ** 2).sum() ** 2  # white noise power per bin under the window
        o['hf_snr'] = o['p_hi'] / noise_p
        o['hf_mid'] = (o['p_hi'] - noise_p) / o['p_mid']
    return o


def frames():
    fr = {}
    for d, fn in (('100EOSR5', 'f100.json'), ('101EOSR5', 'f101.json')):
        for f in json.load(open(os.path.join(VIEW, fn)))['frames']:
            fr[(d, f['file'])] = f
    return fr


def main():
    fr = frames()
    r2 = pd.read_csv(R2)
    r2 = r2.assign(round=2, bx0=r2.x0, by0=r2.y0, bx1=r2.x1, by1=r2.y1)[
        ['round', 'dir', 'file', 'iso', 'rating', 'bx0', 'by0', 'bx1', 'by1']
    ]
    r1 = pd.read_csv(R1)
    r1 = r1[~r1.kind.str.startswith('repeat')].copy()
    rows = []
    for _, x in r1.iterrows():
        f = fr.get((x.dir, x.file))
        if not f or f['af_mode'] != 'single' or not f['af_boxes']:
            continue
        b = [float(v) for v in f['af_boxes'].split(',')]
        rows.append(
            dict(round=1, dir=x.dir, file=x.file, iso=x.iso, rating=x.rating, bx0=b[0], by0=b[1], bx1=b[2], by1=b[3])
        )
    d = pd.concat([r2, pd.DataFrame(rows)], ignore_index=True)
    d['key'] = d['round'].astype(str) + ':' + d.dir + '/' + d.file
    d['kind'] = [fr[(a, b)]['box_kind'] for a, b in zip(d.dir, d.file)]
    d['es_view'] = [fr[(a, b)]['es'] for a, b in zip(d.dir, d.file)]
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        res = list(ex.map(feats, d.to_dict('records'), chunksize=2))
    d = d.merge(pd.DataFrame(res), on='key')
    d.to_csv(OUT, index=False)
    print(len(d), 'frames;', d.groupby('round').size().to_dict())


if __name__ == '__main__':
    main()
