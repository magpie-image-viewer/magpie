# SPDX-License-Identifier: GPL-3.0-or-later
"""ctypes binding to the Subject Measure kernels of libsharp (include/sharp/submeasure.h): the hot loops of
focus_abs.measure_subject (tile_values, outline_points) and of subject_cpu.pack_mask (the cell grid) in C++.

The calls run without Python's global interpreter lock, so the per-frame measurement of a burst runs on several
threads at once, and they return the numpy path's numbers bit for bit (the library does each operation in the same
order and precision; tools and tests compare them). Newer exports are probed with hasattr like the other sharplib
calls: with an older library, or MAGPIE_SUBMEASURE=0, every function here returns None and the callers run their
numpy code. Nothing here imports focus_abs: the callers pass the constants.
"""

import ctypes, os

import numpy as np

from field import cppbox

NAMES = (
    'sharp_sm_tile_values',
    'sharp_sm_outline_points',
    'sharp_sm_points_take',
    'sharp_sm_points_free',
    'sharp_sm_mask_cells',
)
_lib = None
_state = None  # None: not probed; '' ok; else why the kernels are not used


def _load():
    """the library with the kernels' argtypes set, or None (status() says why)"""
    global _lib, _state
    if _state is not None:
        return _lib
    if os.environ.get('MAGPIE_SUBMEASURE', '1') == '0':
        _state = 'switched off (MAGPIE_SUBMEASURE=0)'
        return None
    lib = cppbox.load()
    if lib is None:
        _state = cppbox.error or 'libsharp not found'
        return None
    if not all(hasattr(lib, n) for n in NAMES):
        _state = 'libsharp has no Subject Measure kernels (sharp_sm_*); rebuild sharplib'
        return None
    i32, i64, f64, vp, sz = ctypes.c_int32, ctypes.c_int64, ctypes.c_double, ctypes.c_void_p, ctypes.c_ssize_t
    P = ctypes.POINTER
    lib.sharp_sm_tile_values.restype = i32
    lib.sharp_sm_tile_values.argtypes = [
        vp,
        i32,
        i32,
        sz,
        P(i32),
        vp,
        sz,
        vp,
        i32,
        i32,
        i32,
        i32,
        f64,
        i32,
        i32,
        i32,
        vp,
        vp,
        vp,
        P(i32),
    ]
    lib.sharp_sm_outline_points.restype = i32
    lib.sharp_sm_outline_points.argtypes = [
        vp,
        i32,
        i32,
        sz,
        P(i32),
        f64,
        vp,
        i32,
        vp,
        i32,
        vp,
        i32,
        f64,
        f64,
        f64,
        f64,
        i32,
        i32,
        P(vp),
        P(i64),
    ]
    lib.sharp_sm_points_take.restype = i32
    lib.sharp_sm_points_take.argtypes = [vp, vp, vp, vp, vp, vp, vp, vp]
    lib.sharp_sm_points_free.restype = None
    lib.sharp_sm_points_free.argtypes = [vp]
    lib.sharp_sm_mask_cells.restype = i32
    lib.sharp_sm_mask_cells.argtypes = [vp, i32, i32, i32, i32, vp]
    _lib, _state = lib, ''
    return lib


def available():
    """the library has the kernels and they are not switched off"""
    return _load() is not None


def status():
    """'' when available(), else why not"""
    _load()
    return _state or ''


def _image(y, box):
    """(contiguous float32 y, int32 box array) when the kernels take them, else (None, None): a float32 2-D array
    and a box inside it"""
    if y.dtype != np.float32 or y.ndim != 2:
        return None, None
    h, w = y.shape
    x0, y0, x1, y1 = (int(v) for v in box)
    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        return None, None
    return np.ascontiguousarray(y), (ctypes.c_int32 * 4)(x0, y0, x1, y1)


def tile_values(y, box, sel, taps, par):
    """focus_abs.tile_values from the library: list of (tile x0, tile y0, value) in y's px; None when the kernels
    cannot take the call (not available, a box that is not inside y, a selection of another shape). taps: (k, r) of
    the sigma 1.5 Gaussian (focus_abs._gkernel); par: (TILE, FLOOR, MIN_EDGE_PX, COH, K_RANGE, WIN_MARGIN)"""
    lib = _load()
    if lib is None:
        return None
    y, b = _image(y, box)
    if y is None:
        return None
    h, w = y.shape
    if sel is not None:
        if sel.shape != y.shape or sel.dtype != np.bool_:
            return None
        sel = np.ascontiguousarray(sel)
    k, r = taps
    k = np.ascontiguousarray(k, np.float64)
    cap = max(64, 4 * (-(-w // par[0]) * -(-h // par[0])))  # tiles fit: at most one per tile of the lattice
    n = ctypes.c_int32(0)
    for _ in range(2):
        tx, ty, v = np.empty(cap, np.int32), np.empty(cap, np.int32), np.empty(cap, np.float64)
        rc = lib.sharp_sm_tile_values(
            y.ctypes.data,
            h,
            w,
            w,
            b,
            None if sel is None else sel.ctypes.data,
            w,
            k.ctypes.data,
            r,
            par[0],
            par[1],
            par[2],
            par[3],
            par[4],
            par[5],
            cap,
            tx.ctypes.data,
            ty.ctypes.data,
            v.ctypes.data,
            ctypes.byref(n),
        )
        if rc == 0:
            m = n.value
            return list(zip(tx[:m].tolist(), ty[:m].tolist(), v[:m].tolist()))
        if n.value <= cap:  # an error other than a short array
            return None
        cap = n.value
    return None


def outline_points(y, box, sn, taps, par):
    """focus_abs.outline_points from the library: (True, dict ey, ex, nx, ny, sb, w, k) or (True, None) as the numpy
    function returns them; (False, None) when the kernels cannot take the call. taps: ((kf, rf), (kc, rc), (kj,
    rj)) of the Gaussians of sigma OB_SF, OB_SC and 3; par: (OB_SF, OB_SC, OB_AMIN, OB_RSTEP, OB_MIN_N, WIN_MARGIN)"""
    lib = _load()
    if lib is None:
        return False, None
    y, b = _image(y, box)
    if y is None:
        return False, None
    h, w = y.shape
    (kf, rf), (kc, rc), (kj, rj) = taps
    kf, kc, kj = (np.ascontiguousarray(a, np.float64) for a in (kf, kc, kj))
    out, n = ctypes.c_void_p(None), ctypes.c_int64(0)
    rcode = lib.sharp_sm_outline_points(
        y.ctypes.data,
        h,
        w,
        w,
        b,
        float(sn),
        kf.ctypes.data,
        rf,
        kc.ctypes.data,
        rc,
        kj.ctypes.data,
        rj,
        par[0],
        par[1],
        par[2],
        par[3],
        par[4],
        par[5],
        ctypes.byref(out),
        ctypes.byref(n),
    )
    if rcode != 0:
        return False, None
    if not out.value:
        return True, None
    m = n.value
    ey, ex = np.empty(m, np.int64), np.empty(m, np.int64)
    nx, ny, sb, wt = (np.empty(m, np.float64) for _ in range(4))
    kp = np.empty(m, np.uint8)
    rcode = lib.sharp_sm_points_take(
        out,
        ey.ctypes.data,
        ex.ctypes.data,
        nx.ctypes.data,
        ny.ctypes.data,
        sb.ctypes.data,
        wt.ctypes.data,
        kp.ctypes.data,
    )
    if rcode != 0:
        lib.sharp_sm_points_free(out)
        return False, None
    return True, dict(ey=ey, ex=ex, nx=nx, ny=ny, sb=sb, w=wt, k=kp.astype(bool))


def mask_cells(m, gw, gh):
    """subject_cpu.pack_mask's cell grid from the library: bool array (gh, gw), a cell set when at least half its
    pixels are; None when the kernels cannot take the call"""
    lib = _load()
    if lib is None:
        return None
    a = np.ascontiguousarray(m, np.uint8)
    h, w = a.shape
    out = np.empty((gh, gw), np.uint8)
    if lib.sharp_sm_mask_cells(a.ctypes.data, h, w, gw, gh, out.ctypes.data) != 0:
        return None
    return out.astype(bool)
