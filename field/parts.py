# SPDX-License-Identifier: GPL-3.0-or-later
"""Subject parts in Canon's priority order: eye, then head, then upper body, then body.

The camera's subject detection focuses on the eye when it finds one, else on the head, else on the upper
body, else on the whole subject. This module finds those parts on the YOLO subject of a frame (the only
source that knows the subject's class) and measures each part with the sharpness library, so the viewer
can say which part is sharp, in that order.

Detection (on the subject box grown by POSE_GROW, decoded at a DCT scale near the model input):

  person  YOLO11-pose (COCO 17 keypoints: nose, eyes, ears, shoulders, hips, ...), AGPL-3.0 like the
          detector, R52_PARTS_PERSON_MODEL (default PERSON_MODEL) in the model folder.
  animal  RTMPose-m trained on AP-10K (17 keypoints: eyes, nose, neck, tail root, shoulders, hips, ...), a
          top-down model on a square crop, R52_PARTS_ANIMAL_MODEL (default ANIMAL_MODEL). Code Apache-2.0;
          the AP-10K annotations' terms are not clear (see docs/viewer/FOCUS-MODEL.md).
  other   vehicles and unknown classes: no parts.

Parts, all in full-res pixels (PART_BOXES):

  eye     a square around each eye keypoint, side max(EYE_MIN, EYE_K x d), d the larger of the eye-to-eye
          distance and the eye-to-nose distance (x 1.6 for a person); pt_eye is the sharper of the two eyes
          (higher p), pt_eye2 the other.
          Two eye squares that overlap by more than half are one eye square over both.
  head    a square over the head keypoints (person: nose, eyes, ears; animal: eyes, nose), side
          max(HEAD_MIN, HEAD_K x their extent).
  upper   person: shoulders to hips; animal: the torso (neck, shoulders, hips, tail root); grown by
          UPPER_GROW, each side at least UPPER_MIN.
  body    the whole subject mask (the YOLO source's Subject-mode features).

Measurement: the Subject mode of the library (sharp_measure_mask_ex_u8 with occluder rejection, through
subject_cpu.mask_features) on the grey image cropped to the part's square, with the subject mask inside it.
The crop is what limits the part: the image ends at the crop edge, so subject pixels outside the part are
neither measured nor taken for an occluder ring. The library's 160 px tiles lie on 16 grids 40 px apart; a
256 px square gets a tile of at least half its area inside the crop on every grid, 192 px does not (grids
at offset 80 or 120 then miss), hence the 256 px minimums. p is cppmodel.classify_subject with the YOLO
source's Subject-mode coefficients (PARTS_COEF_PROVISIONAL: not fitted on part ratings).

Runtime: numpy, Pillow and onnxruntime only (the models run on the CPU unless R52_PARTS_PROVIDERS picks
another provider). Without onnxruntime or a model file the stage reports pt_cls with no parts.
"""
import math
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import paths, tjdec

PARTS_V = 'p1'              # bump when the models, the part geometry or the measurement change
LEVELS = ('eye', 'head', 'upper', 'body')
PERSON_MODEL = 'yolo11s-pose.onnx'
ANIMAL_MODEL = 'rtmpose-m_ap10k.onnx'
PERSON, ANIMALS = 0, tuple(range(14, 24))      # COCO class ids (field/subject.COCO)

POSE_GROW = 0.10            # pose crop: the subject box grown by this share of its size per side
POSE_LONG = 384             # YOLO-pose input, long side (px)
RTM_SIZE = (256, 256)       # RTMPose AP-10K input (w, h)
RTM_PAD = 1.25              # RTMPose crop: the box's long side x this (mmpose's padding)
PERSON_BOX_MIN = 0.4        # the pose detection kept: IoU with the subject box at least this
PERSON_CONF_MIN = 0.5       # a person pose below this confidence: the subject is taken for an animal (the
                            # detector calls birds 'person' at times; the pose model then finds a weak person)
IN_GROW = 0.10              # keypoints and parts must lie in the subject box grown by this share per side
IN_MIN = 0.5                # a part box with less than this share of its area in that grown box is dropped
KP_MIN_PERSON = 0.5         # keypoint kept when its confidence is at least this (YOLO-pose visibility)
KP_MIN_ANIMAL = 0.4         # (RTMPose SimCC peak)
EYE_MIN, EYE_K = 256, 0.6
HEAD_MIN, HEAD_K = 256, 1.5
UPPER_MIN, UPPER_GROW = 256, 0.10
MIN_TILES = 4               # part_verdict: a level counts when at least this many tiles qualified (16 grids)
PARTS_COEF_PROVISIONAL = True     # p uses the YOLO Subject-mode coefficients, not a fit on part ratings

# COCO-17 keypoints (YOLO-pose)
P_NOSE, P_LEYE, P_REYE, P_LEAR, P_REAR, P_LSHO, P_RSHO, P_LHIP, P_RHIP = 0, 1, 2, 3, 4, 5, 6, 11, 12
# AP-10K keypoints (RTMPose)
A_LEYE, A_REYE, A_NOSE, A_NECK, A_TAIL, A_LSHO, A_RSHO, A_LHIP, A_RHIP = 0, 1, 2, 3, 4, 5, 8, 11, 14

COLS = ('pt_v', 'pt_cls') + tuple(f'pt_{l}_{k}' for l in LEVELS for k in ('box', 'conf', 'p', 'n')) + \
    ('pt_eye2_box', 'pt_eye2_p', 'pt_ms')
TEXT_COLS = ('pt_v', 'pt_cls') + tuple(f'pt_{l}_box' for l in LEVELS) + ('pt_eye2_box',)

_sess = {}
_state = {}


def _model(kind):
    env = 'R52_PARTS_PERSON_MODEL' if kind == 'person' else 'R52_PARTS_ANIMAL_MODEL'
    name = os.environ.get(env) or (PERSON_MODEL if kind == 'person' else ANIMAL_MODEL)
    if os.path.isabs(name):
        p = Path(name)
    else:
        d = paths.models()
        p = (d / name) if d is not None else None
    return p if p is not None and p.is_file() else None


def model_tag():
    """'' with the default pose models, else '+p<person stem>' and/or '+a<animal stem>' of the chosen files (part
    of the parts version, so parts found with other models are found again)"""
    t = ''
    for env, dflt, c in (('R52_PARTS_PERSON_MODEL', PERSON_MODEL, 'p'), ('R52_PARTS_ANIMAL_MODEL', ANIMAL_MODEL, 'a')):
        n = Path(os.environ.get(env) or dflt).name
        if n != dflt:
            t += f'+{c}{Path(n).stem}'
    return t


def _open(ort, mp):
    """onnxruntime session on the CPU (R52_PARTS_PROVIDERS picks others: the models are small, and the
    detector's GPU provider shared by many worker processes was 15 x slower than one CPU thread each),
    R52_ORT_THREADS threads when set"""
    so = ort.SessionOptions()
    th = os.environ.get('R52_ORT_THREADS')
    if th and th.isdigit() and int(th) > 0:
        so.intra_op_num_threads = int(th)
        so.inter_op_num_threads = 1
        so.add_session_config_entry('session.intra_op.allow_spinning', '0')
    so.log_severity_level = 3
    want = [p.strip() for p in os.environ.get('R52_PARTS_PROVIDERS', '').split(',') if p.strip()]
    want = [p for p in want if p in ort.get_available_providers()]
    for plist in ([*want, 'CPUExecutionProvider'], ['CPUExecutionProvider']):
        try:
            return ort.InferenceSession(str(mp), sess_options=so, providers=plist)
        except Exception:
            pass
    return None


def session(kind):
    """onnxruntime session of the person or animal pose model, or None (onnxruntime or the file missing)"""
    if kind in _sess:
        return _sess[kind]
    s = None
    mp = _model(kind)
    if mp is None:
        _state[kind] = 'model file missing'
    else:
        try:
            import onnxruntime as ort
            s = _open(ort, mp)
            _state[kind] = '' if s is not None else 'onnxruntime could not open the model'
        except ImportError:
            _state[kind] = 'onnxruntime not installed'
    _sess[kind] = s
    return s


def available():
    """True when at least one pose model can run in this process"""
    return os.environ.get('R52_PARTS', '1') != '0' and (session('person') is not None or
                                                          session('animal') is not None)


def can_run():
    """True when the stage could run here (onnxruntime importable, a model file present), without opening a
    session: for a process that only schedules the work (the viewer's main process)"""
    import importlib.util
    return os.environ.get('R52_PARTS', '1') != '0' and importlib.util.find_spec('onnxruntime') is not None and \
        (_model('person') is not None or _model('animal') is not None)


def why_not():
    """why can_run() is False, for the page; '' when it is True"""
    import importlib.util
    if os.environ.get('R52_PARTS', '1') == '0':
        return 'turned off (R52_PARTS=0)'
    if importlib.util.find_spec('onnxruntime') is None:
        return 'no onnxruntime in this Python'
    if _model('person') is None and _model('animal') is None:
        return 'no pose model (python3 launch.py --get-models)'
    return ''


def status():
    return dict(_state)


def kind_of(cls):
    """'person', 'animal' or '' (no parts) for a COCO class id (None / unknown: '')"""
    try:
        c = int(cls)
    except (TypeError, ValueError):
        return ''
    return 'person' if c == PERSON else 'animal' if c in ANIMALS else ''


def subject_class(jpg, box, W, H):
    """COCO class id of the subject in box (the detector run again on the box grown by 15 %: the class of the
    detection that overlaps it most), or None; for frames whose stored YOLO result has no class"""
    from . import subject
    if not subject.available():
        return None
    x0, y0, x1, y1 = box
    g = 0.15 * max(x1 - x0, y1 - y0)
    R = (int(max(0, x0 - g)), int(max(0, y0 - g)), int(min(W, x1 + g)), int(min(H, y1 + g)))
    try:
        dets = subject._run_region(jpg, R, subject.DET_LONG)
    except Exception:
        return None
    best = max(dets, key=lambda d: subject._iou(d['box'], box), default=None)
    return None if best is None or subject._iou(best['box'], box) < 0.3 else int(best['cls'])


# ---------------------------------------------------------------- pose models

def _decode_rgb(jpg, R, want_long):
    """RGB of full-res region R at the largest DCT scale that keeps >= want_long px on its long side
    -> (rgb, scale, (ox, oy) full-res top-left of rgb)"""
    long_ = max(R[2] - R[0], R[3] - R[1])
    sc = 1
    for s in (8, 4, 2):
        if long_ / s >= want_long:
            sc = s
            break
    Rs = (R[0] // sc, R[1] // sc, -(-R[2] // sc), -(-R[3] // sc))
    return tjdec.decode(jpg, Rs, scale=sc, gray=False), sc, (Rs[0] * sc, Rs[1] * sc)


def _grow(box, g, W, H):
    x0, y0, x1, y1 = box
    d = g * max(x1 - x0, y1 - y0)
    return (int(max(0, x0 - d)), int(max(0, y0 - d)), int(min(W, math.ceil(x1 + d))), int(min(H, math.ceil(y1 + d))))


def person_keypoints(jpg, box, W, H):
    """COCO-17 keypoints of the person whose box best matches the subject box -> (17 x 3 array of x, y (full
    res px), confidence; the pose box's confidence) or (None, 0)"""
    from . import subject
    sess = session('person')
    if sess is None:
        return None, 0.0
    R = _grow(box, POSE_GROW, W, H)
    rgb, sc, (ox, oy) = _decode_rgb(jpg, R, POSE_LONG)
    if rgb.size == 0:
        return None, 0.0
    x, k, _ = subject._letterbox(rgb, POSE_LONG, subject._fixed(sess))
    out = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]      # (56, N): cx, cy, w, h, conf, 17 x (x, y, v)
    conf = out[4]
    keep = np.flatnonzero(conf >= 0.25)
    if not keep.size:
        return None, 0.0
    o = out[:, keep]
    f = sc / k
    bx = np.stack([o[0] - o[2] / 2, o[1] - o[3] / 2, o[0] + o[2] / 2, o[1] + o[3] / 2], 1) * f
    bx[:, [0, 2]] += ox
    bx[:, [1, 3]] += oy
    ious = np.array([subject._iou(b, box) for b in bx])
    # the subject's own person: best IoU, confidence as the tie-break
    j = int(np.argmax(ious + 0.01 * o[4]))
    if ious[j] < PERSON_BOX_MIN:
        return None, 0.0
    kp = o[5:, j].reshape(17, 3).astype(np.float64)
    kp[:, 0] = kp[:, 0] * f + ox
    kp[:, 1] = kp[:, 1] * f + oy
    return kp, float(o[4, j])


def animal_keypoints(jpg, box, W, H):
    """AP-10K keypoints of the animal in the subject box (RTMPose top-down) -> (17 x 3 array, 1.0) or (None, 0)"""
    sess = session('animal')
    if sess is None:
        return None, 0.0
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    tw, th = RTM_SIZE
    s = max(x1 - x0, (y1 - y0) * tw / th) * RTM_PAD      # crop width (full-res px), aspect tw:th
    cw, ch = s, s * th / tw
    C = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    R = (int(max(0, C[0])), int(max(0, C[1])), int(min(W, math.ceil(C[2]))), int(min(H, math.ceil(C[3]))))
    if R[2] - R[0] < 8 or R[3] - R[1] < 8:
        return None, 0.0
    rgb, sc, (ox, oy) = _decode_rgb(jpg, R, max(tw, th))
    if rgb.size == 0:
        return None, 0.0
    # place the decoded region on the crop canvas (zero padding outside the image), resize to the input
    kx = tw / cw * sc                                    # input px per decoded px
    nw, nh = max(1, round(rgb.shape[1] * kx)), max(1, round(rgb.shape[0] * kx))
    im = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR), np.float32)
    canvas = np.zeros((th, tw, 3), np.float32)
    dx, dy = round((ox - C[0]) * tw / cw), round((oy - C[1]) * th / ch)
    xa, ya = max(0, dx), max(0, dy)
    xb, yb = min(tw, dx + nw), min(th, dy + nh)
    if xb <= xa or yb <= ya:
        return None, 0.0
    mean = np.array([123.675, 116.28, 103.53], np.float32)
    std = np.array([58.395, 57.12, 57.375], np.float32)
    canvas[ya:yb, xa:xb] = (im[ya - dy:yb - dy, xa - dx:xb - dx] - mean) / std
    inp = np.ascontiguousarray(canvas.transpose(2, 0, 1)[None])
    sx, sy = sess.run(None, {sess.get_inputs()[0].name: inp})
    sx, sy = sx[0], sy[0]                                # (17, 2 * tw), (17, 2 * th): SimCC split ratio 2
    ix, iy = sx.argmax(1), sy.argmax(1)
    v = np.minimum(sx.max(1), sy.max(1))
    kp = np.stack([C[0] + (ix / 2.0) * cw / tw, C[1] + (iy / 2.0) * ch / th, v], 1).astype(np.float64)
    return kp, 1.0


# ---------------------------------------------------------------- part boxes

def _square(cx, cy, side, W, H):
    """square of side px centred on (cx, cy), shifted inside the image where it fits, clipped otherwise"""
    s = int(round(side))
    x0 = int(round(cx - s / 2))
    y0 = int(round(cy - s / 2))
    x0 = min(max(0, x0), max(0, W - s))
    y0 = min(max(0, y0), max(0, H - s))
    return (x0, y0, min(W, x0 + s), min(H, y0 + s))


def _rect(pts, grow, mn, W, H):
    x0, y0 = pts[:, 0].min(), pts[:, 1].min()
    x1, y1 = pts[:, 0].max(), pts[:, 1].max()
    g = grow * max(x1 - x0, y1 - y0)
    x0, y0, x1, y1 = x0 - g, y0 - g, x1 + g, y1 + g
    if x1 - x0 < mn:
        c = (x0 + x1) / 2
        x0, x1 = c - mn / 2, c + mn / 2
    if y1 - y0 < mn:
        c = (y0 + y1) / 2
        y0, y1 = c - mn / 2, c + mn / 2
    return (int(max(0, round(x0))), int(max(0, round(y0))), int(min(W, round(x1))), int(min(H, round(y1))))


def _iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def _inside(b, G):
    """share of box b's area inside box G"""
    a = (b[2] - b[0]) * (b[3] - b[1])
    ix = max(0, min(b[2], G[2]) - max(b[0], G[0])) * max(0, min(b[3], G[3]) - max(b[1], G[1]))
    return ix / a if a > 0 else 0.0


def part_boxes(kp, kind, W, H, sub_box=None):
    """{level: (box, conf)} and a list of eye (box, conf) from keypoints (full-res px); body is not included.
    sub_box: keypoints outside the subject box grown by IN_GROW are ignored, head and upper boxes are clipped
    to that grown box, and a part with less than IN_MIN of its area inside it is dropped (a part larger than
    a small subject says nothing the body does not)."""
    out, eyes = {}, []
    if kp is None:
        return out, eyes
    kmin = KP_MIN_PERSON if kind == 'person' else KP_MIN_ANIMAL
    ok = kp[:, 2] >= kmin
    G = None
    if sub_box is not None:
        G = _grow(sub_box, IN_GROW, W, H)
        ok &= (kp[:, 0] >= G[0]) & (kp[:, 0] <= G[2]) & (kp[:, 1] >= G[1]) & (kp[:, 1] <= G[3])
    if kind == 'person':
        ie, ihead = (P_LEYE, P_REYE), (P_NOSE, P_LEYE, P_REYE, P_LEAR, P_REAR)
        iupper, ref = (P_LSHO, P_RSHO, P_LHIP, P_RHIP), P_NOSE
    else:
        ie, ihead = (A_LEYE, A_REYE), (A_LEYE, A_REYE, A_NOSE)
        iupper, ref = (A_NECK, A_LSHO, A_RSHO, A_LHIP, A_RHIP, A_TAIL), A_NOSE
    ve = [i for i in ie if ok[i]]
    # eye scale: eye-to-eye distance (person, both eyes), else eye-to-nose (x 1.6 for a person, whose
    # eye-nose distance is about 0.6 of the eye distance)
    d = 0.0
    if len(ve) == 2:
        d = float(np.hypot(*(kp[ie[0], :2] - kp[ie[1], :2])))
    if ok[ref] and ve:
        dn = max(float(np.hypot(*(kp[i, :2] - kp[ref, :2]))) for i in ve)
        d = max(d, dn * (1.6 if kind == 'person' else 1.0))
    side = max(EYE_MIN, EYE_K * d)
    for i in ve:
        eyes.append((_square(kp[i, 0], kp[i, 1], side, W, H), float(kp[i, 2])))
    if len(eyes) == 2 and _iou(eyes[0][0], eyes[1][0]) > 0.5:
        c = (kp[ie[0], :2] + kp[ie[1], :2]) / 2
        eyes = [(_square(c[0], c[1], side + abs(kp[ie[0], 0] - kp[ie[1], 0]), W, H),
                 max(eyes[0][1], eyes[1][1]))]
    vh = [i for i in ihead if ok[i]]
    if len(vh) >= 2:
        p = kp[vh, :2]
        ext = max(float(np.ptp(p[:, 0])), float(np.ptp(p[:, 1])), d)
        c = (p.min(0) + p.max(0)) / 2
        out['head'] = (_square(c[0], c[1], max(HEAD_MIN, HEAD_K * ext), W, H), float(kp[vh, 2].mean()))
    vu = [i for i in iupper if ok[i]]
    if len(vu) >= 2:
        p = kp[vu, :2]
        if kind == 'person' and not any(ok[i] for i in (P_LHIP, P_RHIP)):
            # no hip: extend below the shoulders by the shoulder width (a chest-up crop or a sitting person)
            w = float(np.ptp(p[:, 0]))
            p = np.vstack([p, p + [0, w]])
        out['upper'] = (_rect(p, UPPER_GROW, UPPER_MIN, W, H), float(kp[vu, 2].mean()))
    if G is not None:
        eyes = [(b, c) for b, c in eyes if _inside(b, G) >= IN_MIN]
        for l in list(out):
            b, c = out[l]
            if _inside(b, G) < IN_MIN:
                del out[l]
                continue
            b = (max(b[0], G[0]), max(b[1], G[1]), min(b[2], G[2]), min(b[3], G[3]))
            out[l] = (b, c) if min(b[2] - b[0], b[3] - b[1]) >= UPPER_MIN else None
            if out[l] is None:
                del out[l]
    return out, eyes


# ---------------------------------------------------------------- measurement

def empty(cls_kind='', computed=True):
    """the pt_* columns of a frame without parts (computed=False: the stage did not run, pt_v '')"""
    d = {c: (math.nan if c not in TEXT_COLS else '') for c in COLS}
    for l in LEVELS:
        d[f'pt_{l}_n'] = 0
    d['pt_v'] = PARTS_V if computed else ''
    d['pt_cls'] = cls_kind
    d['pt_ms'] = math.nan
    return d


def _box_s(b):
    return '' if b is None else f'{int(b[0])},{int(b[1])},{int(b[2])},{int(b[3])}'


def _p(sm):
    """(p, qualifying tiles) of mask_features' output, with the YOLO Subject-mode coefficients"""
    from . import cppmodel
    r = {'fa_s_conf': 1.0, 'subj_box': 'x'}
    r.update({'fa_' + k: v for k, v in sm.items()})
    n = int(sm.get('sm_tiles_meas') or 0) - int(sm.get('sm_tiles_rej') or 0)
    p, band = cppmodel.classify_subject(r, 'yolo')
    return (p if band not in ('noedge', 'nodata', 'nosubject') else math.nan), max(0, n)


def measure_part(gray, origin, part, mask_full, iso, exclude=None):
    """(p, tiles, sm features) of the subject mask inside part (full-res box) on the grey crop gray whose
    top-left is origin; the crop is cut to the part, so the library sees nothing outside it"""
    from . import subject_cpu
    x0, y0 = max(part[0], origin[0]), max(part[1], origin[1])
    x1, y1 = min(part[2], origin[0] + gray.shape[1]), min(part[3], origin[1] + gray.shape[0])
    if x1 - x0 < 32 or y1 - y0 < 32:
        return math.nan, 0, None
    g = gray[y0 - origin[1]:y1 - origin[1], x0 - origin[0]:x1 - origin[0]]
    sm = subject_cpu.mask_features(g, (x0, y0), mask_full, iso, exclude=exclude)
    p, n = _p(sm)
    return p, n, sm


def frame_parts(jpg, W, H, sub_box, cls, mask_packed, iso=math.nan, cam_packed=None, body_sm=None,
                gray=None, origin=None, keypoints=False):
    """pt_* columns of one frame's YOLO subject: sub_box (x0, y0, x1, y1 full-res), cls (COCO class id, None
    when unknown: no parts), mask_packed (subject_cpu.pack_mask string of the YOLO mask), cam_packed (the
    Camera mask, the occluder-exclusion reference as for the YOLO source), body_sm (the YOLO source's
    Subject-mode features when already measured: the body level reuses them), gray / origin (a grey
    full-res crop to reuse when it covers a part). keypoints: also '_kp' (the raw keypoints) for scripts."""
    from . import subject_cpu
    t0 = time.perf_counter()
    kind = kind_of(cls)
    if sub_box is None or not mask_packed:
        return empty(kind)
    out = empty(kind)
    mf = subject_cpu.unpack_mask(mask_packed)
    xm = subject_cpu.source_exclusion('yolo', mf, cam_packed)
    kp = None
    if kind == 'person':
        kp, pc = person_keypoints(jpg, tuple(sub_box), W, H)
        if pc < PERSON_CONF_MIN and session('animal') is not None:
            kind, kp = 'animal', None
            out['pt_cls'] = kind
    if kind == 'animal':
        kp, _ = animal_keypoints(jpg, tuple(sub_box), W, H)
    t1 = time.perf_counter()
    parts, eyes = part_boxes(kp, kind, W, H, sub_box) if kind else ({}, [])
    # one grey decode over every part square (or reuse the caller's crop when it covers them)
    need = [b for b, _ in eyes] + [b for b, _ in parts.values()]
    if need:
        U = (min(b[0] for b in need), min(b[1] for b in need), max(b[2] for b in need), max(b[3] for b in need))
        if gray is None or not (U[0] >= origin[0] and U[1] >= origin[1] and U[2] <= origin[0] + gray.shape[1]
                                and U[3] <= origin[1] + gray.shape[0]):
            gray, origin = tjdec.decode_gray(jpg, U), U[:2]
    ev = []
    for b, c in eyes:
        p, n, _ = measure_part(gray, origin, b, mf, iso, xm)
        ev.append((b, c, p, n))
    if ev:
        # the sharper eye first (NaN p last), then the more tiles
        ev.sort(key=lambda e: (-(e[2] if math.isfinite(e[2]) else -1.0), -e[3]))
        b, c, p, n = ev[0]
        out.update(pt_eye_box=_box_s(b), pt_eye_conf=c, pt_eye_p=p, pt_eye_n=n)
        if len(ev) > 1:
            out.update(pt_eye2_box=_box_s(ev[1][0]), pt_eye2_p=ev[1][2])
    for l in ('head', 'upper'):
        if l in parts:
            b, c = parts[l]
            p, n, _ = measure_part(gray, origin, b, mf, iso, xm)
            out.update({f'pt_{l}_box': _box_s(b), f'pt_{l}_conf': c, f'pt_{l}_p': p, f'pt_{l}_n': n})
    if kind:
        if body_sm is None:
            R = subject_cpu.sm_region(mf, W, H)
            if gray is not None and R[0] >= origin[0] and R[1] >= origin[1] and \
                    R[2] <= origin[0] + gray.shape[1] and R[3] <= origin[1] + gray.shape[0]:
                g = gray[R[1] - origin[1]:R[3] - origin[1], R[0] - origin[0]:R[2] - origin[0]]
            else:
                g = tjdec.decode_gray(jpg, R)
            body_sm = subject_cpu.mask_features(g, R[:2], mf, iso, exclude=xm)
        p, n = _p(body_sm)
        out.update(pt_body_box=_box_s(sub_box), pt_body_conf=1.0, pt_body_p=p, pt_body_n=n)
    t2 = time.perf_counter()
    out['pt_ms'] = round((t2 - t0) * 1e3, 2)
    out['_t_pose'], out['_t_meas'] = round((t1 - t0) * 1e3, 2), round((t2 - t1) * 1e3, 2)   # for scripts
    if keypoints:
        out['_kp'] = kp
    return out


# ---------------------------------------------------------------- verdict

def _num(r, k):
    try:
        v = float(r.get(k))
    except (TypeError, ValueError):
        return math.nan
    return v


def part_verdict(row):
    """(level, p, band) of a frame row's parts in priority order: the first of eye, head, upper, body that
    was measured with at least MIN_TILES qualifying tiles, its p, and cppmodel.subject_band(p).
    ('', nan, 'nodata') when the parts were not computed (pt_v missing); ('', nan, 'noparts') when they
    were but no level qualified (no subject, a vehicle, or too few tiles)."""
    from . import cppmodel
    v = row.get('pt_v')
    if not isinstance(v, str) or not v:        # the viewer fills missing columns with NaN
        return '', math.nan, 'nodata'
    for l in LEVELS:
        p, n = _num(row, f'pt_{l}_p'), _num(row, f'pt_{l}_n')
        b = row.get(f'pt_{l}_box')
        if isinstance(b, str) and b and math.isfinite(p) and n >= MIN_TILES:
            return l, p, cppmodel.subject_band(p)
    return '', math.nan, 'noparts'
