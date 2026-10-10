# THROWAWAY spike code (raw-first, 2026-10-11). Not runtime. numpy only. CR3s are opened read only.
"""p1: RAW-derived 8-bit luminance images of the AF zone fed to the SAME C++ library box measurement.

Per usable row of the 854 set (835 rows with a RAW frame reading): the JPEG control (embedded JPEG grey crop of box + 32 px,
even origin, as field/fastframe.py; cppbox.measure_u8) and 12 RAW variants named <dec><res><tone>:
  dec   F full crxfast decode of the window, P pruned decode (plane_mask 15 | PRUNE_HF)
  res   D white-balanced Malvar-He-Cutler demosaic at full resolution, camera matrix to linear luma (rawcrop.luma recipe);
        H half resolution, G1 and G2 averaged (no demosaic; widths come out in half pixels: stored x 2)
  tone  T per-frame monotone curve fitted on this frame's JPEG crop (rawcrop.tone_curve; uses the JPEG, so not RAW-only)
        S fixed sRGB gamma of the linear luma, gain 1 (no exposure term)
        M fixed sRGB gamma after a per-frame gain that puts the crop's median linear luma at 0.18 (no JPEG)
Black-subtract and white balance from the file, no denoise, no sharpening, no distortion correction. Crop offset from the file.
Output: $FUSCAL_OUT/p1_feat.csv (path, variant, every library feature, ms columns). Usage: p1_feat.py [limit] [skip]"""

import csv
import io
import os
import sys
import time

import numpy as np
from PIL import Image

import common as C
import v3lib as L
from field import cppbox, cr3, rawcrop
from field.rawcrop import PAD, PRUNE_HF

OUT = os.environ['FUSCAL_OUT']
MARGIN = 32
VARS = [d + r + t for d in 'FP' for r in 'DH' for t in 'TSM']
FEATS = [k for k, _ in cppbox._FIELDS if k not in ('box', 'version', 'crop_w', 'crop_h')]


def srgb(v):
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)


def plane(path, R, pm):
    """(mosaic float32 black-subtracted and white-balanced, cfa, meta) of the JPEG-pixel region R, decoded with plane_mask pm"""
    m0 = rawcrop._measure(rawcrop._frame(path))
    cl, ct, cw, chh = m0['crop']
    x0, y0, x1, y1 = R
    sx0, sy0, sx1, sy1 = x0 + cl - PAD, y0 + ct - PAD, x1 + cl + PAD, y1 + ct + PAD
    f, win = rawcrop._window(path, sx0, sy0, sx1, sy1, plane_mask=pm)
    meta = rawcrop._measure(f)
    ys, xs = np.arange(sy0, sy1) % 2, np.arange(sx0, sx1) % 2
    cfa = meta['ph'][ys[:, None], xs[None, :]]
    m = win.astype(np.float32)
    black = meta['black'][:3][cfa]
    gain = meta['wb'][cfa] / (meta['white'] - meta['black'].mean())
    return np.maximum(m - black, 0) * gain, cfa, meta, (sx0, sy0)


def luma_d(m, cfa, meta):
    r, g, b = rawcrop._demosaic(m, cfa)
    wy = np.array([0.299, 0.587, 0.114], np.float32) @ meta['rgb_cam']
    return wy[0] * r + wy[1] * g + wy[2] * b


def luma_h(m, cfa, org):
    """half-resolution G average over the interior (PAD cut), origin even: one value per 2 x 2 cell"""
    a = m[PAD:-PAD, PAD:-PAD]
    c = cfa[PAD:-PAD, PAD:-PAD]
    g = np.where(c == 1, a, 0.0)
    h, w = (a.shape[0] // 2) * 2, (a.shape[1] // 2) * 2
    gs = g[:h, :w].reshape(h // 2, 2, w // 2, 2).sum((1, 3))
    return gs * 0.5  # exactly two G per 2 x 2 cell


def tone(y, ref, kind):
    if kind == 'T':
        xp, fp = rawcrop.tone_curve(y, ref)
        return np.clip(np.rint(np.interp(y, xp, fp)), 0, 255).astype(np.uint8)
    if kind == 'M':
        y = y * (0.18 / max(float(np.median(y)), 1e-6))
    return np.clip(np.rint(255 * srgb(y)), 0, 255).astype(np.uint8)


def measure(img, box, iso):
    rc, f = cppbox.measure_u8(np.ascontiguousarray(img), box, iso)
    d = f.as_dict() if rc == 0 else {}
    return rc, {k: d.get(k, np.nan) for k in FEATS}


def main():
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else 10**9
    skip = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    S = C.load_set()
    import csv as _c

    mv = {r['path']: r for r in _c.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
    cppbox.load()
    outp = os.path.join(OUT, 'p1_feat.csv')
    new = not os.path.exists(outp) or skip == 0
    fh = open(outp, 'w' if new else 'a', newline='')
    wr = csv.writer(fh)
    head = ['path', 'variant', 'rc', 'ms_dec', 'ms_luma', 'ms_meas', 'corr'] + FEATS
    if new:
        wr.writerow(head)
    n = 0
    for i, p in enumerate(S['path']):
        if i < skip:
            continue
        if n >= lim:
            break
        n += 1
        r = mv[p]
        box = tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        iso = float(S['iso'][i])
        try:
            _, jpg = cr3.read_cr3(p)
            W, H = Image.open(io.BytesIO(jpg)).size
            Rd = (
                max(0, box[0] - MARGIN) & ~1,
                max(0, box[1] - MARGIN) & ~1,
                min(W, box[2] + MARGIN),
                min(H, box[3] + MARGIN),
            )
            jc = cppbox.jpeg_luma_u8(jpg, Rd)
            bx = (box[0] - Rd[0], box[1] - Rd[1], box[2] - Rd[0], box[3] - Rd[1])
            t0 = time.perf_counter()
            rc, fj = measure(jc, bx, iso)
            tj = 1e3 * (time.perf_counter() - t0)
            wr.writerow([p, 'J', rc, 0, 0, f'{tj:.2f}', 1.0] + [fj[k] for k in FEATS])
            for dec, pm in (('F', 15), ('P', 15 | PRUNE_HF)):
                t0 = time.perf_counter()
                m, cfa, meta, org = plane(p, Rd, pm)
                td = 1e3 * (time.perf_counter() - t0)
                for res in 'DH':
                    t0 = time.perf_counter()
                    if res == 'D':
                        y = luma_d(m, cfa, meta)
                        ref, bb, sc = jc, bx, 1
                    else:
                        y = luma_h(m, cfa, org)
                        h2, w2 = y.shape
                        ref = jc[: 2 * h2, : 2 * w2].astype(np.float32).reshape(h2, 2, w2, 2).mean((1, 3))
                        bb, sc = tuple(v // 2 for v in bx), 2
                    tl = 1e3 * (time.perf_counter() - t0)
                    for tn in 'TSM':
                        img = tone(y, ref, tn)
                        t0 = time.perf_counter()
                        rc, f = measure(img, bb, iso)
                        tm = 1e3 * (time.perf_counter() - t0)
                        if sc != 1:  # widths in half pixels -> JPEG pixels
                            for k in (
                                'es_q50',
                                'es_q75',
                                'es_max',
                                'es_n50',
                                'es_n75',
                                'es_c50',
                                'es_c75',
                                'ob_med',
                                'ob_q25',
                                'ob_q75',
                            ):
                                f[k] = f[k] * sc
                        cc = float(np.corrcoef(img.ravel(), ref[: img.shape[0], : img.shape[1]].ravel())[0, 1])
                        wr.writerow(
                            [p, dec + res + tn, rc, f'{td:.2f}', f'{tl:.2f}', f'{tm:.2f}', f'{cc:.4f}']
                            + [f[k] for k in FEATS]
                        )
            fh.flush()
        except Exception as e:  # noqa
            print('ERR', i, p, repr(e), flush=True)
        if n % 25 == 0:
            print(n, i, flush=True)
    fh.close()


if __name__ == '__main__':
    main()
