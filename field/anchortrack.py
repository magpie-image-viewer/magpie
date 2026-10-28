# SPDX-License-Identifier: GPL-3.0-or-later
"""Anchor Tracker: follow the user's box through a burst by the sharplib Point Runner's H3 carry, no neural network
(docs/viewer/ALGORITHMS.md).

The revived pure-C++ core of the Point Tracker that Magpie removed on 2026-10-06 (notes/2026-10-06-point-tracker-
removed.md). The removed tracker fed the Point Runner (sharp_ptrack_*) with XFeat candidates (an ONNX network) and kept
the Detector Tracker's box chain for the box; this one keeps only the Point Runner's own H3 mode, the carry from one
anchor point, and makes the box from it:

  decode      every frame once: the grey of the full-size JPEG at DCT scale 1/2 (the NCC input, 1/2 grey px) and its
              2 x 2 box mean (the 1/4 grey, the KLT input)
  Point Runner  sharp_ptrack_open runs the KLT over the frames (the background fit gives the camera pan of every step,
              pan_src KLT); sharp_ptrack_run in mode H3 carries the anchor, the centre of the user's box on the seed
              frame, frame by frame: an NCC search of the 128 x 128 template (1/2 grey px) cut at the point, within
              +-32 1/2 grey px of a prediction (the pan plus a blend of the local KLT motion and the recent moves), with
              the seed patch looked for near the result so the point does not drift away from the seed's look
  box         the user's box moved with the anchor: box_i = seed_box + (p_i - p_seed), the size kept

The frames after the seed run forward from it, the frames before it on the reversed burst (one runner each). A frame
whose anchor leaves the image is 'out' and so is every later frame of that direction; every other frame is 'anchor'.
H3 has no loss test: on a frame where the subject is gone the carry still places a box (on the background). A box only,
no mask, no class. Nothing here reads a row, a level or a cache: the boxes go through the same measurement path as the
other trackers' boxes (af_viewer.track_burst). The Point Runner must exist in the loaded sharplib (sharp_ptrack_open,
probed with hasattr; ABI 4); without it available() is False and status() says why.
"""

import ctypes as C
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from field import cpus, imgapi, tjdec

RUN_H3 = dict(mode=0, pan_src=1, threads=1)  # Point Runner: the H3 carry (mode 0), the pan from the KLT background (1)
G2_BYTES = 4e9  # the 1/2 and 1/4 greys of the burst held at once, bytes; a longer burst is refused
WORKERS = 4  # frames decoded at once
_PTRACK = (30, 31, 32, 33)  # SHARP_STRUCT_PTRACK_PARAMS, _CAND, _INPUT, _TIMES


class Unavailable(Exception):
    """the Anchor Tracker cannot run (the library lacks the Point Runner, or the burst is too long for memory)"""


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


class Runner:
    """one direction of a burst opened in the Point Runner: g4 and g2 are lists of 2-D uint8 arrays (the 1/4 and 1/2
    grey of every frame, frame 0 the seed), w the frames' full width in px. The arrays stay referenced while the handle
    lives. One thread uses a handle."""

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

    def run(self, m, p0):
        """-> (points (m, 2) full px, Times) of the frames 0 .. m - 1, the anchor p0 (x, y full px) on frame 0"""
        I = Input(0, int(m), float(p0[0]), float(p0[1]))
        out = np.empty((m, 2), np.float64)
        fl = np.empty(m, np.uint8)
        tm = Times()
        st = self.lib.sharp_ptrack_run(self.h, C.byref(I), out.ctypes.data, fl.ctypes.data, C.byref(tm))
        imgapi.check(self.lib, 'sharp', st, 'sharp_ptrack_run')
        return out, tm

    def close(self):
        if self.h:
            self.lib.sharp_ptrack_close(self.h)
            self.h = C.c_void_p()


# ---- one burst ------------------------------------------------------------------------------------------------


def _mean4(g2):
    """the 2 x 2 box mean of a grey (an odd last row or column dropped) -> uint8"""
    hh, ww = g2.shape[0] // 2 * 2, g2.shape[1] // 2 * 2
    v = g2[:hh, :ww].astype(np.uint16)
    return ((v[0::2, 0::2] + v[1::2, 0::2] + v[0::2, 1::2] + v[1::2, 1::2] + 2) >> 2).astype(np.uint8)


def _greys(jpg):
    """-> (the 1/4 grey, the grey at DCT scale 1/2, full width, full height) of a full-size JPEG"""
    W, H, _ = tjdec.header(jpg)
    g2 = np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=2))
    return _mean4(g2), g2, int(W), int(H)


def follow(read, n, seed_i, seed_box):
    """the Anchor Tracker over frames 0 .. n - 1 of a burst. read(i) -> (jpeg bytes, W, H), the frame's full-size JPEG
    (as track.track reads it); seed_box (x0, y0, x1, y1) full px on frame seed_i, clipped by the caller.
    -> (boxes, ms): boxes = n entries, each the box (x0, y0, x1, y1) full px as floats or None (the anchor left the
    image on this frame or an earlier one of its direction); ms = dict of the stage times in ms per frame (decode,
    klt, run) and the wall time. Raises Unavailable when the library has no Point Runner, the burst does not fit in
    memory or its frames differ in size"""
    if _load() is None:
        raise Unavailable(_state)
    t_wall = time.perf_counter()
    jpg, W0, H0 = read(seed_i)
    if n * (W0 // 2 * (H0 // 2) + W0 // 4 * (H0 // 4)) > G2_BYTES:
        raise Unavailable(f'{n} frames of {W0} x {H0} px do not fit in memory for the Anchor Tracker')
    p0 = ((seed_box[0] + seed_box[2]) / 2.0, (seed_box[1] + seed_box[3]) / 2.0)
    t_dec = []

    def prep(i):
        t0 = time.perf_counter()
        r = _greys(jpg if i == seed_i else read(i)[0])
        t_dec.append(time.perf_counter() - t0)
        return r

    fwd = list(range(seed_i, n))
    rev = list(range(seed_i, -1, -1))
    with ThreadPoolExecutor(max(1, min(WORKERS, cpus.usable())), thread_name_prefix='anchor-prep') as pool:
        g = dict(zip(range(n), pool.map(prep, range(n))))
    if any(g[i][0].shape != g[seed_i][0].shape or g[i][1].shape != g[seed_i][1].shape for i in range(n)):
        raise Unavailable('the frames of the burst differ in size')

    def direction(idx):
        """one direction's carry over the frames idx (idx[0] the seed frame) -> (points (len(idx), 2), Times or None,
        KLT ms)"""
        if len(idx) < 2:
            return np.array([p0], np.float64), None, 0.0
        R = Runner([g[i][0] for i in idx], [g[i][1] for i in idx], W0, RUN_H3)
        try:
            p, tm = R.run(len(idx), p0)
        finally:
            R.close()
        return p, tm, R.klt_ms

    with ThreadPoolExecutor(2, thread_name_prefix='anchor-run') as ex:
        outs = [f.result() for f in [ex.submit(direction, fwd), ex.submit(direction, rev)]]
    boxes = [None] * n
    bw, bh = seed_box[2] - seed_box[0], seed_box[3] - seed_box[1]
    for idx, (p, _, _) in zip((fwd, rev), outs):
        gone = False
        for i, (x, y) in zip(idx, p):
            gone = gone or not (np.isfinite(x) and np.isfinite(y) and 0 <= x < W0 and 0 <= y < H0)
            if not gone:
                boxes[i] = (x - bw / 2.0, y - bh / 2.0, x + bw / 2.0, y + bh / 2.0)
    boxes[seed_i] = tuple(float(v) for v in seed_box)
    ms = dict(
        decode=1e3 * sum(t_dec) / n,
        klt=sum(o[2] for o in outs) / n,
        run=sum(o[1].total for o in outs if o[1] is not None) / n,
        wall=1e3 * (time.perf_counter() - t_wall),
    )
    return boxes, ms
