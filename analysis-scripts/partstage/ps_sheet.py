# THROWAWAY research script (part-stage prototype): contact sheet of field/parts.py results. Each tile is the subject crop
# (box grown 25 %) with the camera's AFTrackingArea (blue), our eye box (yellow), head box (cyan), body box (purple), and the
# eye point. Usage: $PY analysis-scripts/partstage/ps_sheet.py EV.pkl OUT.png CLS N [SEED]   (EV.pkl: ps_eval.py output)
import pickle
import random
import sys

from PIL import Image, ImageDraw

from field import cr3, parts, subject

ev, out, cls, n = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
seed = int(sys.argv[5]) if len(sys.argv) > 5 else 1
rows = [r for r in pickle.load(open(ev, 'rb')) if (r.get('subj') or {}).get('cls') == cls]
random.Random(seed).shuffle(rows)
T = 420
tiles = []
for r in rows[:n]:
    _, jpg = cr3.read_cr3(r['path'])
    W, H = r['W'], r['H']
    s = subject.find_subject(jpg, r['box'], None, W, H)
    if s is None:
        continue
    p = parts.run(jpg, W, H, s['box'], s['cls'], s['mask'], r['box'])
    b = s['box']
    g = 0.25 * max(b[2] - b[0], b[3] - b[1])
    x0, y0, x1, y1 = max(0, b[0] - g), max(0, b[1] - g), min(W, b[2] + g), min(H, b[3] + g)
    sc = 1
    for k in (8, 4, 2):
        if (x1 - x0) / k >= T:
            sc = k
            break
    from field import tjdec

    a = tjdec.decode(jpg, (int(x0 // sc), int(y0 // sc), int(x1 // sc), int(y1 // sc)), scale=sc, gray=False)
    im = Image.fromarray(a)
    f = im.width / (x1 - x0)
    dr = ImageDraw.Draw(im)

    def rect(bx, col, w=2):
        dr.rectangle([(bx[0] - x0) * f, (bx[1] - y0) * f, (bx[2] - x0) * f, (bx[3] - y0) * f], outline=col, width=w)

    cx, cy, w, h = r['trk']
    rect((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), (60, 120, 255))
    tag = 'none'
    if p:
        for k, col in (('body', (193, 140, 255)), ('head', (46, 230, 200)), ('eye', (255, 212, 0))):
            if p.get(k):
                rect(p[k]['box'], col)
        if p.get('eye'):
            ex, ey = p['eye']['pt']
            dr.ellipse([(ex - x0) * f - 3, (ey - y0) * f - 3, (ex - x0) * f + 3, (ey - y0) * f + 3], fill=(255, 0, 0))
        tag = ' '.join(k[0] for k in ('eye', 'head', 'body') if p.get(k))
    im.thumbnail((T, T))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, 210, 14], fill=(0, 0, 0))
    dr.text((3, 2), f'{r["file"]} {r["target"]} {tag}', fill=(255, 255, 255))
    tiles.append(im)
cols = 5
rowsn = -(-len(tiles) // cols)
sheet = Image.new('RGB', (cols * T, rowsn * T), (20, 20, 20))
for i, t in enumerate(tiles):
    sheet.paste(t, ((i % cols) * T, (i // cols) * T))
sheet.save(out)
print(len(tiles), out)
