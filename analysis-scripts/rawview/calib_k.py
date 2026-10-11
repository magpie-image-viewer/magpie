"""Calibration of the RAW view's global exposure gain k (field/rawrender.py EXPOSURE_K).

For frames of every noise band (the test sets named on the command line) the script renders the linear RAW view
(rawrender._linear_strips, every STEP-th pixel), applies the tone LUT for each k of a grid, and takes the median
grey (PIL 'L', 0.299 R + 0.587 G + 0.114 B of the 8-bit values) of the render and of the camera JPEG of the same frame
(the same pixels, every STEP-th). k is the value at which the mean over the ISO bands of the band median of
log(render median / JPEG median) is 0. Writes the per-frame medians to <out>/calib_medians.npz and prints k and the
per-band spread of the median ratio at that k.

  python analysis-scripts/rawview/calib_k.py <out dir> <test set dir> [<test set dir> ...]

Env: MAGPIE_SHARPLIB, MAGPIE_CANON_CRXFAST as for the viewer. Reads the CR3 files only."""

import io
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, rawcrop, rawrender

STEP = 8  # every STEP-th pixel in x and y
PER_BAND = 12  # frames per ISO band at most (evenly spaced in file order)
KS = np.round(np.arange(1.0, 3.001, 0.05), 3)  # the k grid


def grey(rgb8):
    return (rgb8[..., 0] * 0.299 + rgb8[..., 1] * 0.587 + rgb8[..., 2] * 0.114).astype(np.float32)


def render_sub(path):
    """float32 linear sRGB (h x w x 3) of the full-decode render, every STEP-th pixel"""
    parts = []
    for y0, rgb in rawrender._linear_strips(path, False):
        a = -y0 % STEP  # keep the global rows that are multiples of STEP
        parts.append(rgb[a::STEP, ::STEP])
    return np.concatenate(parts, 0)


def main(out, dirs):
    frames, seen = {}, set()
    for d in dirs:
        for fn in sorted(os.listdir(d)):
            if fn.lower().endswith('.cr3') and fn not in seen:  # a frame in two test sets counts once
                seen.add(fn)
                frames.setdefault(rawcrop.info(os.path.join(d, fn))['iso'], []).append(os.path.join(d, fn))
    luts = [rawrender.lut(k) for k in KS]
    rows = []  # (band label, path, jpeg median, render medians per k)
    for iso, ps in sorted(frames.items()):
        pick = [ps[int(i)] for i in np.unique(np.linspace(0, len(ps) - 1, min(PER_BAND, len(ps))).round())]
        for p in pick:
            jpg = Image.open(io.BytesIO(cr3.read_cr3(p)[1])).convert('RGB')
            jg = grey(np.asarray(jpg)[::STEP, ::STEP])
            lin = render_sub(p)
            idx = np.rint(lin * (rawrender.LUT_N - 1)).astype(np.intp)
            med = np.array([np.median(grey(L[idx])) for L in luts])
            rows.append((f'ISO {iso}', p, float(np.median(jg)), med))
            print(rows[-1][0], os.path.basename(p), 'jpeg median %.1f' % rows[-1][2], flush=True)
    labels = np.array([r[0] for r in rows])
    jm = np.array([r[2] for r in rows])
    rm = np.array([r[3] for r in rows])
    np.savez(os.path.join(out, 'calib_medians.npz'), labels=labels, jpeg=jm, render=rm, ks=KS)
    bands = sorted(set(labels))
    obj = np.array(
        [np.mean([np.median(np.log(rm[labels == b, i] / jm[labels == b])) for b in bands]) for i in range(len(KS))]
    )
    k = float(np.interp(0.0, obj, KS))  # obj rises with k
    print('k = %.3f (grid %s..%s step %s)' % (k, KS[0], KS[-1], KS[1] - KS[0]))
    i = int(np.argmin(np.abs(KS - k)))
    print('per band at the nearest grid k=%.2f: median ratio (min..max over frames), n' % KS[i])
    for b in bands:
        r = rm[labels == b, i] / jm[labels == b]
        print('  %s: %.3f (%.3f..%.3f) n=%d' % (b, np.median(r), r.min(), r.max(), len(r)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])
