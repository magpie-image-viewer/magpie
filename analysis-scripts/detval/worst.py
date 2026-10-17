"""THROWAWAY prototype (detector validation spike, 2026-10-17). Not part of the runtime.

Side-by-side images of the worst disagreements of one variant with the reference: left = ref, right = the variant. Each
panel is the 1/4-scale decode with the AF box (yellow), the picked subject's mask (red, translucent) and box, and the
variant's other detections (thin cyan). Ranking (worst first): no agreement on the chosen subject, then a changed level,
then the size of the change of the headline Score, then 1 - box IoU.

usage: python worst.py WORK ANALYSIS.json VARIANT OUTDIR [N]    (N images, default 12)
"""

import os
import pickle
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json  # noqa: E402

import analyze  # noqa: E402


def rank(r):
    if not r.get('af') or 'agree' not in r:
        return None
    dp = abs(r['p_ref'] - r['p_var']) if r.get('p_ref') is not None and r.get('p_var') is not None else 0.0
    lc = 'lvl_ref' in r and r['lvl_ref'] != r['lvl_var']
    lost = r.get('seed_ref') and not r.get('seed_var')
    return (not r['agree'], bool(lc or lost), dp, 1 - r.get('box_iou', 0.0))


def panel(rgb, dets, pick, af, title, shape, W=900):
    im = Image.fromarray(rgb).convert('RGBA')
    k = 1.0 if pick is None else 1.0
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    for d in dets:
        b = d['box']
        dr.rectangle(b, outline=(0, 255, 255, 160), width=1)
    if pick is not None:
        d = pick['d']
        if d['mask'] is not None:
            m = analyze.full_mask(d, shape)
            kk = d['mask_k']
            mm = Image.fromarray((m * 110).astype(np.uint8)).resize((int(m.shape[1] / kk), int(m.shape[0] / kk)))
            red = Image.new('RGBA', mm.size, (255, 0, 0, 0))
            red.putalpha(mm)
            ov.alpha_composite(red.crop((0, 0, im.size[0], im.size[1])) if red.size[0] >= im.size[0] else red)
        dr = ImageDraw.Draw(ov)
        dr.rectangle(d['box'], outline=(255, 0, 0, 255), width=3)
    if af is not None:
        dr.rectangle([v / 4 for v in af], outline=(255, 255, 0, 255), width=3)
    im = Image.alpha_composite(im, ov).convert('RGB')
    s = W / im.size[0]
    im = im.resize((W, int(im.size[1] * s)))
    ImageDraw.Draw(im).text((8, 6), title, fill=(255, 255, 255))
    return im


def main():
    work, an, v, outdir = sys.argv[1:5]
    n = int(sys.argv[5]) if len(sys.argv) > 5 else 12
    from field import cr3, tjdec

    import af_viewer as av

    rows = json.load(open(an))['variants'][v]['rows']
    rk = [(rank(r), r) for r in rows]
    rk = sorted((x for x in rk if x[0] is not None), key=lambda x: x[0], reverse=True)[:n]
    os.makedirs(outdir, exist_ok=True)
    for i, (key, r) in enumerate(rk):
        p = os.path.join(work, 'data', r['chunk'], r['file'])
        rgb = tjdec.decode(cr3.read_cr3(p)[1], None, scale=4, gray=False)
        d = pickle.load(open(os.path.join(work, 'p1', 'det', f"{r['chunk']}__{r['file']}.pkl"), 'rb'))
        af = r['af_box']
        ps = {}
        for name in ('ref', v):
            ps[name] = av.autoseed_pick(analyze.candidates(d['dets'][name], af, av), af)

        def t(name):
            pk = ps[name]
            a = '%s: pick %s' % (
                name,
                'none' if pk is None else '%s %.2f' % (av.subject.COCO[pk['d']['cls']], pk['conf']),
            )
            return a

        # detection boxes of the panel are in decoded px; the picks' boxes too
        left = panel(rgb, d['dets']['ref'], ps['ref'], af, t('ref'), d['shape'])
        right = panel(rgb, d['dets'][v], ps[v], af, t(v), d['shape'])
        sbs = Image.new('RGB', (left.size[0] + right.size[0] + 6, left.size[1]), (30, 30, 30))
        sbs.paste(left, (0, 0))
        sbs.paste(right, (left.size[0] + 6, 0))
        cap = '%s %s ISO %s | key %s | box IoU %s' % (
            r['chunk'],
            r['file'],
            r['band'],
            tuple(round(float(x), 3) for x in key),
            r.get('box_iou'),
        )
        ImageDraw.Draw(sbs).text((8, sbs.size[1] - 16), cap, fill=(255, 255, 255))
        fn = os.path.join(outdir, '%s_%02d_%s_%s.jpg' % (v, i + 1, r['chunk'], r['file'].replace('.CR3', '')))
        sbs.save(fn, quality=88)
        print(fn, cap)


if __name__ == '__main__':
    main()
