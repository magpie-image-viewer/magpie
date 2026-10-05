# SPDX-License-Identifier: GPL-3.0-or-later
"""Pan Diff: what moves against the background of a panned burst, and the track of a seeded target through it.

View-only. Nothing here feeds a focus value, a level or the burst tracker; the motion overlay of the page (key N, GET
/api/motion) draws the result over the main image so a person can see the pan of the camera, the things that move
against the background and the path of a chosen subject. The result is a candidate list, not a decision.

The work is done by the pan-compensated differencing tracker in sharplib (sharp_pdiff_*, src/pdiff.cpp and
src/pdiff_assoc.cpp), on the 1/4-scale grey decode of the embedded full-size JPEGs (2048 x 1366 px for 8192 px).
Per frame step the global pan is found by phase correlation; the residual is the absolute difference of the frame and
the pan-warped previous frame, divided by the local gradient; a median + MAD level cuts it into a mask; cells and
connected components give the blobs of the frame, which keep ids from frame to frame. A target track starts from a
seed box and follows the best blob near its prediction; it is held while no blob fits, lost after a few held frames
and re-acquired when a blob of a fitting size shows up again. The seed is, in this order, the subject the viewer
already has cached for the window's first frame (a selection of the burst, else the frame's own subject box),
sharp_pdiff_seed_auto (the largest blob that persists over the first frames), or none (blobs only). The library is the
one cppbox loads (MAGPIE_SHARPLIB); a library without sharp_pdiff_open reports the method unavailable with a rebuild
message and nothing else changes. The tuned library defaults are used; chroma planes are not passed (the appearance
feature is off).

Anchors (anchor(), used by the viewer's /api/motion): the target track is not left to the library's seed. The viewer
hands over the burst's chain of boxes (the tracked selection, else the per-frame subject boxes: the Detector Anchor) and
the boxes the user placed (the User Anchor, Ctrl+click or Ctrl+drag in the overlay). The best blob-id track of the
window picks the chain boxes that are consistent with each other; a user box is a hard entry that is kept as it is and
makes the chain thin or thick regardless of CHAIN_SHARE; a chain box that disagrees with the track that starts from the
user boxes is dropped. Between chain frames the box is carried by the Pan Diff blobs, else held, then lost. Precedence:
user anchors, detector chain, tracked selection or subject box seed (library track), the Motion Seed, nothing.
MAGPIE_MOTION_ANCHOR=0 gives the library track only.

Motion Seed (motion_seed(), used when the window has no selection, subject seed, user anchor or chain): the target is the
blob track that moves most against the background of the whole window, seeded at its largest box, instead of the
library's automatic seed (the largest blob of the first frames). MAGPIE_MOTION_WBSEED=0 gives the library's seed.

Vectors and boxes are in full-size pixels of the unrotated frame (the page rotates the picture by the EXIF
orientation and turns the overlay with it).
"""

import base64
import ctypes
import hashlib
import json
import os
import struct
import threading
import time
import zlib
from collections import OrderedDict

import numpy as np

MOTION_V = 6  # bump when a pan, a blob or a target track can change (cache key of the stored windows)
QS = 4  # grey decode scale: 1/4 of the full size (2048 x 1366 px for 8192 px)
WHOLE = 48  # a burst of up to this many frames is tracked whole; a longer one in blocks (see window())
BLOCK = 32  # frames of a block of a long burst (aligned: the block of frame i starts at i // BLOCK * BLOCK)
CONTEXT = 8  # frames tracked beyond each side of a block, so a blob has its past and future at the block's edge
MAP_DIV = 8  # the residual map thumbnail is the residual averaged over MAP_DIV x MAP_DIV grey px (0: no maps)
MAX_SEEDS = 4  # target tracks of one window (the library takes 16)
GREYS = 8  # decoded 1/4 grey frames kept in memory (a block run reuses frames across neighbouring windows)
SOFT_CAP = 400  # entries of the stored-window folder that trigger a trim of the oldest files
STATES = ('ok', 'held', 'lost', 'reacq')  # SHARP_PDIFF_OK .. SHARP_PDIFF_REACQ

_lock = threading.Lock()
_grey = OrderedDict()
_lib = [
    None,
    '',
    1,
]  # the sharplib handle with sharp_pdiff_* bound (None when unavailable), the reason, sharp_pdiff_version()

_i, _f = ctypes.c_int, ctypes.c_float
_HYP = 4  # SHARP_PDIFF_MAX_HYP


class _Params(ctypes.Structure):
    _fields_ = [
        ('pan_reduce', _i),
        ('hyps', _i),
        ('pan_min_z', _f),
        ('eps', _f),
        ('k_sig', _f),
        ('r_floor', _f),
        ('cell', _i),
        ('cell_frac', _f),
        ('min_cells', _i),
        ('blob_gate', _f),
        ('blob_gap', _i),
        ('feat_gate', _f),
        ('gate', _f),
        ('gate_grow', _f),
        ('pick', _i),
        ('neigh', _f),
        ('str_frac', _f),
        ('str_ema', _f),
        ('lost_n', _i),
        ('size_smooth', _f),
        ('size_lo', _f),
        ('size_hi', _f),
        ('merge_max', _f),
        ('area_lo', _f),
        ('area_hi', _f),
        ('reacq_lo', _f),
        ('reacq_hi', _f),
        ('vel_smooth', _f),
        ('keep_maps', _i),
        ('map_div', _i),
    ]


class _ParamsV2(_Params):
    # sharp_pdiff_version() >= 2: the fields appended to the end of the struct (min3 residual, neighbour gate, size
    # cap, edge exit); the defaults of sharp_pdiff_params_default are the new behaviour
    _fields_ = [
        ('min3', _i),
        ('nmin', _f),
        ('size_cap', _f),
        ('exit_x', _f),
        ('exit_tol', _f),
        ('exit_reacq', _f),
    ]


class _Info(ctypes.Structure):
    _fields_ = [
        ('frames', _i),
        ('blobs', _i),
        ('targets', _i),
        ('map_w', _i),
        ('map_h', _i),
        ('ms_pan', _f),
        ('ms_resid', _f),
        ('ms_blobs', _f),
        ('ms_assoc', _f),
    ]


class _Frame(ctypes.Structure):
    _fields_ = [
        ('pan_x', _f),
        ('pan_y', _f),
        ('pan_z', _f),
        ('nhyp', _i),
        ('hyp', _i),
        ('hyp_x', _f * _HYP),
        ('hyp_y', _f * _HYP),
        ('hyp_res', _f * _HYP),
        ('level', _f),
        ('med', _f),
        ('mad', _f),
        ('nblobs', _i),
    ]


class _Blob(ctypes.Structure):
    _fields_ = [
        ('frame', _i),
        ('id', _i),
        ('x0', _f),
        ('y0', _f),
        ('x1', _f),
        ('y1', _f),
        ('area', _i),
        ('mean_res', _f),
        ('cx', _f),
        ('cy', _f),
        ('vx', _f),
        ('vy', _f),
        ('age', _i),
        ('has_feat', _i),
        ('feat', _f * 2),
    ]


class _Target(ctypes.Structure):
    _fields_ = [
        ('track', _i),
        ('frame', _i),
        ('state', _i),
        ('id', _i),
        ('x0', _f),
        ('y0', _f),
        ('x1', _f),
        ('y1', _f),
        ('nmerge', _i),
    ]


def _sharp():
    """-> the sharplib handle with sharp_pdiff_* bound, or None; the reason is kept in _lib[1]"""
    with _lock:
        if _lib[0] is None:
            from field import cppbox

            lib = cppbox.load()
            if lib is None:
                _lib[1] = f'sharplib is not available: {cppbox.error or "not found"}'
            elif not hasattr(lib, 'sharp_pdiff_open'):
                _lib[1] = f'{cppbox.path} has no sharp_pdiff_open; rebuild sharplib (main, Pan Diff Blobs)'
            else:
                vp, st, i = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int
                P = ctypes.POINTER
                lib.sharp_pdiff_version.restype = i
                lib.sharp_pdiff_version.argtypes = []
                ver = lib.sharp_pdiff_version()
                pt = _ParamsV2 if ver >= 2 else _Params  # the struct layout of the library's version
                lib.sharp_pdiff_params_default.restype = None
                lib.sharp_pdiff_params_default.argtypes = [P(pt)]
                lib.sharp_pdiff_open.restype = i
                lib.sharp_pdiff_open.argtypes = [i, i, P(pt), P(vp)]
                if hasattr(lib, 'sharp_pdiff_threads'):
                    lib.sharp_pdiff_threads.restype = i
                    lib.sharp_pdiff_threads.argtypes = [vp, i]
                lib.sharp_pdiff_push.restype = i
                lib.sharp_pdiff_push.argtypes = [vp, vp, st, vp, vp, i, i, st]
                lib.sharp_pdiff_seed.restype = i
                lib.sharp_pdiff_seed.argtypes = [vp, i, P(_f)]
                lib.sharp_pdiff_seed_auto.restype = i
                lib.sharp_pdiff_seed_auto.argtypes = [vp, P(_f)]
                lib.sharp_pdiff_finish.restype = i
                lib.sharp_pdiff_finish.argtypes = [vp, P(_Info)]
                lib.sharp_pdiff_get.restype = i
                lib.sharp_pdiff_get.argtypes = [vp, vp, vp, vp]
                lib.sharp_pdiff_map.restype = i
                lib.sharp_pdiff_map.argtypes = [vp, i, vp, st]
                lib.sharp_pdiff_close.restype = None
                lib.sharp_pdiff_close.argtypes = [vp]
                _lib[0], _lib[1], _lib[2] = lib, '', ver
        return _lib[0]


def available():
    """-> {ok, why}: whether the tracker can run here and, when not, the reason (shown by the page in the settings row)"""
    return dict(ok=_sharp() is not None, why=_lib[1])


def file_key(p):
    """-> a string naming the file's content for the caches (path, size, modified second)"""
    return f'{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'


def grey_of(key, jpg_of):
    """-> (grey uint8 at 1/QS, full width, full height) of one frame; jpg_of() returns its full-size JPEG bytes. The
    last GREYS frames stay in memory."""
    with _lock:
        if key in _grey:
            _grey.move_to_end(key)
            return _grey[key]
    from field import tjdec

    jpg = jpg_of()
    w, h, _ = tjdec.header(jpg)
    v = (np.ascontiguousarray(tjdec.decode_gray(jpg, None, scale=QS)), int(w), int(h))
    with _lock:
        _grey[key] = v
        while len(_grey) > GREYS:
            _grey.popitem(last=False)
    return v


# ---- the tracker --------------------------------------------------------------------------------------


def window(i, n):
    """-> (start, stop): the frames [start, stop) of a burst of n frames that one tracker run covers for frame i, and
    (core_start, core_stop) inside it, the frames this window answers for. A burst of up to WHOLE frames is one
    window. A longer one is cut into aligned blocks of BLOCK frames, each run with CONTEXT frames on both sides (the
    blobs of a block's first and last frames then have a past and a future); the cost of a frame is paid once per
    block plus its context, and a walk through the burst reuses the stored block."""
    if n <= WHOLE:
        return (0, n), (0, n)
    c0 = i // BLOCK * BLOCK
    c1 = min(n, c0 + BLOCK)
    return (max(0, c0 - CONTEXT), min(n, c1 + CONTEXT)), (c0, c1)


def seeds_key(seeds):
    """-> a hashable form of a seed list (boxes in full px, rounded), for the cache keys"""
    return tuple(tuple(int(round(v)) for v in b) for b in (seeds or [])[:MAX_SEEDS])


def _png(a):
    """-> the base64 text of an 8-bit grey PNG of the uint8 array a (standard library only; the page shows it as a data
    URL). Values are cut to 16 levels first: the map is a picture for the eye and the coarser grey compresses better."""
    a = (np.ascontiguousarray(a, dtype=np.uint8) >> 4) * 17
    h, w = a.shape

    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)

    raw = np.hstack([np.zeros((h, 1), np.uint8), a]).tobytes()  # filter type 0 (None) before each row
    # Run-length matching only (Z_RLE): the 16-level map is mostly runs, so this is 3-4 % smaller than level 9 and
    # about 100 times faster (0.2 against 27 ms for a 256 x 171 map, which made level 9 a third of a 32-frame
    # window's tracking time). The pixels are the same.
    z = zlib.compressobj(6, zlib.DEFLATED, 15, 8, zlib.Z_RLE)
    png = (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0))
        + chunk(b'IDAT', z.compress(raw) + z.flush())
        + chunk(b'IEND', b'')
    )
    return base64.b64encode(png).decode('ascii')


def track(greys, w, h, seeds=None, progress=None, params=None):
    """Run the tracker on the grey frames (list of uint8 2-D arrays of one shape, 1/QS of the full size w x h) and
    return the window result, all lengths in full px of the unrotated frame: n frames, seed ('subject' when seeds, a
    list of boxes [x0, y0, x1, y1] on frame 0, were given; 'auto' when the library picked one (sharp_pdiff_seed_auto);
    else 'none'), seeds (the boxes used), steps (per frame k: {pan: [dx, dy] the shift of the background from frame
    k - 1 to k, 0 for frame 0, z: its phase-correlation peak z-score, level: the residual level of the blob mask, nb:
    blobs of the frame}), blobs [[frame, id, x0, y0, x1, y1, area (cells), mean_res, vx, vy, age] ...] (v: px per frame
    step, pan included), targets (one per seed: {box0: the seed box, st: [state per frame 'ok' | 'held' | 'lost' |
    'reacq'], id: [target id per frame], b: [[x0, y0, x1, y1] per frame, all 0 when lost]}), maps (a base64 PNG of the
    residual per frame, [] when MAP_DIV is 0), map ([width, height] of the PNG), ms {pan, resid, blobs, assoc: library
    time per frame, frame: their sum}. progress(k) is called after each pushed frame. params is a dict of _Params field
    overrides (the evaluation scripts use it). Raises RuntimeError with the library's code when it fails."""
    lib = _sharp()
    if lib is None:
        raise RuntimeError(_lib[1])
    gh, gw = greys[0].shape
    sx, sy = w / gw, h / gh  # full px per grey px (QS, to the exact size)
    p = (_ParamsV2 if _lib[2] >= 2 else _Params)()
    lib.sharp_pdiff_params_default(ctypes.byref(p))
    p.keep_maps = 1 if MAP_DIV else 0
    p.map_div = MAP_DIV or 4
    for k, v in (params or {}).items():
        setattr(p, k, v)
    hd = ctypes.c_void_p()
    rc = lib.sharp_pdiff_open(gw, gh, ctypes.byref(p), ctypes.byref(hd))
    if rc:
        raise RuntimeError(f'sharp_pdiff_open failed ({rc})')
    try:
        if hasattr(lib, 'sharp_pdiff_threads'):
            lib.sharp_pdiff_threads(hd, 0)  # auto: the smaller of 8 and the hardware threads
        for k, g in enumerate(greys):
            g = np.ascontiguousarray(g, dtype=np.uint8)
            rc = lib.sharp_pdiff_push(hd, g.ctypes.data, g.strides[0], None, None, 0, 0, 0)
            if rc:
                raise RuntimeError(f'sharp_pdiff_push failed ({rc})')
            if progress:
                progress(k + 1)
        used, kind = [], 'none'
        for b in (seeds or [])[:MAX_SEEDS]:
            gb = (_f * 4)(b[0] / sx, b[1] / sy, b[2] / sx, b[3] / sy)
            if lib.sharp_pdiff_seed(hd, 0, gb) == 0:
                used.append([int(round(v)) for v in b[:4]])
                kind = 'subject'
        if not used and len(greys) >= 3:
            gb = (_f * 4)()
            if lib.sharp_pdiff_seed_auto(hd, gb) == 0:
                used.append(
                    [int(round(gb[0] * sx)), int(round(gb[1] * sy)), int(round(gb[2] * sx)), int(round(gb[3] * sy))]
                )
                kind = 'auto'
        info = _Info()
        rc = lib.sharp_pdiff_finish(hd, ctypes.byref(info))
        if rc:
            raise RuntimeError(f'sharp_pdiff_finish failed ({rc})')
        n = info.frames
        fr = (_Frame * n)()
        bl = (_Blob * max(1, info.blobs))()
        tg = (_Target * max(1, info.targets * n))()
        rc = lib.sharp_pdiff_get(hd, ctypes.addressof(fr), ctypes.addressof(bl), ctypes.addressof(tg))
        if rc:
            raise RuntimeError(f'sharp_pdiff_get failed ({rc})')
        maps = []
        if p.keep_maps and info.map_w:
            m = np.zeros((info.map_h, info.map_w), np.uint8)
            for k in range(n):
                if lib.sharp_pdiff_map(hd, k, m.ctypes.data, m.strides[0]):
                    raise RuntimeError('sharp_pdiff_map failed')
                maps.append(_png(m))
        mw, mh = info.map_w, info.map_h
    finally:
        lib.sharp_pdiff_close(hd)
    steps = [
        dict(
            pan=[round(f.pan_x * sx, 1), round(f.pan_y * sy, 1)],
            z=round(f.pan_z, 1),
            level=round(f.level, 2),
            nb=int(f.nblobs),
        )
        for f in fr
    ]
    blobs = [
        [
            int(b.frame),
            int(b.id),
            int(round(b.x0 * sx)),
            int(round(b.y0 * sy)),
            int(round(b.x1 * sx)),
            int(round(b.y1 * sy)),
            int(b.area),
            round(b.mean_res, 2),
            round(b.vx * sx, 1),
            round(b.vy * sy, 1),
            int(b.age),
        ]
        for b in bl[: info.blobs]
    ]
    targets = []
    for t in range(info.targets):
        rows = tg[t * n : (t + 1) * n]
        targets.append(
            dict(
                box0=used[t] if t < len(used) else None,
                st=[STATES[min(r.state, 3)] for r in rows],
                id=[int(r.id) for r in rows],
                b=[
                    [int(round(r.x0 * sx)), int(round(r.y0 * sy)), int(round(r.x1 * sx)), int(round(r.y1 * sy))]
                    for r in rows
                ],
            )
        )
    ms = dict(pan=info.ms_pan / n, resid=info.ms_resid / n, blobs=info.ms_blobs / n, assoc=info.ms_assoc / n)
    ms['frame'] = sum(ms.values())
    return dict(
        v=MOTION_V,
        n=int(n),
        w=int(w),
        h=int(h),
        seed=kind,
        seeds=used,
        steps=steps,
        blobs=blobs,
        targets=targets,
        maps=maps,
        map=[int(mw), int(mh)],
        ms={k: round(v, 1) for k, v in ms.items()},
    )


# ---- Detector Anchor ----------------------------------------------------------------------------------------

ANCHOR = os.environ.get('MAGPIE_MOTION_ANCHOR', '1') != '0'  # 0: the target is the library's own track (Pan Diff v2)
CHAIN_BY_MOTION = True  # the chain is picked by the best blob track (see _chain_tracks), not by box linking alone
JUMP_K = 1.0  # a chain box farther than this many box sides from its neighbours' world median is a jump and dropped
MINCHAIN = 3  # least chain frames of a window for the anchor to apply ...
CHAIN_SHARE = 0.25  # ... and least share of the window's frames: a thin chain is on a wrong object more often than not
CHAIN_GAP = 4  # chain links join boxes up to this many frames apart ...
CHAIN_K = 1.5  # ... whose world centres are within this many box sides (sqrt of the area) of each other
DOMDIAG = 1.0  # a motion box is accepted while its centre is within this many chain-box diagonals of the chain position
LOST_N = 2  # frames without a chain or motion box that are held; the next ones are lost
VIS_MIN = 0.65  # a held box whose visible share of the inset frame is below this is lost
EDGE_TOL = 150.0  # the frame is inset by this many full px for the visible share and the edge exit
SIZE_CHAIN = os.environ.get('MAGPIE_MOTION_ANCHOR_SIZE', '0') != '0'  # motion boxes take the chain's size (see anchor)
# the Pan Diff v2 target rules of sharplib used between chain frames (min3 is the library's own filter, in the blobs)
T3_NEIGH, T3_STR, T3_NMIN, T3_CAP, T3_EXIT = 0.3, 0.5, 0.25, 3.0, 0.65


def anchor_on():
    """-> whether the Detector Anchor is switched on (MAGPIE_MOTION_ANCHOR, default on)"""
    return ANCHOR


def _ctr(b):
    return np.array([(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0])


def _vis(box, w, h, t=0.0):
    """-> the share of the box that lies inside the frame inset by t px on every side"""
    a = max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])
    v = max(0.0, min(box[2], w - t) - max(box[0], t)) * max(0.0, min(box[3], h - t) - max(box[1], t))
    return v / a if a > 0 else 0.0


def _gap(a, b):
    """-> the distance in px between two boxes (0 when they overlap)"""
    return float(np.hypot(max(0.0, max(a[0], b[0]) - min(a[2], b[2])), max(0.0, max(a[1], b[1]) - min(a[3], b[3]))))


class _Track:
    """One target followed by the Pan Diff v2 rules (the library's neighbour pick, strength gate, size cap and edge exit)
    on the blobs of a window, in Python so that it can start from any box on any frame and run in either direction.
    step(blobs, pan) takes the frame's blobs ([dict(box, area, mres)]) and the pan from the previous frame in the
    direction of the run, and returns (box or None, state, why): state 'ok' | 'held' | 'lost', why 'exit' when the edge
    exit made it lost."""

    def __init__(self, seed, mres, w, h):
        self.box, self.size, self.mres = list(seed), np.array([seed[2] - seed[0], seed[3] - seed[1]], float), mres
        self.seed_size, self.w, self.h = self.size.copy(), w, h
        self.v, self.misses = np.zeros(2), 0

    def step(self, blobs, pan):
        c, sz = _ctr(self.box), self.size
        pc = c + np.asarray(pan, float) + self.v
        gw = sz * 1.5 * (1 + 0.5 * self.misses)
        cand = [b for b in blobs if abs(_ctr(b['box'])[0] - pc[0]) <= gw[0] and abs(_ctr(b['box'])[1] - pc[1]) <= gw[1]]
        diag = float(np.hypot(*sz))
        meas = best = None
        if cand:
            best = max(
                cand, key=lambda g: g['area'] * g['mres'] / (1.0 + float(np.hypot(*(_ctr(g['box']) - pc))) / diag)
            )
            bm = best['area'] * best['mres']
            grp = [
                g
                for g in cand
                if g is best
                or (_gap(g['box'], best['box']) <= T3_NEIGH * diag and g['area'] * g['mres'] >= T3_NMIN * bm)
            ]
            u = [
                min(g['box'][0] for g in grp),
                min(g['box'][1] for g in grp),
                max(g['box'][2] for g in grp),
                max(g['box'][3] for g in grp),
            ]
            lo, hi = (0.3, 2.5) if self.misses > LOST_N else (0.05, 9.0)
            ar = (u[2] - u[0]) * (u[3] - u[1]) / (sz[0] * sz[1])
            gm = sum(g['area'] * g['mres'] for g in grp) / sum(g['area'] for g in grp)
            if lo <= ar <= hi and not (self.mres is not None and gm < T3_STR * self.mres):
                meas = u
        if meas is None:
            self.misses += 1
            self.v = self.v * 0.5
            self.box = [pc[0] - sz[0] / 2, pc[1] - sz[1] / 2, pc[0] + sz[0] / 2, pc[1] + sz[1] / 2]
            return (None, 'lost', '') if self.misses > LOST_N else (list(self.box), 'held', '')
        bb = best['box']
        msz = np.array([meas[2] - meas[0], meas[3] - meas[1]], float)
        msz = np.minimum(msz, np.maximum(T3_CAP * self.seed_size, [bb[2] - bb[0], bb[3] - bb[1]]))
        self.size = 0.5 * sz + 0.5 * np.clip(msz, 0.8 * sz, 1.25 * sz)
        self.misses = 0
        r = _ctr(meas) - pc
        self.v = self.v + 0.5 * r
        self.mres = gm if self.mres is None else 0.7 * self.mres + 0.3 * gm
        nc, s = pc + r, self.size
        self.box = [nc[0] - s[0] / 2, nc[1] - s[1] / 2, nc[0] + s[0] / 2, nc[1] + s[1] / 2]
        d, b, t = pc - c, self.box, EDGE_TOL
        out = (b[0] < t and d[0] < 0) or (b[2] > self.w - t and d[0] > 0)
        out = out or (b[1] < t and d[1] < 0) or (b[3] > self.h - t and d[1] > 0)
        if out and _vis(b, self.w, self.h, t) < T3_EXIT:
            self.misses = LOST_N + 1  # the edge exit: lost now; a re-acquisition needs a fitting blob
            return None, 'lost', 'exit'
        return list(self.box), 'ok', ''


def _chain(cands, cum):
    """-> the chain of a window, [(frame, [x0, y0, x1, y1])] in frame order, or None. cands: per frame the candidate
    boxes (full px; a frame without a subject has []); cum: the cumulative pan per frame. Candidates are linked when
    they are up to CHAIN_GAP frames apart and their world centres (the centre less the cumulative pan) are within
    CHAIN_K box sides; the linked set with the most frames is the chain, which drops the boxes that jump in world
    coordinates; of several candidates in one frame the one nearest the chain's world path at that frame stays. A chain
    of fewer than MINCHAIN frames is none."""
    nodes = [(f, [float(v) for v in b[:4]], _ctr(b) - cum[f]) for f, bs in enumerate(cands) for b in bs]
    if not nodes:
        return None
    par = list(range(len(nodes)))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    side = [float(np.sqrt(max(1.0, (nd[1][2] - nd[1][0]) * (nd[1][3] - nd[1][1])))) for nd in nodes]
    for i, a in enumerate(nodes):
        for j in range(i + 1, len(nodes)):
            b = nodes[j]
            if 0 < b[0] - a[0] <= CHAIN_GAP and float(np.hypot(*(a[2] - b[2]))) <= CHAIN_K * max(side[i], side[j]):
                par[find(i)] = find(j)
    groups = {}
    for i in range(len(nodes)):
        groups.setdefault(find(i), []).append(i)
    best = max(groups.values(), key=lambda g: (len({nodes[i][0] for i in g}), -min(nodes[i][0] for i in g)))
    frames = sorted({nodes[i][0] for i in best})
    if len(frames) < MINCHAIN:
        return None
    pick = {}
    for f in frames:  # the frames with one candidate first, then the others by the nearest world path
        at = [i for i in best if nodes[i][0] == f]
        if len(at) == 1:
            pick[f] = at[0]
    for f in frames:
        if f in pick:
            continue
        at = [i for i in best if nodes[i][0] == f]
        if pick:
            ks = sorted(pick)
            px = np.interp(f, ks, [nodes[pick[k]][2][0] for k in ks])
            py = np.interp(f, ks, [nodes[pick[k]][2][1] for k in ks])
            pick[f] = min(at, key=lambda i: float(np.hypot(nodes[i][2][0] - px, nodes[i][2][1] - py)))
        else:
            pick[f] = at[0]
    return [(f, nodes[pick[f]][1]) for f in frames]


def _iou(a, b):
    iw, ih = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    i = iw * ih
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _ov(a, b):
    """-> whether two boxes overlap enough to be the same thing: IoU of 0.1, or one centre inside the other box"""
    ca, cb = _ctr(a), _ctr(b)
    ina = b[0] <= ca[0] <= b[2] and b[1] <= ca[1] <= b[3]
    inb = a[0] <= cb[0] <= a[2] and a[1] <= cb[1] <= a[3]
    return _iou(a, b) >= 0.1 or ina or inb


def _tracks(blobs, cum, w, h, n):
    """-> the blob-id tracks of a window as dicts(fr, box, w, res, score): fr the frame numbers, box (k x 4), w the world
    centres (centre less the cumulative pan), res the mean residual per frame, score the S2path score (world path
    length x straightness x share of the window x share of frames off the frame edge); tracks of fewer than 3 frames
    are dropped."""
    b = np.asarray(blobs, float).reshape(-1, 11)
    out = []
    for i in np.unique(b[:, 1]):
        rr = b[b[:, 1] == i]
        rr = rr[np.argsort(rr[:, 0], kind='stable')]
        fr = rr[:, 0].astype(int)
        if len(fr) >= 3:
            out.append(dict(fr=fr, box=rr[:, 2:6], res=rr[:, 7], w=None))
    for t in out:
        bx = t['box']
        t['w'] = np.stack([(bx[:, 0] + bx[:, 2]) / 2, (bx[:, 1] + bx[:, 3]) / 2], 1) - cum[t['fr']]
    return out


def _score(t, w, h, n):
    ww = t['w']
    st = np.hypot(*np.diff(ww, axis=0).T)
    path = float(st.sum()) / w * 1000
    net = float(np.hypot(*(ww[-1] - ww[0]))) / w * 1000
    bx, m = t['box'], 0.01 * w
    edge = float(np.mean((bx[:, 0] <= m) | (bx[:, 1] <= m) | (bx[:, 2] >= w - m) | (bx[:, 3] >= h - m)))
    return path * (net / path if path > 0 else 0.0) * (len(t['fr']) / n) * (1 - edge)


def _chain_tracks(r, cands, cum):
    """-> the chain of a window picked by motion, [(frame, box)] or None. The subject boxes are linked into detection
    chains as in _chain (world centres within CHAIN_K box sides, up to CHAIN_GAP frames apart); blob tracks whose boxes
    overlap boxes of one chain are merged (a frame seen by two fragments keeps the stronger residual); the best merged
    track by S2path score that overlaps boxes on at least MINCHAIN frames gives the chain: on each of those frames the
    overlapping box with the best IoU. The motion decides which boxes belong together, which a linking of the boxes alone
    does not (a wrong object that sits still in the world joins the real one)."""
    n, w, h = r['n'], r['w'], r['h']
    tr = _tracks(r['blobs'], cum, w, h, n)
    if not tr:
        return None
    nodes = [(f, [float(v) for v in b[:4]], _ctr(b) - cum[f]) for f, bs in enumerate(cands) for b in bs]
    side = [float(np.sqrt(max(1.0, (nd[1][2] - nd[1][0]) * (nd[1][3] - nd[1][1])))) for nd in nodes]
    par = list(range(len(nodes)))

    def find(p, a):
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return a

    for i, a in enumerate(nodes):
        for j in range(i + 1, len(nodes)):
            b = nodes[j]
            if 0 < b[0] - a[0] <= CHAIN_GAP and float(np.hypot(*(a[2] - b[2]))) <= CHAIN_K * max(side[i], side[j]):
                par[find(par, i)] = find(par, j)
    tp, owner = list(range(len(tr))), {}
    for ti, t in enumerate(tr):
        for f, bx in zip(t['fr'], t['box']):
            for ni, nd in enumerate(nodes):
                if nd[0] == f and _ov(bx, nd[1]):
                    g = find(par, ni)
                    if g in owner:
                        tp[find(tp, ti)] = find(tp, owner[g])
                    else:
                        owner[g] = ti
    groups = {}
    for ti in range(len(tr)):
        groups.setdefault(find(tp, ti), []).append(ti)
    merged = []
    for g in groups.values():
        ts = [tr[i] for i in g]
        fr, res = np.concatenate([t['fr'] for t in ts]), np.concatenate([t['res'] for t in ts])
        box, ww = np.concatenate([t['box'] for t in ts]), np.concatenate([t['w'] for t in ts])
        o = np.lexsort((-res, fr))  # frame, then the strongest residual first
        fr, res, box, ww = fr[o], res[o], box[o], ww[o]
        k = np.r_[True, np.diff(fr) > 0]
        merged.append(dict(fr=fr[k], box=box[k], res=res[k], w=ww[k]))
    merged = [t for t in merged if len(t['fr']) >= 3]
    merged.sort(key=lambda t: -_score(t, w, h, n))
    for t in merged:
        ch = []
        for f, bx in zip(t['fr'], t['box']):
            c = [b for b in cands[f] if _ov(bx, b)]
            if c:
                ch.append((int(f), [float(v) for v in max(c, key=lambda b: _iou(bx, b))[:4]]))
        ch = _drop_jumps(ch, cum)
        if len(ch) >= MINCHAIN:
            return ch
    return None


def _drop_jumps(ch, cum):
    """-> the chain without its jumps: repeatedly the box whose world centre is farthest from the median world centre of
    its (up to) four nearest chain neighbours in frame order, while that distance exceeds JUMP_K box sides"""
    ch = list(ch)
    while len(ch) > MINCHAIN:
        wc = np.array([_ctr(b) - cum[f] for f, b in ch])
        fr = np.array([f for f, _ in ch])
        worst, wd = -1, 0.0
        for i, (f, b) in enumerate(ch):
            o = np.argsort(np.abs(fr - f) + (np.arange(len(ch)) == i) * 1e6, kind='stable')[:4]
            d = float(np.hypot(*(wc[i] - np.median(wc[o], axis=0)))) / float(
                np.sqrt(max(1.0, (b[2] - b[0]) * (b[3] - b[1])))
            )
            if d > wd:
                worst, wd = i, d
        if wd <= JUMP_K:
            break
        del ch[worst]
    return ch


def _blobs_by_frame(r):
    out = [[] for _ in range(r['n'])]
    for b in r['blobs']:
        out[b[0]].append(dict(box=[b[2], b[3], b[4], b[5]], area=float(b[6]), mres=float(b[7])))
    return out


def _run(bl, pan, w, h, f0, box, step, stop):
    """-> {frame: (box or None, state, why)} of a _Track started with box on frame f0 and run toward stop (exclusive)
    in direction step (+1 or -1). pan[k] is the shift from frame k - 1 to k; a backward step uses the negated pan."""
    g = [x['mres'] for x in bl[f0] if box[0] <= _ctr(x['box'])[0] <= box[2] and box[1] <= _ctr(x['box'])[1] <= box[3]]
    tr = _Track(box, float(np.mean(g)) if g else None, w, h)
    out, i = {}, f0 + step
    while i != stop and 0 <= i < len(bl):
        out[i] = tr.step(bl[i], pan[i] if step > 0 else -pan[i - step])
        i += step
    return out


def _with_user(ch, user, cum, bl, pan, w, h):
    """-> the chain with the user's anchors in it, [(frame, box)] in frame order. user: [(frame, box)], hard entries
    (the box on its frame as given). The detector chain boxes stay only where they continue the anchors. The anchors
    are tracked on their own, both ways (_run, up to the next anchor); a chain box on a frame where that track holds
    an ok box stays when the two overlap (_ov: the same thing) and goes when they do not (another object). On a frame
    where the track holds nothing the box stays when its world centre is within JUMP_K box sides per frame of the
    nearest kept box. So with the anchor on the bird the chain stays, and with the anchor on a leaf the bird's boxes,
    which the leaf track does not overlap, go. An anchor confirms the chain when the chain box on its frame (else the
    nearest chain box within CHAIN_GAP frames, moved by the cumulative pan to the anchor frame) overlaps it (_ov). If
    any anchor confirms the chain, every chain box stays (on an anchor frame the anchor's box wins) and the anchor
    track does not veto; the other anchors are hard entries on their own frames. Only when no anchor confirms the
    chain does the filter above run."""
    acc = {f: [float(v) for v in b[:4]] for f, b in user}
    fr = sorted(acc)
    cd = dict(ch or [])
    for f in fr:
        near = [g for g in cd if abs(g - f) <= CHAIN_GAP]
        if near:
            g = min(near, key=lambda q: abs(q - f))
            d = cum[f] - cum[g]
            bx = cd[g]
            if _ov([bx[0] + d[0], bx[1] + d[1], bx[2] + d[0], bx[3] + d[1]], acc[f]):
                return sorted({**{g: b for g, b in cd.items() if g not in acc}, **acc}.items())
    trk = {}
    for j, f in enumerate(fr):
        for step, stop in ((1, fr[j + 1] if j + 1 < len(fr) else len(bl)), (-1, fr[j - 1] if j > 0 else -1)):
            for g, (bx, st, _) in _run(bl, pan, w, h, f, acc[f], step, stop).items():
                if st == 'ok' and bx is not None:
                    trk[g] = bx
    rest = {f: b for f, b in (ch or []) if f not in acc}
    while rest:
        f = min(rest, key=lambda q: min(abs(q - a) for a in acc))
        a = min(acc, key=lambda q: abs(q - f))
        b = rest.pop(f)
        side = float(np.sqrt(max(1.0, (b[2] - b[0]) * (b[3] - b[1]))))
        if f in trk:
            keep = _ov(b, trk[f])
        else:
            keep = float(np.hypot(*((_ctr(b) - cum[f]) - (_ctr(acc[a]) - cum[a])))) <= JUMP_K * side * abs(f - a)
        if keep:
            acc[f] = b
    return sorted(acc.items())


def anchor(r, cands, user=None):
    """The Detector Anchor target of a window result r (see track()) from the per-frame subject boxes cands (see _chain)
    -> dict(targets, anchor) or None when the window has no chain. The chain frames carry the subject box as it is.
    Between them the Pan Diff blobs carry it: a _Track run from the nearest chain frame, forward and backward, whose
    box is accepted while its state is ok and its centre is within DOMDIAG chain-box diagonals of the chain position
    interpolated in world coordinates. Frames with neither a chain nor an accepted box are misses: the first LOST_N in
    a row are held (when the held box keeps VIS_MIN of the inset frame in view), the next ones and the edge exit of the
    run are lost. A held box is the last emitted chain or motion box before it, moved by the cumulative pan between
    the two frames (before the first box: the first box, moved back). The first ok frame after lost frames is
    'reacq' with the next target id. targets: one target in the shape of track() (box0 is the first chain box);
    anchor: {chain, motion, held, lost: the number of frames of each kind, user: the frames of the user's anchors}.
    user: [(frame, box)], the User Anchor: each is a hard chain entry (ok, the box as given) from which the track runs
    both ways; the detector chain stays only where it continues them (_with_user), and MINCHAIN and CHAIN_SHARE do not
    apply (one anchor is enough, with or without a detector chain)."""
    n, w, h = r['n'], r['w'], r['h']
    pan = np.array([s['pan'] for s in r['steps']], float)
    bl = _blobs_by_frame(r)
    cum = np.cumsum(pan, axis=0)
    ch = (_chain_tracks(r, cands, cum) if CHAIN_BY_MOTION else _chain(cands, cum)) if any(cands) else None
    if ch is not None and len(ch) < CHAIN_SHARE * n:
        ch = None
    if user:
        ch = _with_user(ch, user, cum, bl, pan, w, h)
    elif ch is None:
        return None
    cf = np.array([c[0] for c in ch])
    cw = np.array([_ctr(c[1]) - cum[c[0]] for c in ch])
    runs = []
    for j, (fi, bx) in enumerate(ch):
        nxt = ch[j + 1][0] if j + 1 < len(ch) else n
        prv = ch[j - 1][0] if j > 0 else -1
        runs.append((_run(bl, pan, w, h, fi, bx, 1, nxt), _run(bl, pan, w, h, fi, bx, -1, prv)))
    # per frame: the chain or accepted motion box, else a miss (exit: the run's edge exit fired on this frame)
    got, exit_at = [None] * n, set()
    for f in range(n):
        j = int(np.argmin(np.abs(cf - f)))
        fi, bx = ch[j]
        if f == fi:
            got[f] = ('chain', bx)
            continue
        run = runs[j][0 if f > fi else 1].get(f)
        if run is None:
            continue
        if run[2] == 'exit':
            exit_at.add(f)
        wx = np.array([np.interp(f, cf, cw[:, 0]), np.interp(f, cf, cw[:, 1])]) + cum[f]
        if run[1] == 'ok' and float(np.hypot(*(_ctr(run[0]) - wx))) <= DOMDIAG * float(
            np.hypot(bx[2] - bx[0], bx[3] - bx[1])
        ):
            box = run[0]
            if SIZE_CHAIN:  # the centre from the motion, the size interpolated between the chain boxes
                sw = [
                    np.interp(f, cf, [c[1][2] - c[1][0] for c in ch]),
                    np.interp(f, cf, [c[1][3] - c[1][1] for c in ch]),
                ]
                c = _ctr(box)
                box = [c[0] - sw[0] / 2, c[1] - sw[1] / 2, c[0] + sw[0] / 2, c[1] + sw[1] / 2]
            got[f] = ('motion', box)
    first = next(f for f in range(n) if got[f] is not None)
    st, ids, boxes = [], [], []
    cnt = dict(chain=0, motion=0, held=0, lost=0)
    tid, misses, was_lost = 1, 0, False
    last = (first, got[first][1])  # the nearest previous chain or motion box in time
    for f in range(n):
        kind, box = got[f] or ('', None)
        if not kind:
            misses = LOST_N + 1 if f in exit_at else misses + 1
            if f < first:  # before the first box the hold counts from the first box backward
                miss_f = first - f
            else:
                miss_f = misses
            if miss_f <= LOST_N and f not in exit_at:
                if f < first:
                    fi, bx = first, got[first][1]
                else:
                    fi, bx = last
                d = cum[f] - cum[fi]
                hb = [bx[0] + d[0], bx[1] + d[1], bx[2] + d[0], bx[3] + d[1]]
                if _vis(hb, w, h, EDGE_TOL) >= VIS_MIN:
                    kind, box = 'held', hb
        else:
            misses = 0
            last = (f, box)
        if not kind:
            st.append('lost')
            ids.append(tid)
            boxes.append([0, 0, 0, 0])
            cnt['lost'] += 1
            was_lost = f > first
            continue
        if was_lost and kind != 'held':
            tid, was_lost = tid + 1, False
            st.append('reacq')
        else:
            st.append('held' if kind == 'held' else 'ok')
        ids.append(tid)
        boxes.append([int(round(v)) for v in box])
        cnt[kind] += 1
    t = dict(box0=[int(round(v)) for v in ch[0][1]], st=st, id=ids, b=boxes)
    return dict(targets=[t], anchor=dict(cnt, user=[f for f, _ in user or []]))


# ---- Motion Seed --------------------------------------------------------------------------------------------

BG_R = 0.125  # Motion Seed: the background step of a track step is the median step of the other tracks within this share of W
BG_MIN = 3  # ... and needs at least this many other tracks on the same frame pair (else (0, 0))


def _track_steps(tr):
    """-> [(track index, frame f, world centre at f, world step f -> f + 1)] of every consecutive-frame step of every
    track of _tracks"""
    out = []
    for i, t in enumerate(tr):
        fr = t['fr']
        for j in range(len(fr) - 1):
            if fr[j + 1] == fr[j] + 1:
                out.append((i, int(fr[j]), t['w'][j], t['w'][j + 1] - t['w'][j]))
    return out


def _bg_steps(steps, rad):
    """-> (len(steps), 2) the background step of each step: the median world step of the OTHER tracks that step on the
    same frame pair with their centre within rad of this step's centre; (0, 0) with fewer than BG_MIN such tracks"""
    bg = np.zeros((len(steps), 2))
    by = {}
    for k, s in enumerate(steps):
        by.setdefault(s[1], []).append(k)
    for ks in by.values():
        c = np.array([steps[k][2] for k in ks])
        v = np.array([steps[k][3] for k in ks])
        ti = np.array([steps[k][0] for k in ks])
        for a, k in enumerate(ks):
            m = (np.hypot(*(c - c[a]).T) <= rad) & (ti != ti[a])
            if m.sum() >= BG_MIN:
                bg[k] = np.median(v[m], axis=0)
    return bg


def motion_seed(r):
    """The Motion Seed target of a window result r (see track()) -> dict(targets, info) or None when the window has no
    blob track of 3 frames. The score of a track of k frames: with s_t its world step and b_t the background step of
    that step (_bg_steps), D = |sum (s_t - b_t)| / W x 1000, Dst = D / (sum |s_t - b_t| / W x 1000), dur = k / n,
    sizecons = 1 - min(1, std / mean of the box side sqrt(w h)), edge = share of the boxes within 1 % of W of the
    frame border, ashare = mean box area / frame area; B2 = D x Dst x dur x sizecons x (1 - edge) x sqrt(ashare). The
    track with the highest B2 (the first of the blob ids on a tie) is the target. It is seeded at its largest box (the
    first on a tie) and run by _run to the last frame and back to the first; the seed frame is ok with that box, a
    frame of a held box keeps it, a frame without a box has [0, 0, 0, 0]. Target ids start at 1 and grow by 1 at each
    'reacq' frame. targets: one target in the shape of track(); info: {track: the blob id, frame: the seed frame index,
    ms}."""
    t0 = time.perf_counter()
    n, w, h = r['n'], r['w'], r['h']
    pan = np.array([s['pan'] for s in r['steps']], float)
    cum = np.cumsum(pan, axis=0)
    tr = _tracks(r['blobs'], cum, w, h, n)
    if not tr:
        return None
    b = np.asarray(r['blobs'], float).reshape(-1, 11)
    ids = [int(i) for i in np.unique(b[:, 1]) if int((b[:, 1] == i).sum()) >= 3]
    steps = _track_steps(tr)
    bg = _bg_steps(steps, BG_R * w)
    sv = np.array([s[3] for s in steps]).reshape(-1, 2)
    ti = np.array([s[0] for s in steps], int)
    m = 0.01 * w
    best, best_b2 = 0, None
    for i, t in enumerate(tr):
        bx = t['box']
        area = (bx[:, 2] - bx[:, 0]) * (bx[:, 3] - bx[:, 1])
        side = np.sqrt(np.maximum(1.0, area))
        sizecons = 1 - min(1.0, float(side.std() / side.mean()))
        edge = float(np.mean((bx[:, 0] <= m) | (bx[:, 1] <= m) | (bx[:, 2] >= w - m) | (bx[:, 3] >= h - m)))
        sel = ti == i
        rel = sv[sel] - bg[sel]
        d = float(np.hypot(*rel.sum(0))) / w * 1000 if sel.any() else 0.0
        den = float(np.hypot(*rel.T).sum()) / w * 1000 if sel.any() else 0.0
        dst = d / den if den > 0 else 0.0
        ashare = float(np.mean(area) / (w * h))
        b2 = d * dst * (len(t['fr']) / n) * sizecons * (1 - edge) * float(np.sqrt(ashare))
        if best_b2 is None or b2 > best_b2:
            best, best_b2 = i, b2
    t = tr[best]
    k = int(np.argmax((t['box'][:, 2] - t['box'][:, 0]) * (t['box'][:, 3] - t['box'][:, 1])))
    f0, box = int(t['fr'][k]), [float(v) for v in t['box'][k]]
    bl = _blobs_by_frame(r)
    st, bs = ['lost'] * n, [[0, 0, 0, 0]] * n
    st[f0], bs[f0] = 'ok', [int(round(v)) for v in box]
    for step, stop in ((1, n), (-1, -1)):
        for f, (bx, s, _) in _run(bl, pan, w, h, f0, box, step, stop).items():
            st[f], bs[f] = s, [int(round(v)) for v in bx] if bx is not None else [0, 0, 0, 0]
    tid, ident = 1, []
    for s in st:
        tid += s == 'reacq'
        ident.append(tid)
    tg = dict(box0=bs[f0], st=st, id=ident, b=bs)
    return dict(targets=[tg], info=dict(track=ids[best], frame=f0, ms=round(1e3 * (time.perf_counter() - t0), 1)))


# ---- the stored windows ------------------------------------------------------------------------------------


def _path(cache_dir, keys, seeds=()):
    h = hashlib.sha1(f'{MOTION_V}|{"|".join(keys)}|{seeds}'.encode()).hexdigest()[:24]
    return os.path.join(cache_dir, 'motion', f'{h}.json')


def stored(cache_dir, keys, seeds=()):
    """-> the stored result of the window of frames (their file_key list) with the seed boxes seeds_key(seeds), or None
    (also when the file is unreadable)"""
    try:
        with open(_path(cache_dir, keys, seeds), encoding='utf-8') as f:
            r = json.load(f)
        return r if r.get('v') == MOTION_V else None
    except (OSError, ValueError):
        return None


def store(cache_dir, keys, r, seeds=()):
    """keep a successful result in the state folder (atomic write); an error result is never stored. The folder keeps
    about SOFT_CAP files: the oldest are removed when it grows past that."""
    if 'error' in r:
        return
    p = _path(cache_dir, keys, seeds)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = f'{p}.{os.getpid()}.{threading.get_ident()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(r, f, separators=(',', ':'))
        os.replace(tmp, p)
        fs = [e for e in os.scandir(os.path.dirname(p)) if e.name.endswith('.json')]
        if len(fs) > SOFT_CAP + 100:
            for e in sorted(fs, key=lambda e: e.stat().st_mtime)[: len(fs) - SOFT_CAP]:
                os.remove(e.path)
    except OSError:
        pass  # a full disk or a read-only folder loses the cache, not the result


def cache_files(cache_dir):
    """-> the stored window files (paths), for the Caches section"""
    d = os.path.join(cache_dir, 'motion')
    try:
        return [os.path.join(d, n) for n in os.listdir(d) if n.endswith('.json')]
    except OSError:
        return []
