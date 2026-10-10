# THROWAWAY spike code (motion into Fusion, 2026-10-11). Not runtime.
"""Contact sheet of the AF zones of burst 705 at 100 % of the embedded JPEG. Usage: sheet705.py FOLDER_JSON OUT_PNG CARD_DIR
Reads the frames' AF box from the viewer's folder json (scratch); card files are read only."""

import io, json, sys
from PIL import Image, ImageDraw
from field import cr3

d = json.load(open(sys.argv[1]))
card = sys.argv[3]
fr = [f for f in d['frames'] if 2153 <= int(f['file'][4:8]) <= 2157]
Wc = 760
tiles = []
for f in fr:
    _, jpg = cr3.read_cr3(card + '/' + f['file'])
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = [float(v) for v in f['af_boxes'].split(';')[0].split(',')]
    s = im.width / f['img_w']
    x0, y0, x1, y1 = x0 * s, y0 * s, x1 * s, y1 * s
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    c = im.crop((int(cx - Wc / 2), int(cy - Wc / 2), int(cx + Wc / 2), int(cy + Wc / 2)))
    t = Image.new('RGB', (Wc, Wc + 30), (20, 20, 20))
    t.paste(c, (0, 0))
    ImageDraw.Draw(t).text(
        (4, Wc + 4),
        f"{f['file'][4:8]} iso{f['iso']} p={f['mg_p']:.2f} blur={f['blur_px']:.1f}px {f['blur_lvl']} la={f['blur_la']:.1f} lc={f['blur_lc']:.1f}  jpeg {im.width}px box {x1 - x0:.0f}px",
        fill=(255, 255, 255),
    )
    tiles.append(t)
sh = Image.new('RGB', (3 * Wc, 2 * (Wc + 30)))
for i, t in enumerate(tiles):
    sh.paste(t, ((i % 3) * Wc, (i // 3) * (Wc + 30)))
sh.save(sys.argv[2])
