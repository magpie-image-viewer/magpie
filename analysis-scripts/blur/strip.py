# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike): side-by-side 100 % subject crops with the estimate written on
each and a line of the estimated blur length drawn at the estimated direction.
Usage: python strip.py <cache-dir> <out.png> <estimator: e1|e2|e4> R52_0088 R52_0094 ...
The estimates are agent output (an algorithm), not human ratings."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image, ImageDraw

import estimators as E

CW, CH = 420, 320  # crop size at 100 %


def crop_of(g, m):
    H, W = g.shape
    if m.any():
        ys, xs = np.nonzero(m)
        cy, cx = int(ys.mean()), int(xs.mean())
    else:
        cy, cx = H // 2, W // 2
    y0 = int(np.clip(cy - CH // 2, 0, max(0, H - CH)))
    x0 = int(np.clip(cx - CW // 2, 0, max(0, W - CW)))
    return y0, x0


def main():
    cache, out, est, names = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    tiles = []
    for n in names:
        z = np.load(os.path.join(cache, n + '.npz'))
        d = json.loads(str(z['meta']))
        g, m = z['g'], z['m']
        r = E.run(est, g, m)
        y0, x0 = crop_of(g, m)
        im = Image.fromarray(g[y0 : y0 + CH, x0 : x0 + CW]).convert('RGB')
        dr = ImageDraw.Draw(im)
        L, th = r['L'], r['th']
        if np.isfinite(L) and np.isfinite(th):
            cx, cy = im.width // 2, im.height // 2
            dx, dy = np.cos(np.radians(th)) * L / 2, np.sin(np.radians(th)) * L / 2
            dr.line([cx - dx, cy - dy, cx + dx, cy + dy], fill=(255, 40, 40), width=2)
        Lh, thh = r['L_hi'], r['th_hi']
        if np.isfinite(Lh) and np.isfinite(thh):
            cx, cy = im.width // 2, im.height // 2 + 12
            dx, dy = np.cos(np.radians(thh)) * Lh / 2, np.sin(np.radians(thh)) * Lh / 2
            dr.line([cx - dx, cy - dy, cx + dx, cy + dy], fill=(60, 160, 255), width=2)
        txt = f"{n[4:]} 1/{round(1 / d['exp_s'])} {est} L={L:.1f}px th={th:.0f} p90={Lh:.1f}@{thh:.0f} {r['ms']:.0f}ms"
        if 'lvl' in r:
            txt = f"{n[4:]} 1/{round(1 / d['exp_s'])} {r['lvl']} {L:.0f}px dir {th:.0f} La {r['la']:.0f} Lc {r['lc']:.0f} t{r['tiles']} {r['ms']:.0f}ms"
        dr.rectangle([0, 0, im.width, 14], fill=(0, 0, 0))
        dr.text((3, 1), txt, fill=(255, 255, 0))
        tiles.append(im)
    cols = min(len(tiles), 3)
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * CW, rows * CH))
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % cols) * CW, (i // cols) * CH))
    sheet.save(out)


if __name__ == '__main__':
    main()
