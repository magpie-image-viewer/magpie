# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike). Cache, per CR3 frame, what the estimators need: the full
resolution grey crop of the subject (embedded JPEG), the subject mask from the YOLO11m-seg detector (found as the
viewer does, find_subject near the AF box), the AF box, the exposure and the time stamp. The CR3 files are only read.
Usage: python loadframes.py <raws-dir> <out-dir> [first last]   (file numbers R52_NNNN)
Env: MAGPIE_MODELS = the detector model folder."""

import os, sys, re, json, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import numpy as np
from PIL import Image
from field import cr3, meta, subject, tjdec

PAD = 48  # margin around the subject box (px)
MAXSIDE = 1400  # largest crop side (px), centred


def load(path, et, prev_box=None):
    name = os.path.basename(path)
    head, jpg = cr3.read_cr3(path)
    e = et.meta(name, head)
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    af = tuple(boxes[0]) if len(boxes) == 1 else None
    sub = subject.find_subject(jpg, af, prev_box, W, H) if af is not None and subject.available() else None
    d = dict(
        name=name,
        W=W,
        H=H,
        exp_s=float(e.get('ExposureTime') or 0),
        iso=float(e.get('ISO') or 0),
        time=e.get('SubSecDateTimeOriginal'),
        fl=float(e.get('FocalLength') or 0),
        af=af,
    )
    box, mask = (af, None) if sub is None else (sub['box'], sub['mask'])
    d['subj_box'] = None if box is None else [float(v) for v in box]
    if box is None:
        return d, None
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    X0, X1 = max(0, max(x0 - PAD, cx - MAXSIDE / 2)), min(W, min(x1 + PAD, cx + MAXSIDE / 2))
    Y0, Y1 = max(0, max(y0 - PAD, cy - MAXSIDE / 2)), min(H, min(y1 + PAD, cy + MAXSIDE / 2))
    R = (int(X0), int(Y0), int(np.ceil(X1)), int(np.ceil(Y1)))
    g = tjdec.decode_gray(jpg, R)
    m = np.zeros(g.shape, bool)
    if mask is not None:
        bx0, by0, bx1, by1 = (int(round(v)) for v in box)
        mm = (
            np.asarray(
                Image.fromarray((np.asarray(mask) > 0).astype(np.uint8) * 255).resize(
                    (max(1, bx1 - bx0), max(1, by1 - by0)), Image.NEAREST
                )
            )
            > 0
        )
        ya, xa = by0 - R[1], bx0 - R[0]
        ys0, xs0 = max(0, ya), max(0, xa)
        ys1, xs1 = min(g.shape[0], ya + mm.shape[0]), min(g.shape[1], xa + mm.shape[1])
        m[ys0:ys1, xs0:xs1] = mm[ys0 - ya : ys1 - ya, xs0 - xa : xs1 - xa]
    d['R'] = list(R)
    d['has_mask'] = mask is not None
    return d, (g, m)


if __name__ == '__main__':
    raws, out = sys.argv[1], sys.argv[2]
    lo, hi = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (0, 10**9)
    os.makedirs(out, exist_ok=True)
    et = meta.ExifTool()
    prev = None
    for fn in sorted(os.listdir(raws)):
        n = int(re.search(r'_(\d+)\.', fn).group(1))
        if not (lo <= n <= hi) or not fn.lower().endswith('.cr3'):
            continue
        t0 = time.perf_counter()
        d, gm = load(os.path.join(raws, fn), et, prev)
        if gm is None:
            print(fn, 'no box')
            continue
        prev = d['af']
        np.savez_compressed(os.path.join(out, fn[:-4] + '.npz'), g=gm[0], m=gm[1], meta=json.dumps(d))
        print(fn, d['exp_s'], d['subj_box'], d['has_mask'], gm[0].shape, f'{time.perf_counter() - t0:.2f}s', flush=True)
