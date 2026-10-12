"""Guide check (b): the jay burst B190 (101EOSR5/R52_1170-1182, WAT off, Flexible Zone AF 1).

usage: python3 bx2_jay.py > jay2.txt    -> v2/img/jay_B190_zone.jpg
Draws, on a crop around the zone, for R52_1176 (body box frame, lens on the branch per FIELD-PARK1-ANALYSIS 7.5),
R52_1181 and R52_1182 (no subject box: all 35 zone points listed, AFPointsInFocus marks the in-focus point):
zone points (thin grey, from field/park1/cache.json focus points / mbox of the multi frames are only the in-focus
ones, so the zone outline is the union x 3502-4882, y 2358-3298 of FIELD-PARK1-ANALYSIS 7.5), the jay body box
(red), the in-focus point(s) (orange). Prints the per-frame box, lens (lag 2) and DOF.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird

BOX = f'{PATHS.RAWS}/park1-work/box/'
RAW = f'{PATHS.RAWS}/shoots/park1/101EOSR5/'
f = pd.read_pickle(BOX + 'frames_box2.pkl')
g = f[f.B == 190][['j', 'file', 'bs', 'af_boxes', 'mbox', 'af_in_focus', 'n_af', 'fd_mm', 'fd2', 'dof2']]
pd.set_option('display.width', 200)
print(g.to_string(index=False))
ZONE = (3502, 2358, 4882, 3298)
try:
    FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 22)
except Exception:
    FONT = ImageFont.load_default()
pans = []
for fn in ['R52_1176.CR3', 'R52_1181.CR3', 'R52_1182.CR3']:
    _, jpg = af_bird.read_cr3(RAW + fn)
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = ZONE[0] - 300, ZONE[1] - 300, ZONE[2] + 300, ZONE[3] + 300
    c = im.crop((x0, y0, x1, y1))
    d = ImageDraw.Draw(c)
    d.rectangle([ZONE[0] - x0, ZONE[1] - y0, ZONE[2] - x0, ZONE[3] - y0], outline=(200, 200, 200), width=3)
    r = g[g.file == fn].iloc[0]
    if isinstance(r.af_boxes, str) and r.af_boxes:
        b = [float(v) for v in r.af_boxes.split(',')]
        d.rectangle([b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0], outline=(255, 0, 0), width=4)
    else:
        b = [float(v) for v in r.mbox.split(',')]
        d.rectangle([b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0], outline=(255, 140, 0), width=5)
    d.rectangle([0, 0, 520, 34], fill=(0, 0, 0))
    lens = r.fd2 if np.isfinite(r.fd2) else np.nan
    d.text(
        (6, 4),
        '%s  %s  lens(lag2) %s' % (fn[:-4], r.bs, '%.1f m' % (lens / 1000) if np.isfinite(lens) else 'n/a'),
        fill=(255, 255, 255),
        font=FONT,
    )
    pans.append(c.resize((c.width // 2, c.height // 2), Image.LANCZOS))
W = sum(p.width for p in pans) + 8 * (len(pans) - 1)
out = Image.new('RGB', (W, pans[0].height), (30, 30, 30))
x = 0
for p in pans:
    out.paste(p, (x, 0))
    x += p.width + 8
out.save(BOX + 'v2/img/jay_B190_zone.jpg', quality=90)
# 1:1 crops of the in-focus points and of the jay box centre in R52_1176
for fn, box in [('R52_1181.CR3', None), ('R52_1182.CR3', None)]:
    r = g[g.file == fn].iloc[0]
    print(fn, 'in-focus point(s):', r.mbox, '| zone x %d-%d y %d-%d' % (ZONE[0], ZONE[2], ZONE[1], ZONE[3]))
print(
    'jay body box R52_1170-1180 union: x %d-%d, y %d-%d'
    % (
        min(float(s.split(',')[0]) for s in g.af_boxes.dropna()),
        max(float(s.split(',')[2]) for s in g.af_boxes.dropna()),
        min(float(s.split(',')[1]) for s in g.af_boxes.dropna()),
        max(float(s.split(',')[3]) for s in g.af_boxes.dropna()),
    )
)
