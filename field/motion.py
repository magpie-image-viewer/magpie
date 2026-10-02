# SPDX-License-Identifier: GPL-3.0-or-later
"""Point Trails and Motion Blobs: the motion of a burst of frames, split into the background and what moves against it.

View-only. Nothing here feeds a focus value, a band or the tracker; the motion overlay of the page (key N, GET
/api/motion) draws the result over the main image so a person can see which things moved against the background
of a panned burst. The result is a candidate list, not a decision: a later step may hand the blobs to the subject
detection as candidate boxes.

The work is done by the multi-frame KLT point tracker in sharplib (sharp_klt_*, src/klt.cpp), on the 1/4-scale
grey decode of the embedded full-size JPEGs (2048 x 1366 px for 8192 px; the tracker reduces them once more): corners
in every bucket of a grid are followed from frame to frame by pyramidal Lucas-Kanade with a forward-backward check;
every step is seeded with the global shift hypotheses (the phase-correlation peaks of the pair and the zero shift),
so a pan of more than a thousand full-size px per frame is followed; a RANSAC affine fit per step is the
background; the points whose residual motion against it is consistent over several frames are grouped into blobs
with ids that hold across frames. A subject the photographer holds still while the background moves is a blob like
any other. The library is the one cppbox loads (MAGPIE_SHARPLIB); a library without sharp_klt_open reports the
method unavailable with a rebuild message and nothing else changes.

Vectors and boxes are in full-size pixels of the unrotated frame (the page rotates the picture by the EXIF
orientation and turns the overlay with it).
"""

import ctypes
import hashlib
import json
import os
import threading
from collections import OrderedDict

import numpy as np

MOTION_V = 2  # bump when a track, the background model or a blob can change (cache key of the stored windows)
QS = 4  # grey decode scale: 1/4 of the full size (2048 x 1366 px for 8192 px)
WHOLE = 48  # a burst of up to this many frames is tracked whole; a longer one in blocks (see window())
BLOCK = 32  # frames of a block of a long burst (aligned: the block of frame i starts at i // BLOCK * BLOCK)
CONTEXT = 8  # frames tracked beyond each side of a block, so a blob has its past and future at the block's edge
BG_TRACKS = 150  # background point tracks sent to the page per window (blob tracks are all sent)
GREYS = 8  # decoded 1/4 grey frames kept in memory (a block run reuses frames across neighbouring windows)
SOFT_CAP = 400  # entries of the stored-window folder that trigger a trim of the oldest files

_lock = threading.Lock()
_grey = OrderedDict()
_lib = [None, '']  # the sharplib handle with sharp_klt_* bound (None when unavailable), the reason

_i, _f = ctypes.c_int, ctypes.c_float
MAX_SEEDS = 4  # SHARP_KLT_MAX_SEEDS


class _Params(ctypes.Structure):
    _fields_ = [
        ('reduce', _i),
        ('cell', _i),
        ('win', _i),
        ('levels', _i),
        ('min_eig', _f),
        ('fb_max', _f),
        ('res_max', _f),
        ('seeds', _i),
        ('try_all', _i),
        ('ransac', _i),
        ('tau0', _f),
        ('tau_rel', _f),
        ('edge', _i),
        ('hwin', _i),
        ('min_steps', _i),
        ('vmin', _f),
        ('outfrac', _f),
        ('link', _f),
        ('link_dv', _f),
        ('min_pts', _i),
        ('max_area', _f),
        ('gap', _i),
    ]


class _Info(ctypes.Structure):
    _fields_ = [('frames', _i), ('tracks', _i), ('blobs', _i), ('ms_track', _f), ('ms_blobs', _f)]


class _Step(ctypes.Structure):
    _fields_ = [
        ('a', _f * 6),
        ('bgx', _f),
        ('bgy', _f),
        ('ok', _i),
        ('npts', _i),
        ('ninl', _i),
        ('nseed', _i),
        ('seed_x', _f * MAX_SEEDS),
        ('seed_y', _f * MAX_SEEDS),
        ('ms', _f),
    ]


class _Blob(ctypes.Structure):
    _fields_ = [
        ('frame', _i),
        ('id', _i),
        ('x0', _f),
        ('y0', _f),
        ('x1', _f),
        ('y1', _f),
        ('npts', _i),
        ('vx', _f),
        ('vy', _f),
        ('ax', _f),
        ('ay', _f),
        ('age', _i),
        ('life', _i),
        ('held', _i),
    ]


def _sharp():
    """-> the sharplib handle with sharp_klt_* bound, or None; the reason is kept in _lib[1]"""
    with _lock:
        if _lib[0] is None:
            from field import cppbox

            lib = cppbox.load()
            if lib is None:
                _lib[1] = f'sharplib is not available: {cppbox.error or "not found"}'
            elif not hasattr(lib, 'sharp_klt_open'):
                _lib[1] = f'{cppbox.path} has no sharp_klt_open; rebuild sharplib (branch motion-klt)'
            else:
                vp, st, i = ctypes.c_void_p, ctypes.c_ssize_t, ctypes.c_int
                P = ctypes.POINTER
                lib.sharp_klt_version.restype = i
                lib.sharp_klt_version.argtypes = []
                lib.sharp_klt_params_default.restype = None
                lib.sharp_klt_params_default.argtypes = [P(_Params)]
                lib.sharp_klt_open.restype = i
                lib.sharp_klt_open.argtypes = [i, i, P(_Params), P(vp)]
                lib.sharp_klt_push.restype = i
                lib.sharp_klt_push.argtypes = [vp, vp, st]
                lib.sharp_klt_finish.restype = i
                lib.sharp_klt_finish.argtypes = [vp, P(_Info)]
                lib.sharp_klt_get.restype = i
                lib.sharp_klt_get.argtypes = [vp, vp, vp, vp, vp, vp, vp]
                lib.sharp_klt_close.restype = None
                lib.sharp_klt_close.argtypes = [vp]
                _lib[0], _lib[1] = lib, ''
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


def track(greys, w, h, progress=None, params=None):
    """Run the tracker on the grey frames (list of uint8 2-D arrays of one shape, 1/QS of the full size w x h) and
    return the window result: n frames, per step {bg: [dx, dy] (full px at the frame centre), ok, np, ni, seeds:
    [[dx, dy] ...], ms}, blobs [[frame, id, x0, y0, x1, y1, points, vx, vy, age, life, held] ...] (full px, residual
    velocity v in px per step), tracks [[f0, [x ...], [y ...], [label ...]] ...] (a track exists for the frames f0 ..
    f0 + len - 1; label: 0 background, -2 moving but in no blob, k > 0 the blob id) with every blob point and a
    BG_TRACKS-strong subsample of the others, and ms {track, blobs, frame} (sharplib time, per frame). progress(k) is
    called after each pushed frame. params is a dict of _Params field overrides (the evaluation scripts use it).
    Raises RuntimeError with the library's code when it fails."""
    lib = _sharp()
    if lib is None:
        raise RuntimeError(_lib[1])
    gh, gw = greys[0].shape
    p = _Params()
    lib.sharp_klt_params_default(ctypes.byref(p))
    for k, v in (params or {}).items():
        setattr(p, k, v)
    hd = ctypes.c_void_p()
    rc = lib.sharp_klt_open(gw, gh, ctypes.byref(p), ctypes.byref(hd))
    if rc:
        raise RuntimeError(f'sharp_klt_open failed ({rc})')
    try:
        for k, g in enumerate(greys):
            g = np.ascontiguousarray(g, dtype=np.uint8)
            rc = lib.sharp_klt_push(hd, g.ctypes.data, g.strides[0])
            if rc:
                raise RuntimeError(f'sharp_klt_push failed ({rc})')
            if progress:
                progress(k + 1)
        info = _Info()
        rc = lib.sharp_klt_finish(hd, ctypes.byref(info))
        if rc:
            raise RuntimeError(f'sharp_klt_finish failed ({rc})')
        n, nt = info.frames, info.tracks
        x, y = np.empty((nt, n), np.float32), np.empty((nt, n), np.float32)
        lab = np.empty((nt, n), np.int32)
        steps = (_Step * max(1, n - 1))()
        blobs = (_Blob * max(1, info.blobs))()
        rc = lib.sharp_klt_get(
            hd, x.ctypes.data, y.ctypes.data, None, lab.ctypes.data, ctypes.addressof(steps), ctypes.addressof(blobs)
        )
        if rc:
            raise RuntimeError(f'sharp_klt_get failed ({rc})')
    finally:
        lib.sharp_klt_close(hd)
    return _shape(info, x, y, lab, steps, blobs, w, h, gw)


def _r(v):
    return int(round(float(v)))


def _shape(info, x, y, lab, steps, blobs, w, h, gw):
    """the window result of track(): grey-px arrays and library records into full-px plain numbers"""
    n, s = info.frames, w / gw  # s: full px per grey px (QS, to the exact width)
    st = []
    for k in range(n - 1):
        r = steps[k]
        st.append(
            dict(
                bg=[round(r.bgx * s, 1), round(r.bgy * s, 1)],
                ok=int(r.ok),
                np=int(r.npts),
                ni=int(r.ninl),
                seeds=[[_r(r.seed_x[j] * s), _r(r.seed_y[j] * s)] for j in range(r.nseed)],
                ms=round(r.ms, 1),
            )
        )
    bl = []
    for k in range(info.blobs):
        b = blobs[k]
        bl.append(
            [
                int(b.frame),
                int(b.id),
                _r(b.x0 * s),
                _r(b.y0 * s),
                _r(b.x1 * s),
                _r(b.y1 * s),
                int(b.npts),
                round(b.vx * s, 1),
                round(b.vy * s, 1),
                int(b.age),
                int(b.life),
                int(b.held),
            ]
        )
    # tracks: every one that is in a blob in some frame, plus an even subsample of the others that live at least 3 frames
    live = ~np.isnan(x)
    ln = live.sum(1)
    inblob = (lab > 0).any(1)
    rest = np.flatnonzero(~inblob & (ln >= 3))
    if len(rest) > BG_TRACKS:
        rest = rest[np.linspace(0, len(rest) - 1, BG_TRACKS).astype(int)]
    tr = []
    for t in np.concatenate([np.flatnonzero(inblob), rest]):
        f = np.flatnonzero(live[t])
        if len(f) < 2:
            continue
        a, z = int(f[0]), int(f[-1]) + 1
        tr.append(
            [
                a,
                [_r(v * s) for v in x[t, a:z]],
                [_r(v * s) for v in y[t, a:z]],
                [int(v) for v in lab[t, a:z]],
            ]
        )
    return dict(
        v=MOTION_V,
        n=int(n),
        w=int(w),
        h=int(h),
        steps=st,
        blobs=bl,
        tracks=tr,
        ms=dict(track=round(info.ms_track, 1), blobs=round(info.ms_blobs, 1), frame=round(info.ms_track / n, 1)),
    )


# ---- the stored windows ------------------------------------------------------------------------------------


def _path(cache_dir, keys):
    h = hashlib.sha1(f'{MOTION_V}|{"|".join(keys)}'.encode()).hexdigest()[:24]
    return os.path.join(cache_dir, 'motion', f'{h}.json')


def stored(cache_dir, keys):
    """-> the stored result of the window of frames (their file_key list), or None (also when the file is unreadable)"""
    try:
        with open(_path(cache_dir, keys), encoding='utf-8') as f:
            r = json.load(f)
        return r if r.get('v') == MOTION_V else None
    except (OSError, ValueError):
        return None


def store(cache_dir, keys, r):
    """keep a successful result in the state folder (atomic write); an error result is never stored. The folder keeps
    about SOFT_CAP files: the oldest are removed when it grows past that."""
    if 'error' in r:
        return
    p = _path(cache_dir, keys)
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
