#!/usr/bin/env python3
"""Render the AF box area of chosen frames: grey crop at 2x (box + margin) next to
the same crop with the coherent sharp-edge pixels (focus_abs.tile75 selection) in red
and a per-cell steepness map. Research aid for "wrong part sharp"."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from field import tjdec, sharp, focus_abs as F

RAW = f'{PATHS.RAWS}/shoots/park1'
OUT = os.path.dirname(os.path.abspath(__file__))


def panel(d, f, box, scale=None, margin=0.6):
    head, jpg = af_bird.read_cr3(os.path.join(RAW, d, f))
    W, H, _ = tjdec.header(jpg)
    x0, y0, x1, y1 = box
    m = margin * max(x1 - x0, y1 - y0)
    R = (int(max(0, x0 - m)), int(max(0, y0 - m)), int(min(W, x1 + m)), int(min(H, y1 + m)))
    y = tjdec.decode_gray(jpg, R).astype(np.float32)
    gx, gy = F._grads(y)
    g = np.hypot(gx, gy)
    jxx, jyy, jxy = F._gblur(gx * gx, 1.5), F._gblur(gy * gy, 1.5), F._gblur(gx * gy, 1.5)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-6)
    r = sharp.local_range(y)
    st = g / np.maximum(r, 1)
    cand = (coh >= F.COH) & (r >= F.FLOOR)
    thr = np.quantile(g[cand], 0.9) if cand.sum() > 50 else np.inf
    sel = cand & (g >= thr)
    b = (x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1])
    base = np.clip(y, 0, 255).astype(np.uint8)
    a = Image.fromarray(base).convert('RGB')
    rgb = np.stack([base] * 3, -1).copy()
    hot = sel & (st >= 0.25)
    warm = sel & (st < 0.25)
    rgb[hot] = (255, 40, 40)
    rgb[warm] = (60, 140, 255)
    c = Image.fromarray(rgb)
    for im in (a, c):
        ImageDraw.Draw(im).rectangle(b, outline=(255, 220, 0), width=1)
    w, h = a.size
    scale = scale or max(1, int(900 // w)) if w < 900 else scale or 1
    if w > 900:
        k = 900 / w
        a = a.resize((900, int(h * k)))
        c = c.resize((900, int(h * k)))
        w, h = a.size
    out = Image.new('RGB', (2 * w * scale + 10, h * scale + 18), (30, 30, 30))
    out.paste(a.resize((w * scale, h * scale), Image.NEAREST), (0, 18))
    out.paste(c.resize((w * scale, h * scale), Image.NEAREST), (w * scale + 10, 18))
    ib = (slice(b[1], b[3]), slice(b[0], b[2]))
    ImageDraw.Draw(out).text(
        (4, 2),
        f'{f}  box sel px {int(sel[ib].sum())}  hot {int(hot[ib].sum())}  cand {int(cand[ib].sum())}',
        fill=(255, 255, 255),
    )
    return out


if __name__ == '__main__':
    d = sys.argv[1]
    ims = []
    for spec in sys.argv[2:]:
        f, bx = spec.split('@')
        ims.append(panel(d, f, tuple(int(v) for v in bx.split(','))))
    W = max(i.size[0] for i in ims)
    Hs = sum(i.size[1] for i in ims)
    sheet = Image.new('RGB', (W, Hs), (30, 30, 30))
    yy = 0
    for i in ims:
        sheet.paste(i, (0, yy))
        yy += i.size[1]
    name = os.environ.get('LOOK', 'look.png')
    sheet.save(os.path.join(OUT, name))
    print(os.path.join(OUT, name), sheet.size)
