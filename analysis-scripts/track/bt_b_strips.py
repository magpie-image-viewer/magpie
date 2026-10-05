# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent B: strips of the hard targets (RESEARCH, THROWAWAY; not imported by the runtime).
One PNG per (burst, target): every STEP-th frame from the seed, a crop of the 1/2 RGB around the user's label (green
circle; dark green for prop_ok; nothing when occluded), H3 in blue, the methods given as --cfg pickle:config in red,
orange, magenta. Usage: python bt_b_strips.py strips --root ... --root3 ... --labels ... --bursts ... --out <scratch>/b
--cfg res_dino.pkl:SM_S1024_T3_R32_g1,res_anchor.pkl:AA_..."""

import argparse
import os
import pickle
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev

STEP = 3
JOBS = [
    ('tern-flight-0807', 2),
    ('wagtail-flight-0503', 2),
    ('soccer-0613', 2),
    ('crow-ground-0930', 1),
    ('reeds-two-birds-0705', 2),
    ('sky-birds-0731', 2),
]
COLOURS = [(255, 40, 40), (255, 160, 0), (255, 0, 255)]
HALF = 0.035  # crop half side as a share of the width (wider than the 3 % hit radius, so a miss is visible as one)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage')
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--cfg', required=True)
    a = ap.parse_args()
    runs = ev.load_runs(a.root3)
    meths = []
    for item in a.cfg.split(','):
        pk, name = item.split(':')
        with open(os.path.join(a.out, pk), 'rb') as f:
            meths.append((name, pickle.load(f)))
    os.makedirs(os.path.join(a.out, 'strips'), exist_ok=True)
    for r in runs:
        key = (r['burst'], r['target'])
        if key not in JOBS:
            continue
        if not os.path.exists(os.path.join(a.out, 'cache', r['burst'], 'rgb2.npy')):
            print(f'{r["burst"]}: no rgb2.npy yet, skipped')
            continue
        rgb = np.load(os.path.join(a.out, 'cache', r['burst'], 'rgb2.npy'), mmap_mode='r')
        sc = r['w'] / rgb.shape[2]
        half = int(HALF * r['w'] / sc)
        side = 2 * half
        frames = list(range(0, len(r['frames']), STEP))
        cols = 10
        rows_n = (len(frames) + cols - 1) // cols
        sheet = Image.new('RGB', (cols * side, rows_n * (side + 14)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        PH = r['m'][ev.BASE][0]
        for i, j in enumerate(frames):
            k = r['frames'][j]
            c = (
                r['truth'][j]
                if np.isfinite(r['truth'][j]).all()
                else (PH[j] if np.isfinite(PH[j]).all() else r['truth'][0])
            )
            cx, cy = int(c[0] / sc), int(c[1] / sc)
            x0 = min(max(cx - half, 0), rgb.shape[2] - side)
            y0 = min(max(cy - half, 0), rgb.shape[1] - side)
            tile = Image.fromarray(np.ascontiguousarray(rgb[k, y0 : y0 + side, x0 : x0 + side]))
            td = ImageDraw.Draw(tile)

            def mark(p, col, rad=6, kind='x'):
                if p is None or not np.isfinite(p).all():
                    return
                x, y = p[0] / sc - x0, p[1] / sc - y0
                if kind == 'o':
                    td.ellipse([x - rad, y - rad, x + rad, y + rad], outline=col, width=2)
                else:
                    td.line([x - rad, y - rad, x + rad, y + rad], fill=col, width=2)
                    td.line([x - rad, y + rad, x + rad, y - rad], fill=col, width=2)

            if r['lab'][j] and r['vis'][j]:
                mark(r['truth'][j], (0, 255, 0) if r['src'][j] == 'user' else (0, 140, 0), 8, 'o')
            mark(PH[j], (60, 120, 255))
            for (name, res), col in zip(meths, COLOURS):
                P = res.get(key, {}).get(name)
                if P is not None:
                    mark(P[j], col)
            ox, oy = (i % cols) * side, (i // cols) * (side + 14)
            sheet.paste(tile, (ox, oy))
            d.text(
                (ox + 2, oy + side), f'f{k}' + ('' if r['vis'][j] or not r['lab'][j] else ' occ'), fill=(230, 230, 230)
            )
        path = os.path.join(a.out, 'strips', f'{r["burst"]}_t{r["target"]}.png')
        sheet.save(path)
        print(
            path,
            'green user, blue H3, '
            + ', '.join(f'{["red", "orange", "magenta"][i]} {n}' for i, (n, _) in enumerate(meths)),
        )


if __name__ == '__main__':
    main()
