# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code.
"""Open item 1: where is the AFTrackingArea? Draws the AF box (red) and the tracking area under three readings of its four
numbers: (x0, y0, w, h) top-left (blue), (cx, cy, w, h) centre (cyan), and centre relative to the image centre, +y up
(yellow), on the embedded JPEG. Usage: t1_trk.py out.png row-index..."""

import io
import os
import pickle
import sys

from PIL import Image, ImageDraw

from field import cr3

OUT = os.environ['ZR_OUT']
R = pickle.load(open(os.path.join(OUT, 'meta.pkl'), 'rb'))
idx = [int(v) for v in sys.argv[2:]]
T = 520
tiles = []
for i in idx:
    r = R[i]
    _, jpg = cr3.read_cr3(r['path'])
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = r['boxes'][0]
    a, b, w, h = r['trk']
    cands = {
        'tl': ((a, b, a + w, b + h), (80, 120, 255)),
        'ctr': ((a - w / 2, b - h / 2, a + w / 2, b + h / 2), (0, 255, 255)),
        'rel': ((im.width / 2 + a - w / 2, im.height / 2 - b - h / 2, im.width / 2 + a + w / 2, im.height / 2 - b + h / 2), (255, 255, 0)),
    }  # fmt: skip
    cx, cy, s = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0, w, h) * 1.6
    k = T / (2 * s)
    c = im.crop((int(cx - s), int(cy - s), int(cx + s), int(cy + s))).resize((T, T), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    ox, oy = cx - s, cy - s
    d.rectangle([(x0 - ox) * k, (y0 - oy) * k, (x1 - ox) * k, (y1 - oy) * k], outline=(255, 0, 0), width=2)
    for nm, (bx, col) in cands.items():
        d.rectangle([(bx[0] - ox) * k, (bx[1] - oy) * k, (bx[2] - ox) * k, (bx[3] - oy) * k], outline=col, width=1)
    t = Image.new('RGB', (T, T + 14), (20, 20, 20))
    t.paste(c, (0, 0))
    ImageDraw.Draw(t).text(
        (3, T + 1), f"{r['file'][4:8]} {r['ori'][:12]} {r['target']} {im.size}", fill=(255, 255, 255)
    )
    tiles.append(t)
cols = 4
rows = (len(tiles) + cols - 1) // cols
sh = Image.new('RGB', (cols * T, rows * (T + 14)))
for j, t in enumerate(tiles):
    sh.paste(t, ((j % cols) * T, (j // cols) * (T + 14)))
sh.save(sys.argv[1])
print(sh.size)
