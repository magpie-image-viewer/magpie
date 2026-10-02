import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from PIL import Image, ImageDraw
from core.af_bird import read_cr3
import tjdec

SSD = PATHS.DATA
d = pd.read_pickle(sys.argv[1])
col = sys.argv[2]
out = sys.argv[3]
a = d.err_box_dof.abs()
bad_in = d[a <= 0.7].nsmallest(8, col)
bad_out = d[a > 2.5].nlargest(8, col)
good_in = d[a <= 0.7].nlargest(4, col)
tiles = []
for grp, lab in ((bad_in, 'IN-low'), (bad_out, 'OUT-high'), (good_in, 'IN-high')):
    for _, r in grp.iterrows():
        jpg = (
            read_cr3(os.path.join(SSD, r.batch, r.file))[1]
            if not r.file.endswith('JPG')
            else open(os.path.join(SSD, r.batch, r.file), 'rb').read()
        )
        x0, y0, x1, y1 = map(float, r.af_boxes.split(','))
        m = 0.5 * max(x1 - x0, y1 - y0)
        R = tuple(int(v) for v in (max(0, x0 - m), max(0, y0 - m), x1 + m, y1 + m))
        g = tjdec.decode_gray(jpg, R)
        im = Image.fromarray(g).convert('RGB')
        dr = ImageDraw.Draw(im)
        dr.rectangle((x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1]), outline=(255, 0, 0), width=3)
        im = im.resize((300, int(300 * im.size[1] / im.size[0])))
        dr = ImageDraw.Draw(im)
        dr.rectangle((0, 0, 300, 14), fill=(0, 0, 0))
        dr.text(
            (2, 1),
            f'{lab} {r.file[4:8]} e{r.err_box_dof:+.1f} {col[4:]}{r[col]:+.2f} rel{r.af_box_rel:.2f}',
            fill=(255, 255, 0),
        )
        tiles.append(im)
W = 4
rows = [tiles[i : i + W] for i in range(0, len(tiles), W)]
H = max(t.size[1] for t in tiles)
sheet = Image.new('RGB', (300 * W, H * len(rows)))
for i, row in enumerate(rows):
    for j, t in enumerate(row):
        sheet.paste(t, (300 * j, H * i))
sheet.save(out, quality=88)
