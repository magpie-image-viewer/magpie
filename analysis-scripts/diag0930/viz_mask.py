"""THROWAWAY diagnosis script (diag0930): overlay the stored track box, subject mask and Subject-mode zone on frames.

Usage: python viz_mask.py <tracked.json> <burst> <out.png> <dir of CR3s> <frame number> [<frame number> ...]
Needs MAGPIE_SHARPLIB only for imports; runs from the repository root with the repository venv.
Draws on the landscape JPEG (the coordinates the viewer stores), crops to the region around the mask and rotates the
crop 90 degrees clockwise so a portrait (Rotate 270 CW) shot reads upright. Blue: tracked box, red: mask outline
(cells set), yellow: the zone, green: the detector's own box (subj_box)."""

import io
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, subject_cpu  # noqa: E402

trk, burst, out, raws = sys.argv[1:5]
nums = [int(a) for a in sys.argv[5:]]
d = list(json.load(open(trk)).values())[0][burst]['frames']
panels = []
for n in nums:
    k = 'R52_%04d.CR3' % n
    e = d[k]
    s = e[8]
    jpg = cr3.read_cr3(os.path.join(raws, k))[1]
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = 2300, 900, 6100, 4500
    crop = im.crop((x0, y0, x1, y1))
    a = np.asarray(crop).astype(np.float32)
    mk = subject_cpu.unpack_mask(s['mask'])
    if mk:
        mx0, my0, mx1, my1, M = mk
        full = np.zeros(a.shape[:2], bool)
        ax, ay = mx0 - x0, my0 - y0
        full[ay : ay + M.shape[0], ax : ax + M.shape[1]] = M
        a[full] = a[full] * 0.6 + np.array([255, 0, 0]) * 0.4
    c = Image.fromarray(a.astype(np.uint8))
    dr = ImageDraw.Draw(c)

    def rect(b, col, w=10):
        dr.rectangle([b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0], outline=col, width=w)

    rect(e[5], (0, 90, 255))
    if s.get('box'):
        rect(s['box'], (0, 255, 0), 6)
    z = (s.get('fusion') or {}).get('fa_sm_zone')
    if z:
        rect([int(v) for v in z.split(',')], (255, 255, 0), 10)
    c = c.rotate(90, expand=True).resize((c.width // 4, c.height // 4))
    dr = ImageDraw.Draw(c)
    dr.text((8, 8), '%s p=%.3f %s src=%s' % (k, e[0] or 0, e[1], s.get('src')), fill=(255, 255, 255))
    panels.append(c)
W = sum(p.width for p in panels)
H = max(p.height for p in panels)
sheet = Image.new('RGB', (W, H))
x = 0
for p in panels:
    sheet.paste(p, (x, 0))
    x += p.width
sheet.save(out)
print(out, sheet.size)
