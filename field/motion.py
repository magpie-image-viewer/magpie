# SPDX-License-Identifier: GPL-3.0-or-later
"""Pan Diff: what moves against the background of a panned burst, and the track of a seeded target through it.

View-only. Nothing here feeds a focus value, a band or the burst tracker; the motion overlay of the page (key N, GET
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
import zlib
from collections import OrderedDict

import numpy as np

MOTION_V = 4  # bump when a pan, a blob or a target track can change (cache key of the stored windows)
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

    raw = b''.join(b'\x00' + a[r].tobytes() for r in range(h))
    png = (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0))
        + chunk(b'IDAT', zlib.compress(raw, 9))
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
