# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough spike A (research, throwaway): YOLO11-seg detections of every frame of the point-label bursts, cached.

Per burst one pickle OUT/det/<burst>.pkl: a list (one entry per frame) of {scale: dets}, scale in SCALES (the DCT
decode scale of the whole frame; 8 = 1024 px long side, 4 = 2048 px), dets = field.subject.detect's reply with the
boxes in full-res px and every mask kept at its own resolution over the box (mask_k = full-res px per mask px).
Also meta: frame files, W, H, ms per frame per scale (perf_counter, decode + detect).

python analysis-scripts/track/bt_a_cache.py --bursts <labels>/bursts --out <scratch>/breakthrough/a [--only b1,b2]
"""

import argparse
import os
import pickle
import sys
import time

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from field import cr3, subject, tjdec  # noqa: E402

SCALES = (8, 4)  # whole-frame decode scales detected (long side 1024 and 2048 px)
CACHE_V = 1


def burst_files(folder):
    return sorted(f for f in os.listdir(folder) if f.lower().endswith('.cr3'))


def detect_frame(jpg, sc):
    """-> (dets in full-res px, ms)"""
    t0 = time.perf_counter()
    rgb = tjdec.decode(jpg, None, scale=sc, gray=False)
    dets = subject.detect(rgb, long_=rgb.shape[1])
    for d in dets:
        d['box'] = tuple(float(v * sc) for v in d['box'])
        if d.get('mask') is not None:
            d['mask_k'] = float(d['mask_k']) * sc  # full-res px per mask px
    return dets, 1e3 * (time.perf_counter() - t0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--only', default='')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    od = os.path.join(a.out, 'det')
    os.makedirs(od, exist_ok=True)
    subject.session()
    print('detector', subject._info, 'mode', subject.det_mode(), flush=True)
    for b in sorted(os.listdir(a.bursts)):
        if a.only and b not in a.only.split(','):
            continue
        pth = os.path.join(od, f'{b}.pkl')
        if os.path.exists(pth) and not a.force:
            print(b, 'cached', flush=True)
            continue
        files = burst_files(os.path.join(a.bursts, b))
        frames, ms = [], {sc: [] for sc in SCALES}
        t0 = time.perf_counter()
        for f in files:
            _, jpg = cr3.read_cr3(os.path.join(a.bursts, b, f))
            W, H, _ = tjdec.header(jpg)
            row = {}
            for sc in SCALES:
                row[sc], m = detect_frame(jpg, sc)
                ms[sc].append(m)
            frames.append(row)
        meta = dict(files=files, W=W, H=H, v=CACHE_V, ms={sc: float(np.median(v)) for sc, v in ms.items()})
        with open(pth, 'wb') as fh:
            pickle.dump(dict(meta=meta, frames=frames), fh)
        print(
            f'{b}: {len(files)} frames, {time.perf_counter() - t0:.0f} s, ms/frame '
            + ' '.join(f'sc{sc} {np.median(v):.0f}' for sc, v in ms.items())
            + ', dets/frame '
            + ' '.join(f'sc{sc} {np.mean([len(r[sc]) for r in frames]):.1f}' for sc in SCALES),
            flush=True,
        )


if __name__ == '__main__':
    main()
