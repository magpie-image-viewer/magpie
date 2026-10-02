#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Preview PNGs of frames with boxes drawn: the camera's AF box (red) and optional named boxes (green, yellow).

usage: preview.py --out out.png [--width 1600] [--label TEXT] FILE[@x0,y0,x1,y1[@x0,y0,x1,y1]] ...
  One panel per FILE, side by side (two rows when more than 3). The embedded JPEG is decoded at reduced size,
  the camera AF box is read from the maker notes; each @box adds a named box (image px). The raw files are opened
  read only.
"""

import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def panel(spec, width, names=('#00ff00', '#ffff00')):
    from field import fastframe, meta, tjdec

    path, *boxes = spec.split('@')
    e, head, jpg = fastframe._meta(path, os.path.basename(path), False)
    W, H, _ = tjdec.header(jpg)
    sc = 4 if W > 4 * width else 2 if W > 2 * width else 1
    rgb = tjdec.decode(jpg, scale=sc, gray=False)
    im = Image.fromarray(rgb)
    f = im.size[0] / W
    dr = ImageDraw.Draw(im)
    for b in meta.af_boxes(e, W, H):
        dr.rectangle([v * f for v in b], outline='#ff0000', width=3)
    for c, bs in zip(names, boxes):
        b = [float(v) for v in bs.split(',')]
        dr.rectangle([v * f for v in b], outline=c, width=3)
    k = width / im.size[0]
    im = im.resize((width, max(1, int(round(im.size[1] * k)))), Image.LANCZOS)
    ImageDraw.Draw(im).text((8, 8), os.path.basename(path), fill='#ffffff')
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--width', type=int, default=800)
    ap.add_argument('specs', nargs='+')
    a = ap.parse_args()
    ims = [panel(s, a.width) for s in a.specs]
    cols = min(3, len(ims))
    rows = -(-len(ims) // cols)
    h = max(i.size[1] for i in ims)
    sheet = Image.new('RGB', (cols * a.width, rows * h), (40, 40, 40))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * a.width, (i // cols) * h))
    sheet.save(a.out)
    print(a.out, sheet.size)


if __name__ == '__main__':
    main()
