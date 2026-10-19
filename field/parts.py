# SPDX-License-Identifier: GPL-3.0-or-later
"""Part Stage (feeds the Subject ROI: eye, then head): a second detection on the tracked subject, eye then head then body, like the Canon cameras.

Stage 1 is the detector and tracker: a box and a mask of the subject (field/subject.py, field/track.py). Stage 2 crops
that box from the full-size JPEG, routes the crop by the subject's COCO class to a part model and returns where the
eye, the head and the upper body are, in full-resolution image px:

  person (class 0)     RTMPose-m (17 COCO keypoints, 256 x 192, top-down, SimCC) on the subject box; YuNet on the head crop
                       sharpens the eye points when the face is frontal enough (else the pose's own eye points stand)
  mammal (classes 15-23: cat, dog, horse, sheep, cow, elephant, bear, zebra, giraffe)
                       RTMPose-m trained on AP-10K (17 animal keypoints, 256 x 256)
  bird (class 14)     eye-pose-v0 (YOLO11n-pose trained on CUB-200-2011, 6 keypoints: beak, left / right eye, head top and
                       two shoulders; 320 px input) on the subject box widened by BIRD_PAD; without that model file the
                       classical Bird Eye detector of sharplib (sharp_eye_detect, a fast radial symmetry transform) on the
                       subject crop, the head a box around the eye scaled by the subject's size (_bird_classic)

The models run through onnxruntime on the CPU, preprocessing and decoding are numpy and Pillow, and the calls are
serialised by one lock (the measuring threads share the sessions). Everything is optional: without onnxruntime, or
without the model files in the models folder (launch.py --get-part-models), run() returns None and the callers behave as
before. The Subject ROI (field/roi.py) always runs the Part Stage when its models exist; the old Detailed switch
(ENABLED, kept in config.json) no longer gates it. version() goes into the stamp of a stored selection so that a changed
model file measures it again.

Mappings follow the brief of the part-stage job: eye = the person's COCO keypoints 1 / 2 (the one with the higher
confidence), the animal's AP-10K keypoints 0 / 1; head = the box of the head keypoints, padded; body = shoulders and hips
(person), neck, shoulders and hips (animal), the mask's bounding box (bird); the bird's eye is the more confident of the
model's two eye keypoints, its head the box of beak, eyes and head top. The box sizes (EYE_IPD and the pads below) are
this prototype's choices, not measured constants.
"""

import os
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

from field import paths, tjdec

PV = 'pt3'  # version of the part stage's logic (the mappings, the sizes, the thresholds below); the model files are added by version()
ENABLED = False  # the old Detailed subject switch (af_viewer sets it from config.json); vestigial: the Subject ROI always runs the Part Stage
PERSON = (0,)  # COCO class ids routed to each model
BIRD = (14,)
MAMMAL = tuple(range(15, 24))
FILES = dict(
    person='rtmpose-m_body7_256x192.onnx',
    mammal='rtmpose-m_ap10k_256x256.onnx',
    face='yunet_2023mar.onnx',
    bird='bird_eye_pose_v0_320.onnx',
)  # model files in the models folder (paths.models()); launch.py --get-part-models downloads them (the bird model is exported by tools/export_bird_eye.py)
POSE_PAD = 1.25  # RTMPose's box padding (the model's training preprocessing: TopDownGetBboxCenterScale padding 1.25)
OVERSAMPLE = 1.5  # the JPEG is decoded at the largest DCT scale that keeps the crop this many times the network input
EYE_CONF = 0.5  # an eye keypoint counts from this SimCC confidence (the lower of its two axes' peak values)
HEAD_CONF = 0.4  # the head keypoints (nose, eyes, ears; neck for animals) count from this confidence
BODY_CONF = 0.3  # the shoulder / hip keypoints count from this confidence
EYE_IPD = (0.5, 0.4)  # eye box side as a share of the inter-ocular distance: person, mammal
EYE_MIN = 24.0  # smallest eye box side, full-res px (the camera's own eye box is 28 px and up on a 8192 px frame)
ZONE_IPD = 1.0  # the Parts zone around an eye (eye, lids, brow): this share of the inter-ocular distance ...
ZONE_MIN = 48.0  # ... and at least this many px (the measurement needs 32 px and some texture)
FACE_SCORE = 0.6  # YuNet face score from which its landmarks refine the pose's eye points
FACE_SIDE = 640  # YuNet's fixed input side (px)
BIRD_SIZE = 320  # the bird model's square input side (px); the human taps put 320 ahead of 640 (79 % vs 61 % within one eye-box unit)
BIRD_PAD = 1.10  # the bird crop is the subject box widened to this multiple of its sides (the model was run so in the bake-off)
BIRD_GREY = 114  # letterbox fill (the Ultralytics default)
BIRD_DET = 0.25  # lowest bird detection confidence of the model that is used at all
BIRD_EYE_CONF = (
    0.9  # a bird eye keypoint counts from this confidence: on the user's taps (birdeye1, 146 tapped frames) 6 eyes fell
)
# below it and 5 of them were misses, and it turns away 4 of the 5 frames marked 'no eye' (eyes the model invents at 0.77-0.86)
BIRD_EYE_U = (
    0.058  # eye box side as a share of the subject's long side (the unit of the bake-off scoring); at least EYE_MIN
)
BIRD_ZONE_U = 2.0  # the Parts zone around the bird's eye: this many eye boxes (at least ZONE_MIN)
BIRD_HEAD_PAD = 0.25  # the bird head box pad around its keypoints' box, as a share of each side
BIRD_HEAD_MIN = 0.15  # smallest head box side as a share of the subject's long side
BIRD_LONG = 384  # the bird crop's long side for the eye detector (px; 192-384 and radii 3-24 plateau at about the same hit rate, see notes)
BIRD_R = (5.0, 20.0)  # the eye detector's radius range at that size (px)
BIRD_SCORE = 400.0  # lowest eye detector peak score kept: the top 75 % of peaks hit more often (66 % vs 56 % within one camera eye box)
BIRD_HEAD = 0.34  # bird head box side as a share of the subject's long side

_lock = threading.Lock()  # one model call at a time
_sess = {}  # model key -> onnxruntime session, or None when it could not be opened
_open_lock = threading.Lock()


def _file(key):
    p = Path(paths.models()) / FILES[key]
    return p if p.is_file() else None


def installed():
    """-> the model keys (FILES) whose file is in the models folder"""
    return [k for k in FILES if _file(k) is not None]


def available():
    """-> True when onnxruntime imports and the person, the mammal or the bird model is installed (the bird path falls
    back to the sharplib eye detector without its model, but a part stage with no network at all is not worth the switch)"""
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return any(k in installed() for k in ('person', 'mammal', 'bird'))


def version():
    """the stamp of the part stage for a stored selection: 'off' when it cannot run (available), else PV and the installed model files
    (name and size, so that a replaced model measures a selection again). The Subject ROI always runs it (the Detailed switch ENABLED no
    longer gates it)"""
    if not available():
        return 'off'
    bits = []
    for k in FILES:
        f = _file(k)
        bits.append(f'{k[0]}{f.stat().st_size >> 10}' if f else f'{k[0]}-')
    return PV + '.' + ''.join(bits)


def _session(key):
    """the onnxruntime CPU session of model key, opened on first use; None when missing or it fails to open"""
    if key in _sess:
        return _sess[key]
    with _open_lock:
        if key in _sess:
            return _sess[key]
        s = None
        f = _file(key)
        if f is not None:
            try:
                import onnxruntime as ort

                from field import subject

                so = ort.SessionOptions()
                so.intra_op_num_threads = max(1, min(4, subject.default_ort_threads()))
                so.inter_op_num_threads = 1
                so.add_session_config_entry('session.intra_op.allow_spinning', '0')
                so.log_severity_level = 3
                s = ort.InferenceSession(str(f), sess_options=so, providers=['CPUExecutionProvider'])
            except Exception:
                s = None
        _sess[key] = s
        return s


def _crop(jpg, W, H, cx, cy, bw, bh, ow, oh, gray=False):
    """the box (centre cx, cy, size bw x bh, full-res px, any part of it may lie outside the image: black there) of the
    full-size JPEG as an oh x ow uint8 array (RGB, or grey), decoded at the largest DCT scale that keeps OVERSAMPLE x
    the output width, then resized with antialiasing -> (array, (x0, y0, sx, sy)) with full-res x = x0 + u sx for an output
    px coordinate u (the same for y), or None when the box misses the image"""
    x0, y0 = cx - bw / 2, cy - bh / 2
    ix0, iy0, ix1, iy1 = max(0.0, x0), max(0.0, y0), min(float(W), x0 + bw), min(float(H), y0 + bh)
    if ix1 - ix0 < 2 or iy1 - iy0 < 2:
        return None
    sc = 1
    for s in (8, 4, 2):
        if bw / s >= OVERSAMPLE * ow:
            sc = s
            break
    Rs = (int(ix0 // sc), int(iy0 // sc), -(-int(np.ceil(ix1)) // sc), -(-int(np.ceil(iy1)) // sc))
    dec = tjdec.decode(jpg, Rs, scale=sc, gray=gray)
    if dec.size == 0:
        return None
    l, t = x0 / sc - Rs[0], y0 / sc - Rs[1]
    r, b = l + bw / sc, t + bh / sc
    pl, pt = max(0, int(np.ceil(-l))), max(0, int(np.ceil(-t)))
    pr, pb = max(0, int(np.ceil(r - dec.shape[1]))), max(0, int(np.ceil(b - dec.shape[0])))
    if pl or pt or pr or pb:
        dec = np.pad(dec, ((pt, pb), (pl, pr)) + ((0, 0),) * (dec.ndim - 2))
    im = Image.fromarray(dec).resize((ow, oh), Image.BILINEAR, box=(l + pl, t + pt, r + pl, b + pt))
    return np.asarray(im), (x0, y0, bw / ow, bh / oh)


def _pose_box(box, aspect):
    """-> (cx, cy, w, h) of the pose network's crop: box padded by POSE_PAD and widened to aspect (width / height)"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w, h = box[2] - box[0], box[3] - box[1]
    if w > aspect * h:
        h = w / aspect
    else:
        w = h * aspect
    return cx, cy, w * POSE_PAD, h * POSE_PAD


MEAN = np.array([123.675, 116.28, 103.53], np.float32)
STD = np.array([58.395, 57.12, 57.375], np.float32)


def pose(key, jpg, W, H, box, size):
    """one top-down pose estimate of the subject in box with the model key (RTMPose SimCC: the argmax of the two 1-D
    heatmaps, halved because the simcc split ratio is 2; the confidence of a keypoint is the lower peak of its two axes).
    size: the network input (width, height). -> (kps, conf) with kps (K, 2) full-res px and conf (K,), or None"""
    s = _session(key)
    if s is None:
        return None
    cx, cy, bw, bh = _pose_box(box, size[0] / size[1])
    got = _crop(jpg, W, H, cx, cy, bw, bh, size[0], size[1])
    if got is None:
        return None
    img, (x0, y0, sx, sy) = got
    x = ((img.astype(np.float32) - MEAN) / STD).transpose(2, 0, 1)[None]
    with _lock:
        ox, oy = s.run(None, {s.get_inputs()[0].name: x})
    ox, oy = ox[0], oy[0]
    u = ox.argmax(1) / 2.0
    v = oy.argmax(1) / 2.0
    conf = np.minimum(ox.max(1), oy.max(1))
    return np.stack([x0 + (u + 0.5) * sx, y0 + (v + 0.5) * sy], 1), conf


def faces(jpg, W, H, region):
    """YuNet faces in the full-res square region (x0, y0, x1, y1), letterboxed into the model's FACE_SIDE square input.
    -> list of dict(score, box (x0, y0, x1, y1), pts (5, 2): right eye, left eye (image sides), nose, mouth corners),
    full-res px, best score first; [] when the model is missing"""
    s = _session('face')
    if s is None:
        return []
    side = max(region[2] - region[0], region[3] - region[1])
    got = _crop(jpg, W, H, (region[0] + region[2]) / 2, (region[1] + region[3]) / 2, side, side, FACE_SIDE, FACE_SIDE)
    if got is None:
        return []
    img, (x0, y0, sx, sy) = got
    x = img[..., ::-1].astype(np.float32).transpose(2, 0, 1)[None]  # BGR, 0-255
    with _lock:
        out = s.run(None, {s.get_inputs()[0].name: np.ascontiguousarray(x)})
    names = [o.name for o in s.get_outputs()]
    o = dict(zip(names, out))
    res = []
    for st in (8, 16, 32):
        n = FACE_SIDE // st
        cls, obj = o[f'cls_{st}'][0, :, 0], o[f'obj_{st}'][0, :, 0]
        sc = np.sqrt(np.clip(cls, 0, 1) * np.clip(obj, 0, 1))
        idx = np.nonzero(sc >= 0.3)[0]
        if idx.size == 0:
            continue
        sc = sc[idx]
        gx, gy = (idx % n).astype(np.float32), (idx // n).astype(np.float32)
        bb, kp = o[f'bbox_{st}'][0][idx], o[f'kps_{st}'][0][idx]
        cxy = np.stack([(bb[:, 0] + gx) * st, (bb[:, 1] + gy) * st], 1)
        wh = np.exp(bb[:, 2:4]) * st
        for j in range(idx.size):
            p = np.stack([(kp[j, 0::2] + gx[j]) * st, (kp[j, 1::2] + gy[j]) * st], 1)
            res.append((float(sc[j]), cxy[j] - wh[j] / 2, cxy[j] + wh[j] / 2, p))
    res.sort(key=lambda r: -r[0])
    keep = []
    for sc, a, b, p in res:  # non-maximum suppression, IoU 0.45
        if all(_iou4(a, b, k[1], k[2]) < 0.45 for k in keep):
            keep.append((sc, a, b, p))
    return [
        dict(
            score=sc,
            box=(x0 + a[0] * sx, y0 + a[1] * sy, x0 + b[0] * sx, y0 + b[1] * sy),
            pts=np.stack([x0 + p[:, 0] * sx, y0 + p[:, 1] * sy], 1),
        )
        for sc, a, b, p in keep
    ]


def _iou4(a0, a1, b0, b1):
    iw, ih = min(a1[0], b1[0]) - max(a0[0], b0[0]), min(a1[1], b1[1]) - max(a0[1], b0[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a1[0] - a0[0]) * (a1[1] - a0[1]) + (b1[0] - b0[0]) * (b1[1] - b0[1]) - i)


def _clip(b, W, H):
    return [int(round(max(0, b[0]))), int(round(max(0, b[1]))), int(round(min(W, b[2]))), int(round(min(H, b[3])))]


def _sq(cx, cy, side):
    return (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)


def _bbox(pts, pad_x=0.0, pad_y=0.0):
    x0, y0 = pts.min(0)
    x1, y1 = pts.max(0)
    w, h = x1 - x0, y1 - y0
    return (x0 - pad_x * w, y0 - pad_y * h, x1 + pad_x * w, y1 + pad_y * h)


def _eye_part(pt, ipd, k, conf, W, H, src, other=None):
    """the eye part for point pt (x, y): box of side max(EYE_MIN, k x ipd), measurement zone of side max(ZONE_MIN,
    ZONE_IPD x ipd), the confidence and the other eye's point when known"""
    side = max(EYE_MIN, k * ipd)
    zone = max(ZONE_MIN, ZONE_IPD * ipd)
    return dict(
        pt=[float(pt[0]), float(pt[1])],
        box=_clip(_sq(pt[0], pt[1], side), W, H),
        zone=_clip(_sq(pt[0], pt[1], zone), W, H),
        conf=float(conf),
        ipd=float(ipd),
        other=None if other is None else [float(other[0]), float(other[1])],
        src=src,
    )


def _person(jpg, W, H, box, anchor, use_face=True):
    """parts of a person: pose on the box, YuNet on the head crop (use_face)"""
    got = pose('person', jpg, W, H, box, (192, 256))
    if got is None:
        return None
    kp, cf = got
    out = dict(
        src='rtmpose-body7',
        eye=None,
        head=None,
        body=None,
        kps=np.round(kp, 1).tolist(),
        kconf=np.round(cf, 3).tolist(),
    )
    hk = [i for i in range(5) if cf[i] >= HEAD_CONF]
    body = [i for i in (5, 6, 11, 12) if cf[i] >= BODY_CONF]
    if len(body) >= 2:
        out['body'] = dict(
            box=_clip(_bbox(kp[body], 0.1, 0.1), W, H), conf=float(np.mean(cf[body])), src='rtmpose-body7'
        )
    head = None
    if hk:
        hp = kp[hk]
        ears = [i for i in (3, 4) if cf[i] >= HEAD_CONF]
        eyes = [i for i in (1, 2) if cf[i] >= EYE_CONF]
        ipd = float(np.hypot(*(kp[1] - kp[2]))) if len(eyes) == 2 else None
        if len(ears) == 2:
            hw = float(np.hypot(*(kp[3] - kp[4]))) * 1.25
        elif ipd:
            hw = ipd * 2.3
        else:
            x0, y0, x1, y1 = _bbox(hp)
            hw = max(x1 - x0, y1 - y0) * 2.2
        hw = max(hw, 8.0)
        ec = hp[[i for i in hk if i in (0, 1, 2)]].mean(0) if any(i in (0, 1, 2) for i in hk) else hp.mean(0)
        hh = hw * 1.4
        top = ec[1] - 0.45 * hh
        head = (ec[0] - hw / 2, top, ec[0] + hw / 2, top + hh)
        out['head'] = dict(box=_clip(head, W, H), conf=float(np.mean(cf[hk])), src='rtmpose-body7')
    # eyes
    pts = {i: kp[i].copy() for i in (1, 2) if cf[i] >= EYE_CONF}
    face = None
    if use_face and head is not None and _file('face') is not None:
        hs = max(head[2] - head[0], head[3] - head[1]) * 1.3
        c = ((head[0] + head[2]) / 2, (head[1] + head[3]) / 2)
        fs = faces(jpg, W, H, _sq(c[0], c[1], hs))
        nose = kp[0]
        fs = [
            f
            for f in fs
            if f['score'] >= FACE_SCORE
            and f['box'][0] <= nose[0] <= f['box'][2]
            and f['box'][1] <= nose[1] <= f['box'][3]
        ]
        if fs:
            face = fs[0]
    if face is not None:
        le, re = face['pts'][1], face['pts'][0]  # YuNet: right eye (image left) first
        lms = [face['pts'][0], face['pts'][1]]
        for i in list(pts):
            d = [float(np.hypot(*(pts[i] - q))) for q in lms]
            pts[i] = lms[int(np.argmin(d))].copy()
        if not pts:  # the pose lost both eyes: the face's landmarks stand, at the face's score
            pts = {1: lms[1].copy(), 2: lms[0].copy()}
            cf = cf.copy()
            cf[1] = cf[2] = face['score'] * 0.9
        out['face'] = dict(box=_clip(face['box'], W, H), score=face['score'])
    if pts:
        if len(pts) == 2:
            ipd = float(np.hypot(*(pts[1] - pts[2])))
        elif face is not None:
            ipd = 0.42 * (face['box'][2] - face['box'][0])
        elif out['head'] is not None:
            ipd = 0.30 * (out['head']['box'][2] - out['head']['box'][0])
        else:
            ipd = 0.1 * (box[2] - box[0])
        order = sorted(pts, key=lambda i: -cf[i])
        pick = order[0]
        if anchor is not None and len(pts) == 2:
            ac = ((anchor[0] + anchor[2]) / 2, (anchor[1] + anchor[3]) / 2)
            pick = min(pts, key=lambda i: float(np.hypot(pts[i][0] - ac[0], pts[i][1] - ac[1])))
        oth = [pts[i] for i in pts if i != pick]
        out['eye'] = _eye_part(
            pts[pick],
            ipd,
            EYE_IPD[0],
            cf[pick],
            W,
            H,
            'rtmpose-body7+yunet' if face is not None else 'rtmpose-body7',
            oth[0] if oth else None,
        )
        out['eyes'] = [[float(pts[i][0]), float(pts[i][1]), float(cf[i])] for i in sorted(pts)]
    return out


def _mammal(jpg, W, H, box, anchor):
    """parts of a mammal: AP-10K keypoints 0 left eye, 1 right eye, 2 nose, 3 neck, 5 / 8 shoulders, 11 / 14 hips"""
    got = pose('mammal', jpg, W, H, box, (256, 256))
    if got is None:
        return None
    kp, cf = got
    out = dict(
        src='rtmpose-ap10k',
        eye=None,
        head=None,
        body=None,
        kps=np.round(kp, 1).tolist(),
        kconf=np.round(cf, 3).tolist(),
    )
    hk = [i for i in (0, 1, 2, 3) if cf[i] >= HEAD_CONF]
    if len(hk) >= 2:
        out['head'] = dict(box=_clip(_bbox(kp[hk], 0.25, 0.25), W, H), conf=float(np.mean(cf[hk])), src='rtmpose-ap10k')
    bk = [i for i in (3, 5, 8, 11, 14) if cf[i] >= BODY_CONF]
    if len(bk) >= 3:
        out['body'] = dict(box=_clip(_bbox(kp[bk], 0.1, 0.1), W, H), conf=float(np.mean(cf[bk])), src='rtmpose-ap10k')
    pts = {i: kp[i].copy() for i in (0, 1) if cf[i] >= EYE_CONF}
    if pts:
        if len(pts) == 2:
            ipd = float(np.hypot(*(pts[0] - pts[1])))
        elif out['head'] is not None:
            ipd = 0.35 * (out['head']['box'][2] - out['head']['box'][0])
        else:
            ipd = 0.1 * (box[2] - box[0])
        pick = max(pts, key=lambda i: cf[i])
        if anchor is not None and len(pts) == 2:
            ac = ((anchor[0] + anchor[2]) / 2, (anchor[1] + anchor[3]) / 2)
            pick = min(pts, key=lambda i: float(np.hypot(pts[i][0] - ac[0], pts[i][1] - ac[1])))
        oth = [pts[i] for i in pts if i != pick]
        out['eye'] = _eye_part(pts[pick], ipd, EYE_IPD[1], cf[pick], W, H, 'rtmpose-ap10k', oth[0] if oth else None)
        out['eyes'] = [[float(pts[i][0]), float(pts[i][1]), float(cf[i])] for i in sorted(pts)]
    return out


def _bird_classic(jpg, W, H, box, mask=None):
    """parts of a bird (no model file): the Bird Eye detector (sharplib) on the grey subject crop resized to BIRD_LONG px on its long
    side. mask: the subject's boolean mask over box (any resolution), or None; with it the pixels outside the mask are
    flattened to the mask's mean grey so that the detector votes on the bird only. The head box is a BIRD_HEAD share
    of the subject's long side around the eye; the body is the mask's bounding box, or the box."""
    from field import cppbox

    x0, y0, x1, y1 = box
    L = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    ow, oh = max(8, int(round((x1 - x0) / L * BIRD_LONG))), max(8, int(round((y1 - y0) / L * BIRD_LONG)))
    got = _crop(jpg, W, H, cx, cy, x1 - x0, y1 - y0, ow, oh, gray=True)
    if got is None:
        return None
    g, (gx0, gy0, sx, sy) = got
    g = np.ascontiguousarray(g)
    body = _clip(box, W, H)
    if mask is not None and mask.size:
        m = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).resize((ow, oh), Image.BILINEAR)) > 127
        if m.sum() > 64:
            ys, xs = np.nonzero(m)
            mb = (gx0 + xs.min() * sx, gy0 + ys.min() * sy, gx0 + (xs.max() + 1) * sx, gy0 + (ys.max() + 1) * sy)
            body = _clip(mb, W, H)
            g = np.where(m, g, np.uint8(g[m].mean())).astype(np.uint8)
    out = dict(
        src='sharplib-eye',
        eye=None,
        head=None,
        body=dict(box=body, conf=1.0, src='mask' if mask is not None else 'box'),
    )
    try:
        with _lock:
            r = cppbox.eye_detect(g, BIRD_R[0], BIRD_R[1])
    except Exception as e:
        out['why'] = f'{type(e).__name__}: {e}'
        return out
    if r.score < BIRD_SCORE:
        return out
    ex, ey = gx0 + (r.x + 0.5) * sx, gy0 + (r.y + 0.5) * sy
    rad = r.radius * sx
    hs = BIRD_HEAD * L
    out['eye'] = dict(
        pt=[float(ex), float(ey)],
        box=_clip(_sq(ex, ey, max(EYE_MIN, 2.6 * rad)), W, H),
        zone=_clip(_sq(ex, ey, max(ZONE_MIN, 5.0 * rad)), W, H),
        conf=float(r.score),
        radius=float(rad),
        glint=bool(r.has_glint),
        src='sharplib-eye',
    )
    out['head'] = dict(box=_clip(_sq(ex, ey, hs), W, H), conf=float(r.score), src='sharplib-eye')
    return out


def _body(box, mask, W, H):
    """the bird's body part: the bounding box of the subject's boolean mask (over box, any resolution; at least 64 px set),
    else the subject box -> dict(box, conf, src)"""
    if mask is not None and mask.size:
        m = np.asarray(mask) > 0
        if m.sum() > 64:
            ys, xs = np.nonzero(m)
            mh, mw = m.shape
            kx, ky = (box[2] - box[0]) / mw, (box[3] - box[1]) / mh
            mb = (
                box[0] + xs.min() * kx,
                box[1] + ys.min() * ky,
                box[0] + (xs.max() + 1) * kx,
                box[1] + (ys.max() + 1) * ky,
            )
            return dict(box=_clip(mb, W, H), conf=1.0, src='mask')
    return dict(box=_clip(box, W, H), conf=1.0, src='box')


def _bird(jpg, W, H, box, mask=None):
    """parts of a bird by the eye-pose-v0 model: the subject box widened by BIRD_PAD, letterboxed (grey BIRD_GREY) into a
    BIRD_SIZE square and run once (the output is 23 x N: box, detection confidence, six keypoints x, y, confidence; the
    most confident detection counts from BIRD_DET). The eye is the more confident of the two eye keypoints (from BIRD_EYE_CONF);
    its box is a BIRD_EYE_U share of the subject's long side (at least EYE_MIN) and its zone BIRD_ZONE_U boxes (at least
    ZONE_MIN). The head is the box of the beak, eye and head-top keypoints from HEAD_CONF (two at least), padded; with
    the eye alone a BIRD_HEAD share of the long side around it. The mask is not applied to the model's input (it halved the
    classical detector) and only gives the body box. Without the model file this is _bird_classic. mask: the subject's
    boolean mask over box, or None. -> dict as run() describes, or None when the box misses the image"""
    s = _session('bird')
    if s is None:
        return _bird_classic(jpg, W, H, box, mask)
    x0, y0, x1, y1 = box
    L = max(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    bw, bh = (x1 - x0) * BIRD_PAD, (y1 - y0) * BIRD_PAD
    k = BIRD_SIZE / max(bw, bh)
    ow, oh = max(8, int(round(bw * k))), max(8, int(round(bh * k)))
    got = _crop(jpg, W, H, cx, cy, bw, bh, ow, oh)
    if got is None:
        return None
    im, (gx0, gy0, sx, sy) = got
    canvas = np.full((BIRD_SIZE, BIRD_SIZE, 3), BIRD_GREY, np.uint8)
    offx, offy = (BIRD_SIZE - ow) // 2, (BIRD_SIZE - oh) // 2
    canvas[offy : offy + oh, offx : offx + ow] = im
    out = dict(src='bird-eye-pose', eye=None, head=None, body=_body(box, mask, W, H))
    x = canvas.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
    with _lock:
        o = s.run(None, {s.get_inputs()[0].name: x})[0][0]
    i = int(np.argmax(o[4]))
    if o[4, i] < BIRD_DET:
        return out
    kp = o[5:23, i].reshape(6, 3)
    pts = np.stack([gx0 + (kp[:, 0] - offx) * sx, gy0 + (kp[:, 1] - offy) * sy], 1)  # canvas px to full-res px
    conf = kp[:, 2]
    unit = max(EYE_MIN, BIRD_EYE_U * L)
    j = 1 if conf[1] >= conf[2] else 2
    if conf[j] >= BIRD_EYE_CONF:
        ex, ey = pts[j]
        out['eye'] = dict(
            pt=[float(ex), float(ey)],
            box=_clip(_sq(ex, ey, unit), W, H),
            zone=_clip(_sq(ex, ey, max(ZONE_MIN, BIRD_ZONE_U * unit)), W, H),
            conf=float(conf[j]),
            unit=float(unit),
            src='bird-eye-pose',
        )
        out['eyes'] = [[float(pts[q, 0]), float(pts[q, 1]), float(conf[q])] for q in (1, 2)]
    use = [q for q in (0, 1, 2, 3) if conf[q] >= HEAD_CONF]
    if len(use) >= 2:
        b = _bbox(pts[use], BIRD_HEAD_PAD, BIRD_HEAD_PAD)
        hs = BIRD_HEAD_MIN * L
        hx, hy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        b = (min(b[0], hx - hs / 2), min(b[1], hy - hs / 2), max(b[2], hx + hs / 2), max(b[3], hy + hs / 2))
        out['head'] = dict(box=_clip(b, W, H), conf=float(conf[use].mean()), src='bird-eye-pose')
    elif out['eye'] is not None:
        out['head'] = dict(box=_clip(_sq(ex, ey, BIRD_HEAD * L), W, H), conf=float(conf[j]), src='bird-eye-pose')
    return out


def run(jpg, W, H, box, cls, mask=None, anchor=None):
    """the parts of the subject in box (x0, y0, x1, y1, full-res px) of the full-size JPEG jpg (W x H), routed by its COCO
    class id cls (the detector's; None or a class with no part model gives None). mask: the subject's boolean mask over
    box, or None (a bird's eye search uses it). anchor: the camera's AF box (x0, y0, x1, y1) when it is the subject's
    single AF box: it picks which of two eyes is the eye. Inference only; nothing is cached.
    -> None, or dict(src, eye, head, body, ms, ...). eye: dict(pt, box, zone, conf, ...) (zone: the Parts zone, a larger
    box around the eye for the measurement), head and body: dict(box, conf, src), each None when not found. Boxes are
    [x0, y0, x1, y1] ints in full-res px. kps / kconf: the pose keypoints of a person or mammal."""
    if box is None or cls is None:
        return None
    t0 = time.perf_counter()
    cls = int(cls)
    try:
        if cls in PERSON:
            r = _person(jpg, W, H, box, anchor)
        elif cls in MAMMAL:
            r = _mammal(jpg, W, H, box, anchor)
        elif cls in BIRD:
            r = _bird(jpg, W, H, box, mask)
        else:
            return None
    except Exception as e:  # a failed part stage leaves the subject's own zone standing
        return dict(src='error', eye=None, head=None, body=None, why=f'{type(e).__name__}: {e}')
    if r is not None:
        r['ms'] = 1e3 * (time.perf_counter() - t0)
        r['cls'] = cls
    return r


def zones(parts, min_side=32):
    """the candidate measurement zones of run()'s result, in the order eye, head, body -> list of (name, [x0, y0, x1, y1]);
    only parts with a confident eye (EYE_CONF) / head (HEAD_CONF) / body (BODY_CONF) and a zone of at least min_side px"""
    out = []
    if not parts:
        return out
    e = parts.get('eye')
    if e and e['conf'] >= (EYE_CONF if e['src'] != 'sharplib-eye' else BIRD_SCORE):
        out.append(('eye', e['zone']))
    h = parts.get('head')
    if h and h['conf'] >= (HEAD_CONF if h['src'] != 'sharplib-eye' else BIRD_SCORE):
        out.append(('head', h['box']))
    b = parts.get('body')
    if b and b['conf'] >= BODY_CONF:
        out.append(('body', b['box']))
    return [(n, z) for n, z in out if z[2] - z[0] >= min_side and z[3] - z[1] >= min_side]


def confident(parts):
    """run()'s result cut to the boxes the Subject ROI (field/roi.py) uses -> dict(eye, head): the eye's and the head's own box
    [x0, y0, x1, y1] (not the Parts zone) when the part is confident (the thresholds of zones), else None"""
    out = dict(eye=None, head=None)
    if not parts:
        return out
    e = parts.get('eye')
    if e and e['conf'] >= (EYE_CONF if e['src'] != 'sharplib-eye' else BIRD_SCORE):
        out['eye'] = [int(v) for v in e['box']]
    h = parts.get('head')
    if h and h['conf'] >= (HEAD_CONF if h['src'] != 'sharplib-eye' else BIRD_SCORE):
        out['head'] = [int(v) for v in h['box']]
    return out


def brief(parts):
    """run()'s result cut to what the page draws and a stored selection keeps -> dict(src, ms, eye, head, body) with each part
    dict(box, conf, src) (the eye also pt and zone), None when not found; None for no result"""
    if not parts:
        return None
    out = dict(src=parts.get('src'), ms=round(parts.get('ms') or 0.0, 1))
    if parts.get('why'):
        out['why'] = parts['why']
    for k in ('eye', 'head', 'body'):
        v = parts.get(k)
        out[k] = None if not v else {x: v[x] for x in ('box', 'conf', 'src', 'pt', 'zone') if x in v}
    if parts.get('eyes'):
        out['eyes'] = parts['eyes']
    return out
