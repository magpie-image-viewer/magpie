# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional compiled kernels (field/native/focuskern.c) for focus_abs.py and sharp.py, via ctypes.

The library is looked up as field/native/libfocuskern.so (Linux), libfocuskern.dylib (macOS) or
focuskern.dll (Windows), also under field/native/build/ (CMake), or at the path in MAGPIE_NATIVE.
MAGPIE_NATIVE=0 disables it. When it is missing or fails the self-test below, every caller
uses its numpy code, which gives the same results, only slower.

On load, each kernel is run on small random arrays and compared with the numpy reference
bit for bit (a library built with fused multiply-add, for example, would differ in the last
bits). Any mismatch disables the library for the process.
"""
import ctypes, os, sys
import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_lib = None
reason = ''


def _candidates():
    env = os.environ.get('MAGPIE_NATIVE', '')
    if env == '0':
        return []
    if env:
        return [env]
    names = {'win32': ['focuskern.dll'], 'darwin': ['libfocuskern.dylib', 'libfocuskern.so']}.get(sys.platform, ['libfocuskern.so'])
    d = os.path.join(_HERE, 'native')
    out = []
    for sub in ('', 'build', os.path.join('build', 'Release')):
        out += [os.path.join(d, sub, n) for n in names]
    return out


_D = ctypes.POINTER(ctypes.c_double)
_F = ctypes.POINTER(ctypes.c_float)
_U = ctypes.POINTER(ctypes.c_ubyte)
_I = ctypes.c_int


def _load():
    global _lib, reason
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


def _selftest():
    """compare each kernel with the numpy reference on random data; disable the library on a mismatch"""
    global _lib, reason
    from . import focus_abs, sharp
    rng = np.random.default_rng(12345)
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
    except Exception as e:                       # mismatch or crash: numpy only
        _lib = None
        reason = f'self-test failed ({e}); using numpy'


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
