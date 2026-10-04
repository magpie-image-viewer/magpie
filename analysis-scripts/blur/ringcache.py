# THROWAWAY prototype (Blur Meter round 3): not part of the runtime.
"""Cache the crop the default pass decodes for every frame with an AF box, full resolution, one npz per frame.

usage: ringcache.py <frames.csv> <out-dir> <set-root> [--wide K]

frames.csv is af_field.py's output on a set of CR3 files (read only; <set-root>/<dir>/<file> locates each). For every frame with
a box (single: the AF box; multi: the union box of the in-focus points, as fastframe.analyse) the crop is field.sharp.region(box),
the box plus the ring margin, the very crop fastframe decodes. Stored: g (the grey crop), lb (the box in crop px), the frame's
mode and metadata. --wide K also stores gw / lbw, a K-times larger region around the box centre (at most 1400 px a side), the
candidate "bigger decode" of the round-3 job. Later scripts need no raw access."""

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, sharp, tjdec  # noqa: E402


def main():
    csv, out, root = sys.argv[1], sys.argv[2], sys.argv[3]
    wide = float(sys.argv[sys.argv.index('--wide') + 1]) if '--wide' in sys.argv else 0
    os.makedirs(out, exist_ok=True)
    d = pd.read_csv(csv)
    n = 0
    for _, r in d.iterrows():
        if r['af_mode'] == 'single':
            x0, y0, x1, y1 = (float(v) for v in r['af_boxes'].split(';')[0].split(','))
        elif r['af_mode'] == 'multi' and isinstance(r['mbox'], str):
            x0, y0, x1, y1 = (float(v) for v in r['mbox'].split(','))
        else:
            continue
        W, H = int(r['img_w']), int(r['img_h'])
        box = (max(0, x0), max(0, y0), min(W, x1), min(H, y1))
        if box[2] - box[0] < 16 or box[3] - box[1] < 16:
            continue
        R, b = sharp.region(box, W, H)
        _, jpg = cr3.read_cr3(os.path.join(root, str(r['dir']), r['file']))
        g = tjdec.decode_gray(jpg, R)
        extra = {}
        if wide:
            cx, cy, s = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, min(1400, wide * max(b[2] - b[0], b[3] - b[1]))
            Rw = (int(max(0, cx - s / 2)), int(max(0, cy - s / 2)), int(min(W, cx + s / 2)), int(min(H, cy + s / 2)))
            extra = dict(
                gw=tjdec.decode_gray(jpg, Rw), lbw=np.array([b[0] - Rw[0], b[1] - Rw[1], b[2] - Rw[0], b[3] - Rw[1]])
            )
        np.savez_compressed(
            os.path.join(out, r['file'].split('.')[0] + '.npz'),
            g=g,
            lb=np.array([b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]]),
            mode=np.array(r['af_mode']),
            meta=np.array(
                [
                    r['file'],
                    str(r['exp_s']),
                    str(r['iso']),
                    str(r['fa_band']),
                    str(r['burst']),
                    str(r['time']),
                    str(r['fl']),
                    str(r['dir']),
                    str(r.get('fa_p', '')),
                ]
            ),
            **extra,
        )
        n += 1
    print(n, 'crops')


if __name__ == '__main__':
    main()
