#!/usr/bin/env python3
"""Stage profile of the viewer's box-only per-frame path (frame.analyse with MAGPIE_SUBJECT=0, no tiles).

usage: prof_stages.py MANIFEST.csv [--n N] [--rep K] [--out stages.csv]

Re-runs the stages of field/frame.analyse one by one on the manifest frames and times each with
perf_counter (per frame, minimum over K repeats; the first repeat also warms the page cache).
Stages: read_cr3, exiftool, jpeg header, crop decode (grey), float32, sharp.measures, the four
focus_abs.measure parts (tile75, noise_sigma, hf_snr, outline_blur), preview decode + grey +
descriptors, and frame.analyse end to end for comparison.
"""

import argparse, os, sys, time

os.environ.setdefault('MAGPIE_SUBJECT', '0')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
from PIL import Image  # noqa: E402
from core import af_bird  # noqa: E402
from field import focus_abs, frame, meta, sharp, tjdec, native  # noqa: E402


def stages(path, et):
    T = {}
    t = time.perf_counter
    t0 = t()
    head, jpg = af_bird.read_cr3(path)
    T['read_cr3'] = t() - t0
    t0 = t()
    e = et.meta(os.path.basename(path), head)
    T['exiftool'] = t() - t0
    t0 = t()
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    T['header+boxes'] = t() - t0
    if len(boxes) != 1:
        return T, None
    b0 = boxes[0]
    mbox = (max(0, b0[0]), max(0, b0[1]), min(W, b0[2]), min(H, b0[3]))
    R, b = sharp.region(mbox, W, H)
    t0 = t()
    crop = tjdec.decode_gray(jpg, R)
    T['decode_crop'] = t() - t0
    bx = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
    t0 = t()
    m = sharp.measures(crop, bx)
    T['sharp.measures'] = t() - t0
    t0 = t()
    y = np.asarray(crop, np.float32)
    T['to_f32'] = t() - t0
    x0, y0, x1, y1 = (int(round(v)) for v in bx)
    x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
    feats = {}
    if x1 - x0 >= 32 and y1 - y0 >= 32:
        box = (x0, y0, x1, y1)
        t0 = t()
        feats['fa_tile75'], feats['fa_tiles'] = focus_abs.tile75(y, box)
        T['fa.tile75'] = t() - t0
        t0 = t()
        sn = feats['fa_sn'] = focus_abs.noise_sigma(y)
        T['fa.noise_sigma'] = t() - t0
        t0 = t()
        feats['fa_hf'] = focus_abs.hf_snr(y[y0:y1, x0:x1], sn)
        T['fa.hf_snr'] = t() - t0
        t0 = t()
        feats['fa_ob'], feats['fa_obn'] = focus_abs.outline_blur(y, box, sn)
        T['fa.outline_blur'] = t() - t0
    t0 = t()
    prv = frame._prvw(head)
    pg = tjdec.decode(prv, gray=False) if prv is not None else tjdec.decode(jpg, scale=4, gray=False)
    T['prvw_decode'] = t() - t0
    t0 = t()
    grey = Image.fromarray(pg).convert('L').convert('F')
    pw, ph = grey.size
    sx, sy = pw / W, ph / H
    np.asarray(grey.resize(frame.GDESC, Image.BOX), np.float32).round(1).ravel().tolist()
    pb = (mbox[0] * sx, mbox[1] * sy, mbox[2] * sx, mbox[3] * sy)
    frame._resample(grey, pb, frame.DESC).round(1).ravel().tolist()
    T['prvw_grey+desc'] = t() - t0
    feats['crop_px'] = crop.size
    feats['box_px'] = (x1 - x0) * (y1 - y0)
    return T, feats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('manifest')
    ap.add_argument('--n', type=int, default=0)
    ap.add_argument('--rep', type=int, default=3)
    ap.add_argument('--out', default='')
    ap.add_argument('--mallopt', action='store_true', help='keep freed memory in the heap (fastframe.tune_malloc)')
    a = ap.parse_args()
    import warnings

    warnings.filterwarnings('ignore')
    d = pd.read_csv(a.manifest)
    if a.n:
        d = d.iloc[np.linspace(0, len(d) - 1, a.n).astype(int)]
    if a.mallopt:
        from field import fastframe

        print('tune_malloc:', fastframe.tune_malloc(), file=sys.stderr)
    native.check()
    print('native:', native.available, native.reason, file=sys.stderr)
    et = meta.ExifTool()
    frame._ET = et
    rows = []
    for p in d.path:
        best, feats = None, None
        for k in range(a.rep):
            T, f = stages(p, et)
            best = T if best is None else {s: min(best[s], T.get(s, np.inf)) for s in best}
            feats = f
        t0 = time.perf_counter()
        frame.analyse(p, None)
        tot = time.perf_counter() - t0
        for k in range(a.rep - 1):
            t0 = time.perf_counter()
            frame.analyse(p, None)
            tot = min(tot, time.perf_counter() - t0)
        best['analyse_total'] = tot
        rows.append(dict(path=p, **{k: v * 1000 for k, v in best.items()}, **(feats or {})))
    df = pd.DataFrame(rows)
    if a.out:
        df.to_csv(a.out, index=False)
    cols = [c for c in df.columns if c not in ('path', 'crop_px', 'box_px') and not c.startswith('fa_')]
    print(f'{len(df)} frames, mean crop {df.crop_px.mean() / 1e6:.3f} Mpx, mean box {df.box_px.mean() / 1e6:.3f} Mpx')
    print(f"{'stage':20s} {'mean ms':>8s} {'median':>8s}")
    for c in cols:
        print(f'{c:20s} {df[c].mean():8.2f} {df[c].median():8.2f}')
    s = [c for c in cols if c != 'analyse_total']
    print(f"{'sum of stages':20s} {df[s].sum(1).mean():8.2f}")


if __name__ == '__main__':
    main()
