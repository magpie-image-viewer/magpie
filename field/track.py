# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst subject tracking (prototype): follow a subject the user marked on one frame through its burst.

The user marks the subject with a box on one frame. track() follows it forward and backward through the other
frames of the burst, one frame at a time, and returns a box per frame. measure() then runs the AF analysis on
the tracked box instead of the AF box, so a frame's result says whether the chosen subject is sharp wherever
the camera's AF box was.

Two trackers, chosen by the nn flag (the viewer's Neural networks setting):

  classic (nn False)  weighted normalised cross-correlation in C++ (r52-sharplib sharp_track_peaks) on a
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

No GPU is needed: the classic tracker is CPU C++, the detector uses field/subject.py's backends with their CPU
fallback. Display only: nothing here changes a stored row, a band or a cache.
"""
import ctypes
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from field import tjdec

SC = 8                      # tracking decode scale (DCT-domain 1/8: 1024 x 683 px for an 8192 px frame)
SCALES_ALT = (0.94, 1.06)   # other template scales tried per frame ...
SIZE_LIM = (0.33, 3.0)      # box size (sqrt area) limits against the seed box
K_PEAKS = 6                 # NCC peaks scored per frame
D_PEN = 1.0                 # peak prior: minus D_PEN x (distance from the prediction / box side)^2 ...
SCALE_PEN = 0.03            # ... minus this for a scale other than 1 ...
BG_PEN = 0.25               # ... minus this when it moves with the background (within BG_EPS x box side of the
BG_EPS = 0.15               # background motion, when that is at least BG_MIN x box side) while the subject has
BG_MIN = 0.2                # moved against the background by REL_MIN x box side a frame (running mean)
REL_MIN = 0.1
DET_GROW = 0.75             # detector region: the predicted and classic boxes + this x box side
NCC_OK = 0.45               # NCC score from which the classic box is trusted
NCC_LOST = 0.30             # below this (and no matching detection) the frame is coasted
MAX_COAST = 5               # coasted frames in a row before the track stops
BG_W = 0.05                 # template weight of box pixels outside the subject mask
ALPHA = 0.5                 # template update: share of the new patch ...
SEED_W = 0.1                # ... and of the seed patch (the rest: the previous template)
WIN_GROW = 0.3              # search window: box + WIN_GROW x box side + the last motion, on every side
V_KEEP = 0.5                # velocity update: share of the old velocity kept
DET_GATE = 0.25             # detection accepted with IoU >= this against the reference box ...
DET_DIST = 0.6              # ... or its centre within this share of the reference box's long side
DET_SIZE = (0.4, 2.5)       # ... and its area within these ratios of the previous box's area
VIS_OUT = 0.5               # prediction with less than this share inside the frame: the subject is leaving it ...
NCC_STAY = 0.8              # ... unless a detection or an NCC match at least this strong still holds it
REACQ_CONF = 0.65           # a lost subject is taken up again by a detection of its class at least this sure,
REACQ_GROW = 2              # in a region around its last box grown by DET_GROW x box side x (this + frames lost)
MIN_SIDE = 32               # smallest seed box side, full-res px (4 px at the 1/SC tracking scale)
AHEAD = 4                   # frames read and grey-decoded ahead of the tracker on worker threads (0: none)
VERSION = 't3'

_lib = None
_state = None


class Unavailable(Exception):
    """the tracker cannot run (the library is missing or too old)"""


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
        _state = f'{cppbox.path} has no sharp_track_peaks; rebuild r52-sharplib (branch burst-track)'
        return None
    vp, st, f, i = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_float, ctypes.c_int
    lib.sharp_track_match.restype = i
    lib.sharp_track_match.argtypes = [vp, i, i, st, vp, i, i, st, vp, st, f, f, f, f, vp, i, vp]
    lib.sharp_track_peaks.restype = i
    lib.sharp_track_peaks.argtypes = [vp, i, i, st, vp, i, i, st, vp, st, f, f, f, f, vp, i, i, vp]
    _lib, _state = lib, ''
    return lib


def available():
    return _load() is not None


def status():
    _load()
    return _state or ''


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
    rc = lib.sharp_track_match(g.ctypes.data, g.shape[1], g.shape[0], g.strides[0], t.ctypes.data, t.shape[1],
                               t.shape[0], t.strides[0], w.ctypes.data, w.strides[0], cx, cy, rx, ry,
                               sc.ctypes.data, len(sc), out.ctypes.data)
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
    n = lib.sharp_track_peaks(g.ctypes.data, g.shape[1], g.shape[0], g.strides[0], t.ctypes.data, t.shape[1],
                              t.shape[0], t.strides[0], w.ctypes.data, w.strides[0], cx, cy, rx, ry,
                              sc.ctypes.data, len(sc), k, out.ctypes.data)
    return [dict(cx=float(out[4 * j]), cy=float(out[4 * j + 1]), scale=float(out[4 * j + 2]),
                 score=float(out[4 * j + 3])) for j in range(max(0, n))]


def bg_shift(a, b):
    """the dominant (background) image motion from grey frame a to grey frame b (both 1/SC), full-res px:
    phase correlation of 2x-reduced, Hann-windowed frames (numpy FFT); (dx, dy, peak strength)"""
    def red(x):
        x = x[:x.shape[0] // 2 * 2, :x.shape[1] // 2 * 2].astype(np.float32)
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
    """the CPU subject finder's mask of box (bool, covering box) or None: the Camera source seeded with box"""
    from field import subject_cpu
    if not subject_cpu.available():
        return None
    b = tuple(int(round(v)) for v in box)
    R, sc, Rs = subject_cpu.region_grid(b, None, W, H)
    rgb = tjdec.decode(jpg, Rs, scale=sc, gray=False)
    c = subject_cpu.camera(rgb, R, sc, b)
    if c['mask'] is None:
        return None
    m = c['mask']                                    # region grid; cut out the box
    x0, y0 = int((b[0] - R[0]) / sc), int((b[1] - R[1]) / sc)
    x1, y1 = int(math.ceil((b[2] - R[0]) / sc)), int(math.ceil((b[3] - R[1]) / sc))
    m = m[max(0, y0):y1, max(0, x0):x1]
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
        self.tpl, _ = _patch(g, box)
        self.seed = self.tpl.astype(np.float32)
        self.wgt = _weights(mask, self.tpl.shape)
        self.cls = cls
        self.area0 = max(1.0, (self.box[2] - self.box[0]) * (self.box[3] - self.box[1]))
        self.coast = 0
        self.rel = 1.0                  # running mean of |subject motion - background motion| / box side
        self.state = None               # None while tracking; 'out' (left the frame) or 'lost' (not found)
        self.gone = 0                   # frames since the track went out or lost

    def restart(self, g, box, mask):
        """take the subject up again at box (a re-acquiring detection): new template, no motion"""
        self.box = tuple(float(v) for v in box)
        self.v = (0.0, 0.0)
        self.tpl, _ = _patch(g, box)
        self.wgt = _weights(mask, self.tpl.shape)
        self.coast, self.rel, self.state, self.gone = 0, 1.0, None, 0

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
    ps = peaks(g, tr.tpl, tr.wgt, pcx / SC, pcy / SC, (WIN_GROW * bw + vx) / SC, (WIN_GROW * bh + vy) / SC,
               (1.0,) + SCALES_ALT, K_PEAKS)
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


def _step(tr, g, jpg, W, H, nn, ms, bg=None):
    """one frame: -> result dict (box, how, score, second, conf, cls)"""
    bw, bh = tr.box[2] - tr.box[0], tr.box[3] - tr.box[1]
    pred = _shift(tr.box, *tr.v)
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
    res = dict(ncc=score, second=m['second'] if m else -2.0, ncc_box=ncc_box, conf=None, cls=None,
               with_bg=bool(m and m['with_bg']), bg=None if bg is None else (round(bg[0]), round(bg[1])),
               vis=round(vis, 3))
    new, how, mask = None, None, None
    if nn:
        refs = [pred] + ([ncc_box] if ncc_box is not None and score >= NCC_OK else [])
        g_ = DET_GROW * (1 + tr.coast) * max(bw, bh)     # a miss widens the next search (recovery)
        R = _clip((min(r[0] for r in refs) - g_, min(r[1] for r in refs) - g_, max(r[2] for r in refs) + g_,
                   max(r[3] for r in refs) + g_), W, H)
        t0 = time.perf_counter()
        dets = detections(jpg, R)
        ms['det'] = ms.get('det', 0) + 1e3 * (time.perf_counter() - t0)
        best, bs = None, -1e9
        a0 = bw * bh
        for d in dets:
            b = d['box']
            ov = max(iou(b, r) for r in refs)
            dist = min(math.hypot(*(p - q for p, q in zip(_c(b), _c(r)))) for r in refs) / max(bw, bh, 1.0)
            ar = (b[2] - b[0]) * (b[3] - b[1]) / max(a0, 1.0)
            if not (ov >= DET_GATE or dist <= DET_DIST * (1 + tr.coast)) or not (DET_SIZE[0] <= ar <= DET_SIZE[1]):
                continue
            sc_ = d['conf'] + ov - dist + (0.2 if tr.cls is None or d['cls'] == tr.cls else -0.3)
            if sc_ > bs:
                best, bs = d, sc_
        if best is not None:
            new, how, mask = tuple(best['box']), 'yolo', best.get('mask')
            res.update(conf=float(best['conf']), cls=int(best['cls']))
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
        ok = (score >= NCC_OK and not res['with_bg']) if nn else \
            (score >= NCC_LOST and not (res['with_bg'] and score < NCC_OK))
        if ok:
            new, how = ncc_box, 'ncc'
    if new is None:
        if vis < VIS_OUT:                       # nothing to coast on inside the frame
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
        tr.box = tuple(float(v) for v in pred)
        res.update(box=tuple(int(round(v)) for v in _clip(pred, W, H)), how='coast')
        return res
    else:
        tr.coast = 0
        (ox, oy), (nx, ny) = _c(tr.box), _c(new)
        tr.v = (V_KEEP * tr.v[0] + (1 - V_KEEP) * (nx - ox), V_KEEP * tr.v[1] + (1 - V_KEEP) * (ny - oy))
    tr.update_template(g, new, mask)
    tr.box = tuple(float(v) for v in new)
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
    ok = [d for d in dets if d['conf'] >= REACQ_CONF and (tr.cls is None or int(d['cls']) == tr.cls)
          and DET_SIZE[0] <= (d['box'][2] - d['box'][0]) * (d['box'][3] - d['box'][1]) / a0 <= DET_SIZE[1]]
    return max(ok, key=lambda d: d['conf']) if ok else None


def _grey(jpg):
    return tjdec.decode_gray(jpg, None, scale=SC)


class _Ahead:
    """the frames' reads and 1/SC grey decodes, run ahead of the tracker on a few worker threads in the order
    the tracker visits the frames. The decode is most of a frame's cost when it runs inline; TurboJPEG handles
    are per thread (field/tjdec.py) and ctypes releases the GIL, so the decodes overlap the tracker's own work.
    get(i) -> (jpg, W, H, g, ms): the results of read(i) and _grey(jpg), whichever thread ran them.
    drop(i): frame i is not needed (its job is cancelled when it has not started)."""

    def __init__(self, read, order, ahead=AHEAD):
        self.read, self.todo, self.fut, self.gone = read, list(order), {}, set()
        self.n = max(0, min(int(ahead), (os.cpu_count() or 2) - 1))
        self.ex = ThreadPoolExecutor(self.n, thread_name_prefix='track-ahead') if self.n else None
        self._fill()

    def _job(self, i):
        t0 = time.perf_counter()
        jpg, W, H = self.read(i)
        t1 = time.perf_counter()
        g = _grey(jpg)
        return jpg, W, H, g, dict(read=1e3 * (t1 - t0), decode=1e3 * (time.perf_counter() - t1))

    def _fill(self):
        while self.ex and self.todo and len(self.fut) < self.n:
            i = self.todo.pop(0)
            if i not in self.gone:
                self.fut[i] = self.ex.submit(self._job, i)

    def get(self, i):
        f = self.fut.pop(i, None)
        if f is None:                            # not scheduled: no worker threads, or asked out of order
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


def track(read, n, seed_i, seed_box, nn=True, seed_mask=None, seed_cls=None):
    """follow seed_box (full-res px) on frame seed_i through frames 0 .. n-1 of a burst.
    read(i) -> (jpeg bytes, W, H): the frame's full-size embedded JPEG (field/cr3.read_cr3).
    nn: combined tracker (YOLO association, classic fallback); False: classic only.
    seed_mask: bool mask covering seed_box (e.g. a YOLO segmentation mask), else the CPU finder's mask.
    The track ends when the subject leaves the frame (how 'out': the prediction runs mostly out of the frame
    and nothing inside holds the subject) or is not found for MAX_COAST frames in a row ('lost'); those frames
    have no box. The combined tracker takes the subject up again ('reacquired') when a whole-frame detection
    of its class is sure enough (REACQ_CONF) and about its last size; the classic tracker stays out or lost.
    -> list of n dicts: box (ints or None), how (seed / yolo / ncc / coast / out / lost / reacquired), ncc,
    second, conf, cls, vis (share of the prediction inside the frame), ms"""
    if _load() is None:
        raise Unavailable(_state)
    out = [None] * n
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
    ah = _Ahead(read, [i for rng in dirs for i in rng])      # the next frames decode during the seed's work
    try:
        _seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, nn, seed_mask, seed_cls, t0, t1)
    finally:
        ah.close()
    return out


def _seeded(ah, dirs, out, jpg, W, H, seed_i, seed_box, nn, seed_mask, seed_cls, t0, t1):
    """track() from its seed frame on: the seed's grey image, mask and class, then both directions"""
    g0 = _grey(jpg)
    t2 = time.perf_counter()
    if seed_mask is None:
        if nn:                                   # the detection that matches the seed gives its mask and class
            b = seed_box
            gw = 0.25 * max(b[2] - b[0], b[3] - b[1])
            ds = detections(jpg, _clip((b[0] - gw, b[1] - gw, b[2] + gw, b[3] + gw), W, H))
            ds = [d for d in ds if iou(d['box'], b) >= 0.5]
            if ds:
                d = max(ds, key=lambda d: iou(d['box'], b))
                seed_mask, seed_cls = d.get('mask'), int(d['cls'])
                if seed_mask is not None:            # the detection's mask covers its box: move it onto seed_box
                    seed_mask = _remap_mask(seed_mask, d['box'], b)
        if seed_mask is None:
            seed_mask = finder_mask(jpg, seed_box, W, H)
    t3 = time.perf_counter()
    out[seed_i] = dict(box=tuple(int(round(v)) for v in seed_box), how='seed', ncc=1.0, second=None, conf=None,
                       cls=seed_cls, ms=dict(read=1e3 * (t1 - t0), decode=1e3 * (t2 - t1), seed=1e3 * (t3 - t2)))
    for rng in dirs:
        _follow(ah, rng, out, g0, seed_box, seed_mask, seed_cls, nn)


def _follow(ah, rng, out, g0, seed_box, seed_mask, seed_cls, nn):
    """track() in one direction: frames rng (in order) from the seed, results into out"""
    tr = _Track(g0, seed_box, seed_mask, seed_cls)
    gp = g0
    for i in rng:
        if tr.state is not None and not nn:         # the classic tracker does not take a subject up again
            for j in rng[rng.index(i):]:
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
            out[i] = dict(box=tuple(int(round(v)) for v in d['box']), how='reacquired', ncc=None, second=None,
                          conf=float(d['conf']), cls=int(d['cls']), ms=ms)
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
        out[ys0 - oy:ys1 - oy, xs0 - ox:xs1 - ox] = mask[ys0:ys1, xs0:xs1]
    return out


# ---- sharpness of a tracked box ---------------------------------------------------------------------------

ROW_KEYS = ('iso', 'Model', 'img_w', 'img_h', 'file', 'dir', 'HighISONoiseReduction', 'PictureStyle', 'Sharpness')


def measure(path, jpg, row, box, floor=None):
    """the AF analysis of the cpp box backend on box instead of the AF box: the library's box features and its
    box-only p (cppmodel.lib_band), the merged model's RAW features (rawgate.add_to_row, when its noise gate is
    on) and the merged P(sharp) with its band (field/merged.py). row: the frame's stored row (iso, Model);
    floor: the burst's contrast floor (the scored row's 'floor'), so es is the burst's focus score measured on
    this box; None: the first floor with a value. Display only: nothing is stored.
    -> dict(box, lib_p, lib_band, p, band, model, es, raw_gate, raw_why, ms) or dict(box, error)"""
    from field import boxbackend, burst, cppmodel, fastsharp, merged, rawgate, sharp
    t0 = time.perf_counter()
    W, H, _ = tjdec.header(jpg)
    ib = (max(0, int(round(box[0]))), max(0, int(round(box[1]))), min(W, int(round(box[2]))), min(H, int(round(box[3]))))
    if ib[2] - ib[0] < 32 or ib[3] - ib[1] < 32:
        return dict(box=ib, error='the box is under 32 px a side')
    try:
        iso = float(row.get('iso'))
    except (TypeError, ValueError):
        iso = float('nan')
    R, b = sharp.region(ib, W, H)
    mg = boxbackend.cpp_box_measure.margin
    Rd = (max(0, min(R[0], ib[0] - mg)) & ~1, max(0, min(R[1], ib[1] - mg)) & ~1,
          min(W, max(R[2], ib[2] + mg)), min(H, max(R[3], ib[3] + mg)))
    crop_d = tjdec.decode_gray(jpg, Rd)
    crop = crop_d[R[1] - Rd[1]:R[3] - Rd[1], R[0] - Rd[0]:R[2] - Rd[0]]
    t1 = time.perf_counter()
    r = {k: row.get(k) for k in ROW_KEYS}
    r.update(af_mode='single', af_boxes='%d,%d,%d,%d' % ib, iso=iso)
    r.update(fastsharp.measures(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])))
    r.update(boxbackend.cpp_box_measure(crop_d, (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1]), iso))
    t2 = time.perf_counter()
    rawgate.add_to_row(path, r) if str(path).lower().endswith('.cr3') else r.update(raw_gate='off',
                                                                                    raw_why='not a CR3')
    t3 = time.perf_counter()
    fl = floor
    try:
        fl = int(fl)
    except (TypeError, ValueError):
        fl = next((f for f in burst.FLOORS if np.isfinite(float(r.get(f'box_es{f}', np.nan)))), burst.FLOORS[0])
    feats = {k: r.get(k) for k in merged.JPEG}
    feats['es'] = r.get(f'box_es{fl}')
    lp, lb = cppmodel.lib_band(r) if cppmodel.has_features(r) else (float('nan'), 'nodata')
    feats['fa_p'] = lp
    feats.update({k: r.get(k) for k in merged.RAW})
    num = lambda v: float(v) if v is not None and np.isfinite(float(v)) else None
    out = dict(box=ib, lib_p=num(lp), lib_band=lb, es=num(feats['es']), floor=fl, raw_gate=r.get('raw_gate'),
               raw_why=r.get('raw_why'), lum_r2post=num(r.get('lum_r2post')), lum_z2_log10=num(r.get('lum_z2_log10')))
    if num(lp) is None:
        out.update(p=None, band='nodata', model=None)
    else:
        ex = merged.explain(feats, iso)
        out.update(p=ex['p'], band=merged.band(ex['p']), model=ex['model'])
    out['ms'] = dict(decode=1e3 * (t1 - t0), measure=1e3 * (t2 - t1), raw=1e3 * (t3 - t2))
    return out
