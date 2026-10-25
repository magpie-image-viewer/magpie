#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): stage 1b of the stack-card explorer = decode the AF zone box of every scored frame
through the runtime RAW path (field/rawcrop.luma: crxfast full decode, Malvar-He-Cutler demosaic, camera-matrix luma; no embedded JPEG)
and write it as a grey JPEG at 1:1 sensor px (quality 95; the explorer page fits it to its panel and a click shows it at 1:1), plus one
full-frame thumbnail per stack (frame 0, pruned decode, block-mean down-sampled) and stacks_meta.json (box in the thumbnail basis).

Tone: the runtime Scoring Tone gamma (sRGB) with ONE gain per stack (median of frame 0's box at 0.18) so the frames of a stack keep
their relative brightness. Not a score input; display only.

usage: taskset -c 0-3 $MAGPIE_PY analysis-scripts/stackcard/render_card.py --scores DIR/scores --out DIR/explorer [--pick 1,11]"""

import argparse
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'stackfalloff'))
import render_frames as R  # noqa: E402  (gamma8, save_jpeg, TONE_MID, THUMB_W)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--scores', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--pick', default='')
    a = ap.parse_args()
    from field import rawcrop

    pick = {int(v) for v in a.pick.split(',') if v}
    mp = os.path.join(a.out, 'stacks_meta.json')
    meta = json.load(open(mp)) if os.path.isfile(mp) else {}
    for fp in sorted(glob.glob(os.path.join(a.scores, '*.json'))):
        sc = json.load(open(fp))
        sn = sc['stack']
        if pick and sn not in pick:
            continue
        d = os.path.join(a.out, 'img', f'{sn:03d}')
        os.makedirs(d, exist_ok=True)
        box = tuple(sc['box'])
        info = rawcrop.info(sc['frames'][0]['path'])
        cl, ct, cw, chh = info['crop']
        gain = None
        for f in sc['frames']:
            y = rawcrop.luma(f['path'], box, plane_mask=15)
            if gain is None:
                gain = R.TONE_MID / max(float(np.median(y)), 1e-6)
            R.save_jpeg(R.gamma8(y, gain), os.path.join(d, f['name'].replace('.CR3', '') + '.jpg'))
        blk = max(1, cw // R.THUMB_W)
        rows = []
        step = (chh // 4 // blk) * blk
        for r0 in range(0, chh, step):
            r1 = min(chh, r0 + step)
            if (r1 - r0) < blk:
                break
            yy = rawcrop.luma(sc['frames'][0]['path'], (0, r0, cw, r1), plane_mask=15 | rawcrop.PRUNE_HF)
            h, w = (yy.shape[0] // blk) * blk, (yy.shape[1] // blk) * blk
            rows.append(yy[:h, :w].reshape(h // blk, blk, w // blk, blk).mean((1, 3)))
        th = np.vstack(rows)
        R.save_jpeg(R.gamma8(th, gain), os.path.join(d, 'thumb.jpg'))
        meta[str(sn)] = dict(iso=sc['iso'], crop_origin=[cl, ct], size=[cw, chh], thumb_blk=blk, thumb_wh=[th.shape[1], th.shape[0]],
                             box=list(box), crop_wh=[int(y.shape[1]), int(y.shape[0])], gain=gain)  # fmt: skip
        json.dump(meta, open(mp, 'w'))
        print(sn, len(sc['frames']), 'frames', y.shape, th.shape, flush=True)


if __name__ == '__main__':
    main()
