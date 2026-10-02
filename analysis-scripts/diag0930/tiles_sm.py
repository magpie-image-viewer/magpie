"""THROWAWAY diagnosis script (diag0930): re-run the Subject-mode tile measurement on a stored mask and draw the tiles.

Usage: python tiles_sm.py <state dir copy> <burst> <CR3 dir> <out.png> <frame number> [<frame number> ...]
For each frame: unpack the stored subject mask of tracked.json, run field/subject_cpu.py mask_features with debug on the
same crop frame.subject_sources uses (mask box + SM_MARGIN), print the feature dict, the zone, tile counts and the
strongest tiles (es_c, occlusion share, rejected), and draw every qualifying tile (colour = es_c: blue weak, red strong;
rejected tiles white outline), the zone (yellow) and the AF box (cyan) on the crop, rotated for a portrait shot.
Same crop arithmetic as the viewer (iso from the cache), so the numbers match the stored zone."""

import io
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, subject_cpu, tjdec  # noqa: E402

st, burst, raws, out = sys.argv[1:5]
nums = [int(a) for a in sys.argv[5:]]
d = list(json.load(open(os.path.join(st, 'tracked.json'))).values())[0][burst]['frames']
cache = {v['file']: v for v in json.load(open(os.path.join(st, 'cache.json'))).values()}
panels = []
for n in nums:
    k = 'R52_%04d.CR3' % n
    e = d[k]
    s = e[8]
    jpg = cr3.read_cr3(os.path.join(raws, k))[1]
    W, H, _ = tjdec.header(jpg)
    full = subject_cpu.unpack_mask(s['mask'])
    c = subject_cpu.sm_region(full, W, H)
    gray = tjdec.decode_gray(jpg, c)
    iso = float(cache[k].get('iso') or 0)
    f, dbg = subject_cpu.mask_features(gray, c[:2], full, iso, debug=True)
    print(
        k,
        'p=%.3f' % (e[0] or 0),
        'zone',
        f['sm_zone'],
        'tiles_q',
        f['sm_tiles_q'],
        'total',
        f['sm_tiles_total'],
        'meas',
        f['sm_tiles_meas'],
        'rej',
        f['sm_tiles_rej'],
        'es_c50_best %.3f es_c50_all %.3f es_c50_raw %.3f'
        % (f['sm_es_c50_best'], f['sm_es_c50_all'], f['sm_es_c50_raw']),
        'iso',
        iso,
    )
    tl = [t for t in (dbg or {}).get('mask_tiles', []) if np.isfinite(t['es_c'])]
    tl.sort(key=lambda t: -t['es_c'])
    for t in tl[:6]:
        print(
            '   tile grid %2d box %s es_c %.3f es_n %.3f occ %.2f rej %s'
            % (t['grid'], t['box'], t['es_c'], t['es_n'], t['occ_frac'], t['rejected'])
        )
    im = Image.fromarray(gray).convert('RGB')
    dr = ImageDraw.Draw(im, 'RGBA')
    mx = max([t['es_c'] for t in tl] + [1e-6])
    for t in tl:
        v = t['es_c'] / mx
        col = (int(255 * v), 40, int(255 * (1 - v)), 40)
        b = [t['box'][0] - c[0], t['box'][1] - c[1], t['box'][2] - c[0], t['box'][3] - c[1]]
        dr.rectangle(b, outline=(255, 255, 255, 255) if t['rejected'] else col[:3] + (200,), fill=col, width=3)
    for box, colr in (
        ([int(v) for v in f['sm_zone'].split(',')] if f['sm_zone'] else None, (255, 255, 0)),
        ([int(v) for v in cache[k]['af_boxes'].split(',')[:4]], (0, 255, 255)),
    ):
        if box:
            dr.rectangle([box[0] - c[0], box[1] - c[1], box[2] - c[0], box[3] - c[1]], outline=colr, width=8)
    im = im.rotate(90, expand=True)
    im = im.resize((im.width // 4, im.height // 4))
    ImageDraw.Draw(im).text((8, 8), '%s p=%.3f zone=%s' % (k, e[0] or 0, f['sm_zone']), fill=(255, 255, 255))
    panels.append(im)
Wt, Ht = sum(p.width for p in panels), max(p.height for p in panels)
sheet = Image.new('RGB', (Wt, Ht))
x = 0
for p in panels:
    sheet.paste(p, (x, 0))
    x += p.width
sheet.save(out)
print(out, sheet.size)
