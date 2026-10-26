# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-file analysis for af_field.py (runs in the worker processes).

For each CR3 / JPG:
  1. header + full-size embedded JPEG by offset (cr3.read_cr3), maker notes
     from the header through one persistent exiftool per worker (meta.py);
  2. the AF box(es) scaled to the frame's own image size (img_w x img_h, meta.af_boxes). Single box = subject tracked.
     Multi-box frames list all 1053 points (no subject); the points the camera
     marks in AFPointsInFocus are then taken as its focus area ("focus points");
  3. only the region around the box is decompressed, grey only, at full
     resolution (TurboJPEG cropping, field/tjdec.py) and measured (sharp.py);
     a single box also gets the absolute focus rating (focus_abs.py: fa_*);
     when the optional bird detector is available (subject.py: onnxruntime and a
     YOLO11 model), the bird near the box is found (the box lags a moving bird)
     and rated too (fa_s_*, fa_z_*, subj_box);
  4. a 1620 px preview (CR3: the PRVW JPEG in the header; JPG: DCT-scaled
     decode) gives the context thumbnail for the contact sheet and small grey
     descriptors of the box area and of the whole frame, used later to tell a
     frozen box (content under an unchanged box changes) from a still subject.
Nothing screen-specific (markers, barcode, focus strip) is read.
"""

import os, re
import numpy as np
from PIL import Image, ImageDraw
from field import cr3, fastmeta, focus_abs, meta, native, optics, orf, precap, sharp, subject, tjdec

DESC = 12  # box descriptor: DESC x DESC grey samples of the box area
GDESC = (32, 22)  # whole-frame descriptor
TILE = 220  # contact-sheet tile size (px)

_ET = None


def _prvw(head):
    """the ~1620x1080 preview JPEG stored in the CR3 header (uuid PRVW box)"""
    i = head.find(b'PRVW')
    if i < 0:
        return None
    j = head.find(b'\xff\xd8', i, i + 64)
    return head[j:] if j >= 0 else None


def _resample(im, box, n):
    """mean grey of an n x n grid over box (x0, y0, x1, y1) of a PIL 'F' image, or of a uint8 grey array (area average:
    PIL's BOX resize; the array goes through native.box_resample_u8, the same numbers, when focuskern is built)"""
    arr = isinstance(im, np.ndarray)
    W, H = (im.shape[1], im.shape[0]) if arr else im.size
    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])
    if x1 - x0 < 1 or y1 - y0 < 1:
        return np.full((n, n), np.nan, np.float32)
    if arr:
        out = native.box_resample_u8(im, (n, n), (x0, y0, x1, y1)) if native.check() else None
        if out is not None:
            return out
        im = Image.fromarray(im).convert('F')
    return np.asarray(im.resize((n, n), Image.BOX, box=(x0, y0, x1, y1)), np.float32)


def _resample_full(im, size):
    """the whole image of a PIL 'F' image or a uint8 grey array resized to size (ow, oh) with PIL's BOX filter (the array
    through native.box_resample_u8 when focuskern is built, the same numbers) -> float32 (oh, ow)"""
    if isinstance(im, np.ndarray):
        out = native.box_resample_u8(im, size) if native.check() else None
        if out is not None:
            return out
        im = Image.fromarray(im).convert('F')
    return np.asarray(im.resize(size, Image.BOX), np.float32)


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
    head = None
    if is_jpg:
        with open(path, 'rb') as f:
            jpg = f.read()
        e = _ET.meta_file(path)
        prv = None
    elif orf.is_orf(path):
        e = orf.read(path)
        jpg = orf.image_jpeg(path, e)
        prv = None
    else:
        head, jpg = cr3.read_cr3(path)
        e = _ET.meta(name, head)
        fastmeta.add_extra(e, head, path)
        prv = _prvw(head)
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    fd, fd_src = meta.focus_mm(e)
    row = dict(
        file=name,
        dir=os.path.basename(os.path.dirname(os.path.abspath(path))),
        path=os.path.abspath(path),
        time=e.get('SubSecDateTimeOriginal'),
        img_w=W,
        img_h=H,
        n_af=int(e.get('ValidAFPoints') or 0),
        fd_mm=fd,
        fd_src=fd_src,
        fd_lo=e.get('FocusDistanceLower'),
        fd_hi=e.get('FocusDistanceUpper'),
        fl=e.get('FocalLength'),
        fnum=e.get('FNumber'),
        sensor_diag=e.get('FocalPlaneDiagonal') or optics.sensor_diag_of(head, jpg if is_jpg else None, W, H),
        exp_s=e.get('ExposureTime'),
        iso=e.get('ISO'),
        expcomp=e.get('ExposureCompensation'),
        roll=e.get('RollAngle'),
        pitch=e.get('PitchAngle'),
        ev=e.get('MeasuredEV'),
        seq=e.get('SequenceNumber'),
        rawburst=e.get('RawBurstImageNum'),
        setting=meta.settings_key(e),
        servo=meta.servo_label(e),
    )
    for k in meta.TEXT_TAGS[1:]:
        if k != 'AFPointsInFocus':
            row[k] = e.get(k)
    row.update((k, e.get(k)) for k in meta.EXTRA_TAGS)  # R5 Mark II tags (field/fastmeta.py KEYS); None elsewhere
    if head is not None:  # a CR3: pre-capture on/off and the press marker counter gap (field/precap.py)
        row.update(precap.read(path, head))
    focus_pts = _in_focus_points(e)
    row['af_in_focus'] = len(focus_pts)
    mode, use = meta.af_mode_use(boxes, focus_pts, W, H)
    row['af_mode'] = mode
    row['af_boxes'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use) if mode == 'single' else ''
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
        if mode == 'multi':  # the points' bounding box is not a subject: no ring
            m = {k: (v if not k.startswith('ring') else float('nan')) for k, v in m.items()}
        row.update(m)
        row['mbox'] = '%d,%d,%d,%d' % tuple(map(round, mbox))
        if mode == 'single':  # absolute focus rating of the tracked subject (focus_abs.py)
            try:
                iso = float(e.get('ISO'))
            except (TypeError, ValueError):
                iso = float('nan')
            row.update(focus_abs.measure(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]), iso))
            # the first pass rates on the AF box alone; the subject comes later, for one burst, when the user
            # selects it (af_viewer track_burst)
            row.update(focus_abs.subject_empty(ran=False))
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


SUBJ_MARGIN, SUBJ_MAX = 32, 1600  # subject crop: its box + margin (px), at most SUBJ_MAX px per side (centred)


def _subj_crop(sbox, W, H):
    """grey crop of subject_features for a subject box: box + SUBJ_MARGIN, at most SUBJ_MAX a side, centred"""
    x0, y0, x1, y1 = sbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    x0, x1 = max(x0 - SUBJ_MARGIN, cx - SUBJ_MAX / 2), min(x1 + SUBJ_MARGIN, cx + SUBJ_MAX / 2)
    y0, y1 = max(y0 - SUBJ_MARGIN, cy - SUBJ_MAX / 2), min(y1 + SUBJ_MARGIN, cy + SUBJ_MAX / 2)
    return (int(max(0, x0)), int(max(0, y0)), int(min(W, np.ceil(x1))), int(min(H, np.ceil(y1))))


def source_versions():
    """{source: version string} of the subject source's current code (YOLO11m-seg mask and the Subject-mode
    measurement)"""
    from field import subject_cpu

    return {'yolo': f'{subject.version()}.{subject_cpu.sm_version()}'}


def available_sources():
    """(sources that can run in this process, {source: reason it cannot}): YOLO needs the detector"""
    why = {}
    if not subject.available():
        why['yolo'] = 'no detector (onnxruntime / ncnn or the model missing)'
    return tuple(s for s in focus_abs.SOURCES if s not in why), why


def subject_sources(jpg, box, sub, W, H, iso=float('nan'), context=False):
    """features of the selected subject in one frame -> dict

    sub: the subject (a subject.segment_box / find_subject dict: box, conf, cls, mask) or None (no subject in
    this frame). box: the frame's AF box, the reference of the AF-box mode's cov / off.
    The AF-box mode's subject features (focus_abs.measure_subject on the mask: fa_s_*, box column subj_box) and
    the Subject-mode features (field/subject_cpu.mask_features on the packed mask, so the library view
    reproduces them: fa_sm_*). No subject: focus_abs.subject_empty (conf 0) and NaN Subject-mode features.
    Also masks {'yolo': packed mask ('' for none)}, sources, src_v {source: version}, ms {source: ms spent}.
    One grey decode of the union of both crops. context: also '_ctx' for evaluation scripts. The Subject-mode zone
    (fa_sm_zone) is the library's; the Subject target is the mask ROI (field/roi.py), not an AF-anchored zone."""
    import time
    from field import subject_cpu

    t0 = time.perf_counter()
    out = dict(masks={}, sources=['yolo'], src_v=source_versions(), ms={})
    cols, smc = focus_abs.src_cols('yolo'), focus_abs.sm_cols('yolo')
    packed, full, crops = '', None, []
    d, sm = focus_abs.subject_empty(True), subject_cpu._empty_sm()
    gray = origin = None
    if sub is not None:
        fm = subject_cpu.full_mask(sub)
        packed = subject_cpu.pack_mask(fm[4], fm[0], fm[1]) if fm is not None else ''
        full = subject_cpu.unpack_mask(packed)
        crops = [_subj_crop(sub['box'], W, H)]
        if full is not None:
            crops.append(subject_cpu.sm_region(full, W, H))
        allc = [c for c in crops if c[2] > c[0] and c[3] > c[1]]
        if allc:
            U = (min(c[0] for c in allc), min(c[1] for c in allc), max(c[2] for c in allc), max(c[3] for c in allc))
            gray, origin = tjdec.decode_gray(jpg, U), U[:2]

        def cut(c):
            if gray is None or c[2] <= c[0] or c[3] <= c[1]:
                return np.zeros((0, 0), np.uint8)
            return gray[c[1] - origin[1] : c[3] - origin[1], c[0] - origin[0] : c[2] - origin[0]]

        c = crops[0]
        d = focus_abs.measure_subject(cut(c), c[:2], sub, box)
        if full is not None:
            c = crops[1]
            if c[2] > c[0] and c[3] > c[1]:
                sm = subject_cpu.mask_features(cut(c), c[:2], full, iso)
    for k, col in cols.items():
        out[col] = d.get(k, '' if k == 'subj_box' else float('nan'))
    for k, col in smc.items():
        out[col] = sm[k]
    out['masks']['yolo'] = packed
    out['ms']['yolo'] = round((time.perf_counter() - t0) * 1e3, 2)
    if context:
        out['_ctx'] = dict(gray=gray, origin=origin, subs={'yolo': sub}, crops={'yolo': crops}, fulls={'yolo': full})
    return out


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
        d.rectangle(
            [b[0] * k, b[1] * k, b[2] * k, b[3] * k],
            outline=(255, 40, 40) if len(boxes) == 1 else (255, 170, 0),
            width=2 if len(boxes) == 1 else 1,
        )
    ctx.save(os.path.join(tile_dir, stem + '_ctx.jpg'), quality=85)
    if crop is not None and mbox is not None:
        R, _ = sharp.region(mbox, W, H)
        m = 0.25 * max(mbox[2] - mbox[0], mbox[3] - mbox[1])  # tile = box + 25 % margin
        a0, b0 = int(max(0, mbox[0] - m - R[0])), int(max(0, mbox[1] - m - R[1]))
        a1, b1 = int(min(crop.shape[1], mbox[2] + m - R[0])), int(min(crop.shape[0], mbox[3] + m - R[1]))
        im = Image.fromarray(np.ascontiguousarray(crop[b0:b1, a0:a1])).convert('RGB')
        d = ImageDraw.Draw(im)
        d.rectangle(
            [mbox[0] - R[0] - a0, mbox[1] - R[1] - b0, mbox[2] - R[0] - a0, mbox[3] - R[1] - b0],
            outline=(255, 40, 40),
            width=max(1, im.size[0] // 200),
        )
        im.thumbnail((TILE, TILE), Image.LANCZOS)
        im.save(os.path.join(tile_dir, stem + '_crop.jpg'), quality=88)
        # 1:1 pixels where the box has the most edge detail (the box centre can be a flat silhouette)
        a0, b0 = _detail_window(crop, (mbox[0] - R[0], mbox[1] - R[1], mbox[2] - R[0], mbox[3] - R[1]), TILE)
        px = Image.fromarray(np.ascontiguousarray(crop[b0 : b0 + TILE, a0 : a0 + TILE]))
        px.save(os.path.join(tile_dir, stem + '_px.jpg'), quality=92)
    return stem
