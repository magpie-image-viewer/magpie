# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY timing (JPEG slim-down, 2026-10-06). Not runtime.

Milliseconds per box of track.measure's JPEG part before and after the slim-down, time.perf_counter, one thread
(the C kernels and the library run single-threaded here), median over the boxes after one warm-up pass. Before = the
crop decode + the es pass (fastsharp.measures, removed from track.measure) + the library box measure; after = the
same without the es pass. Also the whole track.measure of this tree (JPEG part + RAW features + models), for scale.
Boxes: a centred square of --side px on the first --n CR3s of a folder (read only), the full-size embedded JPEG.

Usage: time_measure.py <cr3 folder> [--n 60] [--side 320]"""

import argparse
import glob
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--n', type=int, default=60)
    ap.add_argument('--side', type=int, default=320)
    a = ap.parse_args()
    from field import boxbackend, cr3, fastsharp, sharp, tjdec, track

    paths = sorted(glob.glob(os.path.join(a.folder, '*.CR3')))[: a.n]
    items = []
    for p in paths:
        j = cr3.read_cr3(p)[1]
        W, H, _ = tjdec.header(j)
        cx, cy, h = W // 2, H // 2, a.side // 2
        items.append((p, j, (cx - h, cy - h, cx + h, cy + h), W, H))
    ms = {'decode': [], 'es_pass': [], 'box_measure': [], 'track.measure (after)': []}
    for rep in range(2):
        for p, j, box, W, H in items:
            R, b = sharp.region(box, W, H)
            mg = boxbackend.cpp_box_measure.margin
            Rd = (
                max(0, min(R[0], box[0] - mg)) & ~1,
                max(0, min(R[1], box[1] - mg)) & ~1,
                min(W, max(R[2], box[2] + mg)),
                min(H, max(R[3], box[3] + mg)),
            )
            t0 = time.perf_counter()
            crop_d = tjdec.decode_gray(j, Rd)
            t1 = time.perf_counter()
            crop = crop_d[R[1] - Rd[1] : R[3] - Rd[1], R[0] - Rd[0] : R[2] - Rd[0]]
            fastsharp.measures(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
            t2 = time.perf_counter()
            boxbackend.cpp_box_measure(crop_d, (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1]), 3200.0)
            t3 = time.perf_counter()
            track.measure(p, j, dict(iso=3200), box)
            t4 = time.perf_counter()
            if rep:
                for k, v in zip(ms, (t1 - t0, t2 - t1, t3 - t2, t4 - t3)):
                    ms[k].append(1e3 * v)
    med = {k: float(np.median(v)) for k, v in ms.items()}
    print(f'boxes {len(items)} (centred {a.side} px square); median ms per box, perf_counter, one thread')
    for k, v in med.items():
        q = np.percentile(ms[k], [25, 75])
        print(f'  {k}: {v:.3f} (q25-q75 {q[0]:.3f}-{q[1]:.3f})')
    jb = med['decode'] + med['es_pass'] + med['box_measure']
    ja = med['decode'] + med['box_measure']
    print(
        f'JPEG part before (decode + es + box measure) {jb:.3f}, after {ja:.3f}, saved {jb - ja:.3f} ms ({100 * (jb - ja) / jb:.0f} %)'
    )
    print(
        f'whole track.measure after {med["track.measure (after)"]:.3f}; before ~ {med["track.measure (after)"] + med["es_pass"]:.3f}'
    )


if __name__ == '__main__':
    main()
