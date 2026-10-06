# SPDX-License-Identifier: GPL-3.0-or-later
"""Point Tracker: follow one clicked point of the subject through a burst (docs/viewer/ALGORITHMS.md).

The box trackers of field/track.py follow a subject's box. This module follows a point: the click. It cancels the
pan as far as it can and gives a path of the subject's own motion, one point per frame, from one click. It is the
sharplib Point Runner (sharp_ptrack_*: the KLT over the burst, the H3 and M2 carries, Leapfrog Steering) fed with
candidates from XFeat:

  decode      every frame once: the 1/2 grey (the NCC input), the 1/4 grey as its 2 x 2 mean (the KLT input) and the
              grey of the CR3's embedded preview JPEG (1620 x 1080) for XFeat
  XFeat       the keypoints and 64-dimension descriptors of the preview grey (ONNX on the CPU, xfeat.onnx in the models
              folder; the sparse step stays here in numpy: top-k, bicubic descriptor sampling)
  Seed Bank   the descriptors of the keypoints near the click (and near accepted points) are matched mutually against
              each frame's descriptors; the proposed points are clustered; a cluster is a candidate scored n / (n + 8).
              Each frame's candidates are made as soon as its XFeat result is in, in frame order from the seed, while
              the pool still decodes and runs XFeat on the later frames
  Point Runner  Leapfrog Steering over the candidates, steered by the box chain of the combined tracker
              (field/track.py) where it holds a detection, with the H3 carry between the anchors

Frames after the seed run forward from the seed frame, frames before it on the reversed burst; every frame gets a
point. A frame's confidence pc is 2 where a candidate was accepted as an anchor (and for the seed), 0 where the
forward and backward carries disagree (the runner took the source's point or the bridge), 1 otherwise (a soft anchor on
the carry, or a frame between anchors whose carries agree). Without xfeat.onnx or onnxruntime the runner runs in its
H3 mode (the carry from the click alone) and says so in info['why']. A sharplib without sharp_ptrack_open cannot run
the tracker at all (available() is False and status() says why). Display only: nothing here is written to a row, a level
or a cache. The functions are thread safe except for one Runner handle, which a single thread uses.
"""

import ctypes as C
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from field import cpus, imgapi, paths, tjdec

MODEL = 'xfeat.onnx'  # the model file in paths.models() (launch.py --get-models builds it)
TOP_K = 4096  # XFeat keypoints per frame
MIN_SIM = 0.82  # Seed Bank: least cosine similarity of a mutual nearest-neighbour match (XFeat's own default)
RS = 1.5  # Seed Bank: keypoints within this share of the width (%) of the click, or of an accepted point, are kept
BANK_MAX = 400  # Seed Bank: descriptors kept (the newest)
BANK_GROW = 4  # Seed Bank: a cluster of at least this many members adds the keypoints around its point
NMIN = 2  # members a cluster needs
CR = 1.5  # cluster radius, share of the width (%)
KC = 4  # clusters kept per frame
SN = 8.0  # cluster score n / (n + SN)
TAU = 0.15  # least candidate score the runner accepts
RUN = dict(mode=2, prior=2, gap=5, lam=0.5, agree=3.0, tau=TAU, pan_src=1, threads=1)  # the runner's Leapfrog Steering
RUN_H3 = dict(mode=0, pan_src=1, threads=1)  # the fallback: the H3 carry from the click
G2_BYTES = 4e9  # the 1/2 and 1/4 greys of the burst held at once; a longer burst is refused
WORKERS = 4  # frames prepared at once (decode and XFeat)
ORT_THREADS = 4  # onnxruntime threads of one XFeat call (WORKERS calls run at once)
GREY_SRC = 2  # the grey the runner reads as g2: 2 the full JPEG at DCT scale 1/2 (the shipped, parity-tested input); 0 the preview grey or 4 the full JPEG at 1/4 are faster but lose about 9 points of in-burst hit@1 and hit@3 on the crow and tit bursts (rejected)

_PTRACK = (30, 31, 32, 33)  # SHARP_STRUCT_PTRACK_PARAMS, _CAND, _INPUT, _TIMES


class Unavailable(Exception):
    """the Point Tracker cannot run (the library lacks the Point Runner, or the burst is too long for memory)"""


# ---- the library ----------------------------------------------------------------------------------------------


class Params(C.Structure):
    _fields_ = [
        ('mode', C.c_int32),
        ('patch', C.c_int32),
        ('search', C.c_int32),
        ('klt_rad', C.c_double),
        ('min_tracks', C.c_int32),
        ('hist_w', C.c_double),
        ('hist_n', C.c_int32),
        ('h3_affine', C.c_int32),
        ('seed_near', C.c_int32),
        ('seed_min', C.c_double),
        ('seed_gap', C.c_double),
        ('prior', C.c_int32),
        ('gap', C.c_int32),
        ('lam', C.c_double),
        ('agree', C.c_double),
        ('tau', C.c_double),
        ('tries', C.c_int32),
        ('rho0', C.c_double),
        ('rho1', C.c_double),
        ('chain_tol', C.c_double),
        ('ncc_t', C.c_int32),
        ('ncc_r', C.c_int32),
        ('pan_src', C.c_int32),
        ('klt_min_inl', C.c_int32),
        ('threads', C.c_int32),
    ]


class Cand(C.Structure):
    _fields_ = [('x', C.c_double), ('y', C.c_double), ('score', C.c_double), ('top', C.c_int32), ('pad', C.c_int32)]


class Input(C.Structure):
    _fields_ = [
        ('k0', C.c_int32),
        ('m', C.c_int32),
        ('x0', C.c_double),
        ('y0', C.c_double),
        ('cand', C.c_void_p),
        ('cand_off', C.c_void_p),
        ('src_xy', C.c_void_p),
        ('src_coast', C.c_void_p),
        ('chain_box', C.c_void_p),
        ('chain_det', C.c_void_p),
    ]


class Times(C.Structure):
    _fields_ = [
        ('klt', C.c_double),
        ('carry', C.c_double),
        ('refine', C.c_double),
        ('steer', C.c_double),
        ('bridge', C.c_double),
        ('total', C.c_double),
        ('h3_steps', C.c_int32),
        ('m2_steps', C.c_int32),
        ('refines', C.c_int32),
        ('carries', C.c_int32),
        ('anchors', C.c_int32),
        ('klt_tracks', C.c_int32),
    ]


_lib = None
_state = None
_lock = threading.Lock()


def _load():
    global _lib, _state
    with _lock:
        if _state is not None:
            return _lib
        from field import cppbox

        lib = cppbox.load()
        if lib is None:
            _state = cppbox.error or 'libsharp not found'
            return None
        if not hasattr(lib, 'sharp_ptrack_open'):
            _state = f'{cppbox.path} has no sharp_ptrack_open (the Point Runner); rebuild sharplib'
            return None
        try:
            for sid, cls in zip(_PTRACK, (Params, Cand, Input, Times)):
                imgapi.check_struct(lib, 'sharp', sid, cls)
        except imgapi.ImgError as e:
            _state = f'{cppbox.path}: {e}; rebuild sharplib'
            return None
        vp, i32, f64, P = C.c_void_p, C.c_int32, C.c_double, C.POINTER
        lib.sharp_ptrack_params_default.restype = i32
        lib.sharp_ptrack_params_default.argtypes = [P(Params)]
        lib.sharp_ptrack_open.restype = i32
        lib.sharp_ptrack_open.argtypes = [vp, vp, i32, f64, vp, vp, P(Params), P(vp), P(Times)]
        lib.sharp_ptrack_run.restype = i32
        lib.sharp_ptrack_run.argtypes = [vp, P(Input), vp, vp, P(Times)]
        lib.sharp_ptrack_close.restype = None
        lib.sharp_ptrack_close.argtypes = [vp]
        _lib, _state = lib, ''
        return lib


def available():
    """True when the loaded sharplib has the Point Runner"""
    return _load() is not None


def status():
    """'' when the Point Runner can run, else why not"""
    _load()
    return _state or ''


# ---- XFeat ----------------------------------------------------------------------------------------------------

_xf = None  # the onnxruntime session (None: not opened yet), or a str: why there is none
_xf_lock = threading.Lock()


def model_path():
    return paths.models() / MODEL


def xfeat_session():
    """-> the XFeat onnxruntime session (CPU), opened on the first call; None when onnxruntime or the model file is
    missing (xfeat_why() says which)"""
    global _xf
    with _xf_lock:
        if _xf is not None:
            return _xf if not isinstance(_xf, str) else None
        mp = model_path()
        if not mp.is_file():
            _xf = f'XFeat model missing ({MODEL} not in {mp.parent}); run launch.py --get-models'
            return None
        try:
            import onnxruntime as ort
        except ImportError:
            _xf = 'onnxruntime is not installed'
            return None
        try:
            so = ort.SessionOptions()
            so.intra_op_num_threads = ORT_THREADS
            so.inter_op_num_threads = 1
            so.add_session_config_entry('session.intra_op.allow_spinning', '0')
            so.log_severity_level = 3
            _xf = ort.InferenceSession(str(mp), sess_options=so, providers=['CPUExecutionProvider'])
        except Exception as e:
            _xf = f'XFeat model not loadable ({type(e).__name__}: {e})'
            return None
        return _xf


def xfeat_why():
    """'' when XFeat can run, else why not"""
    xfeat_session()
    return _xf if isinstance(_xf, str) else ''


def xfeat_reset():
    """forget the opened session (a test points MAGPIE_MODELS elsewhere between calls)"""
    global _xf
    with _xf_lock:
        _xf = None


def _bilinear(F, x, y, W, H):
    """grid_sample bilinear (align_corners False, zero padding) of F (C, h, w) at the positions x, y of an H x W
    input, the normalisation of XFeat's InterpolateSparse2d -> (N, C)"""
    Cn, h, w = F.shape
    ix = x / (W - 1) * w - 0.5
    iy = y / (H - 1) * h - 0.5
    x0, y0 = np.floor(ix).astype(int), np.floor(iy).astype(int)
    out = np.zeros((len(x), Cn), np.float32)
    for dy in (0, 1):
        for dx in (0, 1):
            xx, yy = x0 + dx, y0 + dy
            wgt = (1 - np.abs(ix - xx)) * (1 - np.abs(iy - yy))
            ok = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
            out[ok] += (F[:, yy[ok], xx[ok]].T * wgt[ok, None]).astype(np.float32)
    return out


def _cubic_w(t, A=-0.75):
    """PyTorch's bicubic weights of the 4 taps at offsets -1, 0, 1, 2 for the fraction t"""

    def c1(u):
        return ((A + 2) * u - (A + 3)) * u * u + 1

    def c2(u):
        return ((A * u - 5 * A) * u + 8 * A) * u - 4 * A

    return [c2(t + 1), c1(t), c1(1 - t), c2(2 - t)]


def _bicubic(F, x, y, W, H):
    """grid_sample bicubic (align_corners False, zero padding) -> (N, C); the map goes channel-last with a zero border
    of 2 so each of the 16 taps is one contiguous row gather"""
    Cn, h, w = F.shape
    Fp = np.zeros((h + 4, w + 4, Cn), np.float32)
    Fp[2:-2, 2:-2] = F.transpose(1, 2, 0)
    ix = x / (W - 1) * w - 0.5
    iy = y / (H - 1) * h - 0.5
    x0, y0 = np.floor(ix).astype(int), np.floor(iy).astype(int)
    wx, wy = _cubic_w(ix - x0), _cubic_w(iy - y0)
    out = np.zeros((len(x), Cn), np.float32)
    for a in range(4):
        yy = np.clip(y0 + 1 + a, 0, h + 3)
        for b in range(4):
            xx = np.clip(x0 + 1 + b, 0, w + 3)
            out += Fp[yy, xx] * (wy[a] * wx[b]).astype(np.float32)[:, None]
    return out


def post(M1, K1h, H1, mask, top_k, rw, rh):
    """XFeat's detectAndCompute after the network, in numpy: M1 (64, h, w) normalised descriptors, K1h (H, W) keypoint
    heatmap, H1 (h, w) reliability, mask (H, W) the NMS maxima above the threshold -> (keypoints (N, 2) in input px
    scaled by rw, rh, L2-normalised descriptors (N, 64)); score = heatmap x bilinear reliability, the top_k best"""
    Hh, Ww = K1h.shape
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return np.zeros((0, 2), np.float32), np.zeros((0, 64), np.float32)
    kn = K1h[
        np.clip(np.rint(ys / (Hh - 1) * Hh - 0.5).astype(int), 0, Hh - 1),
        np.clip(np.rint(xs / (Ww - 1) * Ww - 0.5).astype(int), 0, Ww - 1),
    ]
    sc = kn * _bilinear(H1[None], xs.astype(np.float64), ys.astype(np.float64), Ww, Hh)[:, 0]
    sc[(xs == 0) & (ys == 0)] = -1
    o = np.argsort(-sc, kind='stable')[:top_k]
    o = o[sc[o] > 0]
    x, y = xs[o].astype(np.float64), ys[o].astype(np.float64)
    D = _bicubic(M1, x, y, Ww, Hh)
    D /= np.maximum(np.linalg.norm(D, axis=1, keepdims=True), 1e-12)
    return np.stack([x * rw, y * rh], 1).astype(np.float32), D


def _resize_bilinear(x, h, w):
    """F.interpolate bilinear, align_corners False, no antialias; separable (rows, then columns only when the width
    changes)"""
    H, W = x.shape
    fy = np.clip((np.arange(h) + 0.5) * (H / h) - 0.5, 0, None)
    y0 = np.floor(fy).astype(int)
    ly = (fy - y0).astype(np.float32)[:, None]
    x = x[y0] * (1 - ly) + x[np.minimum(y0 + 1, H - 1)] * ly
    if w != W:
        fx = np.clip((np.arange(w) + 0.5) * (W / w) - 0.5, 0, None)
        x0 = np.floor(fx).astype(int)
        lx = (fx - x0).astype(np.float32)[None, :]
        x = x[:, x0] * (1 - lx) + x[:, np.minimum(x0 + 1, W - 1)] * lx
    return np.ascontiguousarray(x, np.float32)


def xfeat(sess, g, top_k=TOP_K):
    """XFeat on a grey image g (H, W) uint8 or float -> (keypoints (N, 2) px of g, descriptors (N, 64) float32,
    network seconds). The input is resized bilinearly to a multiple of 32 as XFeat does"""
    H, W = g.shape
    _H, _W = (H // 32) * 32, (W // 32) * 32
    x = np.asarray(g, np.float32)
    if (_H, _W) != (H, W):
        x = _resize_bilinear(x, _H, _W)
    t0 = time.perf_counter()
    M1, K1h, H1, mask = sess.run(None, {'x': x[None, None]})
    dt = time.perf_counter() - t0
    kp, ds = post(M1[0], K1h[0, 0], H1[0, 0], mask[0, 0].astype(bool), top_k, W / _W, H / _H)
    return kp, ds, dt


# ---- the Seed Bank --------------------------------------------------------------------------------------------


class Bank:
    """the seed bank: the descriptors, and the offsets to the click, of the keypoints near the click (and near accepted
    points). Per frame candidates() matches them mutually against the frame's descriptors and clusters the proposals"""

    def __init__(self, kp, ds, W):
        self.kp, self.ds, self.W = kp, ds, W
        self.d = np.zeros((0, 64), np.float32)
        self.o = np.zeros((0, 2), np.float32)

    def near(self, k, p):
        kp = self.kp[k]
        if len(kp) == 0:
            return self.d[:0], self.o[:0]
        m = np.hypot(kp[:, 0] - p[0], kp[:, 1] - p[1]) <= RS / 100 * self.W
        return self.ds[k][m], np.asarray(p, np.float32) - kp[m]

    def grow(self, k, p):
        d2, o2 = self.near(k, p)
        if len(d2):
            self.d = np.concatenate([self.d, d2])[-BANK_MAX:]
            self.o = np.concatenate([self.o, o2])[-BANK_MAX:]

    def candidates(self, k):
        """-> [(point (2,), members n, score n / (n + SN))] of frame k, the largest cluster first, at most KC"""
        kp = self.kp[k]
        if len(self.d) == 0 or len(kp) == 0:
            return []
        S = self.d @ self.ds[k].T
        j = S.argmax(1)
        ib = S.argmax(0)
        i = np.arange(len(self.d))
        ok = (ib[j] == i) & (S[i, j] >= MIN_SIM)
        if ok.sum() < NMIN:
            return []
        prop = kp[j[ok]] + self.o[ok]
        r = CR / 100 * self.W
        dd = np.hypot(prop[:, None, 0] - prop[None, :, 0], prop[:, None, 1] - prop[None, :, 1]) <= r
        left = np.ones(len(prop), bool)
        out = []
        while len(out) < KC and left.sum() >= NMIN:
            cnt = (dd & left[None, :]).sum(1) * left
            c = int(np.argmax(cnt))
            if cnt[c] < NMIN:
                break
            mem = dd[c] & left
            left &= ~mem
            n = int(mem.sum())
            out.append((np.median(prop[mem], 0), n, n / (n + SN)))
        return out


# ---- the runner -----------------------------------------------------------------------------------------------


def _ptr(a):
    return None if a is None else a.ctypes.data


class Runner:
    """one burst (or one direction of it) opened in the Point Runner: g4 and g2 are lists of 2-D uint8 arrays (the 1/4
    and 1/2 grey of every frame, each frame one array), w the frames' full width. params: dict of Params fields over
    the library defaults. The arrays stay referenced while the handle lives. One thread uses a handle."""

    def __init__(self, g4, g2, w, params):
        lib = _load()
        self.lib, self.g4, self.g2 = lib, g4, g2
        n = len(g4)
        self.v4 = (imgapi.IcImage * n)(*[imgapi.view(a)[0] for a in g4])
        self.v2 = (imgapi.IcImage * n)(*[imgapi.view(a)[0] for a in g2])
        self.p4 = (C.c_void_p * n)(*[C.addressof(v) for v in self.v4])
        self.p2 = (C.c_void_p * n)(*[C.addressof(v) for v in self.v2])
        P = Params()
        lib.sharp_ptrack_params_default(C.byref(P))
        for k, v in params.items():
            setattr(P, k, v)
        self.P = P
        self.h = C.c_void_p()
        tm = Times()
        st = lib.sharp_ptrack_open(
            C.addressof(self.p4),
            C.addressof(self.p2),
            n,
            float(w),
            None,
            None,
            C.byref(P),
            C.byref(self.h),
            C.byref(tm),
        )
        imgapi.check(lib, 'sharp', st, 'sharp_ptrack_open')
        self.klt_ms = tm.klt
        self.tracks = tm.klt_tracks

    def run(self, m, p0, cands=None, src_xy=None, coast=None, box=None, det=None):
        """-> (points (m, 2) full px, flags (m,) uint8, Times) of the frames 0 .. m - 1 from the seed point p0 on frame
        0. cands: per frame a list of (x, y, score) (all of them the source's own points)"""
        keep = []
        I = Input(0, int(m), float(p0[0]), float(p0[1]))
        if cands is not None:
            flat = [c for cs in cands for c in cs]
            arr = (Cand * max(1, len(flat)))(*[Cand(float(c[0]), float(c[1]), float(c[2]), 1, 0) for c in flat])
            off = np.zeros(m + 1, np.int32)
            off[1:] = np.cumsum([len(cs) for cs in cands])
            keep += [arr, off]
            I.cand, I.cand_off = C.addressof(arr), off.ctypes.data
        for name, a, dt in (
            ('src_xy', src_xy, np.float64),
            ('src_coast', coast, np.uint8),
            ('chain_box', box, np.float64),
            ('chain_det', det, np.uint8),
        ):
            if a is not None:
                a = np.ascontiguousarray(a, dt)
                keep.append(a)
                setattr(I, name, a.ctypes.data)
        out = np.empty((m, 2), np.float64)
        fl = np.empty(m, np.uint8)
        tm = Times()
        st = self.lib.sharp_ptrack_run(self.h, C.byref(I), out.ctypes.data, fl.ctypes.data, C.byref(tm))
        imgapi.check(self.lib, 'sharp', st, 'sharp_ptrack_run')
        return out, fl, tm

    def close(self):
        if self.h:
            self.lib.sharp_ptrack_close(self.h)
            self.h = C.c_void_p()


def confidence(flags):
    """the runner's flag bytes -> pc per frame: 2 an anchor (bit 0, not soft), 0 the carries disagree (bit 1), 1 else"""
    f = np.asarray(flags, np.uint8)
    pc = np.ones(len(f), np.int8)
    pc[(f & 1).astype(bool) & ~(f & 4).astype(bool)] = 2
    pc[(f & 2).astype(bool)] = 0
    return pc


# ---- one burst ------------------------------------------------------------------------------------------------


def _mean4(g2):
    """the 2 x 2 box mean of a grey (an odd last row or column dropped) -> uint8"""
    hh, ww = g2.shape[0] // 2 * 2, g2.shape[1] // 2 * 2
    v = g2[:hh, :ww].astype(np.uint16)
    return ((v[0::2, 0::2] + v[1::2, 0::2] + v[0::2, 1::2] + v[1::2, 1::2] + 2) >> 2).astype(np.uint8)


def _grey_half(jpg, scale=2):
    """-> (the grey of the JPEG at DCT scale 1/scale (contiguous uint8), its 2 x 2 box mean, full width, full height)"""
    W, H, _ = tjdec.header(jpg)
    g2 = np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=scale))
    return _mean4(g2), g2, int(W), int(H)


def _mem(n, W, H):
    return n * (W // 2 * (H // 2) + W // 4 * (H // 4))


def follow(read, prvw, n, seed_i, pt, boxes=None, dets=None, xf=True):
    """follow the point pt (x, y full px) of frame seed_i through frames 0 .. n - 1 of a burst.
    read(i) -> (jpeg bytes, W, H): the frame's full-size JPEG (as track.track reads it). prvw(i) -> the frame's
    preview JPEG bytes, or None (XFeat then runs on the 1/4 grey). boxes: per frame the box chain's box (x0, y0, x1,
    y1 full px) or None, dets: per frame True where the chain's box is a detection (the combined tracker's 'yolo');
    both steer the runner (prior ch3) and may be None. xf False: no XFeat (the H3 carry only).
    -> (rows, info): rows = n dicts {pt: [x, y] full px, pf: the runner's flag byte, pc: confidence 0 .. 2, see the
    module docstring}; info = dict(mode 'LF' or 'H3', why: '' or the reason for the H3 fallback, bank: descriptors
    of the first bank, anchors, ms: dict of the stage times in ms per frame (read, g2, prvw, net, post, cands, klt,
    run) and the wall time). Raises Unavailable when the library has no Point Runner or the burst is too long"""
    if _load() is None:
        raise Unavailable(_state)
    t_wall = time.perf_counter()
    boxes = boxes if boxes is not None else [None] * n
    dets = dets if dets is not None else [False] * n
    sess = xfeat_session() if xf else None
    why = '' if sess is not None else (xfeat_why() if xf else 'XFeat off')
    mode = 'LF' if sess is not None else 'H3'
    if sess is None:
        why = f'{why}; the point follows the H3 carry'
    T = dict(read=[], g2=[], prvw=[], net=[], post=[], cands=[])
    sizes = []

    # the greys are held for the whole burst (the runner reads them on every call): refuse a burst that does not fit
    jpg, W0, H0 = read(seed_i)
    pj0 = prvw(seed_i) if GREY_SRC == 0 else None
    from_prvw = pj0 is not None  # g2 is the preview grey: no frame but the seed is read in full, all share its size
    if _mem(n, W0, H0) > G2_BYTES:
        raise Unavailable(f'{n} frames of {W0} x {H0} px do not fit in memory for the Point Tracker')

    def prep(i):
        t0 = time.perf_counter()
        pj = prvw(i) if sess is not None or from_prvw else None
        pg = None
        if from_prvw:
            if pj is None:
                raise Unavailable(f'frame {i} has no preview')
            W, H = W0, H0
            t1 = time.perf_counter()
            pg = np.ascontiguousarray(tjdec.decode_gray(pj, None, scale=1))
            g2, g4 = pg, _mean4(pg)
            T['prvw'].append(time.perf_counter() - t1)
            T['g2'].append(0.0)
        else:
            jpg, W, H = read(i)
            t1 = time.perf_counter()
            g4, g2, W, H = _grey_half(jpg, GREY_SRC or 2)
            T['read'].append(t1 - t0)
            T['g2'].append(time.perf_counter() - t1)
        kp = ds = None
        if sess is not None:
            if pg is None:
                if pj is not None:
                    t3 = time.perf_counter()
                    pg = np.ascontiguousarray(tjdec.decode_gray(pj, None, scale=1))
                    T['prvw'].append(time.perf_counter() - t3)
                else:  # no preview: the 1/4 grey
                    pg = g4
            sx, sy = W / pg.shape[1], H / pg.shape[0]
            t4 = time.perf_counter()
            kp, ds, dt = xfeat(sess, pg)
            T['net'].append(dt)
            T['post'].append(time.perf_counter() - t4 - dt)
            kp = kp * np.array([sx, sy], np.float32)
        return g4, g2, W, H, kp, ds

    fwd = list(range(seed_i, n))
    rev = list(range(seed_i, -1, -1))
    order = [seed_i]
    for a, b in zip(fwd[1:] + [None] * n, rev[1:] + [None] * n):
        order += [v for v in (a, b) if v is not None]
        if len(order) >= n:
            break
    pool = ThreadPoolExecutor(max(1, min(WORKERS, cpus.usable())), thread_name_prefix='point-prep')
    futs = {i: pool.submit(prep, i) for i in order}

    def direction(idx):
        """one direction's run over the frames idx (idx[0] the seed frame) -> (points, flags, bank0, Times, klt ms)"""
        m = len(idx)
        pts, fl = np.empty((m, 2)), np.zeros(m, np.uint8)
        pts[0] = pt
        if m < 2:
            fl[0] = 1
            return pts, fl, 0, None, 0.0
        res = [futs[idx[0]].result()]
        W = res[0][2]
        cands = src = coast = None
        bank0 = 0
        if (
            sess is not None
        ):  # the candidates of a frame as soon as its XFeat result is in: they hide behind the others' decode and net
            bank = Bank([res[0][4]], [res[0][5]], W)
            bank.grow(0, np.asarray(pt, np.float64))
            bank0 = len(bank.d)
            cands = [[] for _ in range(m)]
            src = np.full((m, 2), np.nan)
            coast = np.ones(m, np.uint8)
        t_c = 0.0
        for j in range(1, m):
            r = futs[idx[j]].result()
            res.append(r)
            if sess is None:
                continue
            t0 = time.perf_counter()
            bank.kp.append(r[4])
            bank.ds.append(r[5])
            cs = bank.candidates(j)
            if cs:
                cs.sort(key=lambda c: -c[2])
                cands[j] = [(float(c[0][0]), float(c[0][1]), float(c[2])) for c in cs]
                src[j], coast[j] = cs[0][0], 0
                if cs[0][1] >= BANK_GROW:
                    bank.grow(j, cs[0][0])
            t_c += time.perf_counter() - t0
        if sess is not None:
            T['cands'].append(t_c)
        g4, g2 = [r[0] for r in res], [r[1] for r in res]
        if any(a.shape != g4[0].shape for a in g4) or any(a.shape != g2[0].shape for a in g2):
            raise Unavailable('the frames of the burst differ in size')
        box = np.nan_to_num(np.array([boxes[i] if boxes[i] is not None else (0, 0, 0, 0) for i in idx], np.float64))
        det = np.array([bool(dets[i]) and boxes[i] is not None for i in idx], np.uint8)
        R = Runner(g4, g2, W, RUN if sess is not None else RUN_H3)
        try:
            p, f, tm = R.run(m, pt, cands, src, coast, box, det)
        finally:
            R.close()
        return p, f, bank0, tm, R.klt_ms

    try:
        with ThreadPoolExecutor(2, thread_name_prefix='point-run') as ex:
            fr = ex.submit(direction, fwd)
            rr = ex.submit(direction, rev)
            outs = [fr.result(), rr.result()]
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    P = np.full((n, 2), np.nan)
    F = np.zeros(n, np.uint8)
    for idx, (p, f, _, _, _) in zip((fwd, rev), outs):
        P[idx], F[idx] = p, f
    pc = confidence(F)
    if sess is None:
        pc[:] = 1
    pc[seed_i] = 2
    rows = [
        dict(pt=[round(float(P[i, 0]), 1), round(float(P[i, 1]), 1)], pf=int(F[i]), pc=int(pc[i])) for i in range(n)
    ]
    tms = [o[3] for o in outs if o[3] is not None]
    ms = {k: 1e3 * sum(v) / n for k, v in T.items()}
    ms['klt'] = sum(o[4] for o in outs) / n
    ms['run'] = sum(t.total for t in tms) / n
    ms['wall'] = 1e3 * (time.perf_counter() - t_wall)
    info = dict(
        mode=mode,
        why=why,
        bank=outs[0][2],
        anchors=int(sum(t.anchors for t in tms)),
        ms=ms,
    )
    return rows, info
