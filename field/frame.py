"""Per-file analysis for af_field.py (runs in the worker processes).

For each CR3 / JPG:
  1. header + full-size embedded JPEG by offset (af_bird.read_cr3), maker notes
     from the header through one persistent exiftool per worker (meta.py);
  2. the AF box(es) scaled to the 8192 px image. Single box = subject tracked.
     Multi-box frames list all 1053 points (no subject); the points the camera
     marks in AFPointsInFocus are then taken as its focus area ("focus points");
  3. only the region around the box is decompressed, grey only, at full
     resolution (TurboJPEG cropping, field/tjdec.py) and measured (sharp.py);
     a single box also gets the absolute focus rating (focus_abs.py: fa_*);
  4. a 1620 px preview (CR3: the PRVW JPEG in the header; JPG: DCT-scaled
     decode) gives the context thumbnail for the contact sheet and small grey
     descriptors of the box area and of the whole frame, used later to tell a
     frozen box (content under an unchanged box changes) from a still subject.
Nothing screen-specific (markers, barcode, focus strip) is read.
"""
import io, os, re
import numpy as np
from PIL import Image, ImageDraw
from core import af_bird
from field import focus_abs, meta, sharp, tjdec

DESC = 12            # box descriptor: DESC x DESC grey samples of the box area
GDESC = (32, 22)     # whole-frame descriptor
TILE = 220           # contact-sheet tile size (px)

_ET = None


def _prvw(head):
    """the ~1620x1080 preview JPEG stored in the CR3 header (uuid PRVW box)"""
    i = head.find(b'PRVW')
    if i < 0:
        return None
    j = head.find(b'\xff\xd8', i, i + 64)
    return head[j:] if j >= 0 else None


def _resample(im, box, n):
    """mean grey of an n x n grid over box (x0, y0, x1, y1) of a PIL 'F' image (area average)"""
    W, H = im.size
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])
    if x1 - x0 < 1 or y1 - y0 < 1:
        return np.full((n, n), np.nan, np.float32)
    return np.asarray(im.resize((n, n), Image.BOX, box=(x0, y0, x1, y1)), np.float32)


def _in_focus_points(e):
    v = e.get('AFPointsInFocus')
    if v is None or v == '':
        return []
    return [int(t) for t in re.findall(r'\d+', str(v))]


def analyse(path, tile_dir=None):
    global _ET
    if _ET is None:
        _ET = meta.ExifTool()
    name = os.path.basename(path)
    is_jpg = path.lower().endswith(('.jpg', '.jpeg'))
    if is_jpg:
        with open(path, 'rb') as f:
            jpg = f.read()
        e = _ET.meta_file(path)
        prv = None
    else:
        head, jpg = af_bird.read_cr3(path)
        e = _ET.meta(name, head)
        prv = _prvw(head)
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    fd, fd_src = meta.focus_mm(e)
    row = dict(file=name, dir=os.path.basename(os.path.dirname(os.path.abspath(path))), path=os.path.abspath(path),
               time=e.get('SubSecDateTimeOriginal'), img_w=W, img_h=H, n_af=int(e.get('ValidAFPoints') or 0),
               fd_mm=fd, fd_src=fd_src, fd_lo=e.get('FocusDistanceLower'), fd_hi=e.get('FocusDistanceUpper'),
               fl=e.get('FocalLength'), fnum=e.get('FNumber'), exp_s=e.get('ExposureTime'), iso=e.get('ISO'),
               roll=e.get('RollAngle'), pitch=e.get('PitchAngle'), ev=e.get('MeasuredEV'),
               seq=e.get('SequenceNumber'), rawburst=e.get('RawBurstImageNum'),
               setting=meta.settings_key(e), servo=meta.servo_label(e))
    for k in meta.TEXT_TAGS[1:]:
        if k != 'AFPointsInFocus':
            row[k] = e.get(k)
    focus_pts = _in_focus_points(e)
    row['af_in_focus'] = len(focus_pts)
    if len(boxes) == 1:
        mode, use = 'single', boxes
    elif boxes:
        mode = 'multi'
        use = [boxes[i] for i in focus_pts if i < len(boxes)]
    else:
        mode, use = 'none', []
    row['af_mode'] = mode
    row['af_boxes'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in boxes) if mode == 'single' else ''
    row['focus_pts'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use) if mode == 'multi' else ''
    # measured box: the single AF box, or the bounding box of the in-focus points
    mbox = None
    if use:
        mbox = (min(b[0] for b in use), min(b[1] for b in use), max(b[2] for b in use), max(b[3] for b in use))
        mbox = (max(0, mbox[0]), max(0, mbox[1]), min(W, mbox[2]), min(H, mbox[3]))
        if mbox[2] - mbox[0] < 16 or mbox[3] - mbox[1] < 16:
            mbox = None
    crop = None
    if mbox is not None:
        R, b = sharp.region(mbox, W, H)
        crop = tjdec.decode_gray(jpg, R)
        m = sharp.measures(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
        if mode == 'multi':                     # the points' bounding box is not a subject: no ring
            m = {k: (v if not k.startswith('ring') else float('nan')) for k, v in m.items()}
        row.update(m)
        row['mbox'] = '%d,%d,%d,%d' % tuple(map(round, mbox))
        if mode == 'single':                    # absolute focus rating of the tracked subject (focus_abs.py)
            try:
                iso = float(e.get('ISO'))
            except (TypeError, ValueError):
                iso = float('nan')
            row.update(focus_abs.measure(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]), iso))
    # preview: descriptors + context thumbnail
    if prv is not None:
        pg = tjdec.decode(prv, gray=False)
    else:
        pg = tjdec.decode(jpg, scale=4, gray=False)
    grey = Image.fromarray(pg).convert('L').convert('F')
    pw, ph = grey.size
    sx, sy = pw / W, ph / H
    row['gdesc'] = np.asarray(grey.resize(GDESC, Image.BOX), np.float32).round(1).ravel().tolist()
    if mbox is not None:
        pb = (mbox[0] * sx, mbox[1] * sy, mbox[2] * sx, mbox[3] * sy)
        row['bdesc'] = _resample(grey, pb, DESC).round(1).ravel().tolist()
    if tile_dir:
        row['tile'] = _tiles(tile_dir, row, pg, crop, mbox, (sx, sy), use if mode == 'multi' else boxes, W, H, jpg)
    return row


def _detail_window(crop, box, n, step=16):
    """top-left of the n x n window inside box (clipped to the crop) with the most
    gradient energy, on a 2x-binned grid; the box centre if the box is smaller"""
    H, W = crop.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    fallback = (int(max(0, min(W - n, cx - n // 2))), int(max(0, min(H - n, cy - n // 2))))
    if x1 - x0 <= n or y1 - y0 <= n:
        return fallback
    b = crop[y0:y1:2, x0:x1:2].astype(np.float32)
    g = np.zeros_like(b)
    g[:, 1:] += np.abs(np.diff(b, axis=1))
    g[1:, :] += np.abs(np.diff(b, axis=0))
    c = np.pad(g.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    k = n // 2
    best, pos = -1.0, fallback
    for yy in range(0, g.shape[0] - k + 1, step // 2):
        for xx in range(0, g.shape[1] - k + 1, step // 2):
            v = c[yy + k, xx + k] - c[yy, xx + k] - c[yy + k, xx] + c[yy, xx]
            if v > best:
                best, pos = v, (x0 + 2 * xx, y0 + 2 * yy)
    return pos


def _tiles(tile_dir, row, pg, crop, mbox, s, boxes, W, H, jpg):
    """two small JPEGs per frame for the contact sheet: the whole frame with the
    AF box(es), and the full-resolution grey crop around the measured box"""
    stem = re.sub(r'[^A-Za-z0-9_.-]', '_', f"{row['dir']}_{os.path.splitext(row['file'])[0]}")
    ctx = Image.fromarray(pg)
    ctx.thumbnail((TILE, TILE))
    k = ctx.size[0] / W
    d = ImageDraw.Draw(ctx)
    for b in boxes[:60]:
        d.rectangle([b[0] * k, b[1] * k, b[2] * k, b[3] * k], outline=(255, 40, 40) if len(boxes) == 1 else (255, 170, 0),
                    width=2 if len(boxes) == 1 else 1)
    ctx.save(os.path.join(tile_dir, stem + '_ctx.jpg'), quality=85)
    if crop is not None and mbox is not None:
        R, _ = sharp.region(mbox, W, H)
        m = 0.25 * max(mbox[2] - mbox[0], mbox[3] - mbox[1])           # tile = box + 25 % margin
        a0, b0 = int(max(0, mbox[0] - m - R[0])), int(max(0, mbox[1] - m - R[1]))
        a1, b1 = int(min(crop.shape[1], mbox[2] + m - R[0])), int(min(crop.shape[0], mbox[3] + m - R[1]))
        im = Image.fromarray(np.ascontiguousarray(crop[b0:b1, a0:a1])).convert('RGB')
        d = ImageDraw.Draw(im)
        d.rectangle([mbox[0] - R[0] - a0, mbox[1] - R[1] - b0, mbox[2] - R[0] - a0, mbox[3] - R[1] - b0],
                    outline=(255, 40, 40), width=max(1, im.size[0] // 200))
        im.thumbnail((TILE, TILE), Image.LANCZOS)
        im.save(os.path.join(tile_dir, stem + '_crop.jpg'), quality=88)
        # 1:1 pixels where the box has the most edge detail (the box centre can be a flat silhouette)
        a0, b0 = _detail_window(crop, (mbox[0] - R[0], mbox[1] - R[1], mbox[2] - R[0], mbox[3] - R[1]), TILE)
        px = Image.fromarray(np.ascontiguousarray(crop[b0:b0 + TILE, a0:a0 + TILE]))
        px.save(os.path.join(tile_dir, stem + '_px.jpg'), quality=92)
    return stem
