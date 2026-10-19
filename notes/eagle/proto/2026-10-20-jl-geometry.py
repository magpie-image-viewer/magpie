#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). RAW-to-JPEG geometry and vignetting map per lens.
"""Measures, per CR3 frame, how far the embedded JPEG's content sits from the runtime's RAW-to-JPEG pixel map (JPEG px = sensor
px - crop origin, no scale, no warp), on a grid of blocks over the frame: centre, mid-field and the edges / corners.

Per block (side B JPEG px, default 384) at normalised position (u, v) in [-1, 1] (0 = centre, |u| = |v| = 0.92 a corner):
  RAW   linear camera-matrix luma of the full decode (rawcrop.luma, MHC demosaic), the region R = the block in JPEG px
  JPEG  the embedded JPEG's grey of the same R (tjdec.decode_gray)
  shift the phase-correlation shift (dy, dx) of the JPEG against the RAW grey (the RAW mapped on the JPEG's levels per block, so
        the tone curve does not bias the peak), sub-pixel, with the peak height (a peak under 0.05 = no reliable match)
  gain  the vignetting / peripheral-illumination gain: the JPEG grey linearised by the inverse of the frame's own tone curve
        (fitted on the pooled central blocks), over the RAW luma, as a ratio to the centre block, in stops (0 = no correction). Corrected corners read > 0.
A radial fit of the shift field gives the scale (px per px) and the residual distortion: dr = s r + k r^3 (r in JPEG px from
the image centre); the worst |shift| over the blocks is the box misplacement.

Read only: CR3 files are opened read only by the runtime readers. No labels.
usage: jl-geometry.py --files LIST.txt --out FILE.json [--block 384]"""

import argparse
import json
import math
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

GRID = [(0, 0), (0.5, 0), (-0.5, 0), (0, 0.5), (0, -0.5), (0.5, 0.5), (-0.5, -0.5), (0.5, -0.5), (-0.5, 0.5)]
GRID += [(0.9, 0), (-0.9, 0), (0, 0.9), (0, -0.9), (0.9, 0.9), (-0.9, -0.9), (0.9, -0.9), (-0.9, 0.9)]

TAGS = (
    'Model LensModel FocalLength FNumber ISO PictureStyle PeripheralLightingSetting ChromaticAberrationSetting '
    'DistortionCorrectionSetting DigitalLensOptimizerSetting'
).split()


def tags(path):
    out = subprocess.run(
        ['exiftool', '-fast', '-j'] + ['-' + t for t in TAGS] + [path], capture_output=True, timeout=60
    )
    return json.loads(out.stdout)[0]


def phase_shift(a, b):
    """(dy, dx, peak): b(x) ~ a(x - d), Hann-windowed phase correlation with a parabolic sub-pixel peak"""
    h, w = a.shape
    win = np.outer(np.hanning(h), np.hanning(w))
    A = np.fft.fft2((a - a.mean()) * win)
    B = np.fft.fft2((b - b.mean()) * win)
    R = np.conj(A) * B
    R /= np.abs(R) + 1e-9
    r = np.real(np.fft.ifft2(R))
    iy, ix = np.unravel_index(np.argmax(r), r.shape)

    def sub(get, c):
        y0, y1, y2 = get(c - 1), get(c), get(c + 1)
        den = y0 - 2 * y1 + y2
        return 0.0 if den == 0 else 0.5 * (y0 - y2) / den

    dy = iy + sub(lambda k: r[k % h, ix], iy)
    dx = ix + sub(lambda k: r[iy, k % w], ix)
    dy = dy - h if dy > h / 2 else dy
    dx = dx - w if dx > w / 2 else dx
    return float(dy), float(dx), float(r[iy, ix])


def tone_fit(y, J):
    """monotone (log2 luma -> grey) curve of one block from 4 x 4 block means (for the gain map)"""
    h, w = (y.shape[0] // 4) * 4, (y.shape[1] // 4) * 4
    yb = y[:h, :w].reshape(h // 4, 4, w // 4, 4).mean((1, 3)).ravel()
    jb = J[:h, :w].astype(float).reshape(h // 4, 4, w // 4, 4).mean((1, 3)).ravel()
    ok = (yb > 1e-5) & (jb > 3) & (jb < 252)
    if ok.sum() < 50:
        return None
    lx, jy = np.log2(yb[ok]), jb[ok]
    o = np.argsort(lx)
    lx, jy = lx[o], jy[o]
    k = 24
    e = np.linspace(0, len(lx), k + 1).astype(int)
    xp = np.array([np.median(lx[a:b]) for a, b in zip(e[:-1], e[1:])])
    fp = np.maximum.accumulate(np.array([np.median(jy[a:b]) for a, b in zip(e[:-1], e[1:])]))
    return xp + np.arange(k) * 1e-9, fp


def measure(path, block):
    from field import fastframe, rawcrop, tjdec

    e, _head, jpg = fastframe._meta(path, os.path.basename(path), False)
    W, H, _ = tjdec.header(jpg)
    inf = rawcrop.info(path)
    cw, ch = inf['crop'][2], inf['crop'][3]
    out = dict(file=os.path.basename(path), jpg_wh=[W, H], raw_crop=list(inf['crop']), tags=tags(path), blocks=[])
    cx, cy = W / 2.0, H / 2.0
    centre_curve = None
    rows = []
    for u, v in GRID:
        x0 = int(round(cx + u * (W / 2 - block / 2 - 40) - block / 2)) & ~1
        y0 = int(round(cy + v * (H / 2 - block / 2 - 40) - block / 2)) & ~1
        R = (x0, y0, x0 + block, y0 + block)
        if x0 < 8 or y0 < 8 or R[2] > min(W, cw) - 8 or R[3] > min(H, ch) - 8:
            continue
        try:
            y = rawcrop.luma(path, R)
        except Exception as ex:
            out['blocks'].append(dict(u=u, v=v, error=str(ex)))
            continue
        J = tjdec.decode_gray(jpg, R)
        rows.append((u, v, R, y, J))
    if rows:  # one tone curve per frame from the central blocks (|u|, |v| <= 0.5) pooled: corners do not bend it
        cen = [(y, J) for u, v, _R, y, J in rows if abs(u) <= 0.5 and abs(v) <= 0.5]
        centre_curve = tone_fit(np.concatenate([y for y, _ in cen], 1), np.concatenate([J for _, J in cen], 1))
    for u, v, R, y, J in rows:
        xp, fp = rawcrop.tone_curve(np.asarray(y, np.float32), J)
        yt = np.interp(y, xp, fp)
        dy, dx, pk = phase_shift(yt, J.astype(float))
        gain = None
        if centre_curve is not None:
            # JPEG linearised with the centre block's curve; ratio to the RAW luma, block median, in stops
            cxp, cfp = centre_curve
            ok = (J > 8) & (J < 248) & (y > 1e-5)
            if ok.sum() > 500:
                # invert grey -> log2 luma on the monotone part of the centre curve
                fpu, idx = np.unique(cfp, return_index=True)
                if len(fpu) > 3:
                    lj = np.interp(J[ok].astype(float), fpu, cxp[idx])
                    gain = float(np.median(lj - np.log2(y[ok])))
        r_px = math.hypot((R[0] + R[2]) / 2 - cx, (R[1] + R[3]) / 2 - cy)
        out['blocks'].append(
            dict(u=u, v=v, R=list(R), r_px=r_px, dy=dy, dx=dx, peak=pk, gain_stops=gain, j_mean=float(J.mean()))
        )
    g0 = next((b['gain_stops'] for b in out['blocks'] if b.get('u') == 0 and b.get('v') == 0), None)
    for b in out['blocks']:
        if b.get('gain_stops') is not None and g0 is not None:
            b['gain_rel'] = b['gain_stops'] - g0
    # radial fit: the shift's radial component dr = s r + k r^3 over the reliable blocks
    good = [b for b in out['blocks'] if b.get('peak', 0) >= 0.05 and b.get('r_px', 0) > 0]
    if len(good) >= 4:
        r = np.array([b['r_px'] for b in good])
        ux = np.array([((b['R'][0] + b['R'][2]) / 2 - cx) / b['r_px'] if b['r_px'] else 0 for b in good])
        uy = np.array([((b['R'][1] + b['R'][3]) / 2 - cy) / b['r_px'] if b['r_px'] else 0 for b in good])
        dr = np.array([b['dx'] for b in good]) * ux + np.array([b['dy'] for b in good]) * uy
        A = np.column_stack([r, r**3])
        sol, *_ = np.linalg.lstsq(A, dr, rcond=None)
        out['radial'] = dict(scale=float(sol[0]), k3=float(sol[1]), resid=float(np.std(dr - A @ sol)))
    out['max_shift'] = max((math.hypot(b['dx'], b['dy']) for b in good), default=None)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--files', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--block', type=int, default=384)
    a = ap.parse_args()
    res = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    for p in [ln.strip() for ln in open(a.files) if ln.strip()]:
        if p in res:
            continue
        try:
            res[p] = measure(p, a.block)
        except Exception as ex:
            res[p] = dict(error=repr(ex))
        m = res[p]
        print(
            os.path.basename(p),
            (m.get('tags') or {}).get('LensModel'),
            (m.get('tags') or {}).get('FocalLength'),
            'max',
            m.get('max_shift'),
            m.get('radial'),
            flush=True,
        )
        with open(a.out + '.new', 'w') as f:
            json.dump(res, f)
        os.replace(a.out + '.new', a.out)


if __name__ == '__main__':
    main()
