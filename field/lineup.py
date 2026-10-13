# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst Lineup (display only): the registered crop of a frame, for the page's Burst Lineup panel (GET /api/lineupcrop).

Burst Registration (field/regdetail.py) finds, for every frame of a burst, the sensor square CROP x CROP px whose
content matches the reference's crop. The lineup shows those squares one after the other, so the subject stays put
while the frames flip. This module cuts such a square out of one frame:

  jpeg   the camera JPEG: a JPEG pixel (x, y) is the sensor pixel (x + crop_left, y + crop_top), so the square is
         the JPEG region [x0 - crop_left, ...) x [y0 - crop_top, ...), decoded with turbojpeg's partial decode.
  raw    the RAW view of that square: the mosaic window (plus the demosaic margin) with the RAW view's maths
         (field/rawrender.py: black level, white balance, highlight clip, Malvar-He-Cutler, camera matrix, the one
         fixed tone LUT).
  rawv   the same, then the view pass (field/viewpass.py) on the square with VIEW_MARGIN px of context.

The square is returned in sensor orientation (as the JPEG pixels are); the page turns it by the frame's Orientation.
Nothing here feeds a level, a cache or a rating, so no version constant changes.

crop_rgb(path, x0, y0, side, src) -> uint8 array (side, side, 3); raises rawcrop.Unavailable (str() says why)
crop_png(path, x0, y0, side, src) -> PNG bytes of it
"""

import io

import numpy as np
from PIL import Image

from field import rawcrop, rawrender, tjdec, viewpass

SOURCES = ('jpeg', 'raw', 'rawv')  # image sources of the crop, as the page's RAW view switch (Shift+S)
VIEW_MARGIN = 24  # sensor px of context decoded around the square for the view pass, cut off again


def _jpeg(jpg, inf, x0, y0, side):
    """uint8 (side, side, 3) of the sensor square at (x0, y0) from the camera JPEG bytes jpg; inf: rawcrop.info(path)"""
    cl, ct, _, _ = inf['crop']
    jx, jy = x0 - cl, y0 - ct
    out = tjdec.decode(jpg, (jx, jy, jx + side, jy + side), gray=False)
    if out.shape[:2] != (side, side):
        raise rawcrop.Unavailable('the crop lies outside the JPEG')
    return out


def _raw(path, inf, x0, y0, side, margin):
    """uint8 (side + 2 margin, side + 2 margin, 3) of the RAW view of the sensor square at (x0 - margin, y0 - margin)"""
    pad = rawcrop.PAD
    n = side + 2 * margin
    sx0, sy0 = x0 - margin, y0 - margin
    W, H = inf['sensor']
    if sx0 - pad < 0 or sy0 - pad < 0 or sx0 + n + pad > W or sy0 + n + pad > H:
        raise rawcrop.Unavailable('the crop reaches the edge of the sensor data')
    _, win = rawcrop._window(path, sx0 - pad, sy0 - pad, sx0 + n + pad, sy0 + n + pad)
    ph = inf['ph']
    b = np.asarray(inf['black'], np.float32)  # R, G1, G2, B (G1: the green of the red rows)
    wb = np.asarray(inf['wb'], np.float32)
    M = np.asarray(inf['rgb_cam'], np.float32)
    ys, xs = np.arange(sy0 - pad, sy0 + n + pad) % 2, np.arange(sx0 - pad, sx0 + n + pad) % 2
    cfa = ph[ys[:, None], xs[None, :]]
    red_row = (ph == 0).any(1)[ys][:, None]
    plane = np.where(cfa == 1, np.where(red_row, 1, 2), np.where(cfa == 0, 0, 3))
    bk = b[plane]
    mm = np.maximum(win.astype(np.float32) - bk, 0) * (wb[cfa] / (inf['white'] - bk))
    np.minimum(mm, 1.0, out=mm)  # highlight clip, before the demosaic
    r, g, bl = rawcrop._demosaic(mm, cfa)
    rgb = np.clip(np.stack([r, g, bl], -1) @ M.T, 0.0, 1.0)
    tone = rawrender.lut()
    return np.ascontiguousarray(tone[np.rint(rgb * (rawrender.LUT_N - 1)).astype(np.intp)])


def crop_rgb(path, x0, y0, side, src, jpg=None):
    """the sensor square [x0, x0 + side)^2 of the CR3 at path as uint8 (side, side, 3) in sensor orientation. src: one of
    SOURCES; jpg: the camera JPEG bytes (for src jpeg, so the caller can pass its cache). Raises rawcrop.Unavailable"""
    if not path.lower().endswith('.cr3'):
        raise rawcrop.Unavailable('not a CR3 file')
    x0, y0, side = int(x0), int(y0), int(side)
    inf = rawcrop.info(path, measure=src != 'jpeg')
    if src == 'jpeg':
        if jpg is None:
            raise rawcrop.Unavailable('no camera JPEG')
        return _jpeg(jpg, inf, x0, y0, side)
    if src not in SOURCES:
        raise rawcrop.Unavailable(f'unknown source {src}')
    if src == 'raw':
        return _raw(path, inf, x0, y0, side, 0)
    try:
        rgb = _raw(path, inf, x0, y0, side, VIEW_MARGIN)
    except rawcrop.Unavailable:  # too near the sensor edge for the context: the view pass without it
        rgb = _raw(path, inf, x0, y0, side, 0)
        viewpass.apply(rgb, False, inf['iso'], rawcrop._crxfast())
        return rgb
    viewpass.apply(rgb, False, inf['iso'], rawcrop._crxfast())
    m = VIEW_MARGIN
    return np.ascontiguousarray(rgb[m : m + side, m : m + side])


def crop_png(path, x0, y0, side, src, jpg=None):
    """crop_rgb as PNG bytes (light compression: the crop is shown 1:1 and sent to this computer)"""
    buf = io.BytesIO()
    Image.fromarray(crop_rgb(path, x0, y0, side, src, jpg)).save(buf, 'PNG', compress_level=1)
    return buf.getvalue()
