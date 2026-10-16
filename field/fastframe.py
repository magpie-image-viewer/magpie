# SPDX-License-Identifier: GPL-3.0-or-later
"""Faster per-frame analysis: frame.analyse with the same row, less time per frame.

analyse(path, tile_dir=None) runs the steps of field/frame.py and returns a row with the same
keys. What changes:
  - maker notes: field/fastmeta.py parses the CR3 header directly (0.7 ms) instead of asking the
    persistent exiftool (20-110 ms depending on machine load); exiftool is still used for JPG
    files and whenever fastmeta is unsure (fastmeta.get). Identical dicts on every test frame.
  - sharp.measures and focus_abs.measure: field/fastsharp.py and field/fastbox.py (compiled
    per-pixel passes in field/native/boxkern.c). Identical values, except box_lapn / ring_lapn
    (float64 instead of float32 pairwise sums: ~1e-8 relative) and fa_sn / fa_hf (~1e-15).
  - preview descriptors (gdesc, bdesc): the luma plane of the PRVW JPEG is decoded directly
    instead of RGB followed by PIL's RGB->L conversion. The descriptors differ by at most
    0.2 grey levels (burst.py compares them with a 6-level threshold). With tile_dir the RGB
    preview is needed for the contact-sheet tile, so the frame.py path is used.
The crop decode and tiles are frame.py's own functions. Without the compiled
library everything falls back to frame.py's code (fastbox.available False).

tune_malloc() (glibc mallopt) is kept as an opt-in experiment: at equal machine load it made no
measurable difference, because glibc's dynamic mmap threshold already adapts.
"""

import ctypes, ctypes.util, os, sys
from collections import deque
import numpy as np
from PIL import Image
from field import (
    blurmeter,
    cr3,
    diffraction,
    orf,
    fastbox,
    fastmeta,
    fastsharp,
    focus_abs,
    frame,
    meta,
    optics,
    precap,
    sharp,
    subject_cpu,
    tjdec,
)

_TUNED = None


def tune_malloc(mmap_threshold=32 << 20, trim_threshold=1 << 30):
    """keep freed large blocks in the process heap (glibc mallopt); -> True when applied.
    32 MB is glibc's largest allowed mmap threshold on 64-bit; larger arrays still use mmap."""
    global _TUNED
    if _TUNED is not None:
        return _TUNED
    _TUNED = False
    if not sys.platform.startswith('linux'):
        return False
    try:
        libc = ctypes.CDLL(ctypes.util.find_library('c') or 'libc.so.6')
        M_TRIM_THRESHOLD, M_MMAP_THRESHOLD = -1, -3
        ok = libc.mallopt(M_MMAP_THRESHOLD, int(mmap_threshold)) == 1
        ok &= libc.mallopt(M_TRIM_THRESHOLD, int(trim_threshold)) == 1
        _TUNED = bool(ok)
    except (OSError, AttributeError):
        pass
    return _TUNED


def _meta(path, name, is_jpg):
    """(exif dict, head, jpg) of a frame: fastmeta for CR3, exiftool for JPG"""
    if is_jpg:
        with open(path, 'rb') as f:
            jpg = f.read()
        if frame._ET is None:
            frame._ET = meta.ExifTool()
        return frame._ET.meta_file(path), None, jpg
    if orf.is_orf(path):
        e = orf.read(path)
        return e, None, orf.image_jpeg(path, e)
    head, jpg = cr3.read_cr3(path)
    e, _ = fastmeta.get(frame._ET, name, head, extra=True, path=path)
    return e, head, jpg


SUBJECT_FRAC = (
    0.5  # share of a tile that must lie in the subject mask for the page's subject view (the default pass keeps 0.2)
)


SCATTERED_PROMPT = 'Several AF points are scattered across the scene: select a subject (T or AutoSubject) to score its Subject Fusion zone.'


def _is_clustered(use, W, H):
    """True when in-focus AF boxes form a compact cluster (span <= 3.5 * point size or connected component)"""
    if len(use) <= 1:
        return True
    min_x = min(b[0] for b in use)
    min_y = min(b[1] for b in use)
    max_x = max(b[2] for b in use)
    max_y = max(b[3] for b in use)
    w_box = max_x - min_x
    h_box = max_y - min_y
    if w_box < 16 or h_box < 16 or w_box > 0.5 * W or h_box > 0.5 * H:
        return False
    w_pts = [b[2] - b[0] for b in use]
    h_pts = [b[3] - b[1] for b in use]
    med_w = float(np.median(w_pts))
    med_h = float(np.median(h_pts))
    if med_w <= 0 or med_h <= 0:
        return False
    if w_box <= 3.5 * med_w and h_box <= 3.5 * med_h and w_box <= 0.35 * W and h_box <= 0.35 * H:
        return True
    n = len(use)
    adj = [[] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            dx = max(0, max(use[i][0], use[j][0]) - min(use[i][2], use[j][2]))
            dy = max(0, max(use[i][1], use[j][1]) - min(use[i][3], use[j][3]))
            if dx <= 1.5 * med_w and dy <= 1.5 * med_h:
                adj[i].append(j)
                adj[j].append(i)
    visited = [False] * n
    queue = deque([0])
    visited[0] = True
    count = 1
    while queue:
        curr = queue.popleft()
        for neighbor in adj[curr]:
            if not visited[neighbor]:
                visited[neighbor] = True
                count += 1
                queue.append(neighbor)
    return count == n


def _use_box(boxes, focus_pts, W, H):
    """(mode, use, mbox) of a frame from its AF boxes and the indices of its in-focus points: mode 'single' (one box),
    'zone' (clustered compact points), 'multi' (scattered points) or 'none'; mbox the box that is measured, clipped
    to the image, None when absent, scattered, or smaller than 16 px"""
    if len(boxes) == 1:
        mode, use = 'single', boxes
    elif boxes:
        use = [boxes[i] for i in focus_pts if i < len(boxes)]
        if not use:
            mode = 'none'
        elif len(use) == 1:
            mode = 'single'
        elif _is_clustered(use, W, H):
            mode = 'zone'
        else:
            mode = 'multi'
    else:
        mode, use = 'none', []
    mbox = None
    if use and mode in ('single', 'zone'):
        mbox = (min(b[0] for b in use), min(b[1] for b in use), max(b[2] for b in use), max(b[3] for b in use))
        mbox = (max(0, mbox[0]), max(0, mbox[1]), min(W, mbox[2]), min(H, mbox[3]))
        if mbox[2] - mbox[0] < 16 or mbox[3] - mbox[1] < 16:
            mbox = None
    return mode, use, mbox


def blur_row(path):
    """the blur_* columns of one frame (blurmeter.row_cols), rated the way the default pass rates them: the same crop
    and box (analyse), decoded again from the file (read only). For a row the first pass left without them (blur_skip,
    the Motion switch was off). -> dict of the blur_* values, or None when the frame has no AF box to rate"""
    name = os.path.basename(path)
    is_jpg = path.lower().endswith(('.jpg', '.jpeg'))
    e, head, jpg = _meta(path, name, is_jpg)
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    mode, use, mbox = _use_box(boxes, frame._in_focus_points(e), W, H)
    if mbox is None:
        return None
    R, b = sharp.region(mbox, W, H)
    crop = tjdec.decode_gray(jpg, R)
    lb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
    return blurmeter.row_cols(blurmeter.rate_crop(crop, lb), exp_s=e.get('ExposureTime'))


def blur_detail(path, region=None):
    """the Blur Meter of one frame with its tiles, for the page's Motion overlay (GET /api/blur): the same crop and
    box as the default pass (analyse), decoded again from the file (read only), rated with blurmeter.rate_crop(detail=True).
    region: None rates the AF box; a dict(box=[x0, y0, x1, y1] image px, mask=packed mask string or '', label=text) rates
    that subject instead: the crop is the box, the mask (subject_cpu.unpack_mask) limits the tiles to those that lie to
    SUBJECT_FRAC in it, no ring is added (a subject with few tiles stays 'unsure'; it does not borrow the background).
    -> dict(rated, why, img_w, img_h, exp_s, region ('box', 'ring', 'mask' or 'subject box'), box (the measured box, image px), crop (the crop
    region, image px), tiles (rect x, y, w, h in image px, status, len (capped like blur_px), len_raw, lvl, la, lc, dir, median), grid, edge_poor, ms,
    and blurmeter.row_cols' blur_* values of the frame, so the page shows the number the grid shows). rated False
    with why when the frame has no AF box or the box is too small. Display only: a row is never written"""
    name = os.path.basename(path)
    is_jpg = path.lower().endswith(('.jpg', '.jpeg'))
    e, head, jpg = _meta(path, name, is_jpg)
    W, H, _ = tjdec.header(jpg)
    out = dict(rated=False, why='', img_w=W, img_h=H, exp_s=e.get('ExposureTime'))
    if region is None:
        boxes = meta.af_boxes(e, W, H)
        mode, use, mbox = _use_box(boxes, frame._in_focus_points(e), W, H)
        out['af_mode'] = mode
        if mbox is None:
            out['why'] = 'no AF box to rate' if not use else 'the AF box is too small'
            return out
        R, b = sharp.region(mbox, W, H)
        crop = tjdec.decode_gray(jpg, R)
        lb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
        r = blurmeter.rate_crop(crop, lb, detail=True)
        ox, oy = r['origin'][0] + R[0], r['origin'][1] + R[1]
        out.update(region=r['region'])
    else:
        sbox = tuple(float(v) for v in region['box'])
        sbox = (max(0, sbox[0]), max(0, sbox[1]), min(W, sbox[2]), min(H, sbox[3]))
        if sbox[2] - sbox[0] < 16 or sbox[3] - sbox[1] < 16:
            out['why'] = 'the subject box is too small'
            return out
        x0, y0, x1, y1 = (
            int(round(v)) for v in sbox
        )  # the whole subject box (no central cap: the rated size is binned)
        R = (x0, y0, x1, y1)
        b = R
        crop = tjdec.decode_gray(jpg, R)
        mask, um = None, subject_cpu.unpack_mask(region.get('mask') or '')
        if um is not None:  # the packed mask over its own box, placed on the crop
            mx0, my0, mx1, my1, M = um
            mask = np.zeros(crop.shape, bool)
            ax0, ay0, ax1, ay1 = max(mx0, x0), max(my0, y0), min(mx1, x1), min(my1, y1)
            if ax1 > ax0 and ay1 > ay0:
                mask[ay0 - y0 : ay1 - y0, ax0 - x0 : ax1 - x0] = M[ay0 - my0 : ay1 - my0, ax0 - mx0 : ax1 - mx0]
        r = blurmeter.rate_region(crop, True, mask, SUBJECT_FRAC)
        ox, oy = x0, y0
        out.update(region='mask' if mask is not None and mask.any() else 'subject box')
    out.update(rated=r['tiles'] > 0, box=[round(v, 1) for v in b], crop=list(R), ms=round(r['ms'], 1))
    out.update(grid=r.get('grid', 0), edge_poor=r.get('edge_poor', 0), tile=r['tile'])
    out.update(blurmeter.row_cols(r, exp_s=e.get('ExposureTime')))
    cap = out[
        'blur_cap'
    ]  # a smear cannot be longer than the image moves in the exposure: a tile's length is capped too
    tiles = []
    for t in r.get('detail', []):
        t = dict(t, rect=[round(t['rect'][0] + ox, 1), round(t['rect'][1] + oy, 1), t['rect'][2], t['rect'][3]])
        if 'len' in t:
            t['len_raw'] = round(t['len'], 1)
            t['len'] = round(min(t['len'], cap) if cap == cap else t['len'], 1)
            t['lvl'] = blurmeter.level(t['len'])
            t['dir'], t['la'], t['lc'] = round(t['dir'], 1), round(t['la'], 1), round(t['lc'], 1)
        tiles.append(t)
    out['tiles'] = tiles
    if not out['rated']:
        out['why'] = 'no tile of the box has enough crisp edges to measure'
    return out


def analyse(path, tile_dir=None, box_measure=None, classify=None, blur=True):
    """frame.analyse(path, tile_dir): the same row keys, faster (module docstring).
    box_measure(crop, box, iso) -> dict replaces fastbox.measure (the fa_* box features) when given, e.g. the
    C++ sharp library's measure_u8 (field/boxbackend.cpp_box_measure; hybrid pipeline: the crop decoded here
    is measured, no second decode). Its crop is the decode region grown to hold the box plus
    box_measure.margin px (clipped to the image), its box the single AF box rounded to ints in crop pixels.
    classify(row) -> (p, level) then rates the frame (box features only) instead of focus_abs.classify. With box_measure the compiled boxkern kernels are optional
    (fastsharp falls back to sharp.measures). blur False leaves the Blur Meter out (the viewer's Motion switch is off): the
    row of a frame that has a box then holds blur_skip = 1 and no blur_* value, and blur_row fills them in later."""
    if not fastbox.available and box_measure is None:
        return frame.analyse(path, tile_dir)
    name = os.path.basename(path)
    is_jpg = path.lower().endswith(('.jpg', '.jpeg'))
    e, head, jpg = _meta(path, name, is_jpg)
    prv = None if (is_jpg or head is None) else frame._prvw(head)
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
    focus_pts = frame._in_focus_points(e)
    row['af_in_focus'] = len(focus_pts)
    mode, use, mbox = _use_box(boxes, focus_pts, W, H)
    row['af_mode'] = mode
    if mode == 'single':
        row['af_boxes'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in boxes)
        row['focus_pts'] = ''
    elif mode == 'zone':
        row['af_boxes'] = '%d,%d,%d,%d' % tuple(map(round, mbox)) if mbox else ''
        row['focus_pts'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use)
    elif mode == 'multi':
        row['af_boxes'] = ''
        row['focus_pts'] = ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in use)
        row['zone_why'] = SCATTERED_PROMPT
    else:
        row['af_boxes'] = ''
        row['focus_pts'] = ''
    crop = None
    if mbox is not None:
        R, b = sharp.region(mbox, W, H)
        margin = getattr(box_measure, 'margin', None) if mode in ('single', 'zone') else None
        if margin is None:
            crop = tjdec.decode_gray(jpg, R)
        else:  # box_measure's own region too (box + margin), one decode for both
            # the origin stays even: the library rounds its region's origin down to an even pixel of the
            # image it gets, so an even crop origin gives it the same region as in the full frame
            ib = tuple(int(round(v)) for v in (boxes[0] if mode == 'single' else mbox))
            Rd = (
                max(0, min(R[0], ib[0] - margin)) & ~1,
                max(0, min(R[1], ib[1] - margin)) & ~1,
                min(W, max(R[2], ib[2] + margin)),
                min(H, max(R[3], ib[3] + margin)),
            )
            crop_d = tjdec.decode_gray(jpg, Rd)
            crop = crop_d[R[1] - Rd[1] : R[3] - Rd[1], R[0] - Rd[0] : R[2] - Rd[0]]
        lb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
        m = fastsharp.measures(crop, lb)
        if mode == 'multi':
            m = {k: (v if not k.startswith('ring') else float('nan')) for k, v in m.items()}
        row.update(m)
        row['mbox'] = '%d,%d,%d,%d' % tuple(map(round, mbox))
        if mode in ('single', 'zone'):
            try:
                iso = float(e.get('ISO'))
            except (TypeError, ValueError):
                iso = float('nan')
            if margin is None:
                row.update((box_measure or fastbox.measure)(crop, lb, iso))
            else:
                row.update(box_measure(crop_d, (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1]), iso))
            # the first pass rates on the AF box alone (no subject stage); a selected subject comes later
            row.update(focus_abs.subject_empty(ran=False))
            if classify is not None:
                row['fa_p'], row['fa_level'] = classify(row)
                row.update(diffraction.row_cols(row))  # flag and terms of the Diffraction Correction the level used
        # Blur Meter on the crop already decoded (the AF box, or the union box of a multi frame, and its ring): no extra
        # decode, display only
        if blur:
            row.update(blurmeter.row_cols(blurmeter.rate_crop(crop, lb), exp_s=e.get('ExposureTime')))
        else:
            row['blur_skip'] = 1
    if tile_dir or prv is None:  # RGB preview needed (tile) or no PRVW: frame.py's path
        pg = tjdec.decode(prv, gray=False) if prv is not None else tjdec.decode(jpg, scale=4, gray=False)
        grey = Image.fromarray(pg).convert('L').convert('F')
    else:  # luma plane only: <= 0.2 grey levels from PIL's RGB->L
        pg = None
        grey = Image.fromarray(tjdec.decode(prv, gray=True)).convert('F')
    pw, ph = grey.size
    sx, sy = pw / W, ph / H
    row['gdesc'] = np.asarray(grey.resize(frame.GDESC, Image.BOX), np.float32).round(1).ravel().tolist()
    if mbox is not None:
        pb = (mbox[0] * sx, mbox[1] * sy, mbox[2] * sx, mbox[3] * sy)
        row['bdesc'] = frame._resample(grey, pb, frame.DESC).round(1).ravel().tolist()
    if tile_dir:
        row['tile'] = frame._tiles(
            tile_dir, row, pg, crop, mbox, (sx, sy), use if mode == 'multi' else boxes, W, H, jpg
        )
    return row
