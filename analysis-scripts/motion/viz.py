# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike). Vector-view PNGs per frame pair, with PIL: grey frame at 1/4 scale,
every vector of one method as a short line (grey: background inlier, yellow: residual outlier), residual cluster
boxes (red; the largest thicker), AF box (green), tracker box (blue, when it has one). Usage:
python viz.py <scratch> <burst> <pair index> [method] [split]   -> <scratch>/png/<burst>_<pair>_<method>_<split>.png"""

import os, sys, json, pickle
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motionlib as M


def draw(g, ent, sm, af=None, trk=None, scale=1, label=''):
    im = Image.fromarray(g).convert('RGB')
    d = ImageDraw.Draw(im)
    s = ent[sm]
    X, Y, vx, vy = ent['X'], ent['Y'], ent['vx'], ent['vy']
    inl, ok = s['inl'], s['ok']
    for yy in range(X.shape[0]):
        for xx in range(X.shape[1]):
            if not ok[yy, xx]:
                continue
            x, y, u, v = X[yy, xx], Y[yy, xx], vx[yy, xx], vy[yy, xx]
            c = (150, 150, 150) if inl[yy, xx] else (255, 220, 0)
            d.line([x, y, x + u, y + v], fill=c, width=2 if not inl[yy, xx] else 1)
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=c)
    for k, cl in enumerate(s['clusters']):
        d.rectangle(cl['box'], outline=(255, 40, 40), width=4 if k == 0 else 2)
    if af:
        d.rectangle([v / M.QS for v in af], outline=(40, 255, 40), width=3)
    if trk:
        d.rectangle([v / M.QS for v in trk], outline=(60, 140, 255), width=3)
    d.text((8, 8), label, fill=(255, 255, 255))
    return im


if __name__ == '__main__':
    S, key, pi = sys.argv[1], sys.argv[2], int(sys.argv[3])
    meth = sys.argv[4] if len(sys.argv) > 4 else 'dis8'
    sm = sys.argv[5] if len(sys.argv) > 5 else 'aff'
    res = pickle.load(open(os.path.join(S, 'results.pkl'), 'rb'))
    meta = json.load(open(os.path.join(S, 'burst_meta.json')))[key]
    trk = json.load(open(os.path.join(S, f'tracker_classic_{key}.json')))['boxes']
    g = np.load(os.path.join(S, f'frames_{key}.npz'))['g']
    ent = res[key][pi][meth]
    s = ent[sm]
    lab = f'{key} {pi}->{pi + 1} {meth}/{sm} bg=({s["bg"][0]:.0f},{s["bg"][1]:.0f}) share={s["share"]:.2f} clusters={len(s["clusters"])} ms={ent["ms"]:.0f}'
    im = draw(g[pi], ent, sm, meta[pi]['af'], trk[pi], label=lab)
    os.makedirs(os.path.join(S, 'png'), exist_ok=True)
    out = os.path.join(S, 'png', f'{key}_{pi:02d}_{meth}_{sm}.png')
    im.save(out)
    print(out)
