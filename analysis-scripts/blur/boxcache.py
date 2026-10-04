# THROWAWAY prototype (Blur Meter round 2): not part of the runtime.
"""Cache the AF-box grey crops of a labelled set, full resolution, one npz per frame.

usage: boxcache.py <frames.csv> <out-dir> <set-root>

frames.csv is af_field.py's output on a set of CR3 files (read only; <set-root>/<dir>/<file> locates each). For every single-box frame the central
MAX_BOX px of the AF box are decoded from the embedded JPEG (luma only) and stored with the row's metadata
(shutter, ISO, band, box, burst, time) so later scripts need no raw access."""

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, tjdec  # noqa: E402

MAX_BOX = 1200


def main():
    csv, out, root = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    d = pd.read_csv(csv)
    n = 0
    for _, r in d.iterrows():
        if r['af_mode'] != 'single' or not isinstance(r['af_boxes'], str) or not r['af_boxes']:
            continue
        x0, y0, x1, y1 = (float(v) for v in r['af_boxes'].split(';')[0].split(','))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        W, H = int(r['img_w']), int(r['img_h'])
        X0, X1 = max(0, max(x0, cx - MAX_BOX / 2)), min(W, min(x1, cx + MAX_BOX / 2))
        Y0, Y1 = max(0, max(y0, cy - MAX_BOX / 2)), min(H, min(y1, cy + MAX_BOX / 2))
        R = (int(X0), int(Y0), int(np.ceil(X1)), int(np.ceil(Y1)))
        path = os.path.join(root, str(r['dir']), r['file'])
        _, jpg = cr3.read_cr3(path)
        g = tjdec.decode_gray(jpg, R)
        np.savez_compressed(
            os.path.join(out, r['file'].split('.')[0] + '.npz'),
            g=g,
            box=np.array([x0, y0, x1, y1]),
            region=np.array(R),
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
        )
        n += 1
    print(n, 'crops')


if __name__ == '__main__':
    main()
