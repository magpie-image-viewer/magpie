#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): stage 1b of the stack falloff explorer = decode every scored frame's judged crop
through the runtime RAW path (field/rawcrop.luma: crxfast full decode, Malvar-He-Cutler demosaic, camera-matrix luma; no embedded JPEG)
and write it as a grey JPEG (480 x 480 sensor px at 1:1, quality 95) plus one full-frame thumbnail per stack (the stack's frame
nearest the geometric focus, pruned decode, block-mean down-sampled) and a stack meta file (iso, f-number, crop boxes in sensor px).

Tone: the runtime Scoring Tone gamma (sRGB) with ONE gain per stack (median of the focus-nearest frame's crop at 0.18), so the frames
of a stack keep their relative brightness (the runtime tone_m normalises every window alone). Not a score input; display only.

usage: taskset -c 0-3 $MAGPIE_PY analysis-scripts/stackfalloff/render_frames.py --geo ugeo.json --set H=H.csv --set C=C.csv
           $MAGPIE_ROOTS_H $MAGPIE_ROOTS_C --scores DIR/scores --out DIR/explorer [--pick 0,12]"""

import argparse
import io
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pairval'))
import validate as V  # noqa: E402

TONE_MID = 0.18  # linear luma the median of the reference crop is moved to (as rawcrop.TONE_MID)
THUMB_W = 480  # thumbnail width, px
JPEG_Q = 95  # jpeg quality of the crops and thumbnails


def gamma8(y, gain):
    """uint8 grey of linear luma y: the gain, clip to 0..1, the sRGB gamma (as rawcrop.tone_m with a given gain)"""
    v = np.clip(y * gain, 0.0, 1.0)
    g = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)
    return np.clip(np.rint(g * 255), 0, 255).astype(np.uint8)


def save_jpeg(a, path):
    """write the uint8 grey array a as a JPEG (PIL when present, else matplotlib's Pillow-free writer fails loudly)"""
    from PIL import Image

    Image.fromarray(a, 'L').save(path, quality=JPEG_Q, subsampling=0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--geo', required=True)
    ap.add_argument('--set', action='append', required=True)
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--scores', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--pick', default='')
    a = ap.parse_args()
    from field import pairscore, rawcrop

    geo = json.load(open(a.geo))
    sets = {n: V.read_picks(p, n) for n, p in (s.split('=', 1) for s in a.set)}
    keys = sorted(geo)
    sel = [int(v) for v in a.pick.split(',') if v] or list(range(len(keys)))
    os.makedirs(os.path.join(a.out, 'img'), exist_ok=True)
    mp = os.path.join(a.out, 'stacks_meta.json')
    meta = json.load(open(mp)) if os.path.isfile(mp) else {}
    for si in sel:
        gk = keys[si]
        sname, key, crop = gk.split('|')
        sc = json.load(open(os.path.join(a.scores, f'{si:03d}.json')))
        g = sets[sname][(key, crop)]
        x0, y0, side = (int(v) for v in crop.split(','))
        d = os.path.join(a.out, 'img', f'{si:03d}')
        os.makedirs(d, exist_ok=True)
        info = rawcrop.info(sc['frames'][0]['path'])
        cl, ct, cw, chh = info['crop']
        gx = geo[gk]
        frs = [f for f in sc['frames'] if f['i'] is not None]
        ref = min(frs, key=lambda f: abs(f['i'] - gx['x0']))
        boxes = {}
        for f in frs:
            dy, dx = g['reg'][f['name']]
            boxes[f['name']] = (x0 + 2 * int(dx), y0 + 2 * int(dy))
        gain = None
        for f in [ref] + frs:  # the reference first: it sets the stack's gain
            sx, sy = boxes[f['name']]
            y = rawcrop.luma(f['path'], (sx - cl, sy - ct, sx - cl + side, sy - ct + side), plane_mask=15)
            if gain is None:
                gain = TONE_MID / max(float(np.median(y)), 1e-6)
            save_jpeg(gamma8(y, gain), os.path.join(d, f['name'].replace('.CR3', '') + '.jpg'))
        # full-frame thumbnail of the reference frame, in row strips (pruned decode), block mean to THUMB_W
        blk = max(1, cw // THUMB_W)
        rows = []
        step = (chh // 4 // blk) * blk
        for r0 in range(0, chh, step):
            r1 = min(chh, r0 + step)
            if (r1 - r0) < blk:
                break
            yy = rawcrop.luma(ref['path'], (0, r0, cw, r1), plane_mask=15 | rawcrop.PRUNE_HF)
            h, w = (yy.shape[0] // blk) * blk, (yy.shape[1] // blk) * blk
            rows.append(yy[:h, :w].reshape(h // blk, blk, w // blk, blk).mean((1, 3)))
        th = np.vstack(rows)
        save_jpeg(gamma8(th, gain), os.path.join(d, 'thumb.jpg'))
        fr0 = pairscore.frame_row(sc['frames'][0]['path'])[0]
        meta[gk] = dict(si=si, iso=fr0.get('iso'), fnum=fr0.get('fnum'), crop_origin=[cl, ct], size=[cw, chh], thumb_blk=blk,
                        thumb_wh=[th.shape[1], th.shape[0]], boxes={n: [b[0], b[1]] for n, b in boxes.items()}, side=side,
                        ref=ref['name'], gain=gain)  # fmt: skip
        json.dump(meta, open(mp, 'w'))
        print(si, gk, len(frs), 'frames', th.shape, flush=True)


if __name__ == '__main__':
    main()
