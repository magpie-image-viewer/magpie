#!/usr/bin/env python3
"""Grid of AF-box crops with coverage.py's sharp pixels: red = not on a thin line,
cyan = thin-line pixels; yellow = box. Usage: LOOK=x.png look2.py KEY... (keys from coverage_feat.csv)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from field import tjdec, sharp, focus_abs as F
from coverage import line_partner

RAW = f'{PATHS.RAWS}/shoots/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
PW = 560


def panel(r):
    head, jpg = af_bird.read_cr3(os.path.join(RAW, r.dir, r.file))
    W, H, _ = tjdec.header(jpg)
    x0, y0, x1, y1 = r.bx0, r.by0, r.bx1, r.by1
    m = 0.4 * max(x1 - x0, y1 - y0)
    R = (int(max(0, x0 - m)), int(max(0, y0 - m)), int(min(W, x1 + m)), int(min(H, y1 + m)))
    y = tjdec.decode_gray(jpg, R).astype(np.float32)
    sn = F.noise_sigma(y)
    gx, gy = F._grads(y)
    g = np.hypot(gx, gy)
    jxx, jyy, jxy = F._gblur(gx * gx, 1.5), F._gblur(gy * gy, 1.5), F._gblur(gx * gy, 1.5)
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy**2) / (jxx + jyy + 1e-6)
    rng = sharp.local_range(y)
    shp = (coh >= F.COH) & (rng >= F.FLOOR) & (g / np.maximum(rng, 1) >= 0.22) & (g >= 4 * sn)
    line = line_partner(gx, gy, g, shp)
    base = np.clip(y, 0, 255).astype(np.uint8)
    rgb = np.stack([base] * 3, -1).copy()
    d = np.zeros_like(shp)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            d |= np.roll(shp & ~line, (dy, dx), (0, 1))
    rgb[d] = (255, 40, 40)
    d = np.zeros_like(shp)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            d |= np.roll(line, (dy, dx), (0, 1))
    rgb[d] = (0, 230, 255)
    im = Image.fromarray(rgb)
    ImageDraw.Draw(im).rectangle((x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1]), outline=(255, 220, 0), width=3)
    k = PW / max(im.size)
    im = im.resize((int(im.size[0] * k), int(im.size[1] * k)), Image.LANCZOS)
    out = Image.new('RGB', (PW, PW + 20), (30, 30, 30))
    out.paste(im, (0, 20))
    ImageDraw.Draw(out).text(
        (4, 4),
        f'{r.file} ISO{r.iso} {r.rating or "-"} p{r.p:.2f} lines {1 - r.n_nlc / max(r.n_sharpc, 1):.2f}',
        fill=(255, 255, 255),
    )
    return out


if __name__ == '__main__':
    d = pd.read_csv(os.path.join(HERE, 'coverage_feat.csv')).fillna({'rating': ''})
    d['p'] = [F.p_sharp(a, b, c) for a, b, c in zip(d.fa_tile75, d.fa_hf, d.iso)]
    rows = [d[d.key == k].iloc[0] for k in sys.argv[1:]]
    ims = [panel(r) for r in rows]
    cols = 4
    sheet = Image.new('RGB', (cols * PW, ((len(ims) + cols - 1) // cols) * (PW + 20)), (30, 30, 30))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * PW, (i // cols) * (PW + 20)))
    name = os.environ.get('LOOK', 'look2.png')
    sheet.save(os.path.join(HERE, name))
    print(name, sheet.size)
