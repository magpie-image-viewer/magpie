#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull: the tile class map over a frame's target.
"""Draws the tile class map of 2026-10-20-pp-lib.py over the RAW green image of a target: left the target (mean of G1 and G2 at
plane resolution, its median put at 0.18 and sRGB-encoded, upscaled 2x to sensor px), right the same with each 32 px tile tinted
by its class (flat blue, defocus orange, coarse grey, edge red, texture green, saturated magenta) and the readings printed below:
the whole-window RAW Edge Width (as shipped), the edge family x_Ee, the texture family, the push-pull x_PP with its edge share,
the Detail SNR of the whole window and of the TEXTURE tiles, the cutoffs, and the tile counts.

The window is the runtime's (rawgate._noise_read: the box plus the rating margin, one decode, the Dark Strip, the frame's own Frame
Noise slope). A box is given in JPEG px (x0, y0, x1, y1, the viewer's image px) or taken from the frame's single camera AF box.
The CR3 is opened read only.

usage: pp-overlay.py --out DIR [--tag NAME] CR3[@x0,y0,x1,y1] ..."""

import argparse
import importlib.util
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PP = _load('pplib', os.path.join(HERE, '2026-10-20-pp-lib.py'))


def af_box(path):
    """the frame's single camera AF box in JPEG px, or None"""
    from field import fastframe, frame, meta, tjdec

    e, _head, jpg = fastframe._meta(path, os.path.basename(path), False)
    W, H, _ = tjdec.header(jpg)
    mode, use, _m = fastframe._use_box(meta.af_boxes(e, W, H), frame._in_focus_points(e), W, H)
    return (tuple(int(round(float(v))) for v in use[0]) if mode == 'single' and use else None), e.get('ISO')


def display(planes):
    """8-bit display of the green image: (G1 + G2) / 2, median -> 0.18 linear, sRGB curve"""
    g = 0.5 * (planes['G1'] + planes['G2'])
    med = max(float(np.median(g)), 1.0)
    v = np.clip(g / med * 0.18, 0, 1)
    s = np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)
    return (255 * s).astype(np.uint8)


def render(path, box, out_png, title=''):
    from field import rawedge, rawgate

    rd = rawgate._noise_read(path, {}, window=box)
    inf, est = rd['inf'], rd['est']
    win, org = rd['win'], tuple(rd['window'][:2])
    a, b_g = float(est['a']), float(est['b_g'])
    blk, wht, obv = list(inf['black']), float(inf['white']), [float(v) for v in rd['obv']]
    r = PP.readings(win, inf['ph'], org, blk, wht, a, obv, b_g)
    whole = rawedge.read_numpy(win, inf['ph'], org, a, obv, blk, wht)
    from field import emptytarget

    td = emptytarget.measure(win, inf['ph'], org, blk)
    tdm_w, tdf_w = emptytarget.detail_snr(td, a, b_g) if td else (math.nan, math.nan)
    cm = r['cm']
    grey = display(cm['planes'])
    H, W = grey.shape
    rgb = np.repeat(grey[:, :, None], 3, axis=2).astype(float)
    tint = rgb.copy()
    for (i0, i1, j0, j1), k in zip(cm['grid'], cm['cls']):
        if k == PP.OUTSIDE:
            continue
        c = np.array(PP.COLOURS[int(k)], float)
        tint[i0:i1, j0:j1] = 0.55 * tint[i0:i1, j0:j1] + 0.45 * c
    sc = 2  # plane px -> sensor px
    left = Image.fromarray(rgb.astype(np.uint8)).resize((W * sc, H * sc), Image.NEAREST)
    right = Image.fromarray(np.clip(tint, 0, 255).astype(np.uint8)).resize((W * sc, H * sc), Image.NEAREST)
    dr = ImageDraw.Draw(right)
    for i0, i1, j0, j1 in cm['grid']:  # tile borders
        dr.rectangle([j0 * sc, i0 * sc, j1 * sc - 1, i1 * sc - 1], outline=(30, 30, 30))
    gap, text_h = 8, 118
    canvas = Image.new('RGB', (2 * W * sc + gap, H * sc + text_h), (255, 255, 255))
    canvas.paste(left, (0, 0))
    canvas.paste(right, (W * sc + gap, 0))
    d = ImageDraw.Draw(canvas)
    s = PP.summary(r)

    def f(v, n=2):
        return '-' if v is None or not math.isfinite(v) else f'{v:+.{n}f}'

    def px(y):
        return '-' if y is None or not math.isfinite(y) else f'{2**y:.2f} px'

    lines = [
        f'{title}  ISO {inf.get("iso", "")}  window {win.shape[1]}x{win.shape[0]} sensor px  a {a:.2f}  s_ref {f(s["s_ref"])}  s_def {s["s_def"]:.2f} px',
        f'RAW Edge Width whole window: x_E {f(whole["x_E"])} (s {whole["s_hat"] and round(whole["s_hat"], 2)} px, {whole["state"]})   '
        f'edge family: x_Ee {f(s["xEe"])} ({px(s["yE"])}, se {f(s["seE"])})   texture family: {px(s["yT"])} (se {f(s["seT"])})',
        f'push-pull: x_PP {f(s["xPP"])} ({px(s["yPP"])}, se {f(s["sePP"])}, edge share {f(s["aE"])}, {s["pp_state"]})   '
        f'defocus family: {px(s["yD"])}',
        f'Detail SNR tdf / tdm: whole {f(tdf_w)} / {f(tdm_w)}, texture tiles {f(s["tdfT"])} / {f(s["tdmT"])}, edge+texture {f(s["tdfF"])} / {f(s["tdmF"])}   '
        f'cutoff (cyc/px): whole {f(s["cutW"], 3)}, texture {f(s["cutT"], 3)}, edge+texture {f(s["cutF"], 3)}',
        'tiles: ' + ', '.join(f'{c} {s["n_" + c]}' for c in PP.CLASSES if s['n_' + c]),
        'tints: flat blue, defocus orange, coarse grey, edge red, texture green, saturated magenta (32 sensor px tiles)',
    ]
    for i, t in enumerate(lines):
        d.text((6, H * sc + 4 + 18 * i), t, fill=(0, 0, 0))
    canvas.save(out_png)
    return s, whole


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('items', nargs='+')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for it in a.items:
        path, _, bx = it.partition('@')
        name = os.path.splitext(os.path.basename(path))[0]
        if bx:
            box = tuple(int(v) for v in bx.split(','))
        else:
            box, _iso = af_box(path)
            if box is None:
                print(name, 'no single AF box: give one as CR3@x0,y0,x1,y1', flush=True)
                continue
        tag = os.path.basename(os.path.dirname(path))
        out = os.path.join(a.out, f'pp-{tag}-{name}.png')
        s, whole = render(path, box, out, f'{tag}/{name}')
        print(
            f'{out}: x_E {whole["x_E"]}, x_Ee {s["xEe"]:.3f}, x_PP {s["xPP"]:.3f}, aE {s["aE"]:.2f}, '
            + ', '.join(f'{c} {s["n_" + c]}' for c in PP.CLASSES if s['n_' + c]),
            flush=True,
        )


if __name__ == '__main__':
    main()
