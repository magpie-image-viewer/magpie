# throwaway spike, 2026-10-15 (subj-burst). Side-by-side zone overlays of the frames where A and B differ most.
"""For the K frames with the largest |p_A - p_B| (frames with p in both): one PNG per frame, left A (per-frame mask),
right B (seed mask moved with the tracked box); drawn: tracked box (white), mask outline (green A / orange B),
Subject Tiles zone (yellow), and the p of each. Output <scratch>/subj-burst/overlays/. Usage: overlays.py [K]"""

import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import analyze as AN  # noqa: E402
import common as C  # noqa: E402
import af_viewer as V  # noqa: E402
from field import subject_cpu, tjdec  # noqa: E402


def outline(img, mask, scale, col):
    m = subject_cpu.unpack_mask(mask or '')
    if m is None:
        return
    x0, y0, x1, y1, a = m
    a = a[::8, ::8]
    h, w = a.shape
    sx, sy = (x1 - x0) / w * scale, (y1 - y0) / h * scale
    edge = a & ~(np.pad(a, 1)[1:-1, 2:] & np.pad(a, 1)[1:-1, :-2] & np.pad(a, 1)[2:, 1:-1] & np.pad(a, 1)[:-2, 1:-1])
    d = ImageDraw.Draw(img)
    for y, x in zip(*np.nonzero(edge)):
        X, Y = x0 * scale + x * sx, y0 * scale + y * sy
        d.rectangle([X, Y, X + max(sx, 2), Y + max(sy, 2)], fill=col)


def main(k=6):
    df = {nm: AN.frame_df(nm)[0] for nm in 'GNP'}
    allf = []
    for nm, d in df.items():
        d = d.dropna(subset=['a_p', 'b_p']).copy()
        d['set'] = nm
        allf.append(d)
    import pandas as pd

    a = pd.concat(allf)
    a['dp'] = (a.a_p - a.b_p).abs()
    top = a.sort_values('dp', ascending=False).head(k)
    out = os.path.join(C.OUT, 'overlays')
    os.makedirs(out, exist_ok=True)
    bursts = {nm: {b['key']: b for b in C.bursts(nm)} for nm in 'GNP'}
    for n, r in enumerate(top.itertuples(), 1):
        b = bursts[r.set][r.burst]
        path = next(f['path'] for f in b['frames'] if f['file'] == r.file)
        jpg = V.full_bytes(path)
        W, H, _ = tjdec.header(jpg)
        boxes = [x for x in (r.a_box, r.b_box) if x]
        zs = [[float(v) for v in z.split(',')] for z in (r.a_zone, r.b_zone) if z]
        allb = boxes + zs
        x0 = int(min(b_[0] for b_ in allb))
        y0 = int(min(b_[1] for b_ in allb))
        x1 = int(max(b_[2] for b_ in allb))
        y1 = int(max(b_[3] for b_ in allb))
        g = 0.1 * max(x1 - x0, y1 - y0)
        R = (int(max(0, x0 - g)), int(max(0, y0 - g)), int(min(W, x1 + g)), int(min(H, y1 + g)))
        sc = 1
        for s in (8, 4, 2):
            if max(R[2] - R[0], R[3] - R[1]) / s >= 700:
                sc = s
                break
        Rs = (R[0] // sc, R[1] // sc, -(-R[2] // sc), -(-R[3] // sc))
        rgb = tjdec.decode(jpg, Rs, scale=sc, gray=False)
        panels = []
        for tag, box, mask, zone, p, col in (
            ('A per-frame', r.a_box, r.a_mask, r.a_zone, r.a_p, (0, 255, 0)),
            ('B per-burst', r.b_box, r.b_mask, r.b_zone, r.b_p, (255, 140, 0)),
        ):
            im = Image.fromarray(np.ascontiguousarray(rgb))
            s = 1.0 / sc
            ox, oy = Rs[0] * sc, Rs[1] * sc
            # draw in decoded px: shift the full-res geometry by the crop origin
            tmp = Image.new('RGB', im.size)
            m = subject_cpu.unpack_mask(mask or '')
            d = ImageDraw.Draw(im)
            if box:
                d.rectangle(
                    [(box[0] - ox) * s, (box[1] - oy) * s, (box[2] - ox) * s, (box[3] - oy) * s],
                    outline=(255, 255, 255),
                    width=3,
                )
            if zone:
                z = [float(v) for v in zone.split(',')]
                d.rectangle(
                    [(z[0] - ox) * s, (z[1] - oy) * s, (z[2] - ox) * s, (z[3] - oy) * s], outline=(255, 255, 0), width=4
                )
            if m is not None:
                x0m, y0m, x1m, y1m, arr = m
                arr = arr[::8, ::8]
                h, w = arr.shape
                ov = np.zeros((h, w, 4), np.uint8)
                ov[arr] = (*col, 110)
                oi = Image.fromarray(ov, 'RGBA').resize(
                    (max(1, int((x1m - x0m) * s)), max(1, int((y1m - y0m) * s))), Image.NEAREST
                )
                im.paste(oi, (int((x0m - ox) * s), int((y0m - oy) * s)), oi)
            d.text((8, 8), f'{tag}  p={p:.3f}  grade {r.grade}', fill=(255, 255, 255))
            panels.append(im)
        w = sum(p.size[0] for p in panels) + 10
        canvas = Image.new('RGB', (w, max(p.size[1] for p in panels)), (30, 30, 30))
        canvas.paste(panels[0], (0, 0))
        canvas.paste(panels[1], (panels[0].size[0] + 10, 0))
        fn = os.path.join(out, f'{n}_{r.set}_{r.file}_dp{r.dp:.2f}.png')
        canvas.save(fn)
        print(fn, r.burst, 'pA', round(r.a_p, 3), 'pB', round(r.b_p, 3), 'grade', r.grade, 'iso', r.iso)


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6)
