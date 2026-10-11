"""The crop of one item: the embedded JPEG at its native scale, cut around the AF zone, in the displayed orientation.

The page shows the crop either fitted (the zone with a small context margin fills the stage) or at a fixed 100 % (one
image pixel per css px). Either way the crop image itself is never resampled and never carries the zone outline: the page
draws the outline as an overlay lying outside the zone pixels, so no zone pixel is changed. The zone comes back as
[x, y, w, h] in the crop image.
"""

import io
import os

import numpy as np

ORI = {
    'Rotate 270 CW': 'ROTATE_90',
    'Rotate 90 CW': 'ROTATE_270',
    'Rotate 180': 'ROTATE_180',
}  # EXIF text -> PIL transpose


def transpose_of(image_mod, ori):
    """the PIL transpose that shows a stored frame in orientation ori, or None"""
    return getattr(getattr(image_mod, 'Transpose', image_mod), ORI[ori]) if ori in ORI else None


def load_jpeg(source):
    """RGB PIL image of a source: the embedded full-size JPEG of a CR3 (needs the repository's field.cr3, read only), or a
    JPEG / PNG file as it is (its pixels are taken as stored; the row's orientation says how to display them)"""
    from PIL import Image

    if source.lower().endswith(('.cr3', '.crw', '.cr2')):
        try:
            from field import cr3
        except ImportError:
            import sys

            sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..')))
            from field import cr3
        _, jpg = cr3.read_cr3(source)
        return Image.open(io.BytesIO(jpg)).convert('RGB')
    return Image.open(source).convert('RGB')


def to_rgba(img, shape=None):
    """RGBA PIL image of a PIL image, an RGBA / L uint8 array, bytes or a file path"""
    from PIL import Image

    if isinstance(img, (str, os.PathLike)):
        img = Image.open(img)
    elif isinstance(img, (bytes, bytearray)):
        img = Image.open(io.BytesIO(img))
    elif isinstance(img, np.ndarray):
        img = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    return img.convert('RGBA')


def subject_window(box, ori, size, crop):
    """-> (stored-frame window, zone) for policy 'subject': the box padded by crop['pad_frac'] of its own width / height on
    every side, each side at least crop['min_side'] px, clamped to the frame, the box as centred as the frame edges allow. The
    zone is the whole displayed crop (tap mode shows no zone outline)."""
    x0, y0, x1, y1 = box
    fw, fh = size
    rw = max((x1 - x0) * (1 + 2 * crop['pad_frac']), crop['min_side'])
    rh = max((y1 - y0) * (1 + 2 * crop['pad_frac']), crop['min_side'])
    rw, rh = int(min(round(rw), fw)), int(min(round(rh), fh))
    cx0 = int(min(max(round((x0 + x1) / 2 - rw / 2), 0), fw - rw))
    cy0 = int(min(max(round((y0 + y1) / 2 - rh / 2), 0), fh - rh))
    dw, dh = (rh, rw) if ori in ('Rotate 270 CW', 'Rotate 90 CW') else (rw, rh)
    return (cx0, cy0, cx0 + rw, cy0 + rh), [0, 0, dw, dh]


def to_frame(win, ori, x, y):
    """(x, y) in the stored frame of the point (x, y) in the displayed crop of window win (x0, y0, x1, y1) with orientation
    ori (the inverse of the transpose make() applies); continuous coordinates, 0 = the left / top edge of the first pixel"""
    cx0, cy0, cx1, cy1 = win
    rw, rh = cx1 - cx0, cy1 - cy0
    if ori == 'Rotate 270 CW':  # ROTATE_90: stored (x, y) -> displayed (y, rw - x)
        sx, sy = rw - y, x
    elif ori == 'Rotate 90 CW':  # ROTATE_270: stored (x, y) -> displayed (rh - y, x)
        sx, sy = y, rh - x
    elif ori == 'Rotate 180':
        sx, sy = rw - x, rh - y
    else:
        sx, sy = x, y
    return cx0 + sx, cy0 + sy


def window(box, ori, size, crop):
    """-> (stored-frame window (x0, y0, x1, y1), zone [x, y, w, h] in the displayed crop). box is the zone (x0, y0, x1, y1) in
    the stored frame, size the stored frame (w, h), crop the config's crop table. The window is width x height displayed
    pixels (policy wide; larger when the zone plus margin needs it) or the zone plus pad (policy zone), clamped to the
    frame, the zone as centred as the frame edges allow."""
    if crop['policy'] == 'subject':
        return subject_window(box, ori, size, crop)
    x0, y0, x1, y1 = box
    fw, fh = size
    swap = ori in ('Rotate 270 CW', 'Rotate 90 CW')
    zw, zh = (y1 - y0, x1 - x0) if swap else (x1 - x0, y1 - y0)  # zone size as displayed
    if crop['policy'] == 'zone':
        W, H = zw + 2 * crop['pad'], zh + 2 * crop['pad']
    else:
        W = max(crop['width'], zw + 2 * crop['margin'])
        H = max(crop['height'], zh + 2 * crop['margin'])
    rw, rh = (H, W) if swap else (W, H)  # the same crop in the stored (unrotated) frame
    rw, rh = min(rw, fw), min(rh, fh)
    cx0 = int(min(max(round((x0 + x1) / 2 - rw / 2), 0), fw - rw))
    cy0 = int(min(max(round((y0 + y1) / 2 - rh / 2), 0), fh - rh))
    bx0, by0, bx1, by1 = x0 - cx0, y0 - cy0, x1 - cx0, y1 - cy0  # zone in the stored crop
    if ori == 'Rotate 270 CW':  # ROTATE_90: (x, y) -> (y, w - x)
        zx, zy = by0, rw - bx1
    elif ori == 'Rotate 90 CW':  # ROTATE_270: (x, y) -> (h - y, x)
        zx, zy = rh - by1, bx0
    elif ori == 'Rotate 180':
        zx, zy = rw - bx1, rh - by1
    else:
        zx, zy = bx0, by0
    return (cx0, cy0, cx0 + rw, cy0 + rh), [int(zx), int(zy), int(zw), int(zh)]


def box_in_crop(box, win, ori):
    """[x, y, w, h] in the displayed crop of window win (x0, y0, x1, y1, stored frame) with orientation ori of the box
    (x0, y0, x1, y1) in the stored frame, clipped to the crop; None when nothing of it is inside (the inverse of to_frame)"""
    cx0, cy0, cx1, cy1 = win
    rw, rh = cx1 - cx0, cy1 - cy0
    bx0, by0 = max(box[0] - cx0, 0), max(box[1] - cy0, 0)
    bx1, by1 = min(box[2] - cx0, rw), min(box[3] - cy0, rh)
    if bx1 <= bx0 or by1 <= by0:
        return None
    if ori == 'Rotate 270 CW':  # ROTATE_90: (x, y) -> (y, w - x)
        x, y, w, h = by0, rw - bx1, by1 - by0, bx1 - bx0
    elif ori == 'Rotate 90 CW':  # ROTATE_270: (x, y) -> (h - y, x)
        x, y, w, h = rh - by1, bx0, by1 - by0, bx1 - bx0
    elif ori == 'Rotate 180':
        x, y, w, h = rw - bx1, rh - by1, bx1 - bx0, by1 - by0
    else:
        x, y, w, h = bx0, by0, bx1 - bx0, by1 - by0
    return [int(round(x)), int(round(y)), int(round(w)), int(round(h))]


def overlay_frame(hl, size, box):
    """the highlight as a transparent RGBA image of the stored frame: a highlight of the frame's size is used as it is, one
    of the zone's size is pasted at the zone, anything else is an error"""
    from PIL import Image

    hl = to_rgba(hl)
    if hl.size == tuple(size):
        return hl
    x0, y0, x1, y1 = box
    if hl.size == (x1 - x0, y1 - y0):
        full = Image.new('RGBA', tuple(size), (0, 0, 0, 0))
        full.paste(hl, (x0, y0))
        return full
    raise ValueError(
        'highlight is %dx%d: it must have the size of the stored frame %dx%d or of the zone' % (*hl.size, *size)
    )


def make(source, box, ori, crop, out_jpg, out_png=None, highlight=None):
    """write the crop of source around box to out_jpg (and the aligned highlight to out_png when highlight is given: the
    same window and orientation, PNG with alpha). -> dict(size=[w, h], zone=[x, y, w, h], win=[x0, y0, x1, y1] the window in
    the stored frame, frame=[w, h] the stored frame size)"""
    from PIL import Image

    im = load_jpeg(source)
    win, zone = window(box, ori, im.size, crop)
    rot = transpose_of(Image, ori)
    c = im.crop(win)
    if rot is not None:
        c = c.transpose(rot)
    c.save(out_jpg, quality=crop['quality'])
    if highlight is not None and out_png:
        h = overlay_frame(highlight, im.size, box).crop(win)
        if rot is not None:
            h = h.transpose(rot)
        h.save(out_png)
    return dict(size=list(c.size), zone=zone, win=list(win), frame=list(im.size))


def save_card(img, path, longest, quality=88):
    """write a card visual as a JPEG, its longest side scaled to `longest` px (never more than 3x; 0 = as given)"""
    from PIL import Image

    im = to_rgba(img).convert('RGB')
    if longest:
        k = min(longest / max(im.size), 3.0)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.BILINEAR)
    im.save(path, quality=quality)
