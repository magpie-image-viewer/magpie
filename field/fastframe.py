# SPDX-License-Identifier: GPL-3.0-or-later
"""Faster per-frame analysis: frame.analyse with the same row, less time per frame.

analyse(path, tile_dir=None) runs the steps of field/frame.py and returns a row with the same
keys. What changes:
  - maker notes: field/fastmeta.py parses the CR3 header directly (0.7 ms) instead of asking the
    persistent exiftool (20-110 ms depending on machine load); exiftool is still used for JPG
    files and whenever fastmeta is unsure (fastmeta.get). Identical dicts on every test frame.
  - sharp.measures and focus_abs.measure: field/fastsharp.py and field/fastbox.py (compiled
    per-pixel passes in field/native/r52fb.c). Identical values, except box_lapn / ring_lapn
    (float64 instead of float32 pairwise sums: ~1e-8 relative) and fa_sn / fa_hf (~1e-15).
  - preview descriptors (gdesc, bdesc): the luma plane of the PRVW JPEG is decoded directly
    instead of RGB followed by PIL's RGB->L conversion. The descriptors differ by at most
    0.2 grey levels (burst.py compares them with a 6-level threshold). With tile_dir the RGB
    preview is needed for the contact-sheet tile, so the frame.py path is used.
The crop decode, subject features and tiles are frame.py's own functions. Without the compiled
library everything falls back to frame.py's code (fastbox.available False).

tune_malloc() (glibc mallopt) is kept as an opt-in experiment: at equal machine load it made no
measurable difference, because glibc's dynamic mmap threshold already adapts.
"""
import ctypes, ctypes.util, os, re, sys
import numpy as np
from PIL import Image
from field import burst as _burst, cr3, fastbox, fastmeta, fastsharp, focus_abs, frame, meta, sharp, subject, tjdec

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
    head, jpg = cr3.read_cr3(path)
    e, _ = fastmeta.get(frame._ET, name, head)
    return e, head, jpg


def _prev_box(path, e, is_jpg):
    """frame._prev_box with fastmeta for the previous frame's maker notes"""
    m = re.match(r'^(.*?)(\d+)(\.[^.]+)$', os.path.basename(path))
    if not m:
        return None
    n = int(m.group(2))
    if n <= 0:
        return None
    prev = os.path.join(os.path.dirname(path), f'{m.group(1)}{n - 1:0{len(m.group(2))}d}{m.group(3)}')
    if not os.path.isfile(prev):
        return None
    try:
        if os.path.abspath(prev) in frame._SEEN:
            ep, W, H = frame._SEEN[os.path.abspath(prev)]
        else:
            ep, _, jpg = _meta(prev, os.path.basename(prev), is_jpg)
            W, H, _ = tjdec.header(jpg)
        t0, t1 = _burst._ts(ep.get('SubSecDateTimeOriginal')), _burst._ts(e.get('SubSecDateTimeOriginal'))
        if not (np.isfinite(t0) and np.isfinite(t1)) or not 0 < t1 - t0 <= 0.1:
            return None
        pb = meta.af_boxes(ep, W, H)
        return pb[0] if len(pb) == 1 else None
    except Exception:
        return None


def analyse(path, tile_dir=None, box_measure=None, classify=None):
    """frame.analyse(path, tile_dir): the same row keys, faster (module docstring).
    box_measure(crop, box, iso) -> dict replaces fastbox.measure (the fa_* box features) when given, e.g. the
    C++ sharp library's measure_u8 (field/boxbackend.cpp_box_measure; hybrid pipeline: the crop decoded here
    is measured, no second decode). Its crop is the decode region grown to hold the box plus
    box_measure.margin px (clipped to the image), its box the single AF box rounded to ints in crop pixels.
    classify(row) -> (p, band) then rates the frame after the subject features (when the detector is
    available) instead of focus_abs.classify. With box_measure the compiled r52fb kernels are optional
    (fastsharp falls back to sharp.measures)."""
    if not fastbox.available and box_measure is None:
        return frame.analyse(path, tile_dir)
    name = os.path.basename(path)
    is_jpg = path.lower().endswith(('.jpg', '.jpeg'))
    e, head, jpg = _meta(path, name, is_jpg)
    prv = None if is_jpg else frame._prvw(head)
    W, H, _ = tjdec.header(jpg)
    if len(frame._SEEN) >= 8:
        frame._SEEN.pop(next(iter(frame._SEEN)))
    frame._SEEN[os.path.abspath(path)] = (e, W, H)
    boxes = meta.af_boxes(e, W, H)
    fd, fd_src = meta.focus_mm(e)
    row = dict(file=name, dir=os.path.basename(os.path.dirname(os.path.abspath(path))), path=os.path.abspath(path),
               time=e.get('SubSecDateTimeOriginal'), img_w=W, img_h=H, n_af=int(e.get('ValidAFPoints') or 0),
               fd_mm=fd, fd_src=fd_src, fd_lo=e.get('FocusDistanceLower'), fd_hi=e.get('FocusDistanceUpper'),
               fl=e.get('FocalLength'), fnum=e.get('FNumber'), exp_s=e.get('ExposureTime'), iso=e.get('ISO'),
               expcomp=e.get('ExposureCompensation'),
               roll=e.get('RollAngle'), pitch=e.get('PitchAngle'), ev=e.get('MeasuredEV'),
               seq=e.get('SequenceNumber'), rawburst=e.get('RawBurstImageNum'),
               setting=meta.settings_key(e), servo=meta.servo_label(e))
    for k in meta.TEXT_TAGS[1:]:
        if k != 'AFPointsInFocus':
            row[k] = e.get(k)
    focus_pts = frame._in_focus_points(e)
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
    mbox = None
    if use:
        mbox = (min(b[0] for b in use), min(b[1] for b in use), max(b[2] for b in use), max(b[3] for b in use))
        mbox = (max(0, mbox[0]), max(0, mbox[1]), min(W, mbox[2]), min(H, mbox[3]))
        if mbox[2] - mbox[0] < 16 or mbox[3] - mbox[1] < 16:
            mbox = None
    crop = None
    if mbox is not None:
        R, b = sharp.region(mbox, W, H)
        margin = getattr(box_measure, 'margin', None) if mode == 'single' else None
        if margin is None:
            crop = tjdec.decode_gray(jpg, R)
        else:                   # box_measure's own region too (box + margin), one decode for both
            # the origin stays even: the library rounds its region's origin down to an even pixel of the
            # image it gets, so an even crop origin gives it the same region as in the full frame
            ib = tuple(int(round(v)) for v in boxes[0])
            Rd = (max(0, min(R[0], ib[0] - margin)) & ~1, max(0, min(R[1], ib[1] - margin)) & ~1,
                  min(W, max(R[2], ib[2] + margin)), min(H, max(R[3], ib[3] + margin)))
            crop_d = tjdec.decode_gray(jpg, Rd)
            crop = crop_d[R[1] - Rd[1]:R[3] - Rd[1], R[0] - Rd[0]:R[2] - Rd[0]]
        lb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
        m = fastsharp.measures(crop, lb)
        if mode == 'multi':
            m = {k: (v if not k.startswith('ring') else float('nan')) for k, v in m.items()}
        row.update(m)
        row['mbox'] = '%d,%d,%d,%d' % tuple(map(round, mbox))
        if mode == 'single':
            try:
                iso = float(e.get('ISO'))
            except (TypeError, ValueError):
                iso = float('nan')
            if margin is None:
                row.update((box_measure or fastbox.measure)(crop, lb, iso))
            else:
                row.update(box_measure(crop_d, (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1]), iso))
            if subject.available() and classify is not None:
                row.update(frame.subject_features(jpg, boxes[0], _prev_box(path, e, is_jpg), W, H))
                row['fa_p'], row['fa_band'] = classify(row)
            elif subject.available() and box_measure is None:
                row.update(frame.subject_features(jpg, boxes[0], _prev_box(path, e, is_jpg), W, H))
                row['fa_p'], row['fa_band'] = focus_abs.classify(
                    row['fa_tile75'], row['fa_tiles'], row['fa_hf'], iso, row['fa_ob'], row['fa_obn'],
                    row.get('fa_s_bb'), row.get('fa_s_bbn', 0), row.get('fa_s_cov'), row.get('fa_s_ob25'),
                    row.get('fa_s_bf25'), row.get('fa_s_conf'))
            else:
                row.update(focus_abs.subject_empty(ran=False))
    if tile_dir or prv is None:     # RGB preview needed (tile) or no PRVW: frame.py's path
        pg = tjdec.decode(prv, gray=False) if prv is not None else tjdec.decode(jpg, scale=4, gray=False)
        grey = Image.fromarray(pg).convert('L').convert('F')
    else:                           # luma plane only: <= 0.2 grey levels from PIL's RGB->L
        pg = None
        grey = Image.fromarray(tjdec.decode(prv, gray=True)).convert('F')
    pw, ph = grey.size
    sx, sy = pw / W, ph / H
    row['gdesc'] = np.asarray(grey.resize(frame.GDESC, Image.BOX), np.float32).round(1).ravel().tolist()
    if mbox is not None:
        pb = (mbox[0] * sx, mbox[1] * sy, mbox[2] * sx, mbox[3] * sy)
        row['bdesc'] = frame._resample(grey, pb, frame.DESC).round(1).ravel().tolist()
    if tile_dir:
        row['tile'] = frame._tiles(tile_dir, row, pg, crop, mbox, (sx, sy), use if mode == 'multi' else boxes, W, H, jpg)
    return row
