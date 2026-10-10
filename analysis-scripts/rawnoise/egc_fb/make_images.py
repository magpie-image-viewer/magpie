# THROWAWAY spike code (Edge Gated Cross on flat-background tiles, 2026-10-10). Not runtime. Raw files are read only.
"""Side-by-side images of FB tiles: JPEG crop of the tile, the same crop with the RAW edge mask (core edge red, dilation
yellow, zone border cyan), and a text block with the J, v1 (ungated RAW, Fusion form), v1 stored and gated (floor 0.02)
verdicts, rank, gamma and mask share. Every k-th FB tile of the list (no choice by value). Reads $EGC_OUT/tiles_ranks.csv
(eval_egc.py). Usage: make_images.py [n]  -> $EGC_OUT/img/fb_<k>.png and an index file"""

import csv
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (
    HERE,
    os.path.join(HERE, '..'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..', '..', '..'),
):
    sys.path.insert(0, p)

SC = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('EGC_OUT', os.path.join(SC, 'egc-fb'))
UP = 2  # enlargement


def verdict(r):
    return 'SHARP' if r >= 0.67 else ('SOFT' if r <= 0.33 else 'MID')


def main():
    import feat_v3n as F
    from field import rawcrop, rawfeat_cpp, rawgate, tjdec

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    rows = [r for r in csv.DictReader(open(os.path.join(OUT, 'tiles_ranks.csv'))) if r['fb'] == '1']
    sel = [rows[i] for i in np.linspace(0, len(rows) - 1, n).round().astype(int)]
    os.makedirs(os.path.join(OUT, 'img'), exist_ok=True)
    idx = []
    for k, r in enumerate(sel):
        p = F.measurer().prep(r['rel'])
        b = p['bundle']
        box = tuple(int(float(v)) for v in r['box'].split(','))
        (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(
            box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
        )
        win = np.ascontiguousarray(rawcrop.sensor(b['path'], sx0, sy0, sx1, sy1))
        lev = rawgate.detect_edge_mask(
            win, b['ph'], (sx0, sy0), float(b['a_frame']), b['obv'], b['black'], return_levels=True
        )
        lev = np.repeat(np.repeat(lev, 2, axis=0), 2, axis=1)[: win.shape[0], : win.shape[1]]
        H, W = win.shape
        # JPEG crop of the window (the tile plus the 16 px the zone leaves out on each side)
        R = (max(0, box[0] - 16), max(0, box[1] - 16), min(p['W'], box[2] + 16), min(p['H'], box[3] + 16))
        jc = np.ascontiguousarray(tjdec.decode(p['jpg'], R, gray=False))
        im = Image.fromarray(jc).resize((jc.shape[1] * UP, jc.shape[0] * UP), Image.LANCZOS).convert('RGB')
        ov = np.array(im)
        L = np.repeat(np.repeat(lev, UP, axis=0), UP, axis=1)[: ov.shape[0], : ov.shape[1]]
        ov = ov.astype(float)
        for v, col in ((1, (255, 220, 0)), (2, (255, 0, 0))):
            m = (L == v)[: ov.shape[0], : ov.shape[1]]
            ov[m] = 0.45 * ov[m] + 0.55 * np.array(col)
        ovi = Image.fromarray(ov.clip(0, 255).astype(np.uint8))
        d = ImageDraw.Draw(ovi)
        z = 16 * UP
        d.rectangle([z, z, ovi.width - z - 1, ovi.height - z - 1], outline=(0, 255, 255))
        w = im.width
        canvas = Image.new('RGB', (2 * w + 330, im.height), (20, 20, 20))
        canvas.paste(im, (0, 0))
        canvas.paste(ovi, (w, 0))
        d = ImageDraw.Draw(canvas)
        g = float(r['gamma'])
        lines = [
            f"{r['file']}  ISO {float(r['iso']):.0f}",
            f"tile box {r['box']}",
            '',
            f"J (JPEG)      {verdict(float(r['rank_J']))}  rank {float(r['rank_J']):.2f}",
            f"v1 stored     {verdict(float(r['rank_v1s']))}  rank {float(r['rank_v1s']):.2f}",
            f"v1 (RAW, a_frame) {verdict(float(r['rank_Ru']))}  {float(r['rank_Ru']):.2f}",
            f"gated floor 0   {verdict(float(r['rank_G0']))}  {float(r['rank_G0']):.2f}",
            f"gated floor 0.02 {verdict(float(r['rank_G0.02']))}  {float(r['rank_G0.02']):.2f}",
            f"gated floor 0.05 {verdict(float(r['rank_G0.05']))}  {float(r['rank_G0.05']):.2f}",
            f"n4 (v3n)      {verdict(float(r['rank_n4']))}  {float(r['rank_n4']):.2f}",
            '',
            f"gamma {g:.3f}  mask share {float(r['mask_frac']):.2f}",
            'left: JPEG crop (window)',
            'right: RAW edge mask: red core,',
            'yellow dilation, cyan = zone',
        ]
        for i, t in enumerate(lines):
            d.text((2 * w + 10, 10 + 18 * i), t, fill=(235, 235, 235))
        name = os.path.join(OUT, 'img', f'fb_{k:02d}.png')
        canvas.save(name)
        idx.append(name + '  ' + r['rel'] + '  ' + r['box'])
        print(name, flush=True)
    open(os.path.join(OUT, 'img', 'index.txt'), 'w').write('\n'.join(idx) + '\n')


if __name__ == '__main__':
    main()
