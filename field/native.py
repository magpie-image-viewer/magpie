# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional compiled kernels (field/native/focuskern.c) for focus_abs.py, sharp.py and rawcrop.luma, via ctypes.

The library is looked up as field/native/libfocuskern.so (Linux), libfocuskern.dylib (macOS) or
focuskern.dll (Windows), also under field/native/build/ (CMake), or at the path in MAGPIE_NATIVE.
MAGPIE_NATIVE=0 disables it. When it is missing or fails the self-test below, every caller
uses its numpy code, which gives the same results, only slower.

On load, each kernel is run on small random arrays and compared with the numpy reference
bit for bit (a library built with fused multiply-add, for example, would differ in the last
bits). A mismatch turns that kernel off for the process (the focus steps as a group, the RAW
luma, the BOX resize, the demosaic); the others stay on. The BOX resize follows the installed
Pillow's pass order (Pillow 13 runs the vertical pass first for some shapes, as focuskern does
now), so with Pillow 12 or older that one kernel is off and PIL resizes.
"""

import ctypes, os, sys
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_lib = None
_luma_ok = False  # the loaded library exports fk_luma_mhc_u16 (an older build does not: rawcrop.luma uses numpy)
_box_ok = False  # the loaded library exports fk_box_resample_u8 (an older build does not: PIL resizes)
_dem_ok = False  # the loaded library exports fk_demosaic_mhc_f32 (an older build does not: rawcrop.demosaic uses numpy)
reason = ''


def _candidates():
    env = os.environ.get('MAGPIE_NATIVE', '')
    if env == '0':
        return []
    if env:
        return [env]
    names = {'win32': ['focuskern.dll'], 'darwin': ['libfocuskern.dylib', 'libfocuskern.so']}.get(
        sys.platform, ['libfocuskern.so']
    )
    d = os.path.join(_HERE, 'native')
    out = []
    for sub in ('', 'build', os.path.join('build', 'Release')):
        out += [os.path.join(d, sub, n) for n in names]
    return out


_D = ctypes.POINTER(ctypes.c_double)
_F = ctypes.POINTER(ctypes.c_float)
_U = ctypes.POINTER(ctypes.c_ubyte)
_US = ctypes.POINTER(ctypes.c_ushort)
_IP = ctypes.POINTER(ctypes.c_int)
_I = ctypes.c_int


def _load():
    global _lib, reason, _luma_ok, _dem_ok, _box_ok
    for p in _candidates():
        if not os.path.isfile(p):
            continue
        try:
            lib = ctypes.CDLL(p)
            lib.fk_version.restype = _I
            lib.fk_gblur_f64.argtypes = [_D, _I, _I, _D, _I, _D]
            lib.fk_gblur_f32.argtypes = [_F, _I, _I, _D, _I, _D]
            lib.fk_local_range_f32.argtypes = [_F, _I, _I, _I, _F]
            lib.fk_run_u8.argtypes = [_U, _I, _I, _I, _I, _I, _U]
            for f in ('fk_gblur_f64', 'fk_gblur_f32', 'fk_local_range_f32', 'fk_run_u8'):
                getattr(lib, f).restype = _I
            _luma_ok = hasattr(lib, 'fk_luma_mhc_u16')
            if _luma_ok:
                lib.fk_luma_mhc_u16.restype = _I
                lib.fk_luma_mhc_u16.argtypes = [_US, ctypes.c_long, _I, _I, _IP, _F, _F, _F, _F]
            _box_ok = hasattr(lib, 'fk_box_resample_u8')
            if _box_ok:
                _f = ctypes.c_float
                lib.fk_box_resample_u8.restype = _I
                lib.fk_box_resample_u8.argtypes = [_U, ctypes.c_long, _I, _I, _f, _f, _f, _f, _I, _I, _F]
            _dem_ok = hasattr(lib, 'fk_demosaic_mhc_f32')
            if _dem_ok:
                lib.fk_demosaic_mhc_f32.restype = _I
                lib.fk_demosaic_mhc_f32.argtypes = [_F, ctypes.c_long, _I, _I, _IP, _F]
            _lib = lib
            reason = p
            return
        except (OSError, AttributeError) as e:
            reason = f'{p}: {e}'
    if not reason:
        reason = 'disabled (MAGPIE_NATIVE=0)' if os.environ.get('MAGPIE_NATIVE') == '0' else 'not built'


def _ptr(a, t):
    return a.ctypes.data_as(t)


def gblur(a, k, r):
    """focus_abs._gblur(a, s) with the kernel k (2r+1 taps) already computed; None when not applicable"""
    if _lib is None or a.ndim != 2 or a.dtype not in (np.float32, np.float64) or 0 in a.shape:
        return None
    a = np.ascontiguousarray(a)
    k = np.ascontiguousarray(k, np.float64)
    out = np.empty(a.shape, np.float64)
    if a.dtype == np.float32:
        rc = _lib.fk_gblur_f32(_ptr(a, _F), a.shape[0], a.shape[1], _ptr(k, _D), int(r), _ptr(out, _D))
    else:
        rc = _lib.fk_gblur_f64(_ptr(a, _D), a.shape[0], a.shape[1], _ptr(k, _D), int(r), _ptr(out, _D))
    return out if rc == 0 else None


def local_range(y, k):
    """sharp.local_range(y, k) for float32 y; None when not applicable"""
    if _lib is None or y.ndim != 2 or y.dtype != np.float32 or y.shape[0] < 2 or y.shape[1] < 2:
        return None
    y = np.ascontiguousarray(y)
    out = np.empty(y.shape, np.float32)
    rc = _lib.fk_local_range_f32(_ptr(y, _F), y.shape[0], y.shape[1], int(k), _ptr(out, _F))
    return out if rc == 0 else None


def run_u8(a, k, axis, mx):
    """sharp._run(a, k, axis, np.maximum if mx else np.minimum) for 2-D uint8 a; None when not applicable"""
    if _lib is None or a.ndim != 2 or a.dtype != np.uint8 or 0 in a.shape or axis not in (0, 1):
        return None
    a = np.ascontiguousarray(a)
    out = np.empty(a.shape, np.uint8)
    rc = _lib.fk_run_u8(_ptr(a, _U), a.shape[0], a.shape[1], int(k), int(axis), 1 if mx else 0, _ptr(out, _U))
    return out if rc == 0 else None


def luma(win, cw, bk, gain, wy):
    """rawcrop._luma_np(win, cw, bk, gain, wy) for a uint16 window; None when not applicable. win: the mosaic
    (h + 4, w + 4) of the region and its 2-sample pad; cw: 2 x 2 colour index by window parity; bk, gain, wy: float32
    triples"""
    if (
        not (_lib is not None and _luma_ok)
        or win.dtype != np.uint16
        or win.ndim != 2
        or win.shape[0] < 5
        or win.shape[1] < 5
        or win.strides[1] != 2
        or win.strides[0] % 2
        or win.strides[0] < 0
    ):
        return None
    cwa = np.ascontiguousarray(cw, np.int32).reshape(4)
    bka, ga, wya = (np.ascontiguousarray(v, np.float32).reshape(3) for v in (bk, gain, wy))
    h, w = win.shape[0] - 4, win.shape[1] - 4
    out = np.empty((h, w), np.float32)
    rc = _lib.fk_luma_mhc_u16(
        win.ctypes.data_as(_US),
        win.strides[0] // 2,
        h,
        w,
        _ptr(cwa, _IP),
        _ptr(bka, _F),
        _ptr(ga, _F),
        _ptr(wya, _F),
        _ptr(out, _F),
    )
    return out if rc == 0 else None


def demosaic(m, cw):
    """rawcrop._demosaic of a float32 mosaic m (h + 4, w + 4) whose colour index is 2 x 2 periodic, cw its 2 x 2 colour
    index by parity of m's rows and columns -> float32 (3, h, w) R, G, B planes; None when not applicable"""
    if (
        not (_lib is not None and _dem_ok)
        or m.dtype != np.float32
        or m.ndim != 2
        or m.shape[0] < 5
        or m.shape[1] < 5
        or m.strides[1] != 4
        or m.strides[0] % 4
        or m.strides[0] < 0
    ):
        return None
    cwa = np.ascontiguousarray(cw, np.int32).reshape(4)
    h, w = m.shape[0] - 4, m.shape[1] - 4
    out = np.empty((3, h, w), np.float32)
    rc = _lib.fk_demosaic_mhc_f32(m.ctypes.data_as(_F), m.strides[0] // 4, h, w, _ptr(cwa, _IP), _ptr(out, _F))
    return out if rc == 0 else None


def box_resample_u8(a, size, box=None):
    """np.asarray(Image.fromarray(a).convert('F').resize(size, Image.BOX, box=box), np.float32) for a 2-D uint8 a (the
    same values: Pillow's coefficients and sums); size (ow, oh); box (x0, y0, x1, y1) or None for the whole image.
    None when not applicable"""
    if not (_lib is not None and _box_ok) or a.dtype != np.uint8 or a.ndim != 2 or 0 in a.shape:
        return None
    if a.strides[1] != 1 or a.strides[0] < a.shape[1]:
        a = np.ascontiguousarray(a)
    H, W = a.shape
    x0, y0, x1, y1 = (0, 0, W, H) if box is None else box
    ow, oh = int(size[0]), int(size[1])
    out = np.empty((oh, ow), np.float32)
    rc = _lib.fk_box_resample_u8(_ptr(a, _U), a.strides[0], H, W, x0, y0, x1, y1, ow, oh, _ptr(out, _F))
    return out if rc == 0 else None


def _selftest():
    """compare each kernel with the numpy reference on random data; a mismatch (or a crash) turns that kernel off:
    the focus steps (gblur, local_range, run_u8) turn the whole library off, the others only their own flag"""
    global _lib, reason, _luma_ok, _box_ok, _dem_ok
    from . import focus_abs, rawcrop, sharp

    rng = np.random.default_rng(12345)
    off = []
    try:
        for shape in ((37, 53), (64, 21), (5, 90)):
            y32 = (rng.random(shape) * 255).astype(np.float32)
            y64 = rng.standard_normal(shape) * 40
            for s in (1.0, 1.5, 2.0, 3.0, 4.0):
                for a in (y32, y64):
                    ref = focus_abs._gblur_np(a, s)
                    got = focus_abs._gblur(a, s)
                    if got.dtype != ref.dtype or not np.array_equal(got, ref):
                        raise ValueError(f'gblur s={s} {a.dtype} {shape}')
            if not np.array_equal(local_range(y32, sharp.K_RANGE), sharp._local_range_np(y32)):
                raise ValueError(f'local_range {shape}')
            u = (rng.random(shape) > 0.5).astype(np.uint8)
            for k in (1, 2, 5, 17, 60):
                for ax in (0, 1):
                    for mx, op in ((1, np.maximum), (0, np.minimum)):
                        if not np.array_equal(run_u8(u, k, ax, mx), sharp._run(u, k, ax, op)):
                            raise ValueError(f'run_u8 k={k} axis={ax}')
    except Exception as e:  # mismatch or crash: numpy only
        _lib = None
        reason = f'self-test failed ({e}); using numpy'
        return
    try:
        if _luma_ok:
            cws = ((0, 1, 1, 2), (1, 0, 2, 1), (1, 2, 0, 1), (2, 1, 1, 0))  # RGGB, GRBG, GBRG, BGGR
            for cw in cws:
                for h, w in ((1, 1), (1, 6), (7, 1), (6, 9), (13, 14), (20, 21)):
                    win = rng.integers(0, 16384, (h + 4, w + 4), dtype=np.uint16)
                    if rng.random() < 0.5:
                        win = np.ascontiguousarray(rng.integers(0, 16384, (h + 4, w + 9), dtype=np.uint16)[:, 2:-3])
                    bk = np.float32([512, 513.5, 511.25])
                    gain = (rng.random(3) + 0.5).astype(np.float32) / np.float32(15000)
                    wy = (rng.random(3) * 2 - 0.3).astype(np.float32)
                    ref = rawcrop._luma_np(win, np.reshape(cw, (2, 2)), bk, gain, wy)
                    got = luma(win, cw, bk, gain, wy)
                    if got is None or not np.array_equal(got.view(np.uint32), ref.view(np.uint32)):
                        raise ValueError(f'luma cfa={cw} {h}x{w}')
    except Exception as e:
        _luma_ok = False
        off.append(f'luma ({e})')
    try:
        if _box_ok:
            from PIL import Image

            for shape in ((1080, 1620), (37, 53), (64, 21), (300, 40)):
                u8 = rng.integers(0, 256, shape, dtype=np.uint8)
                H, W = shape
                for size, box in (
                    ((32, 22), None),
                    ((12, 12), (W * 0.31, H * 0.27, W * 0.62, H * 0.71)),
                    ((12, 12), (0.0, 0.5, W - 0.25, H * 1.0)),
                    ((W, 3), None),
                    ((5, H), (1.5, 0.0, W - 2.0, H * 1.0)),
                ):
                    ref = np.asarray(Image.fromarray(u8).convert('F').resize(size, Image.BOX, box=box), np.float32)
                    got = box_resample_u8(u8, size, box)
                    if got is None or not np.array_equal(got.view(np.uint32), ref.view(np.uint32)):
                        raise ValueError(f'box_resample {shape} {size} {box}')
    except Exception as e:
        _box_ok = False
        off.append(f'box_resample ({e})')
    try:
        if _dem_ok:
            for cw in ((0, 1, 1, 2), (1, 0, 2, 1), (1, 2, 0, 1), (2, 1, 1, 0)):
                for h, w in ((1, 1), (1, 6), (7, 1), (6, 9), (13, 14), (20, 21)):
                    mm = (rng.random((h + 4, w + 9)) * 1.2 - 0.1).astype(np.float32)[:, 2:-3]
                    cfa = np.reshape(cw, (2, 2))[np.arange(h + 4)[:, None] % 2, np.arange(w + 4)[None, :] % 2]
                    ref = rawcrop._demosaic(mm, cfa)
                    got = demosaic(mm, cw)
                    if got is None or any(
                        not np.array_equal(got[i].view(np.uint32), ref[i].view(np.uint32)) for i in range(3)
                    ):
                        raise ValueError(f'demosaic cfa={cw} {h}x{w}')
    except Exception as e:
        _dem_ok = False
        off.append(f'demosaic ({e})')
    if off:
        reason = f'{reason}; self-test turned off: {"; ".join(off)} (numpy / PIL for those)'


_load()
available = _lib is not None


def check():
    """run the self-test once (called lazily by focus_abs / sharp on first use); -> available"""
    global available, _checked
    if not _checked:
        _checked = True
        if _lib is not None:
            _selftest()
        available = _lib is not None
    return available


_checked = False
