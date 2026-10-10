# THROWAWAY spike code (raw-first, 2026-10-11). Not runtime. numpy only.
"""p4: timing, perf_counter, warm (one untimed pass first), median of 5 per frame, then median over frames.

Per frame (10 frames of the 854 set spread over ISO): the JPEG path (read_cr3 + embedded JPEG grey crop of box + 32 px + library measure), the
RAW box path (window decode full / pruned, demosaic luma, tone, library measure) and whole-frame decodes (the cost for Subject / Track / Motion /
Focus Map style whole-image readings): full-frame crxfast decode full vs pruned, the full embedded JPEG decode, and the half-size
(G average) luminance from a pruned whole-frame decode. Output: stdout. Usage: p4_timing.py [nframes]"""

import csv
import io
import os
import sys
import time

import numpy as np
from PIL import Image

import common as C
import p1_feat as P1
import v3lib as L
from field import cppbox, cr3, rawcrop

MARGIN = P1.MARGIN


def tm(f, n=5):
    f()
    t = []
    for _ in range(n):
        t0 = time.perf_counter()
        f()
        t.append(1e3 * (time.perf_counter() - t0))
    return float(np.median(t))


def main():
    nf = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    S = C.load_set()
    cppbox.load()
    mv = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
    idx = np.linspace(0, len(S['path']) - 1, nf).astype(int)
    R = {}
    for i in idx:
        p = S['path'][i]
        r = mv[p]
        box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        iso = float(S['iso'][i])
        _, jpg = cr3.read_cr3(p)
        W, H = Image.open(io.BytesIO(jpg)).size
        Rd = (
            max(0, box[0] - MARGIN) & ~1,
            max(0, box[1] - MARGIN) & ~1,
            min(W, box[2] + MARGIN),
            min(H, box[3] + MARGIN),
        )
        bx = (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1])

        def jpath():
            _, j = cr3.read_cr3(p)
            jc = cppbox.jpeg_luma_u8(j, Rd)
            return cppbox.measure_u8(np.ascontiguousarray(jc), bx, iso)

        jc0 = cppbox.jpeg_luma_u8(jpg, Rd)

        def rpath(pm, tn):
            def f():
                m, cfa, meta, _ = P1.plane(p, Rd, pm)
                y = P1.luma_d(m, cfa, meta)
                return cppbox.measure_u8(np.ascontiguousarray(P1.tone(y, jc0, tn)), bx, iso)

            return f

        def wdec(pm):
            def f():
                fr = rawcrop._frame(p)
                m0 = rawcrop._measure(fr)
                cl, ct, cw, ch = m0['crop']
                rawcrop._window(p, 0, 0, 2 * (cw // 2), 2 * (ch // 2), plane_mask=pm)

            return f

        def jfull():
            _, j = cr3.read_cr3(p)
            Image.open(io.BytesIO(j)).convert('L').load()

        R.setdefault('JPEG box path (read_cr3 + crop decode + measure)', []).append(tm(jpath))
        R.setdefault('RAW box path, full decode, demosaic, tone T (JPEG-fitted)', []).append(tm(rpath(15, 'T')))
        R.setdefault('RAW box path, full decode, demosaic, tone M (fixed gamma)', []).append(tm(rpath(15, 'M')))
        R.setdefault('RAW box path, pruned decode, demosaic, tone T', []).append(tm(rpath(15 | rawcrop.PRUNE_HF, 'T')))
        R.setdefault('RAW box path, pruned decode, demosaic, tone M', []).append(tm(rpath(15 | rawcrop.PRUNE_HF, 'M')))
        R.setdefault('whole frame: embedded JPEG decode to grey (read_cr3 + PIL)', []).append(tm(jfull, 3))
        R.setdefault('whole frame: crxfast decode full (4 planes)', []).append(tm(wdec(15), 2))
        R.setdefault('whole frame: crxfast decode pruned (PRUNE_HF)', []).append(tm(wdec(15 | rawcrop.PRUNE_HF), 2))
        print(i, {k[:30]: round(v[-1], 1) for k, v in R.items()}, flush=True)
    print('\nmedian over frames (ms), n frames', len(idx))
    for k, v in R.items():
        print(f'  {k}: {np.median(v):.1f} (min {np.min(v):.1f}, max {np.max(v):.1f})')


if __name__ == '__main__':
    main()
