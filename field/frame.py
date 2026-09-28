# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-file analysis for af_field.py (runs in the worker processes).

For each CR3 / JPG:
  1. header + full-size embedded JPEG by offset (cr3.read_cr3), maker notes
     from the header through one persistent exiftool per worker (meta.py);
  2. the AF box(es) scaled to the 8192 px image. Single box = subject tracked.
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
import io, os, re
import numpy as np
from PIL import Image, ImageDraw
from field import burst as _burst, cr3, focus_abs, meta, sharp, subject, tjdec

DESC = 12            # box descriptor: DESC x DESC grey samples of the box area
GDESC = (32, 22)     # whole-frame descriptor
TILE = 220           # contact-sheet tile size (px)

_ET = None
_SEEN = {}     # abs path -> (exiftool dict, W, H) of the frames this process analysed last (_prev_box)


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
        head, jpg = cr3.read_cr3(path)
        e = _ET.meta(name, head)
        prv = _prvw(head)
    W, H, _ = tjdec.header(jpg)
    if len(_SEEN) >= 8:
        _SEEN.pop(next(iter(_SEEN)))
    _SEEN[os.path.abspath(path)] = (e, W, H)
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
            if subject.available():
                row.update(subject_features(jpg, boxes[0], _prev_box(path, e, is_jpg), W, H))
                row['fa_p'], row['fa_band'] = focus_abs.classify(
                    row['fa_tile75'], row['fa_tiles'], row['fa_hf'], iso, row['fa_ob'], row['fa_obn'],
                    row.get('fa_s_bb'), row.get('fa_s_bbn', 0), row.get('fa_s_cov'), row.get('fa_s_ob25'),
                    row.get('fa_s_bf25'), row.get('fa_s_conf'))
            else:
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


SUBJ_MARGIN, SUBJ_MAX = 32, 1600   # subject crop: its box + margin (px), at most SUBJ_MAX px per side (centred)


def subject_features(jpg, box, prev_box, W, H, frozen=False):
    """subject-context features (focus_abs.measure_subject) of the bird that subject.find_subject
    finds near the AF box; {} when the detector is not available (rows stay as before), the
    empty set (fa_s_conf 0) when it found no bird"""
    if not subject.available():
        return {}
    try:
        sub = subject.find_subject(jpg, box, prev_box, W, H, frozen)
    except Exception:
        return {}
    if sub is None:
        return focus_abs.subject_empty(True)
    x0, y0, x1, y1 = sub['box']
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    x0, x1 = max(x0 - SUBJ_MARGIN, cx - SUBJ_MAX / 2), min(x1 + SUBJ_MARGIN, cx + SUBJ_MAX / 2)
    y0, y1 = max(y0 - SUBJ_MARGIN, cy - SUBJ_MAX / 2), min(y1 + SUBJ_MARGIN, cy + SUBJ_MAX / 2)
    R = (int(max(0, x0)), int(max(0, y0)), int(min(W, np.ceil(x1))), int(min(H, np.ceil(y1))))
    y = tjdec.decode_gray(jpg, R)
    return focus_abs.measure_subject(y, (R[0], R[1]), sub, box)


def _subj_crop(sbox, W, H):
    """grey crop of subject_features for a subject box: box + SUBJ_MARGIN, at most SUBJ_MAX a side, centred"""
    x0, y0, x1, y1 = sbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    x0, x1 = max(x0 - SUBJ_MARGIN, cx - SUBJ_MAX / 2), min(x1 + SUBJ_MARGIN, cx + SUBJ_MAX / 2)
    y0, y1 = max(y0 - SUBJ_MARGIN, cy - SUBJ_MAX / 2), min(y1 + SUBJ_MARGIN, cy + SUBJ_MAX / 2)
    return (int(max(0, x0)), int(max(0, y0)), int(min(W, np.ceil(x1))), int(min(H, np.ceil(y1))))


def source_versions():
    """{source: version string} of the subject sources' current code (journal rows older than this re-run)"""
    from field import subject_cpu
    # YOLO carries the Camera finder's version while its mask is the occluder-exclusion reference (exclusion and
    # rejection on); Hybrid always does: its mask is built from the Camera finder's region mask
    cv = f'.{subject_cpu.camera_version()}' if subject_cpu.exclusion_live() else ''
    sv = subject_cpu.sm_version()           # SM_V, and whether occluder rejection is on
    return {'camera': f'{subject_cpu.camera_version()}.{sv}',
            'yolo': f'{subject.MODEL_V}{subject.model_tag()}{cv}.{sv}',
            'hybrid': f'{subject_cpu.HYBRID_V}.{subject_cpu.camera_version()}.{subject.MODEL_V}{subject.model_tag()}.{sv}'}


def available_sources():
    """(sources that can run in this process, {source: reason it cannot}): Camera needs libsharp with the
    Subject-mode calls, YOLO the detector, Hybrid both"""
    from field import subject_cpu
    lib, det = subject_cpu.available(), subject.available()
    why = {}
    if not lib:
        why['camera'] = subject_cpu.library_status() or 'libsharp not available'
    if not det:
        why['yolo'] = 'no detector (onnxruntime / ncnn or the model missing)'
    if not (lib and det):
        why['hybrid'] = why.get('yolo') or why.get('camera')
    return tuple(s for s in focus_abs.SOURCES if s not in why), why


def parts_version():
    """version of the parts stage (field/parts.py): its own version and the YOLO source's, whose mask and box
    the parts are measured on"""
    from field import parts
    return f"{parts.PARTS_V}{parts.model_tag()}.{source_versions()['yolo']}"


def subject_sources(jpg, box, prev_box, W, H, frozen=False, sources=focus_abs.SOURCES, iso=float('nan'),
                    context=False, cam_mask=None, yolo_prior=None):
    """features of every requested and available subject source of one frame -> dict

    Per computed source (field/focus_abs.SRC_PREFIX): the AF-box mode's subject features
    (focus_abs.measure_subject on that source's mask: fa_s_* / cs_* / hs_*, box column subj_box / cs_box /
    hs_box) and the Subject-mode features (field/subject_cpu.mask_features on the packed mask, so the
    library view reproduces them: fa_sm_* / cs_sm_* / hs_sm_*). A source without a subject gets
    focus_abs.subject_empty (conf 0) and NaN Subject-mode features. Also: masks {source: packed mask ('' for
    none)}, sources (computed, in focus_abs.SOURCES order), src_v {source: version}, ms {source: ms spent},
    hs_fallback (1 when the Hybrid finder separated nothing and the YOLO mask was used), hs_fconf (the
    finder's confidence). YOLO's AF-box features equal subject_features (same crop, same mask).
    One RGB decode of the search region (Camera, Hybrid) and one grey decode (union of every crop). Hybrid
    runs the Camera finder too (its mask checks the Hybrid mask for thin occluders, subject_cpu.hybrid).
    The YOLO / Hybrid Subject-mode features exclude the parts of their masks next to the Camera mask that the
    Camera finder rejects (subject_cpu.source_exclusion): for a YOLO-only run the Camera finder runs for that
    too, unless cam_mask (the frame's current packed Camera mask; '' = it found none) is given. When the Camera
    finder ran in this call, its mask is the exclusion reference (cam_mask is then not used).
    context: also '_ctx' = dict(gray, origin, subs {source: find_subject-style dict or None}, crops) for
    evaluation scripts.
    'parts' in sources: also the subject parts of the YOLO subject (field/parts.py, pt_* columns, pt_coco the
    subject's COCO class id or -1, src_v['parts'] = parts_version(), ms['parts']), when a pose model can run.
    'parts' is not a subject source: it is not added to sources. With YOLO computed in this call the parts use
    its subject; else yolo_prior = dict(box, mask (packed), cls (None: found again with the detector; -1: an
    earlier run found none), sm (the YOLO Subject-mode features, or None)), the frame's stored YOLO result."""
    import time
    from field import subject_cpu
    avail, _ = available_sources()
    todo = [s for s in focus_abs.SOURCES if s in sources and s in avail]
    out = dict(masks={}, sources=[], src_v={}, ms={})
    subs, t = {}, {}
    vers = source_versions()
    if 'yolo' in todo or 'hybrid' in todo:
        t0 = time.perf_counter()
        try:
            subs['yolo'] = subject.find_subject(jpg, box, prev_box, W, H, frozen)
        except Exception:
            todo = [s for s in todo if s == 'camera']
        t['yolo'] = time.perf_counter() - t0
    # with occluder rejection on, the Camera mask is also the reference of the YOLO / Hybrid occluder exclusion
    # (subject_cpu.source_exclusion), so the Camera finder then runs whenever YOLO does (its features are only
    # stored when requested); without rejection a YOLO-only job skips it
    # Hybrid h2 needs the Camera finder's region mask (subject_cpu.hybrid), so the finder always runs with it
    need_cam = 'camera' in todo or 'hybrid' in todo or (subject_cpu.exclusion_live() and cam_mask is None
                                                        and 'camera' in avail and 'yolo' in todo)
    if need_cam:
        t0 = time.perf_counter()
        R, sc, Rs = subject_cpu.region_grid(box, prev_box, W, H, frozen)
        rgb = tjdec.decode(jpg, Rs, scale=sc, gray=False) if R[2] - R[0] >= 32 and R[3] - R[1] >= 32 else None
        td = time.perf_counter() - t0
        t0 = time.perf_counter()
        c = subject_cpu.camera(rgb, R, sc, box) if rgb is not None and rgb.size else None
        tc = time.perf_counter() - t0
        subs['camera'] = None if c is None else c['sub']     # also the YOLO / Hybrid exclusion reference
        if 'camera' in todo:
            t['camera'] = tc + td
        if 'hybrid' in todo:
            t0 = time.perf_counter()
            y = subs.get('yolo')
            hy = None
            if y is not None and rgb is not None and rgb.size:
                ym = subject_cpu.yolo_region_mask(y, R, sc, rgb.shape)
                if ym.any():
                    cm = c['mask'] if c is not None and c['conf'] > 0 else None
                    hy = subject_cpu.hybrid(rgb, R, sc, y['box'], ym, y['conf'], cm)
            if hy is not None and hy['sub'] is not None:
                subs['hybrid'] = hy['sub']
                out['hs_fallback'], out['hs_fconf'] = int(hy['fallback']), hy['fconf']
            else:
                subs['hybrid'] = y          # no region mask to refine: the YOLO subject as it is
                out['hs_fallback'], out['hs_fconf'] = (1 if y is not None else 0), 0.0
            t['hybrid'] = time.perf_counter() - t0 + (td + tc if 'camera' not in todo else 0.0)
        elif need_cam and 'camera' not in todo and 'yolo' in todo:
            t['yolo'] = t.get('yolo', 0.0) + td + tc     # the Camera finder ran only for the YOLO exclusion
    # masks at full res, packed, and the crops of both feature sets
    crops, fulls, packed = {}, {}, {}
    for s in [x for x in focus_abs.SOURCES if x in todo or (x == 'camera' and need_cam)]:
        sub = subs.get(s)
        if sub is None:
            packed[s] = ''
            continue
        fm = subject_cpu.full_mask(sub)
        packed[s] = subject_cpu.pack_mask(fm[4], fm[0], fm[1]) if fm is not None else ''
    if not need_cam and cam_mask is not None:
        packed['camera'] = cam_mask
    for s in todo:
        sub = subs.get(s)
        out['masks'][s] = packed.get(s, '')
        if sub is None:
            continue
        fulls[s] = subject_cpu.unpack_mask(out['masks'][s])
        crops[s] = [_subj_crop(sub['box'], W, H)]
        if fulls[s] is not None:
            crops[s].append(subject_cpu.sm_region(fulls[s], W, H))
    allc = [c for v in crops.values() for c in v if c[2] > c[0] and c[3] > c[1]]
    gray = origin = None
    tg = 0.0

    def cut(c):
        if gray is None or c[2] <= c[0] or c[3] <= c[1]:
            return np.zeros((0, 0), np.uint8)
        return gray[c[1] - origin[1]:c[3] - origin[1], c[0] - origin[0]:c[2] - origin[0]]
    if allc:
        t0 = time.perf_counter()
        U = (min(c[0] for c in allc), min(c[1] for c in allc), max(c[2] for c in allc), max(c[3] for c in allc))
        gray, origin = tjdec.decode_gray(jpg, U), U[:2]
        tg = (time.perf_counter() - t0) / max(1, len(crops))
    sms = {}
    for s in todo:
        t0 = time.perf_counter()
        cols, smc = focus_abs.src_cols(s), focus_abs.sm_cols(s)
        sub = subs.get(s)
        if sub is None:
            d, sm = focus_abs.subject_empty(True), subject_cpu._empty_sm()
        else:
            c = crops[s][0]
            d = focus_abs.measure_subject(cut(c), c[:2], sub, box)
            sm = subject_cpu._empty_sm()
            if fulls[s] is not None:
                c = crops[s][1]
                if c[2] > c[0] and c[3] > c[1]:
                    xm = subject_cpu.source_exclusion(s, fulls[s], packed.get('camera'))
                    sm = subject_cpu.mask_features(cut(c), c[:2], fulls[s], iso, exclude=xm)
                    sms[s] = sm
        for k, col in cols.items():
            out[col] = d.get(k, '' if k == 'subj_box' else float('nan'))
        for k, col in smc.items():
            out[col] = sm[k]
        out['sources'].append(s)
        out['src_v'][s] = vers[s]
        out['ms'][s] = round((t.get(s, 0.0) + time.perf_counter() - t0 + (tg if sub is not None else 0.0)) * 1e3, 2)
    if 'parts' in sources:
        _parts(out, jpg, W, H, iso, subs, packed, sms, todo, yolo_prior, cam_mask, gray, origin)
    if context:
        out['_ctx'] = dict(gray=gray, origin=origin, subs=subs, crops=crops, fulls=fulls)
    return out


def _parts(out, jpg, W, H, iso, subs, packed, sms, todo, prior, cam_mask, gray, origin):
    """the parts stage of subject_sources (field/parts.py) into out"""
    import time
    from field import parts
    if not parts.available():
        return
    t0 = time.perf_counter()
    if 'yolo' in todo:
        y = subs.get('yolo')
        box, mask, cls = (y['box'], packed.get('yolo', ''), y.get('cls')) if y is not None else (None, '', None)
        cam, sm = packed.get('camera', cam_mask), sms.get('yolo')
    elif prior is not None:
        box, mask, cls, sm, cam = prior.get('box'), prior.get('mask') or '', prior.get('cls'), prior.get('sm'), cam_mask
        if box is not None and mask and cls is None:
            t1 = time.perf_counter()
            cls = parts.subject_class(jpg, box, W, H)
            out['_t_cls'] = (time.perf_counter() - t1) * 1e3
    else:
        return
    try:
        d = parts.frame_parts(jpg, W, H, box, cls, mask, iso, cam, body_sm=sm, gray=gray, origin=origin)
    except Exception:
        return
    out.update(d)
    out['pt_coco'] = int(cls) if cls is not None and cls >= 0 and box is not None else -1
    out['src_v']['parts'] = parts_version()
    out['ms']['parts'] = round((time.perf_counter() - t0) * 1e3, 2)


def _prev_box(path, e, is_jpg):
    """the AF box of the previous frame of the same burst (file number - 1 in the same folder,
    <= 100 ms earlier, single box), for the motion bias of the subject search; None otherwise"""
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
        if os.path.abspath(prev) in _SEEN:        # analysed just before by this process: no second read
            ep, W, H = _SEEN[os.path.abspath(prev)]
        elif is_jpg:
            ep = _ET.meta_file(prev)
            with open(prev, 'rb') as f:
                W, H, _ = tjdec.header(f.read())
        else:
            head, jpg = cr3.read_cr3(prev)
            ep = _ET.meta(os.path.basename(prev), head)
            W, H, _ = tjdec.header(jpg)

        t0, t1 = _burst._ts(ep.get('SubSecDateTimeOriginal')), _burst._ts(e.get('SubSecDateTimeOriginal'))
        if not (np.isfinite(t0) and np.isfinite(t1)) or not 0 < t1 - t0 <= 0.1:
            return None
        pb = meta.af_boxes(ep, W, H)
        return pb[0] if len(pb) == 1 else None
    except Exception:
        return None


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
