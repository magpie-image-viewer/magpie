# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. Raw files are opened read only.
"""Side-by-side images: left the zone window (G1 plane, 2-98 percentile stretch, 2x), middle the same with the RAW Edge Width
core mask in red and the zone border in cyan, right a text block with the state, s_hat (sensor px), its standard error, the
shrunk reading x_E and the v1 verdict (RAW Detail Fusion v1 form: FB tiles rank_Ru of the egc-fb run; frames the within-ISO-band
rank of lum_r2post). Picks: every k-th item of a fixed list, no choice by value. 3 FB tiles (the 77 FB, in file order) and
3 frames of ISO >= 6400 (the human-graded 854 set, in file order). Reads ew_tiles.csv, ew_854.csv, egc-fb tiles_ranks.csv.

Usage: make_images.py   Output $EW_OUT/img/ewimg_<k>.png and index.txt"""

import csv
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)

import common as C  # noqa: E402
import ew  # noqa: E402
import extract as X  # noqa: E402

OUT = X.OUT
EGC = os.path.join(X.SC, 'egc-fb')
UP = 2  # enlargement


def verdict(r):
    return 'SHARP' if r >= 0.67 else ('SOFT' if r <= 0.33 else 'MID')


def panel(planes, core, zone_margin):
    g = planes['G1']
    lo, hi = np.percentile(g, [2, 98])
    v = np.clip((g - lo) / max(hi - lo, 1e-6), 0, 1)
    im = np.repeat(np.repeat((255 * v**0.8).astype(np.uint8), UP, 0), UP, 1)
    rgb = np.stack([im] * 3, -1).astype(float)
    m = np.repeat(np.repeat(core, UP, 0), UP, 1)
    ov = rgb.copy()
    ov[m] = 0.35 * ov[m] + 0.65 * np.array([255, 0, 0])
    a = Image.fromarray(rgb.astype(np.uint8))
    b = Image.fromarray(ov.astype(np.uint8))
    d = ImageDraw.Draw(b)
    z = zone_margin * UP
    d.rectangle([z, z, b.width - z - 1, b.height - z - 1], outline=(0, 255, 255))
    return a, b


def compose(a, b, lines, name):
    w = a.width
    canvas = Image.new('RGB', (2 * w + 360, a.height), (20, 20, 20))
    canvas.paste(a, (0, 0))
    canvas.paste(b, (w, 0))
    d = ImageDraw.Draw(canvas)
    for i, t in enumerate(lines):
        d.text((2 * w + 10, 10 + 18 * i), t, fill=(235, 235, 235))
    canvas.save(name)


def lines_of(head, r, rd, extra):
    s = 2.0 ** r['y'] if np.isfinite(r['y']) else float('nan')
    x = (
        -((r['y'] / r['se'] ** 2 + C_MU / C_TAU**2) / (1 / r['se'] ** 2 + 1 / C_TAU**2))
        if np.isfinite(r['y'])
        else -C_MU
    )
    return (
        head
        + [
            '',
            f"state {rd['state']}  core px {rd['n_core']}  share {rd['share']:.2f}",
            f"s_hat {s:.2f} sensor px  se(log2 s) {r['se']:.2f}",
            f"x_E (shrunk, EB prior) {x:+.2f}",
            '',
        ]
        + extra
        + ['', 'left: G1 plane of the window', 'middle: core mask red, zone border cyan']
    )


def main():
    import pickle

    global C_MU, C_TAU
    eb = pickle.load(open(os.path.join(OUT, 'eb.pkl'), 'rb'))
    C_MU, C_TAU = eb['mu0'], eb['tau0']
    os.makedirs(os.path.join(OUT, 'img'), exist_ok=True)
    idx = []
    # FB tiles
    fb = [r for r in csv.DictReader(open(os.path.join(EGC, 'tiles_ranks.csv'))) if r['fb'] == '1']
    sel = [fb[i] for i in np.linspace(0, len(fb) - 1, 3).round().astype(int)]
    import feat_v3n as F

    for k, r in enumerate(sel):
        p = F.measurer().prep(r['rel'])
        box = tuple(int(float(v)) for v in r['box'].split(','))
        planes, off, a, bd, wmb, win = X.planes_of(p['bundle'], box)
        excl = ew.sat_mask(planes, wmb, a, bd)
        rd = ew.reading(planes, a, bd, mu0=C_MU, tau0=C_TAU, off=off, excl=excl, keep=True)
        rr = {kk: float(v) for kk, v in rd.items() if kk in ('y', 'se')}
        ex = [
            f"J (JPEG)   {verdict(float(r['rank_J']))}  rank {float(r['rank_J']):.2f}",
            f"v1 (RAW)   {verdict(float(r['rank_Ru']))}  rank {float(r['rank_Ru']):.2f}",
        ]
        a_, b_ = panel(planes, rd['core'], ew.ZONE_MARGIN)
        name = os.path.join(OUT, 'img', f'ewimg_fb{k}.png')
        compose(
            a_, b_, lines_of([f"FB tile  {r['file']}  ISO {float(r['iso']):.0f}", f"box {r['box']}"], rr, rd, ex), name
        )
        idx.append(f"{name}  FB tile {r['rel']} {r['box']}")
        print(name, flush=True)
    # high-ISO frames of the 854 set
    import rawdetail_v2 as R

    S = C.load_set()
    iso = S['iso']
    mg = {r['path']: r for r in csv.DictReader(open(os.path.join(X.RN, 'merged854', 'merged_v2.csv')))}
    hi = np.where(iso >= 6400)[0]
    band = iso >= 6400
    v1 = S['D']['lum_r2post']
    rk = np.array([(v1[band] < v1[i]).mean() + 0.5 * (v1[band] == v1[i]).mean() for i in range(len(iso))])
    sel = hi[np.linspace(0, len(hi) - 1, 3).round().astype(int)]
    for k, i in enumerate(sel):
        path = S['path'][i]
        m = mg[path]
        box = tuple(int(float(m[c])) for c in ('x0', 'y0', 'x1', 'y1'))
        planes, off, a, bd, wmb, win = X.planes_of(R.prepare(path, box), box)
        excl = ew.sat_mask(planes, wmb, a, bd)
        rd = ew.reading(planes, a, bd, mu0=C_MU, tau0=C_TAU, off=off, excl=excl, keep=True)
        rr = {kk: float(v) for kk, v in rd.items() if kk in ('y', 'se')}
        ex = [f"human grade {m['grade']}", f"v1 (lum_r2post) {verdict(rk[i])}  rank {rk[i]:.2f} (within ISO >= 6400)"]
        a_, b_ = panel(planes, rd['core'], ew.ZONE_MARGIN)
        name = os.path.join(OUT, 'img', f'ewimg_hi{k}.png')
        compose(a_, b_, lines_of([f"{m['file']}  ISO {iso[i]:.0f}"], rr, rd, ex), name)
        idx.append(f'{name}  frame {m["file"]} ISO {iso[i]:.0f}')
        print(name, flush=True)
    open(os.path.join(OUT, 'img', 'index.txt'), 'w').write('\n'.join(idx) + '\n')


if __name__ == '__main__':
    main()
