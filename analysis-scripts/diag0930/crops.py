"""THROWAWAY diagnosis script (diag0930): side-by-side crops of frames around the tracked box, rotated for a portrait shot.

Usage: python crops.py <state dir copy> <burst> <CR3 dir> <out.png> <frame number> [<frame number> ...]
Each panel: the tracked box grown by 15 %, the tracked box (blue), the AF box (cyan), labelled with the frame number,
the stored p and band, and the stored subject source. Decoded gray from the embedded JPEG, like the viewer. Saves one sheet."""

import json
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, tjdec  # noqa: E402

st, burst, raws, out = sys.argv[1:5]
d = list(json.load(open(os.path.join(st, 'tracked.json'))).values())[0][burst]['frames']
cache = {v['file']: v for v in json.load(open(os.path.join(st, 'cache.json'))).values()}
panels = []
for n in (int(a) for a in sys.argv[5:]):
    k = 'R52_%04d.CR3' % n
    e = d[k]
    jpg = cr3.read_cr3(os.path.join(raws, k))[1]
    W, H, _ = tjdec.header(jpg)
    b = e[5]
    g = 0.15 * max(b[2] - b[0], b[3] - b[1])
    c = (int(max(0, b[0] - g)) & ~1, int(max(0, b[1] - g)) & ~1, int(min(W, b[2] + g)), int(min(H, b[3] + g)))
    im = Image.fromarray(tjdec.decode_gray(jpg, c)).convert('RGB')
    dr = ImageDraw.Draw(im)
    af = [int(v) for v in cache[k]['af_boxes'].split(',')[:4]]
    for bx, col in ((b, (80, 120, 255)), (af, (0, 255, 255))):
        dr.rectangle([bx[0] - c[0], bx[1] - c[1], bx[2] - c[0], bx[3] - c[1]], outline=col, width=8)
    im = im.rotate(90, expand=True)
    im = im.resize((im.width // 4, im.height // 4))
    ImageDraw.Draw(im).text(
        (8, 8), '%s p=%s %s src=%s' % (k[4:8], e[0], e[1], (e[8] or {}).get('src')), fill=(255, 255, 0)
    )
    panels.append(im)
sheet = Image.new('RGB', (sum(p.width for p in panels), max(p.height for p in panels)))
x = 0
for p in panels:
    sheet.paste(p, (x, 0))
    x += p.width
sheet.save(out)
print(out, sheet.size)
