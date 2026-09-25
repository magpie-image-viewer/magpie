#!/usr/bin/env python3
"""Second batch of candidate features, merged into hiso_features.csv by key:
  es80, es100, es80_coh      higher local-range floors (edges far above the noise)
  tile_{max,p75}_{F}         edge steepness per 160 px tile of the box (coherence
                             >= 0.7, floor F, >= 40 edge pixels in the tile), then the
                             sharpest / 75th-percentile tile: "any part of the bird sharp"
  tile_n                     tiles that had enough edges
  hfsnr_tmax                 detail-above-noise (p_hi / sn^2) of the best 128 px tile
"""
import os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hiso_features as h

T = 160


def tile_es(m, r, keep, inb, x0, y0, x1, y1, floor):
    vals = []
    for ty in range(y0, max(y0 + 1, y1 - T // 2), T):
        for tx in range(x0, max(x0 + 1, x1 - T // 2), T):
            sl = (slice(ty, min(ty + T, y1)), slice(tx, min(tx + T, x1)))
            sel = keep[sl] & (r[sl] >= floor)
            v = m[sl][sel]
            if v.size < 400:
                continue
            thr = np.quantile(v, 0.9)
            s = sel & (m[sl] >= thr)
            if s.sum() >= 40:
                vals.append(float(np.median(m[sl][s] / r[sl][s])))
    return vals


def tile_hf(y, x0, y0, x1, y1, sn):
    t = 128
    if sn <= 0:
        return float('nan')
    win = np.outer(np.hanning(t), np.hanning(t))
    f = np.fft.fftfreq(t)
    rad = np.hypot(f[:, None], f[None, :])
    band = (rad >= 0.16) & (rad < 0.30)
    best = float('nan')
    for i in range(y0, y1 - t + 1, t):
        for j in range(x0, x1 - t + 1, t):
            a = y[i:i + t, j:j + t]
            p = float((np.abs(np.fft.fft2((a - a.mean()) * win)) ** 2)[band].mean())
            best = p if not np.isfinite(best) else max(best, p)
    return best / (sn ** 2 * (np.hanning(t) ** 2).sum() ** 2)


def feats(r):
    head, jpg = h.af_bird.read_cr3(os.path.join(h.RAW, r['dir'], r['file']))
    W, H, _ = h.tjdec.header(jpg)
    R, b = h.sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
    y = h.tjdec.decode_gray(jpg, R).astype(np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
    x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
    rows = np.arange(y.shape[0])[:, None]; cols = np.arange(y.shape[1])[None, :]
    inb = (rows >= y0) & (rows < y1) & (cols >= x0) & (cols < x1)
    coh = h.coherence(y) >= 0.7
    o = dict(key=r['key'])
    o['es80'] = h.es_of(y, inb, 80)
    o['es100'] = h.es_of(y, inb, 100)
    o['es80_coh'] = h.es_of(y, inb, 80, keep=coh)
    gx, gy = h.grads(y)
    m = np.hypot(gx, gy)
    rr = h.sharp.local_range(y)
    for f in (40, 60):
        v = tile_es(m, rr, coh, inb, x0, y0, x1, y1, f)
        o[f'tile_max_{f}'] = max(v) if v else float('nan')
        o[f'tile_p75_{f}'] = float(np.quantile(v, 0.75)) if v else float('nan')
        if f == 40:
            o['tile_n'] = len(v)
    o['hfsnr_tmax'] = tile_hf(y, x0, y0, x1, y1, r['sn'])
    return o


def main():
    d = pd.read_csv(h.OUT)
    d = d.drop(columns=[c for c in d.columns if c.startswith(('es80', 'es100', 'tile_', 'hfsnr_tmax'))])
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        res = list(ex.map(feats, d.to_dict('records'), chunksize=2))
    d = d.merge(pd.DataFrame(res), on='key')
    d.to_csv(h.OUT, index=False)
    print(len(d), 'frames')


if __name__ == '__main__':
    main()
