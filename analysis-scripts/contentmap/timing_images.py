# THROWAWAY spike (Content Map, 2026-10-17). Not runtime.
"""Timing (perf_counter, median of runs) of Content Map + tiled RAW Detail vs the current single-window RAW Detail, and the
side-by-side content-map images of burst frames. Reads the windows stored in extract_burst.pkl (keep_win).
Usage: timing_images.py  -> results_timing.md, map_<frame>.png in the scratch folder.
"""

import os
import pickle
import time

import env
import numpy as np

import cmap
import variants as V
from field import rawfeat_cpp

REP = 7
SCR = env.SCR


def med(fn):
    t = []
    for _ in range(REP):
        t0 = time.perf_counter()
        fn()
        t.append(1e3 * (time.perf_counter() - t0))
    return float(np.median(t))


def timing(res):
    lines = [
        '| frame / box | box px | RAW tiles | current lum_features (ms) | map only (ms) | map + tiles (ms) | + variants (ms) |',
        '|---|---|---|---|---|---|---|',
    ]
    byk = {r['key']: r for r in res}
    cases = []
    for k in ('R52_0016', 'R52_0022'):
        ex = byk[k]['ex']
        cases.append((k, ex, ex['box_in_win']))
    ex = byk['R52_0016']['ex']
    x0, y0, x1, y1 = ex['box_in_win']
    cases.append(('R52_0016 480 px square', ex, (x0, y0, x0 + 480, y0 + 480)))
    cases.append(('R52_0016 206 px box', ex, (x0, y0, x0 + 206, y0 + 206)))
    for name, ex, bw in cases:
        win, ph, black = ex['win'], tuple(ex['ph']), ex['black']
        obv = ex['tiles'][0]['ob']
        origin = (ex['window'][0], ex['window'][1])
        bx0, by0, bx1, by1 = [int(v) for v in bw]
        sub = win[max(0, by0) : by1, max(0, bx0) : bx1]
        cur = med(
            lambda: rawfeat_cpp.lum_features(
                sub, ph, black, obv, ex['est_a'], origin=(origin[0] + bx0, origin[1] + by0), threads=1
            )
        )
        planes_t = med(
            lambda: cmap.map_ingredients(
                *cmap.planes(win, ph, black, origin)[1:3],
                0,
                0,
                min(14, (win.shape[0] // 64)),
                min(14, (win.shape[1] // 64)),
            )
        )
        full = []

        def run():
            full.append(cmap.extract(win, ph, black, obv, origin, bw))

        t_ext = med(run)
        e = full[-1]
        t_var = med(lambda: V.lum_variants(e, ex['est_a'], 0.0))
        lines.append(
            f'| {name} | {bx1 - bx0}x{by1 - by0} | {len(e["tiles"])} | {cur:.1f} | {planes_t:.1f} | {t_ext:.1f} | {t_var:.1f} |'
        )
    return lines


def images(res):
    import zlib
    import struct

    def png(path, a):
        h, w = a.shape[:2]
        raw = b''.join(b'\x00' + a[i].tobytes() for i in range(h))

        def ch(t, d):
            c = struct.pack('>I', len(d)) + t + d
            return c + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)

        with open(path, 'wb') as fh:
            fh.write(
                b'\x89PNG\r\n\x1a\n'
                + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                + ch(b'IDAT', zlib.compress(raw, 6))
                + ch(b'IEND', b'')
            )

    byk = {r['key']: r for r in res}
    chain = {'R52_0012': 2.6873, 'R52_0016': 2.6865, 'R52_0022': 3.2869}
    out = []
    for k, a in chain.items():
        ex = byk[k]['ex']
        win, ph, black = ex['win'], tuple(ex['ph']), ex['black']
        g = cmap.planes(win, ph, black, (ex['window'][0], ex['window'][1]))
        gg = 0.5 * (g[1] + g[2])
        v = np.clip(gg / max(np.percentile(gg, 99.5), 1.0), 0, 1) ** (1 / 2.2)
        left = (255 * v).astype(np.uint8)
        left = np.stack([left] * 3, -1)
        H, W = left.shape[:2]
        right = left.copy()
        c, snr = cmap.content(ex, a)
        bx0, by0, bx1, by1 = [int(t) for t in ex['box_in_win']]
        if c is not None:
            kept = set(cmap.kept_tiles(ex, a))
            T = cmap.CMAP_TILE
            for i in range(ex['ny']):
                for j in range(ex['nx']):
                    y, x = ex['y0'] // 2 + i * T, ex['x0'] // 2 + j * T
                    if c[i, j]:
                        right[y : y + T, x : x + T, 1] = np.minimum(
                            255, right[y : y + T, x : x + T, 1].astype(int) + 90
                        ).astype(np.uint8)
                    else:
                        right[y : y + T, x : x + T, 0] = np.minimum(
                            255, right[y : y + T, x : x + T, 0].astype(int) + 90
                        ).astype(np.uint8)
            for n, (ti, tj) in enumerate(zip(ex['ti'], ex['tj'])):
                if n in kept:  # white frame around kept RAW tiles
                    R = 2 * T  # a RAW tile is 2 x 2 map tiles
                    y, x = ex['y0'] // 2 + ti * R, ex['x0'] // 2 + tj * R
                    right[y, x : x + R] = 255
                    right[y + R - 1, x : x + R] = 255
                    right[y : y + R, x] = 255
                    right[y : y + R, x + R - 1] = 255
        out_im = np.concatenate([left, np.full((H, 8, 3), 255, np.uint8), right], 1)
        s = max(1, int(np.ceil(out_im.shape[1] / 1900)))
        out_im = out_im[::s, ::s]
        p = os.path.join(SCR, 'map_%s.png' % k)
        png(p, np.ascontiguousarray(out_im))
        out.append(p)
    return out


if __name__ == '__main__':
    res = pickle.load(open(os.path.join(SCR, 'extract_burst.pkl'), 'rb'))
    L_ = timing(res)
    print('\n'.join(L_))
    open(os.path.join(SCR, 'results_timing.md'), 'w').write('\n'.join(L_) + '\n')
    print(images(res))
