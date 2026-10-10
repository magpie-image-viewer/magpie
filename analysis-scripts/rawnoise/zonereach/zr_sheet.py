# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code.
"""Contact sheets: AF box red, tracking area blue, grown zone (seed + disc at the stop radius) green, reading and grade in the caption.
Usage: zr_sheet.py out.png set row-index... ; set is s9, r7 or d4 (picks the grade file)."""

import io
import os
import pickle
import sys

from PIL import Image, ImageDraw

from field import cr3
from raterkit import analysis as A

OUT = os.environ['ZR_OUT']
SCR = os.environ['MAGPIE_SCRATCH']
R = pickle.load(open(os.path.join(OUT, 'meta.pkl'), 'rb'))
run = pickle.load(open(os.path.join(OUT, 'run.pkl'), 'rb'))
g = {}
for d in ('spot9/round', 'rater7'):
    for r in A.load_rows(os.path.join(SCR, d)):
        g[(d[:2], r['idx'])] = r['pick']
T = 480
tiles = []
for i in [int(v) for v in sys.argv[3:]]:
    m, r = R[i], run[i]
    z = r['zr']['mask']
    _, jpg = cr3.read_cr3(m['path'])
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    x0, y0, x1, y1 = m['boxes'][0]
    sx0, sy0, sx1, sy1 = r['seed']
    cx, cy = r['c0']
    s = max(x1 - x0, y1 - y0, r['R'] * 2.4, 120) * 1.3
    k = T / (2 * s)
    ox, oy = cx - s, cy - s
    c = im.crop((int(ox), int(oy), int(cx + s), int(cy + s))).resize((T, T), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    f = lambda b: [(b[0] - ox) * k, (b[1] - oy) * k, (b[2] - ox) * k, (b[3] - oy) * k]  # noqa: E731
    d.rectangle(f((x0, y0, x1, y1)), outline=(255, 0, 0), width=2)
    if m.get('trk') is not None:
        a, b, w, h = m['trk']
        d.rectangle(f((a - w / 2, b - h / 2, a + w / 2, b + h / 2)), outline=(60, 120, 255), width=2)
    if 'radius' in z:
        rr = z['radius']
        d.ellipse(f((cx - rr, cy - rr, cx + rr, cy + rr)), outline=(0, 230, 0), width=2)
    det = r.get('mask')
    pick = g.get((m['set'][:2] if m['set'] == 'r7' else 'sp', m.get('idx')), '') if False else ''
    t = Image.new('RGB', (T, T + 28), (20, 20, 20))
    t.paste(c, (0, 0))
    gr = g.get(('sp', int(m['idx']))) if m['set'] == 's9' else g.get(('ra', int(m['idx']))) if m['set'] == 'r7' else ''
    ImageDraw.Draw(t).text(
        (3, T + 1),
        '%s %s grade %s ISO %d seed %s' % (m['file'][4:8], m['set'], gr, int(m['iso']), r['kind']),
        fill=(255, 255, 255),
    )
    ImageDraw.Draw(t).text(
        (3, T + 13),
        'ZR %s k %s lv %s p %s | box %s'
        % (
            z['state'],
            z.get('k', '-'),
            z.get('level', '-'),
            '%.2f' % z['p'] if z.get('p') is not None and z['state'] == 'edge' else '-',
            r['box']['state'],
        ),
        fill=(255, 255, 0),
    )
    tiles.append(t)
cols = 4
rows = (len(tiles) + cols - 1) // cols
sh = Image.new('RGB', (cols * T, rows * (T + 28)))
for j, t in enumerate(tiles):
    sh.paste(t, ((j % cols) * T, (j // cols) * (T + 28)))
sh.save(sys.argv[1])
print(sh.size)
