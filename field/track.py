# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst subject tracking (prototype): follow a subject the user marked on one frame through its burst.

The user marks the subject with a box on one frame. track() follows it forward and backward through the other
frames of the burst, one frame at a time, and returns a box per frame. measure() then runs the AF analysis on
the tracked box instead of the AF box, so a frame's result says whether the chosen subject is sharp wherever
the camera's AF box was.

Two trackers, chosen by the nn flag (the viewer's Neural networks setting):

  classic (nn False)  weighted normalised cross-correlation in C++ (sharplib sharp_track_peaks) on a
                      1/8-scale grey decode of each frame. The template is the subject's grey patch, weighted
                      by the seed's subject mask (background inside the box counts BG_W). The search
                      window is the predicted box grown by part of its size and the last motion; three
                      template scales. Each NCC peak is scored against priors: distance from the prediction,
                      a scale change, and moving with the background (phase correlation of consecutive
                      frames), so the box does not slide onto a background a panning camera sweeps past.
                      The template follows the subject's look (blended with the seed patch). A weak match is
                      coasted along the last motion; MAX_COAST coasted frames in a row end the track, and
                      so does a prediction that runs mostly out of the frame with nothing holding the subject
                      (it has left the frame).
  combined (nn True)  the YOLO detector (field/subject.py) first, on a region around the prediction and the
                      classic match: the detection that best matches them (overlap, centre distance, class,
                      size) becomes the tracked box and re-anchors the template and its weights (the
                      detection's segmentation mask). When no detection matches, a strong classic match that
                      does not move with the background stands; otherwise the frame is coasted and the next
                      detector search is wider. After the track ends, a sure detection of the subject's
                      class near its last box takes it up again.
                      While the velocity is unknown (first step after the seed or a re-acquisition) the detector
                      region and gate count VEL_UNKNOWN_COAST coasted frames. With merge (Auto Seed) a second track
                      from the burst's far end is merged into the first (Seed Merge, _merge_ends).

No GPU is needed: the classic tracker is CPU C++, the detector uses field/subject.py's backends with their CPU
fallback. Display only: nothing here changes a stored row, a level or a cache.
"""

import ctypes
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from field import cppbox, cpus, imgapi, tjdec

SC = 8  # tracking decode scale (DCT-domain 1/8: 1024 x 683 px for an 8192 px frame)
SCALES_ALT = (0.94, 1.06)  # other template scales tried per frame ...
SIZE_LIM = (0.33, 3.0)  # box size (sqrt area) limits against the seed box
K_PEAKS = 6  # NCC peaks scored per frame
D_PEN = 1.0  # peak prior: minus D_PEN x (distance from the prediction / box side)^2 ...
SCALE_PEN = 0.03  # ... minus this for a scale other than 1 ...
BG_PEN = 0.25  # ... minus this when it moves with the background (within BG_EPS x box side of the
BG_EPS = 0.15  # background motion, when that is at least BG_MIN x box side) while the subject has
BG_MIN = 0.2  # moved against the background by REL_MIN x box side a frame (running mean)
REL_MIN = 0.1
DET_GROW = 0.75  # detector region: the predicted and classic boxes + this x box side
NCC_OK = 0.45  # NCC score from which the classic box is trusted
NCC_LOST = 0.30  # below this (and no matching detection) the frame is coasted
MAX_COAST = 5  # coasted frames in a row before the track stops
BG_W = 0.05  # template weight of box pixels outside the subject mask
ALPHA = 0.5  # template update: share of the new patch ...
SEED_W = 0.1  # ... and of the seed patch (the rest: the previous template)
WIN_GROW = 0.3  # search window: box + WIN_GROW x box side + the last motion, on every side
V_KEEP = 0.5  # velocity update: share of the old velocity kept
DET_GATE = 0.25  # detection accepted with IoU >= this against the reference box ...
DET_DIST = 0.6  # ... or its centre within this share of the reference box's long side
DET_SIZE = (0.4, 2.5)  # ... and its area within these ratios of the previous box's area
VIS_OUT = 0.5  # prediction with less than this share inside the frame: the subject is leaving it ...
NCC_STAY = 0.8  # ... unless a detection or an NCC match at least this strong still holds it
REACQ_CONF = 0.65  # a lost subject is taken up again by a detection of its class at least this sure,
REACQ_GROW = 2  # in a region around its last box grown by DET_GROW x box side x (this + frames lost)
MIN_SIDE = 32  # smallest seed box side, full-res px (4 px at the 1/SC tracking scale)
AHEAD = 2  # frames read and grey-decoded ahead of the tracker on worker threads (0: none; 2 was as fast as 4)
VEL_UNKNOWN_COAST = 1  # no motion estimate yet (first step after the seed or a re-acquisition): a detector search that
# finds nothing is repeated with the region and gate of this many more coasted frames
EYE_HEAD_SZ = 128  # head template patch side for eye tracking (sharp_head_step)
EYE_SEARCH_SZ = 256  # search crop side around predicted eye for eye tracking
VERSION = 't13'  # t13: the Subject Score of a tracked subject carries the Diffraction Correction (diffraction.subj_row); t12: the Fusion Score has two JPEG inputs, track.measure no longer measures es; t11: the Point Tracker is removed; its stored selections are measured again from their boxes;
# t9: Mask Check, a detector mask that does not cover the anchor (single AF box, else tracked box)
# gives way to the Box Ellipse; t8: Box Ellipse, the tracked box's ellipse stands in for a missing detector mask in
# the Subject Score, and the 'best' Subject variant with refitted coefficients; t7: Seed Merge, and the detector gate
# widened while the velocity is unknown; t6: the subject network's mask and Subject Score (af_viewer.track_subject)
TRACKERS = ('target', 'combined', 'classic', 'crawl', 'landmark', 'eye', 'pdiff')

_lib = None
_state = None


class Unavailable(Exception):
    """the tracker cannot run (the library is missing or too old)"""


class TrackError(ValueError):
    """tracking could not initialize or find the subject (e.g. no bird eye in seed box)"""


def _load():
    global _lib, _state
    if _state is not None:
        return _lib
    from field import cppbox

    lib = cppbox.load()
    if lib is None:
        _state = cppbox.error or 'libsharp not found'
        return None
    if not hasattr(lib, 'sharp_track_peaks'):
        _state = f'{cppbox.path} has no sharp_track_peaks; rebuild sharplib'
        return None
    try:
        imgapi.check_struct(lib, 'sharp', 11, _CrawlRes)  # CRAWL
    except imgapi.ImgError as e:
        _state = f'{cppbox.path}: {e}; rebuild sharplib'
        return None
    vp, f, i, P = ctypes.c_void_p, ctypes.c_float, ctypes.c_int32, ctypes.POINTER
    im, bx = P(imgapi.IcImage), P(imgapi.IcBox)
    lib.sharp_track_match.restype = i
    lib.sharp_track_match.argtypes = [im, im, im, f, f, f, f, vp, i, vp]
    lib.sharp_track_peaks.restype = i
    lib.sharp_track_peaks.argtypes = [im, im, im, f, f, f, f, vp, i, i, vp, P(i)]
    if hasattr(lib, 'sharp_crawl_at'):  # the Crawl Tracker's step (optional)
        lib.sharp_crawl_at.restype = i
        lib.sharp_crawl_at.argtypes = [im, im, vp, f, f, i, vp, im]
    if hasattr(lib, 'sharp_crawl_at_dfx'):  # the crawl step with the Defocus Cue (field/defocus.py)
        lib.sharp_crawl_at_dfx.restype = i
        lib.sharp_crawl_at_dfx.argtypes = [im, im, vp, f, f, i, vp, vp, im]
    _lib, _state = lib, ''
    return lib


def available():
    return _load() is not None


def status():
    _load()
    return _state or ''


def trackers(nn=True):
    """-> the trackers that can run here: combined (needs the neural networks, nn), classic, crawl (needs a
    library with sharp_crawl_at), landmark (needs a library with sharp_patch_step), and pdiff (Pan Diff)"""
    from field import motion

    if _load() is None:
        return []
    return [
        t
        for t in TRACKERS
        if (t != 'combined' or nn)
        and (t != 'crawl' or hasattr(_lib, 'sharp_crawl_at'))
        and (t not in ('landmark', 'eye') or hasattr(_lib, 'sharp_patch_step') or hasattr(_lib, 'sharp_eye_detect'))
        and (t != 'pdiff' or motion.available()['ok'])
        and (t != 'target' or (motion.available()['ok'] and hasattr(_lib, 'sharp_patch_step')))
    ]


# ---- geometry ---------------------------------------------------------------------------------------------


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return ix / u if u > 0 else 0.0


def _c(b):
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


def _shift(b, dx, dy):
    return (b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy)


def _clip(b, W, H):
    return (max(0.0, b[0]), max(0.0, b[1]), min(float(W), b[2]), min(float(H), b[3]))


def _vis(b, W, H):
    """the share of box b's area that lies inside the W x H frame (0 for an empty box)"""
    a = (b[2] - b[0]) * (b[3] - b[1])
    if not a > 0:
        return 0.0
    ix = max(0.0, min(float(W), b[2]) - max(0.0, b[0])) * max(0.0, min(float(H), b[3]) - max(0.0, b[1]))
    return ix / a


def _resize(a, w, h, mode='bilinear'):
    from PIL import Image

    if a.shape[1] == w and a.shape[0] == h:
        return a
    m = Image.BILINEAR if mode == 'bilinear' else Image.NEAREST
    if a.dtype == np.float32:
        return np.asarray(Image.fromarray(a, 'F').resize((w, h), m))
    return np.asarray(Image.fromarray(a).resize((w, h), m))


def _patch(g, box):
    """(patch uint8, (x0, y0) scaled px) of the box on the 1/SC grey frame g"""
    h, w = g.shape
    x0 = int(max(0, min(w - 4, math.floor(box[0] / SC))))
    y0 = int(max(0, min(h - 4, math.floor(box[1] / SC))))
    x1 = int(max(x0 + 4, min(w, math.ceil(box[2] / SC))))
    y1 = int(max(y0 + 4, min(h, math.ceil(box[3] / SC))))
    return np.ascontiguousarray(g[y0:y1, x0:x1]), (x0, y0)


# ---- the C++ match ----------------------------------------------------------------------------------------


def match(g, tpl, wgt, cx, cy, rx, ry, scales=(1.0,)):
    """sharp_track_match: -> dict(cx, cy (scaled px), scale, score, second) or None"""
    lib = _load()
    if lib is None:
        raise Unavailable(_state)
    g = np.ascontiguousarray(g, np.uint8)
    t = np.ascontiguousarray(tpl, np.uint8)
    w = np.ascontiguousarray(wgt, np.uint8)
    sc = np.asarray(scales, np.float32)
    out = np.zeros(8, np.float32)
    gi, ti, wi = imgapi.view(g)[0], imgapi.view(t)[0], imgapi.view(w)[0]
    rc = lib.sharp_track_match(
        ctypes.byref(gi),
        ctypes.byref(ti),
        ctypes.byref(wi),
        cx,
        cy,
        rx,
        ry,
        sc.ctypes.data,
        len(sc),
        out.ctypes.data,
    )
    if rc != 0:
        return None
    return dict(cx=float(out[0]), cy=float(out[1]), scale=float(out[2]), score=float(out[3]), second=float(out[4]))


def peaks(g, tpl, wgt, cx, cy, rx, ry, scales=(1.0,), k=6):
    """sharp_track_peaks: up to k separated NCC peaks, best first -> [dict(cx, cy (scaled px), scale, score)]"""
    lib = _load()
    if lib is None:
        raise Unavailable(_state)
    g = np.ascontiguousarray(g, np.uint8)
    t = np.ascontiguousarray(tpl, np.uint8)
    w = np.ascontiguousarray(wgt, np.uint8)
    sc = np.asarray(scales, np.float32)
    out = np.zeros(4 * k, np.float32)
    gi, ti, wi = imgapi.view(g)[0], imgapi.view(t)[0], imgapi.view(w)[0]
    n = ctypes.c_int32(0)
    rc = lib.sharp_track_peaks(
        ctypes.byref(gi),
        ctypes.byref(ti),
        ctypes.byref(wi),
        cx,
        cy,
        rx,
        ry,
        sc.ctypes.data,
        len(sc),
        k,
        out.ctypes.data,
        ctypes.byref(n),
    )
    n = n.value if rc == 0 else 0  # IC_E_SMALL: no template position fits
    return [
        dict(cx=float(out[4 * j]), cy=float(out[4 * j + 1]), scale=float(out[4 * j + 2]), score=float(out[4 * j + 3]))
        for j in range(max(0, n))
    ]


def bg_shift(a, b):
    """the dominant (background) image motion from grey frame a to grey frame b (both 1/SC), full-res px:
    phase correlation of 2x-reduced, Hann-windowed frames (numpy FFT); (dx, dy, peak strength)"""

    def red(x):
        x = x[: x.shape[0] // 2 * 2, : x.shape[1] // 2 * 2].astype(np.float32)
        x = 0.25 * (x[0::2, 0::2] + x[1::2, 0::2] + x[0::2, 1::2] + x[1::2, 1::2])
        x -= x.mean()
        return x * np.outer(np.hanning(x.shape[0]), np.hanning(x.shape[1])).astype(np.float32)

    A, B = np.fft.rfft2(red(a)), np.fft.rfft2(red(b))
    R = B * np.conj(A)
    R /= np.abs(R) + 1e-6
    c = np.fft.irfft2(R, s=(a.shape[0] // 2, a.shape[1] // 2))
    y, x = np.unravel_index(int(np.argmax(c)), c.shape)
    h, w = c.shape
    dy, dx = (y - h if y > h // 2 else y), (x - w if x > w // 2 else x)
    return dx * 2 * SC, dy * 2 * SC, float(c[y, x])


# ---- masks ------------------------------------------------------------------------------------------------


def _weights(mask, shape):
    """template weights (uint8) of a patch of shape (h, w) from a bool mask covering the box (any size, or None)"""
    h, w = shape
    if mask is None or not np.any(mask):
        yy, xx = np.mgrid[0:h, 0:w]
        r = ((xx + 0.5 - w / 2) / (w / 2)) ** 2 + ((yy + 0.5 - h / 2) / (h / 2)) ** 2
        return np.where(r <= 1.0, 255, int(255 * BG_W)).astype(np.uint8)
    m = _resize(np.asarray(mask, np.uint8) * 255, w, h) >= 128
    return np.where(m, 255, int(255 * BG_W)).astype(np.uint8)


def finder_mask(jpg, box, W, H):
    """the CPU subject finder's mask of box (bool, covering box) or None: subject_cpu.finder seeded with box"""
    from field import subject_cpu

    if not subject_cpu.available():
        return None
    b = tuple(int(round(v)) for v in box)
    R, sc, Rs = subject_cpu.region_grid(b, None, W, H)
    rgb = tjdec.decode(jpg, Rs, scale=sc, gray=False)
    c = subject_cpu.finder(rgb, R, sc, b)
    if c['mask'] is None:
        return None
    m = c['mask']  # region grid; cut out the box
    x0, y0 = int((b[0] - R[0]) / sc), int((b[1] - R[1]) / sc)
    x1, y1 = int(math.ceil((b[2] - R[0]) / sc)), int(math.ceil((b[3] - R[1]) / sc))
    m = m[max(0, y0) : y1, max(0, x0) : x1]
    return m if m.size and m.any() else None


def detections(jpg, R):
    """YOLO detections (field/subject.py) in full-res region R: [dict(box, conf, cls, mask)]"""
    from field import subject

    if not subject.available():
        return []
    return subject._run_region(jpg, tuple(int(round(v)) for v in R), subject.DET_LONG, True)


# ---- tracking ---------------------------------------------------------------------------------------------


class _Track:
    def __init__(self, g, box, mask, cls=None):
        self.box = tuple(float(v) for v in box)
        self.v = (0.0, 0.0)
        self.v_rel = (0.0, 0.0)
        self.tpl, _ = _patch(g, box)
        self.seed = self.tpl.astype(np.float32)
        self.wgt = _weights(mask, self.tpl.shape)
        self.cls = cls
        self.area0 = max(1.0, (self.box[2] - self.box[0]) * (self.box[3] - self.box[1]))
        self.coast = 0
        self.vfresh = True  # no motion estimate yet: until a frame is matched, the detector gate is wider
        self.rel = 1.0  # running mean of |subject motion - background motion| / box side
        self.state = None  # None while tracking; 'out' (left the frame) or 'lost' (not found)
        self.gone = 0  # frames since the track went out or lost
        self.step_count = 0
        self.last_mask = mask
        self.last_sbox = list(box)
        self.last_conf = 1.0

    def restart(self, g, box, mask):
        """take the subject up again at box (a re-acquiring detection): new template, no motion"""
        self.box = tuple(float(v) for v in box)
        self.v = (0.0, 0.0)
        self.v_rel = (0.0, 0.0)
        self.tpl, _ = _patch(g, box)
        self.wgt = _weights(mask, self.tpl.shape)
        self.coast, self.rel, self.state, self.gone = 0, 1.0, None, 0
        self.vfresh = True
        self.step_count = 0
        self.last_mask = mask
        self.last_sbox = list(box)
        self.last_conf = 1.0

    def update_template(self, g, box, mask=None):
        p, _ = _patch(g, box)
        h, w = p.shape
        old = _resize(self.tpl.astype(np.float32), w, h)
        seed = _resize(self.seed, w, h)
        t = ALPHA * p.astype(np.float32) + (1 - ALPHA - SEED_W) * old + SEED_W * seed
        self.tpl = np.clip(np.round(t), 0, 255).astype(np.uint8)
        self.wgt = _weights(mask, (h, w)) if mask is not None else _resize(self.wgt, w, h, 'nearest')


def _ncc(tr, g, pcx, pcy, bw, bh, bg):
    """the classic match: the NCC peaks in a window around the prediction (sharp_track_peaks), each scored by
    its NCC minus priors: distance from the prediction, a scale change, and moving with the background when
    the subject has moved against it so far (bg: the frame's background motion, or None). The priors keep the
    box from shrinking frame by frame and from sliding onto the background a panning camera sweeps past."""
    vx, vy = abs(tr.v[0]), abs(tr.v[1])
    side = max(bw, bh, 1.0)
    ps = peaks(
        g,
        tr.tpl,
        tr.wgt,
        pcx / SC,
        pcy / SC,
        (WIN_GROW * bw + vx) / SC,
        (WIN_GROW * bh + vy) / SC,
        (1.0,) + SCALES_ALT,
        K_PEAKS,
    )
    if not ps:
        return None
    ox, oy = _c(tr.box)
    best, bs = None, -1e9
    for p in ps:
        cx, cy = p['cx'] * SC, p['cy'] * SC
        d = math.hypot(cx - pcx, cy - pcy) / side
        v = p['score'] - D_PEN * d * d - (SCALE_PEN if p['scale'] != 1.0 else 0.0)
        p['with_bg'] = False
        if bg is not None and math.hypot(bg[0], bg[1]) >= BG_MIN * side and tr.rel >= REL_MIN:
            if math.hypot(cx - ox - bg[0], cy - oy - bg[1]) <= BG_EPS * side:
                v -= BG_PEN
                p['with_bg'] = True
        p['prior'] = v
        if v > bs:
            best, bs = p, v
    best = dict(best, second=max((p['score'] for p in ps if p is not best), default=-2.0))
    return best


def _pick_det(dets, refs, bw, bh, coast, cls):
    """the detection that best matches the reference boxes refs (the prediction, a strong NCC box) of a subject
    of size bw x bh, coasted for `coast` frames and of class cls (None: any): gated on IoU or distance and on size,
    scored by confidence + IoU - distance, with a bonus for the class -> the detection dict or None"""
    best, bs = None, -1e9
    a0 = bw * bh
    for d in dets:
        b = d['box']
        ov = max(iou(b, r) for r in refs)
        dist = min(math.hypot(*(p - q for p, q in zip(_c(b), _c(r)))) for r in refs) / max(bw, bh, 1.0)
        ar = (b[2] - b[0]) * (b[3] - b[1]) / max(a0, 1.0)
        if not (ov >= DET_GATE or dist <= DET_DIST * (1 + coast)) or not (DET_SIZE[0] <= ar <= DET_SIZE[1]):
            continue
        sc_ = d['conf'] + ov - dist + (0.2 if cls is None or d['cls'] == cls else -0.3)
        if sc_ > bs:
            best, bs = d, sc_
    return best


def _det_search(tr, jpg, refs, bw, bh, W, H, ms):
    """the detection that matches the reference boxes refs of track tr (a miss widens the next search: recovery):
    the region is the refs + DET_GROW x (1 + coast) box sides, the gate counts `coast` frames. While the track's
    velocity is unknown (tr.vfresh) and this finds nothing, it is searched once more as if VEL_UNKNOWN_COAST more
    frames were coasted: a subject that moved most of a box side since the seed is not in the seed-sized region.
    The wide search comes second, so a frame the narrow one matched is unchanged (a wider crop also changes what the
    detector reports) -> the detection dict or None"""
    for ce in (tr.coast, tr.coast + VEL_UNKNOWN_COAST) if tr.vfresh else (tr.coast,):
        g_ = DET_GROW * (1 + ce) * max(bw, bh)
        R = _clip(
            (
                min(r[0] for r in refs) - g_,
                min(r[1] for r in refs) - g_,
                max(r[2] for r in refs) + g_,
                max(r[3] for r in refs) + g_,
            ),
            W,
            H,
        )
        t0 = time.perf_counter()
        dets = detections(jpg, R)
        ms['det'] = ms.get('det', 0) + 1e3 * (time.perf_counter() - t0)
        best = _pick_det(dets, refs, bw, bh, ce, tr.cls)
        if best is not None:
            return best
    return None


def _step(tr, g, jpg, W, H, nn, ms, bg=None):
    """one frame: -> result dict (box, how, score, second, conf, cls)"""
    bw, bh = tr.box[2] - tr.box[0], tr.box[3] - tr.box[1]
    if bg is not None and not tr.vfresh:
        pvx = bg[0] + tr.v_rel[0]
        pvy = bg[1] + tr.v_rel[1]
    else:
        pvx, pvy = tr.v[0], tr.v[1]
    pred = _shift(tr.box, pvx, pvy)
    pcx, pcy = _c(pred)
    vis = _vis(pred, W, H)
    t0 = time.perf_counter()
    m = _ncc(tr, g, pcx, pcy, bw, bh, bg)
    ms['ncc'] = ms.get('ncc', 0) + 1e3 * (time.perf_counter() - t0)
    ncc_box = None
    if m is not None:
        s = m['scale']
        nw, nh = bw * s, bh * s
        a = max(1e-9, math.sqrt(max(0.0, nw * nh) / tr.area0))  # the box stays within SIZE_LIM of the seed's size
        if not SIZE_LIM[0] <= a <= SIZE_LIM[1]:
            k = min(max(a, SIZE_LIM[0]), SIZE_LIM[1]) / a
            nw, nh = nw * k, nh * k
        cx, cy = m['cx'] * SC, m['cy'] * SC
        ncc_box = _clip((cx - nw / 2, cy - nh / 2, cx + nw / 2, cy + nh / 2), W, H)
    score = m['score'] if m else -2.0
    res = dict(
        ncc=score,
        second=m['second'] if m else -2.0,
        ncc_box=ncc_box,
        conf=None,
        cls=None,
        with_bg=bool(m and m['with_bg']),
        bg=None if bg is None else (round(bg[0]), round(bg[1])),
        vis=round(vis, 3),
    )
    new, how, mask = None, None, None
    if nn:
        refs = [pred] + ([ncc_box] if ncc_box is not None and score >= NCC_OK else [])
        best = _det_search(tr, jpg, refs, bw, bh, W, H, ms)
        if best is not None:
            new, how, mask = tuple(best['box']), 'yolo', best.get('mask')
            res.update(conf=float(best['conf']), cls=int(best['cls']))
            tr.last_conf = float(best['conf'])
            tr.last_mask = mask
            tr.last_sbox = list(best['box'])
    if new is None and vis < VIS_OUT and score < NCC_STAY:
        # the prediction runs mostly out of the frame and nothing in the frame holds the subject: it has
        # left the frame. A weaker NCC match there sits on the background where the subject was.
        tr.state = 'out'
        res.update(box=None, how='out')
        return res
    if new is None and ncc_box is not None:
        # the NCC fallback: with the detector on it must be a strong match that does not move with the
        # background (else coast and search wider next frame); alone, a weak match is taken unless it
        # moves with the background
        ok = (
            (score >= NCC_OK and not res['with_bg'])
            if nn
            else (score >= NCC_LOST and not (res['with_bg'] and score < NCC_OK))
        )
        if ok:
            new, how = ncc_box, 'ncc'
            if nn and tr.last_mask is not None:
                mask = _remap_mask(tr.last_mask, tr.last_sbox, new)
                res.update(conf=tr.last_conf, cls=tr.cls)
    if new is None:
        if vis < VIS_OUT:  # nothing to coast on inside the frame
            tr.state = 'out'
            res.update(box=None, how='out')
            return res
        tr.coast += 1
        if tr.coast > MAX_COAST:
            tr.state = 'lost'
            res.update(box=None, how='lost')
            return res
        # coast on the prediction: the track keeps the whole predicted box (so its size does not shrink at
        # the frame edge), the result is its part inside the frame (at least VIS_OUT of it, see above)
        tr.v = (tr.v[0] * 0.9, tr.v[1] * 0.9)
        tr.v_rel = (tr.v_rel[0] * 0.9, tr.v_rel[1] * 0.9)
        tr.box = tuple(float(v) for v in pred)
        res.update(box=tuple(int(round(v)) for v in _clip(pred, W, H)), how='coast')
        return res
    else:
        tr.coast = 0
        tr.vfresh = False
        (ox, oy), (nx, ny) = _c(tr.box), _c(new)
        dx, dy = nx - ox, ny - oy
        tr.v = (V_KEEP * tr.v[0] + (1 - V_KEEP) * dx, V_KEEP * tr.v[1] + (1 - V_KEEP) * dy)
        bgx, bgy = (bg[0], bg[1]) if bg is not None else (0.0, 0.0)
        tr.v_rel = (V_KEEP * tr.v_rel[0] + (1 - V_KEEP) * (dx - bgx), V_KEEP * tr.v_rel[1] + (1 - V_KEEP) * (dy - bgy))
    tr.update_template(g, new, mask)
    tr.box = tuple(float(v) for v in new)
    tr.step_count += 1
    if mask is not None:
        res['seg'] = dict(
            box=tuple(int(round(v)) for v in new),
            conf=float(res.get('conf') or tr.last_conf or 0.8),
            cls=int(res.get('cls') if res.get('cls') is not None else (tr.cls if tr.cls is not None else 14)),
            mask=mask,
        )
    res.update(box=tuple(int(round(v)) for v in new), how=how)
    return res


def _reacquire(tr, jpg, W, H, ms):
    """a lost subject (combined tracker): the surest detection of the subject's class, at least REACQ_CONF sure
    and of about its last size (DET_SIZE), in a region around its last box that grows with every frame it has
    been gone (a whole-frame pass at the detector's input size misses small subjects and finds false ones)
    -> the detection dict or None"""
    tr.gone += 1
    b = tr.box
    g_ = DET_GROW * (REACQ_GROW + tr.gone) * max(b[2] - b[0], b[3] - b[1])
    R = _clip((b[0] - g_, b[1] - g_, b[2] + g_, b[3] + g_), W, H)
    t0 = time.perf_counter()
    dets = detections(jpg, R) if R[2] > R[0] and R[3] > R[1] else []
    ms['det'] = ms.get('det', 0) + 1e3 * (time.perf_counter() - t0)
    a0 = max(1.0, (b[2] - b[0]) * (b[3] - b[1]))
    ok = [
        d
        for d in dets
        if d['conf'] >= REACQ_CONF
        and (tr.cls is None or int(d['cls']) == tr.cls)
        and DET_SIZE[0] <= (d['box'][2] - d['box'][0]) * (d['box'][3] - d['box'][1]) / a0 <= DET_SIZE[1]
    ]
    return max(ok, key=lambda d: d['conf']) if ok else None


def _grey(jpg):
    return tjdec.decode_gray(jpg, None, scale=SC)


class _Ahead:
    """the frames' reads and 1/SC grey decodes, run ahead of the tracker on a few worker threads in the order
    the tracker visits the frames. The decode is most of a frame's cost when it runs inline; TurboJPEG handles
    are per thread (field/tjdec.py) and ctypes releases the GIL, so the decodes overlap the tracker's own work.
    get(i) -> (jpg, W, H, g, ms): the results of read(i) and _grey(jpg), whichever thread ran them.
    drop(i): frame i is not needed (its job is cancelled when it has not started)."""

    def __init__(self, read, order, ahead=AHEAD, decode=None):
        self.read, self.todo, self.fut, self.gone = read, list(order), {}, set()
        self.decode = decode or _grey
        self.n = max(0, min(int(ahead), cpus.usable() - 1))
        self.ex = ThreadPoolExecutor(self.n, thread_name_prefix='track-ahead') if self.n else None
        self._fill()

    def _job(self, i):
        t0 = time.perf_counter()
        jpg, W, H = self.read(i)
        t1 = time.perf_counter()
        g = self.decode(jpg)
        return jpg, W, H, g, dict(read=1e3 * (t1 - t0), decode=1e3 * (time.perf_counter() - t1))

    def _fill(self):
        while self.ex and self.todo and len(self.fut) < self.n:
            i = self.todo.pop(0)
            if i not in self.gone:
                self.fut[i] = self.ex.submit(self._job, i)

    def get(self, i):
        f = self.fut.pop(i, None)
        if f is None:  # not scheduled: no worker threads, or asked out of order
            if i in self.todo:
                self.todo.remove(i)
            r = self._job(i)
        else:
            r = f.result()
        self._fill()
        return r

    def drop(self, i):
        self.gone.add(i)
        f = self.fut.pop(i, None)
        if f is not None:
            f.cancel()
        self._fill()

    def close(self):
        if self.ex:
            self.ex.shutdown(wait=True, cancel_futures=True)


class _Out(list):
    """track()'s result list: calls on_frame(i, row) as each frame's row is placed. A failing callback only loses
    its notice (the caller measures what it missed afterwards); the track goes on"""

    def __init__(self, n, on_frame):
        super().__init__([None] * n)
        self.on_frame = on_frame

    def __setitem__(self, i, r):
        super().__setitem__(i, r)
        if isinstance(i, int) and r is not None:
            try:
                self.on_frame(i, r)
            except Exception:
                pass


def track(
    read,
    n,
    seed_i,
    seed_box,
    nn=True,
    seed_mask=None,
    seed_cls=None,
    tracker=None,
    merge=False,
    on_frame=None,
    names=None,
):
    """follow seed_box (full-res px) on frame seed_i through frames 0 .. n-1 of a burst.
    read(i) -> (jpeg bytes, W, H): the frame's full-size embedded JPEG (field/cr3.read_cr3).
    nn: combined tracker (YOLO association, classic fallback); False: classic only.
    seed_mask: bool mask covering seed_box (e.g. a YOLO segmentation mask), else the CPU finder's mask.
    The track ends when the subject leaves the frame (how 'out': the prediction runs mostly out of the frame
    and nothing inside holds the subject) or is not found for MAX_COAST frames in a row ('lost'); those frames
    have no box. The combined tracker takes the subject up again ('reacquired') when a whole-frame detection
    of its class is sure enough (REACQ_CONF) and about its last size; the classic tracker stays out or lost.
    tracker 'crawl': the Crawl Tracker; 'landmark': Generic Landmark/Patch Tracker.
    merge (combined tracker only; Auto Seed): Seed Merge, see _merge_ends: a second track from the burst's far end
    is merged into the first frame by frame. Off for a seed the user drew: nothing vouches that a detection at the
    far end is the user's subject.
    -> list of n dicts: box (ints or None), how (seed / yolo / ncc / coast / out / lost / reacquired / landmark), ncc,
    second, conf, cls, vis (share of the prediction inside the frame), ms
    on_frame(i, row): called as the track places each frame's row, before Seed Merge, which may replace rows
    (the returned list is the result; the calls only let the caller start work early)"""
    if _load() is None:
        raise Unavailable(_state)
    tracker = tracker or ('combined' if nn else 'classic')
    if tracker == 'eye':
        tracker = 'landmark'
    if tracker not in TRACKERS:
        raise ValueError(f'unknown tracker {tracker!r}')
    if tracker == 'crawl' and not hasattr(_lib, 'sharp_crawl_at'):
        raise Unavailable('the library has no sharp_crawl_at; rebuild sharplib')
    if tracker == 'landmark' and not hasattr(_lib, 'sharp_patch_step'):
        raise Unavailable('the library has no sharp_patch_step; rebuild sharplib')
    if tracker == 'pdiff':
        from field import motion

        if not motion.available()['ok']:
            raise Unavailable(motion.available()['why'])
    nn = tracker == 'combined'
    out = [None] * n if on_frame is None else _Out(n, on_frame)
    t0 = time.perf_counter()
    jpg, W, H = read(seed_i)
    t1 = time.perf_counter()
    seed_box = tuple(float(v) for v in seed_box)
    if not all(math.isfinite(v) for v in seed_box):
        raise ValueError('the seed box is not finite')
    seed_box = _clip(seed_box, W, H)
    if seed_box[2] - seed_box[0] < MIN_SIDE or seed_box[3] - seed_box[1] < MIN_SIDE:
        raise ValueError(f'the seed box is under {MIN_SIDE} px a side inside the frame')
    dirs = (range(seed_i + 1, n), range(seed_i - 1, -1, -1))
    order = [i for rng in dirs for i in rng]
    ah = None
    try:
        if tracker == 'crawl':
            ah = _Ahead(read, order, decode=_crawl_decode)
            _crawl_seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, seed_mask, t0, t1)
        elif tracker == 'target':
            from field import target

            t_res = target.track_burst(read, n, [{'frame': seed_i, 'box': list(seed_box)}], names=names)
            for k, f in enumerate(t_res['frames']):
                out[k] = dict(
                    box=f['box'],
                    how=f['how'],
                    score=f['score'],
                    state=f['state'],
                    landmark=f['landmark'],
                    confidence=f['confidence'],
                    camera_pan=f['camera_pan'],
                    subject_velocity=f['subject_velocity'],
                    active_layer=f['active_layer'],
                    layer_metrics=f['layer_metrics'],
                    focus_tile=f['focus_tile'],
                    ms=f.get('ms', {}),
                )
        elif tracker == 'landmark':
            ah = _Ahead(read, order)
            _landmark_seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, names, t0, t1)
        elif tracker == 'pdiff':
            _pdiff_seeded(read, n, dirs, out, jpg, W, H, seed_i, seed_box, names, t0, t1)
        else:
            ah = _Ahead(read, order)  # the next frames decode during the seed's work
            _seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, nn, seed_mask, seed_cls, t0, t1)
    finally:
        if ah is not None:
            ah.close()
    if merge and tracker == 'combined':
        out = _merge_ends(read, n, seed_i, out)
    return list(out)


HOW_RANK = {
    'seed': 4,
    'yolo': 3,
    'reacquired': 3,
    'landmark': 3,
    'pdiff': 3,
    'eye': 3,
    'ncc': 2,
    'coast': 1,
}  # Seed Merge: a detection link beats NCC beats a coast


def _merge_ends(read, n, seed_i, out):
    """Seed Merge (proposed): the track from the seed frame is followed by a second track from the burst's far end,
    the frame farthest from the seed. Its seed is a detection there: of the seed's class, at least REACQ_CONF sure,
    of about the subject's size, in a region around the box the first track holds on the frame nearest to the far
    end (grown like a re-acquisition's), and the one _pick_det prefers against that box (gate widened by the frames
    between). No such detection: the first track stands. The second track runs from there back towards the seed
    frame with the same tracker. Per frame the better link wins (HOW_RANK: detection, then NCC, then coast; 'out'
    and 'lost' have no box and lose to any box); on a tie of kind the track whose seed is nearer in frame index
    wins, the first track on an equal distance. When the first track holds every frame by detection there is
    nothing to gain and the second track is not run (tracker time stays at most twice). -> the merged list"""
    if n < 2 or out[seed_i] is None:
        return out
    e = 0 if seed_i >= n - 1 - seed_i else n - 1
    if e == seed_i or all(r is not None and r['how'] in ('seed', 'yolo', 'reacquired') for r in out):
        return out
    cls = out[seed_i].get('cls')
    refs = [j for j in range(n) if out[j] is not None and out[j].get('box') is not None]
    j = min(refs, key=lambda k: abs(k - e))
    ref = tuple(float(v) for v in out[j]['box'])
    gap = abs(e - j)
    jpg, W, H = read(e)
    side = max(ref[2] - ref[0], ref[3] - ref[1], 1.0)
    g_ = DET_GROW * (REACQ_GROW + gap) * side
    R = _clip((ref[0] - g_, ref[1] - g_, ref[2] + g_, ref[3] + g_), W, H)
    dets = detections(jpg, R) if R[2] > R[0] and R[3] > R[1] else []
    a0 = max(1.0, (ref[2] - ref[0]) * (ref[3] - ref[1]))
    dets = [
        d
        for d in dets
        if d['conf'] >= REACQ_CONF
        and (cls is None or int(d['cls']) == cls)
        and DET_SIZE[0] <= (d['box'][2] - d['box'][0]) * (d['box'][3] - d['box'][1]) / a0 <= DET_SIZE[1]
    ]
    d = _pick_det(dets, [ref], ref[2] - ref[0], ref[3] - ref[1], gap, cls)
    if d is None:
        return out
    step = -1 if e > seed_i else 1  # from the far end towards the seed frame
    rng = range(e + step, seed_i, step)
    box = tuple(float(v) for v in d['box'])
    out2 = [None] * n
    ah = _Ahead(read, list(rng))
    try:
        g0 = _grey(jpg)
        out2[e] = dict(
            box=tuple(int(round(v)) for v in box),
            how='yolo',
            ncc=None,
            second=None,
            conf=float(d['conf']),
            cls=int(d['cls']),
            ms={},
        )
        _follow(ah, rng, out2, g0, box, d.get('mask'), int(d['cls']), True)
    finally:
        ah.close()
    merged = list(out)
    for i in range(n):
        a, b = out[i], out2[i]
        if b is None or i == seed_i:
            continue
        ra = HOW_RANK.get(a['how'], 0) if a is not None and a.get('box') is not None else 0
        rb = HOW_RANK.get(b['how'], 0) if b.get('box') is not None else 0
        if rb > ra or (rb == ra and abs(i - e) < abs(i - seed_i)):
            merged[i] = b
    return merged


def _seed_mask(jpg, W, H, seed_box, seed_mask, seed_cls, det):
    """the seed's mask and class: the detection that matches the seed box gives its mask and class (det: the
    detector may run), else the CPU finder's mask -> (mask or None, class)"""
    b = seed_box
    if seed_mask is None:
        if det:
            gw = 0.25 * max(b[2] - b[0], b[3] - b[1])
            ds = detections(jpg, _clip((b[0] - gw, b[1] - gw, b[2] + gw, b[3] + gw), W, H))
            ds = [d for d in ds if iou(d['box'], b) >= 0.5]
            if ds:
                d = max(ds, key=lambda d: iou(d['box'], b))
                seed_mask, seed_cls = d.get('mask'), int(d['cls'])
                if seed_mask is not None:  # the detection's mask covers its box: move it onto seed_box
                    seed_mask = _remap_mask(seed_mask, d['box'], b)
        if seed_mask is None:
            seed_mask = finder_mask(jpg, seed_box, W, H)
    return seed_mask, seed_cls


def _seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, nn, seed_mask, seed_cls, t0, t1):
    """track() from its seed frame on: the seed's grey image, mask and class, then both directions"""
    g0 = _grey(jpg)
    t2 = time.perf_counter()
    seed_mask, seed_cls = _seed_mask(jpg, W, H, seed_box, seed_mask, seed_cls, nn)
    t3 = time.perf_counter()
    out[seed_i] = dict(
        box=tuple(int(round(v)) for v in seed_box),
        how='seed',
        ncc=1.0,
        second=None,
        conf=None,
        cls=seed_cls,
        ms=dict(read=1e3 * (t1 - t0), decode=1e3 * (t2 - t1), seed=1e3 * (t3 - t2)),
    )
    if seed_mask is not None:
        out[seed_i]['seg'] = dict(
            box=tuple(int(round(v)) for v in seed_box),
            conf=1.0,
            cls=seed_cls if seed_cls is not None else 14,
            mask=seed_mask,
        )
    for rng in dirs:
        _follow(ah, rng, out, g0, seed_box, seed_mask, seed_cls, nn)


def _follow(ah, rng, out, g0, seed_box, seed_mask, seed_cls, nn):
    """track() in one direction: frames rng (in order) from the seed, results into out"""
    tr = _Track(g0, seed_box, seed_mask, seed_cls)
    gp = g0
    for i in rng:
        if tr.state is not None and not nn:  # the classic tracker does not take a subject up again
            for j in rng[rng.index(i) :]:
                ah.drop(j)
                out[j] = dict(box=None, how=tr.state, ncc=None, second=None, conf=None, cls=None, ms={})
            return
        ta = time.perf_counter()
        jpg, W, H, g, ms = ah.get(i)
        ms['wait'] = 1e3 * (time.perf_counter() - ta)
        if tr.state is not None:
            d = _reacquire(tr, jpg, W, H, ms)
            if d is None:
                out[i] = dict(box=None, how=tr.state, ncc=None, second=None, conf=None, cls=None, ms=ms)
                continue
            tr.restart(g, d['box'], d.get('mask'))
            gp = g
            out[i] = dict(
                box=tuple(int(round(v)) for v in d['box']),
                how='reacquired',
                ncc=None,
                second=None,
                conf=float(d['conf']),
                cls=int(d['cls']),
                ms=ms,
            )
            if d.get('mask') is not None:
                out[i]['seg'] = dict(
                    box=tuple(int(round(v)) for v in d['box']),
                    conf=float(d['conf']),
                    cls=int(d['cls']),
                    mask=d.get('mask'),
                )
            continue
        t0 = time.perf_counter()
        bg = bg_shift(gp, g)
        ms['bg'] = 1e3 * (time.perf_counter() - t0)
        gp = g
        ob = tr.box
        r = _step(tr, g, jpg, W, H, nn, ms, bg)
        if r['how'] in ('yolo', 'ncc'):
            (ox, oy), (nx, ny) = _c(ob), _c(tr.box)
            side = max(ob[2] - ob[0], ob[3] - ob[1], 1.0)
            tr.rel = 0.5 * tr.rel + 0.5 * math.hypot(nx - ox - bg[0], ny - oy - bg[1]) / side
        r['ms'] = ms
        out[i] = r


def _remap_mask(mask, mbox, box):
    """a bool mask covering mbox, cut / padded to cover box (both full-res px)"""
    mh, mw = mask.shape
    sx, sy = mw / max(1e-6, mbox[2] - mbox[0]), mh / max(1e-6, mbox[3] - mbox[1])
    w, h = max(1, int(round((box[2] - box[0]) * sx))), max(1, int(round((box[3] - box[1]) * sy)))
    ox, oy = int(round((box[0] - mbox[0]) * sx)), int(round((box[1] - mbox[1]) * sy))
    out = np.zeros((h, w), bool)
    xs0, ys0 = max(0, ox), max(0, oy)
    xs1, ys1 = min(mw, ox + w), min(mh, oy + h)
    if xs1 > xs0 and ys1 > ys0:
        out[ys0 - oy : ys1 - oy, xs0 - ox : xs1 - ox] = mask[ys0:ys1, xs0:xs1]
    return out


# ---- the Crawl Tracker ------------------------------------------------------------------------------------
# No neural network. Each frame is decoded once at 1/CS RGB; the NCC grey frame (1/SC) is its 2x2 mean. The
# subject is crawled (sharplib sharp_crawl_at: the Region Crawler, seeded with the previous frame's subject
# mask) at the NCC match and at the prediction; a crawl that agrees with the previous mask in size, shape and
# colour gives the box (the crawled mask's bounding box), the next frame's prior mask and a template update on
# the mask's pixels only. Without such a crawl a strong NCC match that does not move with the background
# stands, else the frame is coasted. After the track ends (out / lost), NCC peaks of the last good template
# in a growing region around the last box are crawled with strict limits to take the subject up again.

CS = 4  # crawl decode scale: 1/4 RGB (2048 x 1366 px for an 8192 px frame)
CR_GROW = 0.5  # crawled region: the candidate box + this x its long side on every side
CR_DIL = 0.15  # the prior mask is dilated by this x the box's long side to form the finder's seed
CR_SIDE = 320  # the crawled region is box-averaged to at most this long side
CR_M = 64  # the prior mask is kept at CR_M x CR_M over its box
CR_AREA = (0.6, 1.3)  # a crawl holds the subject when its area is within these ratios of the median of the
# last CR_HIST good ones (and within SIZE_LIM of the seed's),
CR_HIST = 5
CR_CONF = 0.3  # a crawl the finder separates at least this clearly may change size more (wings opening):
CR_AREA_C = (0.33, 3.0)  #   area and
CR_STEP_C = (0.55, 1.8)  #   long-side step limits then (a mask leaking onto the ground separates weakly)
RQ_AREA_C = (0.4, 3.0)
CR_STEP = (0.7, 1.25)  # its box's long side within these ratios of the current box's,
CR_COVER = 0.4  # it covers at least this share of the prior placed at the candidate,
CR_COL = 25.0  # and its mean colour lies within this Lab distance of the subject's colour model
CR_COL_KEEP = 0.8  # colour model update: share of the old colour kept
RQ_NCC = 0.5  # re-acquisition: NCC peak at least this strong,
RQ_COVER = 0.6  # crawl covering at least this share of the placed prior,
RQ_IOU = 0.5  # overlapping it by at least this IoU,
RQ_AREA = (0.6, 1.6)  # its area within these ratios of the last good one,
RQ_COL = 15.0  # and its colour within this Lab distance of the model
RQ_SCALES = (1.0, 0.8, 1.25)
CR_RETRY = (1.0, 0.05)  # a crawl that separates nothing is retried with this grow and dilation
CH_KEEP = 0.7  # colour model update: share of the old subject / background histograms kept
CH_WIN = 1.5  # colour search: the prediction +- (CH_WIN + 0.5 x frames coasted) x the box's long side
CH_PEN = 0.1  # colour peak prior: minus CH_PEN x distance from the prediction / box side
CR_COAST_STRICT = 2  # after this many coasted frames a crawl must pass the re-acquisition limits (RQ_*)
RQ_CONF = 0.3  # a re-acquisition crawl must separate the subject clearly (finder conf) ...
RQ_LIK = 0.5  # ... and its mask must match the subject's colour model
CH_LIK = 0.3  # a crawl holds the subject only when its mask's mean colour likelihood is at least this
CH_MIN = 0.15  # a colour peak counts when its likelihood contrast (box against ring) is at least this
RQ_GONE_MAX = 2  # re-acquisition: the search region stops growing after this many frames gone
RQ_TPL = 24  # re-acquisition: templates longer than this (1/SC px) are searched on a reduced frame
RQ_CRAWLS = 3  # re-acquisition: at most this many NCC peaks (the strongest) crawled per frame gone
DF_SC = 2  # Defocus Cue: the map is measured on a grey decode of this DCT scale (<= defocus.CUE_SC_MAX)
DF_GROW = 0.75  #   over the candidate box + this x its long side on every side,
DF_MAX_PX = 1.5e6  #   at most this many decoded px (larger regions crawl on colour alone),
DF_MAPS = 2  #   and at most this many maps per frame; a crawl reuses a map that covers its box +
#   CR_GROW x its long side
DF_USE = ('seed', 'step', 'reacq')  # the crawls that get the cue: the seed frame's, the frame steps', re-acquisition's
DF_W = None  # the cue's weight (None: the library's default)
# Defocus Cue in the crawls: off by default, MAGPIE_CRAWL_DFX=1 turns it on (it then follows the Defocus Cue
# setting). Measured on the six track bursts it lowered the hits (93 against 102) and held bird-free frames as the
# subject on the synthetic check: the cue pulls a crawl to the in-focus plane, not to the subject
# (notes/defocus-wire.md)
DEFOCUS_CUE = os.environ.get('MAGPIE_CRAWL_DFX', '0').strip().lower() in ('1', 'on', 'true', 'yes')


def cue_live():
    """the Crawl Tracker uses the Defocus Cue: DEFOCUS_CUE (MAGPIE_CRAWL_DFX) and a library
    with sharp_crawl_at_dfx"""
    if _load() is None or not hasattr(_lib, 'sharp_crawl_at_dfx'):
        return False
    from field import subject_cpu

    return bool(DEFOCUS_CUE) and subject_cpu.cue_live()


class _Dfx:
    """the Defocus Maps of one frame for its crawls: measured lazily on a 1/DF_SC grey decode of the region
    around a crawl's box, at most DF_MAPS per frame, reused by crawls whose region they cover"""

    def __init__(self, jpg, W, H, ms):
        self.jpg, self.W, self.H, self.ms, self.maps, self.n = jpg, W, H, ms, [], 0

    def cue(self, box):
        """-> the sharp_defocus_cue (rect in 1/CS frame px) for a crawl at box (full-res px), or None"""
        side = max(box[2] - box[0], box[3] - box[1])
        g = CR_GROW * side
        need = (max(0, box[0] - g), max(0, box[1] - g), min(self.W, box[2] + g), min(self.H, box[3] + g))
        for r, c in self.maps:
            if r[0] <= need[0] and r[1] <= need[1] and r[2] >= need[2] and r[3] >= need[3]:
                return c
        if self.n >= DF_MAPS:
            return None
        self.n += 1
        g = DF_GROW * side
        R = _clip((box[0] - g, box[1] - g, box[2] + g, box[3] + g), self.W, self.H)
        if not (R[2] > R[0] and R[3] > R[1]) or (R[2] - R[0]) * (R[3] - R[1]) / DF_SC**2 > DF_MAX_PX:
            return None
        from field import defocus

        t0 = time.perf_counter()
        x1, y0, y1 = int(math.ceil(R[2] / DF_SC)), int(R[1] // DF_SC), int(math.ceil(R[3] / DF_SC))
        gray = tjdec.decode(self.jpg, (int(R[0] // DF_SC), y0, x1, y1), scale=DF_SC, gray=True)
        gray = np.ascontiguousarray(gray.reshape(gray.shape[0], gray.shape[1]))
        r = defocus.defocus_map(gray) if gray.shape[0] >= 16 and gray.shape[1] >= 16 else None
        c = None
        if r is not None:
            sig = r[0] * np.float32(DF_SC)
            # the decode starts at an MCU column: its left edge is x1 minus its width
            x0 = x1 - gray.shape[1]
            got = (x0 * DF_SC, y0 * DF_SC, x1 * DF_SC, y0 * DF_SC + gray.shape[0] * DF_SC)
            k = defocus.make_cue(sig, tuple(v / CS for v in got))
            if k is not None and DF_W is not None:
                k[0].w = DF_W
            if k is not None:
                c = k
                self.maps.append((got, c))
        self.ms['dfx'] = self.ms.get('dfx', 0) + 1e3 * (time.perf_counter() - t0)
        return c


def _remap(mask, mbox, box):
    """a CR_M x CR_M mask over mbox (full-res px) resampled (nearest) onto a CR_M x CR_M grid over box; cells
    outside mbox are off"""
    n = mask.shape[0]
    t = (np.arange(CR_M) + 0.5) / CR_M
    xs = box[0] + t * (box[2] - box[0])
    ys = box[1] + t * (box[3] - box[1])
    ix = np.floor((xs - mbox[0]) / max(1e-6, mbox[2] - mbox[0]) * n).astype(np.int64)
    iy = np.floor((ys - mbox[1]) / max(1e-6, mbox[3] - mbox[1]) * n).astype(np.int64)
    ox, oy = (ix >= 0) & (ix < n), (iy >= 0) & (iy < n)
    out = np.zeros((CR_M, CR_M), bool)
    out[np.ix_(oy, ox)] = mask[np.ix_(iy[oy], ix[ox])]
    return out


def _lik(tr, rgb, c):
    """mean subject likelihood (subject / (subject + background) histogram ratio) of the crawl's mask pixels"""
    if tr.chist is None or c is None or not c['mask'].any():
        return None
    hf, hb = tr.chist
    lut = hf / (hf + hb + 1e-4)
    b = c['box']
    t = (np.arange(CR_M) + 0.5) / CR_M
    xs = np.clip(((b[0] + t * (b[2] - b[0])) / CS).astype(np.int64), 0, rgb.shape[1] - 1)
    ys = np.clip(((b[1] + t * (b[3] - b[1])) / CS).astype(np.int64), 0, rgb.shape[0] - 1)
    L = lut[_cidx(rgb[np.ix_(ys, xs)])]
    return float(L[c['mask']].mean())


def _crawl_t(tr, rgb, box, retry=False, dfx=None):
    """crawl() with the track's prior at box (retried with CR_RETRY when it separates nothing), with the
    Defocus Cue of dfx (a _Dfx or None); 'lik' added"""
    cue = None if dfx is None else dfx.cue(box)
    c = crawl(rgb, tr.prior, box, cue=cue)
    if c is None and retry:
        c = crawl(rgb, tr.prior, box, *CR_RETRY, cue=cue)
    if c is not None:
        c['lik'] = _lik(tr, rgb, c)
    return c


def _cidx(px):
    """4096-bin RGB histogram index (16 levels a channel) of uint8 RGB pixels (..., 3)"""
    px = px.astype(np.int32) >> 4
    return (px[..., 0] << 8) | (px[..., 1] << 4) | px[..., 2]


def _chist(rgb, box, mask):
    """(subject, background) colour histograms (4096 bins, normalised) of the 1/CS frame: the mask's pixels over
    box (full-res px), and the ring of the box grown by half its long side, outside the mask"""
    Hh, Ww = rgb.shape[:2]
    x0, y0, x1, y1 = (v / CS for v in box)
    g_ = 0.5 * max(x1 - x0, y1 - y0)
    X0, Y0 = max(0, int(x0 - g_)), max(0, int(y0 - g_))
    X1, Y1 = min(Ww, int(x1 + g_) + 1), min(Hh, int(y1 + g_) + 1)
    if X1 - X0 < 2 or Y1 - Y0 < 2 or x1 - x0 < 1 or y1 - y0 < 1:
        return None
    reg = rgb[Y0:Y1, X0:X1]
    yy = ((np.arange(Y0, Y1) + 0.5 - y0) / (y1 - y0) * mask.shape[0]).astype(np.int64)
    xx = ((np.arange(X0, X1) + 0.5 - x0) / (x1 - x0) * mask.shape[1]).astype(np.int64)
    iy, ix = (yy >= 0) & (yy < mask.shape[0]), (xx >= 0) & (xx < mask.shape[1])
    on = np.zeros(reg.shape[:2], bool)
    on[np.ix_(iy, ix)] = mask[np.ix_(yy[iy], xx[ix])]
    idx = _cidx(reg)
    hf = np.bincount(idx[on], minlength=4096).astype(np.float32)
    hb = np.bincount(idx[~on], minlength=4096).astype(np.float32)
    if hf.sum() < 4 or hb.sum() < 4:
        return None
    return hf / hf.sum(), hb / hb.sum()


def _csearch(tr, rgb, pred, win=None):
    """the colour localiser: the subject's colour likelihood (subject / (subject + background) histogram ratio) on
    the 1/(2 CS) frame in a window around the prediction; the box of the current size with the highest likelihood
    contrast against its ring, minus a distance prior -> (box (full-res px), contrast) or None"""
    if tr.chist is None:
        return None
    hf, hb = tr.chist
    lut = hf / (hf + hb + 1e-4)
    Hh, Ww = rgb.shape[:2]
    S2 = 2 * CS
    bw, bh = (pred[2] - pred[0]) / S2, (pred[3] - pred[1]) / S2
    side = max(bw, bh)
    if not side >= 2:
        return None
    w = (CH_WIN + 0.5 * tr.coast if win is None else win) * side
    cx, cy = (pred[0] + pred[2]) / 2 / S2, (pred[1] + pred[3]) / 2 / S2
    X0, Y0 = max(0, int(cx - w - bw)), max(0, int(cy - w - bh))
    X1, Y1 = min(Ww // 2, int(cx + w + bw) + 1), min(Hh // 2, int(cy + w + bh) + 1)
    if X1 - X0 < bw + 2 or Y1 - Y0 < bh + 2:
        return None
    L = lut[_cidx(rgb[2 * Y0 : 2 * Y1 : 2, 2 * X0 : 2 * X1 : 2])]
    I = np.zeros((L.shape[0] + 1, L.shape[1] + 1), np.float64)
    I[1:, 1:] = L.cumsum(0).cumsum(1)
    hw, hh = max(1, int(round(bw / 2))), max(1, int(round(bh / 2)))
    rw, rh = 2 * hw, 2 * hh
    ys, xs = np.arange(L.shape[0]), np.arange(L.shape[1])

    def bsum(ax, ay):
        x0 = np.clip(xs - ax, 0, L.shape[1])
        x1 = np.clip(xs + ax, 0, L.shape[1])
        y0 = np.clip(ys - ay, 0, L.shape[0])
        y1 = np.clip(ys + ay, 0, L.shape[0])
        a = (y1 - y0)[:, None] * (x1 - x0)[None, :]
        t = I[y1][:, x1] - I[y0][:, x1] - I[y1][:, x0] + I[y0][:, x0]
        return t, a

    si, ai = bsum(hw, hh)
    so, ao = bsum(rw, rh)
    inner = si / np.maximum(ai, 1)
    ring = (so - si) / np.maximum(ao - ai, 1)
    con = inner - ring
    gx, gy = xs + X0 + 0.5, ys + Y0 + 0.5
    d = np.hypot((gx[None, :] - cx), (gy[:, None] - cy)) / side
    sc = con - CH_PEN * d
    full = ai >= 0.8 * (2 * hw) * (2 * hh)
    sc = np.where(full, sc, -9.0)
    j = int(np.argmax(sc))
    y, x = divmod(j, sc.shape[1])
    if con[y, x] < CH_MIN:
        return None
    px, py = (x + X0 + 0.5) * S2, (y + Y0 + 0.5) * S2
    W2, H2 = (pred[2] - pred[0]) / 2, (pred[3] - pred[1]) / 2
    return (px - W2, py - H2, px + W2, py + H2), float(con[y, x])


def _crawl_decode(jpg):
    """(1/CS RGB frame, 1/SC grey frame: the RGB frame's luma, 2x2 averaged)"""
    rgb = np.ascontiguousarray(tjdec.decode(jpg, None, scale=CS, gray=False))
    y = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    h, w = y.shape[0] // 2 * 2, y.shape[1] // 2 * 2
    y = 0.25 * (y[0:h:2, 0:w:2] + y[1:h:2, 0:w:2] + y[0:h:2, 1:w:2] + y[1:h:2, 1:w:2])
    return rgb, np.clip(np.round(y), 0, 255).astype(np.uint8)


def _lab(c):
    """CIE Lab of an sRGB colour (3 values 0..255)"""
    c = np.asarray(c, np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]) @ c
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


class _CrawlRes(ctypes.Structure):
    _fields_ = [
        ('box', ctypes.c_float * 4),
        ('conf', ctypes.c_float),
        ('area', ctypes.c_float),
        ('seed_area', ctypes.c_float),
        ('iou', ctypes.c_float),
        ('cover', ctypes.c_float),
        ('rgb', ctypes.c_float * 3),
        ('ring', ctypes.c_float * 3),
        ('ms', ctypes.c_float),
    ]


def crawl(rgb, prior, box, grow=None, dil=None, cue=None):
    """sharp_crawl_at on the 1/CS RGB frame at box (full-res px) with the prior mask (bool, covering box, or
    None: the ellipse in box) -> dict(box (full-res px), conf, area (full-res px), iou, cover, lab, ring,
    mask (CR_M x CR_M bool over box), ms), or None when nothing was crawled. cue: (defocus.Cue with its rect
    in 1/CS frame px, sigma) from _Dfx.cue: sharp_crawl_at_dfx with the Defocus Cue"""
    lib = _load()
    if lib is None:
        raise Unavailable(_state)
    b = (ctypes.c_float * 4)(*(float(v) / CS for v in box))
    if not (b[2] - b[0] >= 2 and b[3] - b[1] >= 2):
        return None
    p = None if prior is None else np.ascontiguousarray(prior, np.uint8)
    r = _CrawlRes()
    m = np.zeros((CR_M, CR_M), np.uint8)
    rgb_im, _k1 = imgapi.view(rgb)
    mask_im, _k2 = imgapi.view(m)
    prior_im = None if p is None else imgapi.view(p)[0]
    args = (
        ctypes.byref(rgb_im),
        None if p is None else ctypes.byref(prior_im),
        ctypes.byref(b),
        CR_GROW if grow is None else grow,
        CR_DIL if dil is None else dil,
        CR_SIDE,
    )
    if cue is not None:
        rc = lib.sharp_crawl_at_dfx(*args, ctypes.byref(cue[0]), ctypes.byref(r), ctypes.byref(mask_im))
    else:
        rc = lib.sharp_crawl_at(*args, ctypes.byref(r), ctypes.byref(mask_im))
    if rc != 0 or not r.conf > 0:
        return None
    return dict(
        box=tuple(v * CS for v in r.box),
        conf=float(r.conf),
        area=float(r.area) * CS * CS,
        iou=float(r.iou),
        cover=float(r.cover),
        lab=_lab(list(r.rgb)),
        ring=_lab(list(r.ring)),
        mask=m > 0,
        ms=float(r.ms),
    )


class _CTrack(_Track):
    def __init__(self, g, box, prior, col, area):
        super().__init__(g, box, prior)
        self.prior, self.col, self.areas, self.seed_area = prior, col, [area], area
        self.chist = None

    def colour_update(self, rgb, box, mask):
        h = _chist(rgb, box, mask)
        if h is None:
            return
        if self.chist is None:
            self.chist = h
        else:
            self.chist = tuple(CH_KEEP * o + (1 - CH_KEEP) * n for o, n in zip(self.chist, h))

    @property
    def area(self):
        return float(np.median(self.areas))

    def add_area(self, a):
        self.areas = (self.areas + [a])[-CR_HIST:]

    def masked_update(self, g, box, mask):
        """template update on the mask's pixels only (the background inside the box keeps the old template)"""
        p, _ = _patch(g, box)
        h, w = p.shape
        old = _resize(self.tpl.astype(np.float32), w, h)
        seed = _resize(self.seed, w, h)
        on = _resize(mask.astype(np.uint8) * 255, w, h) >= 128
        t = np.where(on, ALPHA * p.astype(np.float32) + (1 - ALPHA - SEED_W) * old + SEED_W * seed, old)
        self.tpl = np.clip(np.round(t), 0, 255).astype(np.uint8)
        self.wgt = np.where(on, 255, int(255 * BG_W)).astype(np.uint8)


def _crawl_q(tr, c, strict=False):
    """-> the crawl's quality (higher is better) when it holds the subject, else None"""
    if c is None:
        return None
    ar = c['area'] / max(tr.area, 1.0)
    dc = float(np.linalg.norm(c['lab'] - tr.col))
    clear = c['conf'] >= CR_CONF
    lo, hi = (RQ_AREA_C if clear else RQ_AREA) if strict else (CR_AREA_C if clear else CR_AREA)
    s0, s1 = CR_STEP_C if clear else CR_STEP
    b, o = c['box'], tr.box
    st = max(b[2] - b[0], b[3] - b[1]) / max(1.0, o[2] - o[0], o[3] - o[1])
    sa = math.sqrt(c['area'] / max(tr.seed_area, 1.0))
    if (
        not (lo <= ar <= hi)
        or not (SIZE_LIM[0] <= sa <= SIZE_LIM[1])
        or (not strict and not s0 <= st <= s1)
        or c['cover'] < (RQ_COVER if strict else CR_COVER)
        or dc > (RQ_COL if strict else CR_COL)
        or (c.get('lik') is not None and c['lik'] < CH_LIK)
        or (strict and (c['iou'] < RQ_IOU or c['conf'] < RQ_CONF or (c.get('lik') or 0.0) < RQ_LIK))
    ):
        return None
    return c['conf'] + c['iou'] - 0.5 * dc / CR_COL - 0.5 * abs(math.log(ar))


def _cand_box(tr, cx, cy, s=1.0):
    bw, bh = (tr.box[2] - tr.box[0]) * s, (tr.box[3] - tr.box[1]) * s
    return (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)


def _crawl_step(tr, rgb, g, W, H, ms, bg=None, dfx=None):
    bw, bh = tr.box[2] - tr.box[0], tr.box[3] - tr.box[1]
    pred = _shift(tr.box, *tr.v)
    pcx, pcy = _c(pred)
    vis = _vis(pred, W, H)
    t0 = time.perf_counter()
    m = _ncc(tr, g, pcx, pcy, bw, bh, bg)
    ms['ncc'] = ms.get('ncc', 0) + 1e3 * (time.perf_counter() - t0)
    ncc_box = None
    if m is not None:
        ncc_box = _cand_box(tr, m['cx'] * SC, m['cy'] * SC, m['scale'])
    score = m['score'] if m else -2.0
    res = dict(
        ncc=score,
        second=m['second'] if m else -2.0,
        ncc_box=None if ncc_box is None else tuple(int(round(v)) for v in _clip(ncc_box, W, H)),
        conf=None,
        cls=None,
        with_bg=bool(m and m['with_bg']),
        bg=None if bg is None else (round(bg[0]), round(bg[1])),
        vis=round(vis, 3),
    )
    cands = []
    if ncc_box is not None and score >= NCC_LOST:
        cands.append((ncc_box, res['with_bg']))
    t0 = time.perf_counter()
    cs = _csearch(tr, rgb, pred)
    ms['colour'] = ms.get('colour', 0) + 1e3 * (time.perf_counter() - t0)
    res['colour'] = None if cs is None else round(cs[1], 3)
    if cs is not None and all(iou(cs[0], cb) < 0.5 for cb, _ in cands):
        cands.append((cs[0], False))
    if all(iou(cb, pred) < 0.7 for cb, _ in cands):
        cands.append((pred, False))
    t0 = time.perf_counter()
    best, bq = None, -1e9
    for cb, wbg in cands:
        c = _crawl_t(tr, rgb, cb, retry=True, dfx=dfx)
        q = _crawl_q(tr, c, strict=tr.coast >= CR_COAST_STRICT)
        if q is None:
            continue
        bx = c['box']
        if not SIZE_LIM[0] <= math.sqrt((bx[2] - bx[0]) * (bx[3] - bx[1]) / tr.area0) <= SIZE_LIM[1]:
            continue
        if wbg:
            q -= BG_PEN
        if q > bq:
            best, bq = c, q
        if best is not None and not wbg:
            break  # the first candidate held: no second crawl
    ms['crawl'] = ms.get('crawl', 0) + 1e3 * (time.perf_counter() - t0)
    new, how = None, None
    if best is not None:
        new, how = best['box'], 'crawl'
        res.update(
            conf=round(best['conf'], 3),
            crawl_iou=round(best['iou'], 3),
            cover=round(best['cover'], 3),
            col=round(float(np.linalg.norm(best['lab'] - tr.col)), 1),
            mask=best['mask'],
        )
    if new is None and vis < VIS_OUT and score < NCC_STAY:
        tr.state = 'out'
        res.update(box=None, how='out')
        return res
    if new is None and ncc_box is not None and score >= NCC_OK and not res['with_bg']:
        new, how = _clip(ncc_box, W, H), 'ncc'
    if new is None:
        if vis < VIS_OUT:
            tr.state = 'out'
            res.update(box=None, how='out')
            return res
        tr.coast += 1
        if tr.coast > MAX_COAST:
            tr.state = 'lost'
            res.update(box=None, how='lost')
            return res
        tr.v = (tr.v[0] * 0.9, tr.v[1] * 0.9)
        tr.box = tuple(float(v) for v in pred)
        res.update(box=tuple(int(round(v)) for v in _clip(pred, W, H)), how='coast')
        return res
    tr.coast = 0
    (ox, oy), (nx, ny) = _c(tr.box), _c(new)
    tr.v = (V_KEEP * tr.v[0] + (1 - V_KEEP) * (nx - ox), V_KEEP * tr.v[1] + (1 - V_KEEP) * (ny - oy))
    if how == 'crawl':
        tr.masked_update(g, new, best['mask'])
        tr.prior = best['mask']
        tr.add_area(best['area'])
        tr.colour_update(rgb, new, best['mask'])
        tr.col = CR_COL_KEEP * tr.col + (1 - CR_COL_KEEP) * best['lab']
        res['mask'] = best['mask']
        res['crawl_box'] = tuple(int(round(v)) for v in best['box'])
    else:  # 'ncc': the template match stands in for the crawl; the mask is the last crawl's
        res['mask'] = tr.prior
        res['crawl_box'] = tuple(int(round(v)) for v in new)
    tr.box = tuple(float(v) for v in new)
    res.update(box=tuple(int(round(v)) for v in new), how=how)
    return res


def _crawl_reacquire(tr, rgb, g, W, H, ms, dfx=None):
    """a gone subject: NCC peaks of the last good template in a region around the last box that grows with every
    frame gone, the RQ_CRAWLS strongest each crawled and held to the strict limits (RQ_*) -> the crawl dict
    (with 'ncc') or None"""
    tr.gone += 1
    b = tr.box
    side = max(b[2] - b[0], b[3] - b[1])
    grow = REACQ_GROW + min(tr.gone, RQ_GONE_MAX)
    g_ = DET_GROW * grow * side
    R = _clip((b[0] - g_, b[1] - g_, b[2] + g_, b[3] + g_), W, H)
    if not (R[2] > R[0] and R[3] > R[1]):
        return None
    t0 = time.perf_counter()
    (cx, cy) = _c(R)
    # cost cap: a large template is searched on a k x k box-averaged frame (NCC cost falls with k^4); the crawl
    # places the box precisely
    k = max(1, int(max(tr.tpl.shape) // RQ_TPL))
    if k > 1:

        def red(a):
            h, w = a.shape[0] // k * k, a.shape[1] // k * k
            return np.round(a[:h, :w].astype(np.float32).reshape(h // k, k, w // k, k).mean((1, 3))).astype(np.uint8)

        gs, ts, ws = red(g), red(tr.tpl), red(tr.wgt)
    else:
        gs, ts, ws = g, tr.tpl, tr.wgt
    ps = peaks(
        gs, ts, ws, cx / SC / k, cy / SC / k, (R[2] - R[0]) / 2 / SC / k, (R[3] - R[1]) / 2 / SC / k, RQ_SCALES, K_PEAKS
    )
    ps = [dict(p, cx=p['cx'] * k, cy=p['cy'] * k) for p in ps]
    ms['ncc'] = ms.get('ncc', 0) + 1e3 * (time.perf_counter() - t0)
    t0 = time.perf_counter()
    best, bq = None, -1e9
    ps = sorted((p for p in ps if p['score'] >= RQ_NCC), key=lambda p: -p['score'])[:RQ_CRAWLS]
    for p in ps:
        c = _crawl_t(tr, rgb, _cand_box(tr, p['cx'] * SC, p['cy'] * SC, p['scale']), dfx=dfx)
        q = _crawl_q(tr, c, strict=True)
        if q is not None and q > bq:
            best, bq = dict(c, ncc=p['score']), q
    if best is None:
        cs = _csearch(tr, rgb, b, win=DET_GROW * grow)
        if cs is not None:
            c = _crawl_t(tr, rgb, cs[0], dfx=dfx)
            if _crawl_q(tr, c, strict=True) is not None:
                best = dict(c, ncc=-1.0)
    ms['crawl'] = ms.get('crawl', 0) + 1e3 * (time.perf_counter() - t0)
    return best


def _crawl_seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, seed_mask, t0, t1):
    """track() for the Crawl Tracker from its seed frame on: the seed's crawl (prior mask, colour, area), then
    both directions. seed_mask (bool, covering seed_box) seeds the crawl; else the ellipse in the box does."""
    rgb, g0 = _crawl_decode(jpg)
    t2 = time.perf_counter()
    prior = None if seed_mask is None else _resize(np.asarray(seed_mask, np.uint8) * 255, CR_M, CR_M) >= 128
    c = crawl(rgb, prior, seed_box, cue=_Dfx(jpg, W, H, {}).cue(seed_box) if cue_live() and 'seed' in DF_USE else None)
    box, area = seed_box, (seed_box[2] - seed_box[0]) * (seed_box[3] - seed_box[1]) * math.pi / 4
    pm = None if c is None else _remap(c['mask'], c['box'], seed_box)
    if pm is not None and pm.mean() >= 0.2:
        # the seed box is the user's: the crawl is clipped to it (a mask leaking onto the ground stays outside)
        ys, xs = np.nonzero(pm)
        sw, sh = (seed_box[2] - seed_box[0]) / CR_M, (seed_box[3] - seed_box[1]) / CR_M
        box = (
            seed_box[0] + xs.min() * sw,
            seed_box[1] + ys.min() * sh,
            seed_box[0] + (xs.max() + 1) * sw,
            seed_box[1] + (ys.max() + 1) * sh,
        )
        prior = _remap(pm, seed_box, box)
        area, col = float(pm.mean()) * (seed_box[2] - seed_box[0]) * (seed_box[3] - seed_box[1]), c['lab']
    else:
        x0, y0, x1, y1 = (int(round(v / CS)) for v in seed_box)
        col = _lab(rgb[max(0, y0) : y1, max(0, x0) : x1].reshape(-1, 3).mean(0))
        if prior is None:
            yy, xx = np.mgrid[0:CR_M, 0:CR_M]
            prior = ((xx + 0.5 - CR_M / 2) / (CR_M / 2)) ** 2 + ((yy + 0.5 - CR_M / 2) / (CR_M / 2)) ** 2 <= 1
    t3 = time.perf_counter()
    out[seed_i] = dict(
        box=tuple(int(round(v)) for v in seed_box),
        how='seed',
        ncc=1.0,
        second=None,
        conf=None,
        cls=None,
        mask=c['mask'] if c is not None else prior,
        crawl_box=tuple(int(round(v)) for v in c['box']) if c is not None else tuple(int(round(v)) for v in seed_box),
        ms=dict(read=1e3 * (t1 - t0), decode=1e3 * (t2 - t1), seed=1e3 * (t3 - t2)),
    )
    for rng in dirs:
        tr = _CTrack(g0, box, prior, col, area)
        tr.colour_update(rgb, box, prior)
        _crawl_follow(ah, rng, out, tr, g0, cue_live())


def _crawl_follow(ah, rng, out, tr, g0, cue=False):
    gp = g0
    for i in rng:
        ta = time.perf_counter()
        jpg, W, H, (rgb, g), ms = ah.get(i)
        ms['wait'] = 1e3 * (time.perf_counter() - ta)
        dfx = _Dfx(jpg, W, H, ms) if cue else None
        if tr.state is not None:
            c = _crawl_reacquire(tr, rgb, g, W, H, ms, dfx if 'reacq' in DF_USE else None)
            if c is None:
                out[i] = dict(box=None, how=tr.state, ncc=None, second=None, conf=None, cls=None, ms=ms)
                continue
            tr.box, tr.v, tr.coast, tr.rel, tr.state, tr.gone = c['box'], (0.0, 0.0), 0, 1.0, None, 0
            tr.masked_update(g, c['box'], c['mask'])
            tr.prior = c['mask']
            tr.add_area(c['area'])
            tr.colour_update(rgb, c['box'], c['mask'])
            gp = g
            out[i] = dict(
                box=tuple(int(round(v)) for v in c['box']),
                how='reacquired',
                ncc=round(c['ncc'], 3),
                second=None,
                conf=round(c['conf'], 3),
                cls=None,
                mask=c['mask'],
                crawl_box=tuple(int(round(v)) for v in c['box']),
                ms=ms,
            )
            continue
        t0 = time.perf_counter()
        bg = bg_shift(gp, g)
        ms['bg'] = 1e3 * (time.perf_counter() - t0)
        gp = g
        ob = tr.box
        r = _crawl_step(tr, rgb, g, W, H, ms, bg, dfx if 'step' in DF_USE else None)
        if r['how'] in ('crawl', 'ncc'):
            (ox, oy), (nx, ny) = _c(ob), _c(tr.box)
            side = max(ob[2] - ob[0], ob[3] - ob[1], 1.0)
            tr.rel = 0.5 * tr.rel + 0.5 * math.hypot(nx - ox - bg[0], ny - oy - bg[1]) / side
        r['ms'] = ms
        out[i] = r


# ---- Generic Landmark / Patch Tracker --------------------------------------------------------------------


def _landmark_seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, names, t0, t1):
    """track() for the Generic Landmark/Patch Tracker from seed_i across burst frames."""
    t2 = time.perf_counter()
    bw = seed_box[2] - seed_box[0]
    bh = seed_box[3] - seed_box[1]

    sb_int = (
        int(max(0, min(W - 1, math.floor(seed_box[0])))),
        int(max(0, min(H - 1, math.floor(seed_box[1])))),
        int(max(1, min(W, math.ceil(seed_box[2])))),
        int(max(1, min(H, math.ceil(seed_box[3])))),
    )
    if sb_int[2] - sb_int[0] < 8 or sb_int[3] - sb_int[1] < 8:
        raise TrackError("Selected box is under 8 px a side; please draw a box over a distinct landmark")

    seed_crop = tjdec.decode_gray(jpg, sb_int, scale=1)
    if seed_crop is None:
        raise TrackError('Could not decode seed box crop')

    # Check seed crop texture with cppbox.patch_saliency
    sal = cppbox.patch_saliency(seed_crop)
    if sal is None or not sal.is_trackable:
        raise TrackError(
            "Selected region lacks distinct 2D texture (corners/details). "
            "Please draw a box over a distinct landmark such as head, eye, tail, or high-contrast mark."
        )

    # Reference landmark center in full frame
    cx = (seed_box[0] + seed_box[2]) / 2.0
    cy = (seed_box[1] + seed_box[3]) / 2.0

    # If user marked a whole subject box, anchor to the most salient landmark inside it
    if bw > 160 or bh > 160:
        best_sal = sal
        best_cx, best_cy = cx, cy
        step_grid = max(32, int(min(bw, bh) // 4))
        for gy in range(sb_int[1], max(sb_int[1] + 1, sb_int[3] - 64), step_grid):
            for gx in range(sb_int[0], max(sb_int[0] + 1, sb_int[2] - 64), step_grid):
                p = tjdec.decode_gray(jpg, (gx, gy, gx + 64, gy + 64), scale=1)
                if p is not None:
                    s = cppbox.patch_saliency(p)
                    if s and s.min_eigenvalue > best_sal.min_eigenvalue:
                        best_sal = s
                        best_cx = float(gx + 32)
                        best_cy = float(gy + 32)
        cx, cy = best_cx, best_cy

    # Landmark template patch: clamped between 32 and 128 px
    tpl_sz = max(32, min(128, int(round(min(bw, bh)))))
    if tpl_sz % 2 != 0:
        tpl_sz += 1
    tx0 = int(round(cx - tpl_sz / 2))
    ty0 = int(round(cy - tpl_sz / 2))
    tx0 = max(0, min(W - tpl_sz, tx0))
    ty0 = max(0, min(H - tpl_sz, ty0))
    tx1 = tx0 + tpl_sz
    ty1 = ty0 + tpl_sz
    ref_tpl = tjdec.decode_gray(jpg, (tx0, ty0, tx1, ty1), scale=1)
    if ref_tpl is None:
        ref_tpl = seed_crop
        tpl_sz = seed_crop.shape[1]

    t3 = time.perf_counter()
    ms_seed = dict(read=1e3 * (t1 - t0), decode=1e3 * (t3 - t2))
    out[seed_i] = dict(
        box=tuple(int(round(v)) for v in seed_box),
        how='seed',
        eye=(float(cx), float(cy)),
        score=float(sal.rms_contrast),
        occluded=False,
        ncc=1.0,
        psr=100.0,
        fb_error=0.0,
        second=None,
        conf=100.0,
        cls=None,
        ms=ms_seed,
    )

    g0 = _grey(jpg)
    for rng in dirs:
        _landmark_follow(ah, rng, out, ref_tpl, cx, cy, bw, bh, names, tpl_sz, g0)


def _landmark_follow(ah, rng, out, seed_tpl, seed_cx, seed_cy, bw, bh, names, tpl_sz, g0):
    """Track landmark template across frames in rng with forward-backward drift gating."""
    cur_cx = float(seed_cx)
    cur_cy = float(seed_cy)
    cur_tpl = seed_tpl
    gp = g0
    vx = 0.0
    vy = 0.0
    lost_count = 0
    step_idx = 0

    search_sz = max(tpl_sz + 128, min(512, int(round(tpl_sz * 2.5))))
    if search_sz % 2 != 0:
        search_sz += 1
    search_radius = float((search_sz - tpl_sz) // 2)

    for i in rng:
        step_idx += 1
        ta = time.perf_counter()
        jpg, W, H, g, ms = ah.get(i)
        ms['wait'] = 1e3 * (time.perf_counter() - ta)
        t_step0 = time.perf_counter()

        bg = bg_shift(gp, g)
        ms['bg'] = 1e3 * (time.perf_counter() - t_step0)
        gp = g

        pred_cx = cur_cx + vx + (bg[0] if bg else 0.0)
        pred_cy = cur_cy + vy + (bg[1] if bg else 0.0)

        if pred_cx < 0 or pred_cx >= W or pred_cy < 0 or pred_cy >= H:
            ms['step'] = 1e3 * (time.perf_counter() - t_step0)
            out[i] = dict(
                box=None,
                how='out',
                eye=None,
                score=0.0,
                occluded=True,
                ncc=None,
                second=None,
                conf=None,
                cls=None,
                ms=ms,
            )
            continue

        sx0 = int(round(pred_cx - search_sz / 2))
        sy0 = int(round(pred_cy - search_sz / 2))
        sx0 = max(0, min(W - search_sz, sx0))
        sy0 = max(0, min(H - search_sz, sy0))
        sx1 = sx0 + search_sz
        sy1 = sy0 + search_sz

        cur_crop = tjdec.decode_gray(jpg, (sx0, sy0, sx1, sy1), scale=1)

        step = None
        if cur_crop is not None and cur_crop.shape[0] >= 8 and cur_crop.shape[1] >= 8:
            try:
                step = cppbox.patch_step(cur_tpl, cur_crop, search_radius)
            except Exception:
                step = None

        is_valid = bool(step and (step.is_valid or (step.ncc >= 0.70 and step.fb_error <= 8.0)))

        if not is_valid:
            lost_count += 1
            fb_err = float(step.fb_error) if step else 99.0
            ncc_val = float(step.ncc) if step else -1.0
            frame_nm = names[i] if names and i < len(names) else str(i)

            # Abort if target is completely untrackable on frame 1, or lost without tracking anything
            if step_idx == 1 and ncc_val < 0.35 and fb_err > 15.0:
                raise TrackError(
                    f"Tracking lost on frame {frame_nm}: target slid off onto background "
                    f"(drift error {fb_err:.1f} px, correlation {ncc_val:.2f}). "
                    f"Please draw a tighter box or pick another landmark."
                )

            if lost_count > 5:
                tracked_so_far = sum(1 for r in out if r and r.get('how') in ('seed', 'landmark'))
                if tracked_so_far < 2:
                    raise TrackError(
                        f"Tracking lost on frame {frame_nm}: target slid off onto background "
                        f"(drift error {fb_err:.1f} px, correlation {ncc_val:.2f}). "
                        f"Please draw a tighter box or pick another landmark."
                    )
                for j in rng[rng.index(i) :]:
                    ah.drop(j)
                    out[j] = dict(
                        box=None,
                        how='lost',
                        eye=None,
                        score=0.0,
                        occluded=True,
                        ncc=None,
                        second=None,
                        conf=None,
                        cls=None,
                        ms={},
                    )
                return

            cur_cx = pred_cx
            cur_cy = pred_cy
            vx *= 0.8
            vy *= 0.8
            cur_box = _clip(
                (
                    cur_cx - bw / 2.0,
                    cur_cy - bh / 2.0,
                    cur_cx + bw / 2.0,
                    cur_cy + bh / 2.0,
                ),
                W,
                H,
            )
            how = 'coast'
            occluded = True
            score = 0.0
        else:
            lost_count = 0
            cand_cx = float(sx0) + float(cur_crop.shape[1]) * 0.5 + float(step.dx)
            cand_cy = float(sy0) + float(cur_crop.shape[0]) * 0.5 + float(step.dy)

            dx = cand_cx - cur_cx
            dy = cand_cy - cur_cy
            vx = V_KEEP * vx + (1.0 - V_KEEP) * dx
            vy = V_KEEP * vy + (1.0 - V_KEEP) * dy
            cur_cx = cand_cx
            cur_cy = cand_cy

            cur_box = _clip(
                (
                    cur_cx - bw / 2.0,
                    cur_cy - bh / 2.0,
                    cur_cx + bw / 2.0,
                    cur_cy + bh / 2.0,
                ),
                W,
                H,
            )
            how = 'landmark'
            occluded = False
            score = float(step.ncc * 100.0)

            if step.ncc >= 0.70:
                ntx0 = int(round(cur_cx - tpl_sz / 2))
                nty0 = int(round(cur_cy - tpl_sz / 2))
                ntx0 = max(0, min(W - tpl_sz, ntx0))
                nty0 = max(0, min(H - tpl_sz, nty0))
                ntx1 = ntx0 + tpl_sz
                nty1 = nty0 + tpl_sz
                if ntx0 >= sx0 and nty0 >= sy0 and ntx1 <= sx1 and nty1 <= sy1:
                    cur_tpl = np.ascontiguousarray(cur_crop[nty0 - sy0 : nty1 - sy0, ntx0 - sx0 : ntx1 - sx0])
                else:
                    new_tpl = tjdec.decode_gray(jpg, (ntx0, nty0, ntx1, nty1), scale=1)
                    if new_tpl is not None:
                        cur_tpl = new_tpl

        ms['step'] = 1e3 * (time.perf_counter() - t_step0)
        out[i] = dict(
            box=tuple(int(round(v)) for v in cur_box),
            how=how,
            eye=(float(cur_cx), float(cur_cy)),
            score=float(score),
            occluded=bool(occluded),
            ncc=float(step.ncc) if step else None,
            psr=float(step.psr) if step else None,
            fb_error=float(step.fb_error) if step else None,
            second=None,
            conf=float(score),
            cls=None,
            ms=ms,
        )


# ---- Pan Diff Motion Tracker ------------------------------------------------------------------------------


def _pdiff_seeded(read, n, dirs, out, jpg, W, H, seed_i, seed_box, names, t0, t1):
    """track() for Pan Diff Motion Tracker using pan-compensated frame differencing."""
    from field import motion

    t_start = time.perf_counter()
    bw = seed_box[2] - seed_box[0]
    bh = seed_box[3] - seed_box[1]
    hcx = (seed_box[0] + seed_box[2]) / 2.0
    hcy = (seed_box[1] + seed_box[3]) / 2.0

    greys = []
    for k in range(n):
        if k == seed_i:
            f_jpg, _, _ = jpg, W, H
        else:
            f_jpg, _, _ = read(k)
        g = tjdec.decode_gray(f_jpg, None, scale=motion.QS)
        greys.append(np.ascontiguousarray(g))

    # 1. Unseeded run to discover motion blobs
    res0 = motion.track(greys, W, H, seeds=[])
    blobs = res0.get('blobs') or []

    # Check if seed_box is inside or part of a larger parent motion blob on frame seed_i
    b_cand = [b for b in blobs if b[0] == seed_i and b[6] >= 20]
    parent = None
    if b_cand:
        inside = [b for b in b_cand if b[2] <= hcx <= b[4] and b[3] <= hcy <= b[5]]
        cand_list = inside if inside else b_cand
        cand = min(cand_list, key=lambda b: (hcx - (b[2] + b[4]) / 2.0) ** 2 + (hcy - (b[3] + b[5]) / 2.0) ** 2)
        c_area = (cand[4] - cand[2]) * (cand[5] - cand[3])
        if c_area >= bw * bh * 1.3:
            parent = cand

    if parent is not None:
        p_box = [parent[2], parent[3], parent[4], parent[5]]
        p_res = motion.track(greys, W, H, seeds=[p_box])
        target = p_res['targets'][0] if p_res.get('targets') else None
        init_pcx = (p_box[0] + p_box[2]) / 2.0
        init_pcy = (p_box[1] + p_box[3]) / 2.0
        rel_x = hcx - init_pcx
        rel_y = hcy - init_pcy
        for k in range(n):
            st = target['st'][k] if target else 'lost'
            pb = target['b'][k] if target else None
            if st == 'lost' or not pb or (pb[0] == 0 and pb[1] == 0 and pb[2] == 0 and pb[3] == 0):
                out[k] = dict(box=None, how='lost', score=0.0, occluded=True, conf=0.0, cls=None, ms={})
            else:
                pcx = (pb[0] + pb[2]) / 2.0
                pcy = (pb[1] + pb[3]) / 2.0
                bk = _clip(
                    (pcx + rel_x - bw / 2.0, pcy + rel_y - bh / 2.0, pcx + rel_x + bw / 2.0, pcy + rel_y + bh / 2.0),
                    W,
                    H,
                )
                how = 'seed' if k == seed_i else ('pdiff' if st == 'ok' else 'coast')
                out[k] = dict(
                    box=tuple(int(round(v)) for v in bk),
                    how=how,
                    score=100.0 if st == 'ok' else 30.0,
                    occluded=(st != 'ok'),
                    conf=1.0 if st == 'ok' else 0.5,
                    cls=None,
                    ms=dict(pdiff=1e3 * (time.perf_counter() - t_start) / n),
                )
    else:
        s_res = motion.track(greys, W, H, seeds=[list(seed_box)])
        target = s_res['targets'][0] if s_res.get('targets') else None
        for k in range(n):
            st = target['st'][k] if target else 'lost'
            pb = target['b'][k] if target else None
            if st == 'lost' or not pb or (pb[0] == 0 and pb[1] == 0 and pb[2] == 0 and pb[3] == 0):
                out[k] = dict(box=None, how='lost', score=0.0, occluded=True, conf=0.0, cls=None, ms={})
            else:
                bk = _clip(pb, W, H)
                how = 'seed' if k == seed_i else ('pdiff' if st == 'ok' else 'coast')
                out[k] = dict(
                    box=tuple(int(round(v)) for v in bk),
                    how=how,
                    score=100.0 if st == 'ok' else 30.0,
                    occluded=(st != 'ok'),
                    conf=1.0 if st == 'ok' else 0.5,
                    cls=None,
                    ms=dict(pdiff=1e3 * (time.perf_counter() - t_start) / n),
                )


# ---- Eye & Rigid Head Tracker -----------------------------------------------------------------------------


def _eye_seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, t0, t1):
    """track() for the Bird Eye & Rigid Head Tracker from seed_i across burst frames."""
    t2 = time.perf_counter()
    bw = seed_box[2] - seed_box[0]
    bh = seed_box[3] - seed_box[1]

    sb_int = (
        int(max(0, min(W - 1, math.floor(seed_box[0])))),
        int(max(0, min(H - 1, math.floor(seed_box[1])))),
        int(max(1, min(W, math.ceil(seed_box[2])))),
        int(max(1, min(H, math.ceil(seed_box[3])))),
    )
    if sb_int[2] - sb_int[0] < 16 or sb_int[3] - sb_int[1] < 16:
        raise TrackError("Selected box is under 16 px a side; please draw a box over the bird's head")

    seed_crop = tjdec.decode_gray(jpg, sb_int, scale=1)
    if seed_crop is None:
        raise TrackError('Could not decode seed box crop')

    # Detect eye across full biological radius spectrum (2.0 px for tiny passerines, up to 24.0 px for raptors)
    res = cppbox.eye_detect(seed_crop, 2.0, 24.0)
    eye_score = float(res.score) if res is not None else 0.0
    contrast = float(res.contrast) if res is not None else 0.0

    # Require minimum radial symmetry and annular contrast
    if res is None or eye_score < 40.0 or contrast < 20.0:
        raise TrackError(
            f"No bird eye detected in the selected box (score {eye_score:.0f}, contrast {contrast:.0f}). "
            "Please draw a tighter box directly over the bird's head/eye, or switch to the Detector Tracker (press K)."
        )

    # Check if the candidate eye is cut off by the border of the user box
    pad = int(math.ceil(res.radius)) + 4
    if res.x < pad or res.y < pad or res.x > seed_crop.shape[1] - pad or res.y > seed_crop.shape[0] - pad:
        raise TrackError(
            "Candidate eye is cut off by the edge of the marked box. "
            "Please draw a box centered directly over the bird's head/eye, or switch to the Detector Tracker (press K)."
        )

    eye_x = sb_int[0] + float(res.x)
    eye_y = sb_int[1] + float(res.y)

    hx0 = int(round(eye_x - EYE_HEAD_SZ / 2))
    hy0 = int(round(eye_y - EYE_HEAD_SZ / 2))
    hx0 = max(0, min(W - EYE_HEAD_SZ, hx0))
    hy0 = max(0, min(H - EYE_HEAD_SZ, hy0))
    hx1 = hx0 + EYE_HEAD_SZ
    hy1 = hy0 + EYE_HEAD_SZ
    head_tpl = tjdec.decode_gray(jpg, (hx0, hy0, hx1, hy1), scale=1)
    ref_eye_x = float(eye_x - hx0)
    ref_eye_y = float(eye_y - hy0)

    t3 = time.perf_counter()
    ms_seed = dict(read=1e3 * (t1 - t0), decode=1e3 * (t3 - t2))
    out[seed_i] = dict(
        box=tuple(int(round(v)) for v in seed_box),
        how='seed',
        eye=(float(eye_x), float(eye_y)),
        score=float(eye_score),
        occluded=False,
        ncc=float(eye_score),
        second=None,
        conf=float(eye_score),
        cls=None,
        ms=ms_seed,
    )

    for rng in dirs:
        _eye_follow(ah, rng, out, head_tpl, eye_x, eye_y, ref_eye_x, ref_eye_y, bw, bh)


def _eye_follow(ah, rng, out, seed_head_tpl, seed_eye_x, seed_eye_y, seed_ref_eye_x, seed_ref_eye_y, bw, bh):
    """Track eye and rigid head template across frames in rng."""
    cur_eye_x = float(seed_eye_x)
    cur_eye_y = float(seed_eye_y)
    cur_head_tpl = seed_head_tpl
    cur_ref_eye_x = float(seed_ref_eye_x)
    cur_ref_eye_y = float(seed_ref_eye_y)
    vx = 0.0
    vy = 0.0

    for i in rng:
        ta = time.perf_counter()
        jpg, W, H, _, ms = ah.get(i)
        ms['wait'] = 1e3 * (time.perf_counter() - ta)
        t_step0 = time.perf_counter()

        pred_eye_x = cur_eye_x + vx
        pred_eye_y = cur_eye_y + vy

        if pred_eye_x < 0 or pred_eye_x >= W or pred_eye_y < 0 or pred_eye_y >= H:
            ms['step'] = 1e3 * (time.perf_counter() - t_step0)
            out[i] = dict(
                box=None,
                how='out',
                eye=None,
                score=0.0,
                occluded=True,
                ncc=None,
                second=None,
                conf=None,
                cls=None,
                ms=ms,
            )
            continue

        sx0 = int(round(pred_eye_x - EYE_SEARCH_SZ / 2))
        sy0 = int(round(pred_eye_y - EYE_SEARCH_SZ / 2))
        sx0 = max(0, min(W - EYE_SEARCH_SZ, sx0))
        sy0 = max(0, min(H - EYE_SEARCH_SZ, sy0))
        sx1 = sx0 + EYE_SEARCH_SZ
        sy1 = sy0 + EYE_SEARCH_SZ

        cur_crop = tjdec.decode_gray(jpg, (sx0, sy0, sx1, sy1), scale=1)

        is_occ = False
        cand_eye_x = pred_eye_x
        cand_eye_y = pred_eye_y
        eye_score = 0.0

        if cur_crop is not None and cur_crop.shape[0] >= 8 and cur_crop.shape[1] >= 8:
            try:
                step = cppbox.head_step(cur_head_tpl, cur_crop, cur_ref_eye_x, cur_ref_eye_y)
                is_occ = bool(step.is_occluded)
                cand_eye_x = sx0 + float(step.eye_x)
                cand_eye_y = sy0 + float(step.eye_y)
                eye_score = float(step.eye_score)
            except Exception:
                is_occ = True
        else:
            is_occ = True

        # Re-acquisition: if LK reported occlusion or low confidence, search cur_crop directly
        if is_occ and cur_crop is not None and cur_crop.shape[0] >= 16 and cur_crop.shape[1] >= 16:
            try:
                rec = cppbox.eye_detect(cur_crop, 2.0, 16.0)
                if rec is not None and rec.score >= 50.0 and rec.contrast >= 25.0:
                    cand_eye_x = sx0 + float(rec.x)
                    cand_eye_y = sy0 + float(rec.y)
                    is_occ = False
                    eye_score = float(rec.score)
            except Exception:
                pass

        if is_occ:
            cur_eye_x = pred_eye_x
            cur_eye_y = pred_eye_y
            vx *= 0.9
            vy *= 0.9
            cur_box = _clip(
                (
                    cur_eye_x - bw / 2.0,
                    cur_eye_y - bh / 2.0,
                    cur_eye_x + bw / 2.0,
                    cur_eye_y + bh / 2.0,
                ),
                W,
                H,
            )
            how = 'coast'
            occluded = True
            score = eye_score
        else:
            dx = cand_eye_x - cur_eye_x
            dy = cand_eye_y - cur_eye_y
            vx = V_KEEP * vx + (1.0 - V_KEEP) * dx
            vy = V_KEEP * vy + (1.0 - V_KEEP) * dy
            cur_eye_x = cand_eye_x
            cur_eye_y = cand_eye_y
            cur_box = _clip(
                (
                    cur_eye_x - bw / 2.0,
                    cur_eye_y - bh / 2.0,
                    cur_eye_x + bw / 2.0,
                    cur_eye_y + bh / 2.0,
                ),
                W,
                H,
            )
            how = 'eye'
            occluded = False
            score = eye_score

            if eye_score >= 50.0:
                nhx0 = int(round(cur_eye_x - EYE_HEAD_SZ / 2))
                nhy0 = int(round(cur_eye_y - EYE_HEAD_SZ / 2))
                nhx0 = max(0, min(W - EYE_HEAD_SZ, nhx0))
                nhy0 = max(0, min(H - EYE_HEAD_SZ, nhy0))
                nhx1 = nhx0 + EYE_HEAD_SZ
                nhy1 = nhy0 + EYE_HEAD_SZ
                if nhx0 >= sx0 and nhy0 >= sy0 and nhx1 <= sx1 and nhy1 <= sy1:
                    cur_head_tpl = np.ascontiguousarray(cur_crop[nhy0 - sy0 : nhy1 - sy0, nhx0 - sx0 : nhx1 - sx0])
                else:
                    cur_head_tpl = tjdec.decode_gray(jpg, (nhx0, nhy0, nhx1, nhy1), scale=1)
                cur_ref_eye_x = float(cur_eye_x - nhx0)
                cur_ref_eye_y = float(cur_eye_y - nhy0)

        ms['step'] = 1e3 * (time.perf_counter() - t_step0)
        out[i] = dict(
            box=tuple(int(round(v)) for v in cur_box),
            how=how,
            eye=(float(cur_eye_x), float(cur_eye_y)),
            score=float(score),
            occluded=bool(occluded),
            ncc=float(score),
            second=None,
            conf=float(score),
            cls=None,
            ms=ms,
        )


# ---- sharpness of a tracked box ---------------------------------------------------------------------------

ROW_KEYS = (
    'iso',
    'Model',
    'img_w',
    'img_h',
    'file',
    'dir',
    'HighISONoiseReduction',
    'PictureStyle',
    'Sharpness',
    'fnum',
    'fl',
    'fd_mm',
    'sensor_diag',
)  # the last four: the Diffraction Correction inputs (field/diffraction.py)


def measure(path, jpg, row, box):
    """the AF analysis of the cpp box backend on box instead of the AF box: the library's box features and its
    box-only p (cppmodel.lib_level), the merged model's RAW features (rawgate.add_to_row, when its noise gate is
    on) and the merged P(sharp) with its level (field/merged.py). row: the frame's stored row (iso, Model).
    Display only: nothing is stored.
    -> dict(box, lib_p, lib_level, p, level, model, fa_sn, raw_gate, raw_why, ms) or dict(box, error)"""
    from field import boxbackend, cppmodel, diffraction, merged, rawgate, sharp

    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    ib = (
        max(0, int(round(box[0]))),
        max(0, int(round(box[1]))),
        min(W, int(round(box[2]))),
        min(H, int(round(box[3]))),
    )
    if ib[2] - ib[0] < 32 or ib[3] - ib[1] < 32:
        return dict(box=ib, error='the box is under 32 px a side')
    try:
        iso = float(row.get('iso'))
    except (TypeError, ValueError):
        iso = float('nan')
    R, _ = sharp.region(ib, W, H)
    mg = boxbackend.cpp_box_measure.margin
    Rd = (
        max(0, min(R[0], ib[0] - mg)) & ~1,
        max(0, min(R[1], ib[1] - mg)) & ~1,
        min(W, max(R[2], ib[2] + mg)),
        min(H, max(R[3], ib[3] + mg)),
    )
    crop_d = tjdec.decode_gray(jpg, Rd)
    t1 = time.perf_counter()
    r = {k: row.get(k) for k in ROW_KEYS}
    r.update(af_mode='single', af_boxes='%d,%d,%d,%d' % ib, iso=iso)
    r.update(boxbackend.cpp_box_measure(crop_d, (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1]), iso))
    t2 = time.perf_counter()
    rawgate.add_to_row(path, r) if str(path).lower().endswith('.cr3') else r.update(raw_gate='off', raw_why='not a CR3')
    if (
        r.get('raw_gate') == 'on'
    ):  # the frame's own noise slope (Frame Noise chain, resolved with its folder) when known
        rf, _ = rawgate.stored({**r, 'raw_a_used': row.get('raw_a_used'), 'raw_step': row.get('raw_step')})
        if rf:
            r.update(lum_r2post=rf['lum_r2post'], lum_z2_log10=rf['lum_z2_log10'])
    t3 = time.perf_counter()
    feats = {k: r.get(k) for k in merged.JPEG + merged.NOISE}  # fa_sn: this box's own noise sigma
    lp, lb = cppmodel.lib_level(r) if cppmodel.has_features(r) else (float('nan'), 'nodata')
    feats['fa_p'] = lp
    feats['fa_tile75'] = diffraction.tile75(r)
    feats.update({k: r.get(k) for k in merged.RAW})
    num = lambda v: float(v) if v is not None and np.isfinite(float(v)) else None
    out = dict(
        box=ib,
        lib_p=num(lp),
        lib_level=lb,
        raw_gate=r.get('raw_gate'),
        raw_why=r.get('raw_why'),
        fa_sn=num(r.get('fa_sn')),
        lum_r2post=num(r.get('lum_r2post')),
        lum_z2_log10=num(r.get('lum_z2_log10')),
    )
    if num(lp) is None:
        out.update(p=None, level='nodata', model=None)
    elif merged.no_edge(feats):  # no edge tile: no p, the noedge level (No-Edge Rule)
        out.update(p=None, level='noedge', model=None, why=merged.NOEDGE_WHY)
    else:
        ex = merged.explain(feats)
        out.update(p=ex['p'], level=merged.level(ex['p']), model=ex['model'])
    out['ms'] = dict(decode=1e3 * (t1 - t0), measure=1e3 * (t2 - t1), raw=1e3 * (t3 - t2))
    return out


def measure_zone(path, jpg, row, zone):
    """the Fusion Score of the Subject-mode zone (Subject Fusion): measure() on the zone rectangle in place of the
    AF box, with the same inputs, the same noise gate (the JPEG noise sigma of the zone decides whether its RAW
    features are taken) and the same J5 fallback. zone: the Subject-mode zone 'x0,y0,x1,y1' in full-image px
    (subject_cpu sm_zone; '' or None: no zone); row as in measure(). The RAW window of the zone is decoded
    on its own (the box measurement of the tracked box does not share it). Display only: nothing is stored here.
    -> dict of the fa_sm_ columns: fa_sm_zone, fa_sm_mg_p (None: no Fusion inputs), fa_sm_mg_model ('main' or 'J5'),
    fa_sm_mg_why (why J5, or why there is no p), fa_sm_fa_p, fa_sm_raw_gate, fa_sm_lum_r2post,
    fa_sm_lum_z2_log10, fa_sm_ms"""
    from field import merged

    out = dict(fa_sm_zone=zone or '', fa_sm_mg_p=None, fa_sm_mg_model=None, fa_sm_mg_why='')
    try:
        z = [float(v) for v in str(zone).split(',')]
        if len(z) != 4:
            raise ValueError
    except ValueError:
        out['fa_sm_mg_why'] = 'the subject has no measurable zone'
        return out
    m = measure(path, jpg, row, z)
    if 'error' in m:
        out['fa_sm_mg_why'] = 'the zone is under 32 px a side'
        return out
    out.update(
        fa_sm_fa_p=m['lib_p'],
        fa_sm_raw_gate=m['raw_gate'],
        fa_sm_lum_r2post=m['lum_r2post'],
        fa_sm_lum_z2_log10=m['lum_z2_log10'],
        fa_sm_ms=m['ms'],
    )
    if m['p'] is None:
        out['fa_sm_mg_why'] = m.get('why') or 'the zone has no library features'
        return out
    out.update(fa_sm_mg_p=m['p'], fa_sm_mg_model=m['model'])
    if m['model'] == 'J5':
        rawf = m['lum_r2post'] is not None or m['lum_z2_log10'] is not None
        out['fa_sm_mg_why'] = merged.why_j5(dict(fa_sn=m['fa_sn']), rawf, m['raw_why'])
    return out
