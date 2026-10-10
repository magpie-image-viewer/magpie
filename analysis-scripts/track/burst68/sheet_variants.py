"""THROWAWAY: side-by-side sheet, a row per variant, a column per selected frame; green = AGENT reference, red = the
variant's box. Writes OUT/variants_best.jpg (m_exact, m_fast) and OUT/variants_worst.jpg (the rest)."""

import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

FR = [1236, 1238, 1250, 1257, 1262, 1268, 1272, 1273]
ref = {int(k): v for k, v in json.load(open(c.OUT + '/reference.json')).items()}


def row(name, rows):
    tr = {r['frame']: r for r in rows}
    bx = {n: tr[n]['box'] for n in FR}
    lab = {n: f"{name} {tr[n]['how']}" for n in FR}
    p = f'{c.OUT}/_row.jpg'
    c.crop_sheet(bx, p, cols=len(FR), cw=420, ch=290, ns=FR, labels=lab, extra={n: ref[n] for n in FR})
    return Image.open(p).copy()


def stack(names, out):
    rs = []
    for nm in names:
        if nm == 'page':
            rs.append(row(nm, [dict(frame=n, box=f['box'], how=f['how']) for n, f in c.load_page_track().items()]))
        else:
            rs.append(row(nm, json.load(open(f'{c.OUT}/run_{nm}.json'))['track']))
    im = Image.new('RGB', (rs[0].size[0], sum(r.size[1] for r in rs)))
    y = 0
    for r in rs:
        im.paste(r, (0, y))
        y += r.size[1]
    im.save(out, quality=88)


stack(['m_exact_combined', 'm_fast_combined', 'm_fast_960_combined'], c.OUT + '/variants_best.jpg')
stack(
    ['n_fast_combined', 's_fast_combined', 'm_fast_crawl', 'm_fast_pdiff', 'm_fast_classic'],
    c.OUT + '/variants_worst.jpg',
)
