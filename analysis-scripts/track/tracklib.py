# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst subject tracking prototype: shared helpers (research, throwaway; not imported by the runtime).

Frames are read with field/cr3.py (read only) and decoded with field/tjdec.py. Boxes are (x0, y0, x1, y1) in
full-resolution image pixels (8192 x 5464 on the R5 Mark II).
"""

import os
import sys
import time

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from field import cr3, tjdec  # noqa: E402

COLORS = dict(
    track=(255, 40, 200),
    af=(255, 200, 0),
    yolo=(0, 220, 255),
    cam=(80, 255, 80),
    seed=(255, 255, 255),
    cand=(255, 120, 40),
    ncc=(255, 40, 200),
    assoc=(0, 150, 255),
)


def burst_files(first, last, folder):
    a, b = int(first[4:8]), int(last[4:8])
    pre = first[:4]
    return [os.path.join(folder, f'{pre}{i:04d}.CR3') for i in range(a, b + 1)]


def read_jpeg(path):
    """(jpeg bytes, W, H, ms) of the CR3's full-size embedded JPEG"""
    t = time.perf_counter()
    _, jpg = cr3.read_cr3(path)
    W, H, _ = tjdec.header(jpg)
    return jpg, W, H, 1e3 * (time.perf_counter() - t)


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def centre(b):
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


def overlap(a, b):
    """share of box a's area inside box b"""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    aa = (a[2] - a[0]) * (a[3] - a[1])
    return ix / aa if aa > 0 else 0.0


def parse_box(s):
    try:
        b = [int(float(v)) for v in str(s).split(';')[0].split(',')]
    except ValueError:
        return None
    return tuple(b) if len(b) == 4 else None


def draw(img, boxes, scale, width=3):
    """draw [(box full-res, rgb, label)] on a PIL image shown at 1/scale"""
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    for b, col, lab in boxes:
        if b is None:
            continue
        x0, y0, x1, y1 = (v / scale for v in b)
        for k in range(width):
            d.rectangle((x0 - k, y0 - k, x1 + k, y1 + k), outline=col)
        if lab:
            tw = 7 * len(lab) + 6
            ty = y0 - 16 if y0 >= 16 else y1 + 2
            d.rectangle((x0, ty, x0 + tw, ty + 15), fill=(0, 0, 0))
            d.text((x0 + 3, ty + 2), lab, fill=col)
    return img
