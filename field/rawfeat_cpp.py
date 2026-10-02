# SPDX-License-Identifier: GPL-3.0-or-later
"""RAW fine-detail features (lum_r2post, lum_z2_log10) through the C++ library, with field/rawfeat.py as fallback.

Same functions, arguments and results as field/rawfeat.py (the numpy reference): noise_a, plane_offsets,
ob_variances, lum_features, box_window, raw_features. When libsharp (repository sharplib) loads and exports
the RAW feature API (sharp_rawfeat_version() == RAWFEAT_VERSION), the transforms and band sums run in C++
(pocketfft on the half-resolution CFA planes, double precision); otherwise every call goes to field/rawfeat.py.
The two agree to float32 precision of the numpy reference (about 1e-6).

The library is loaded through field/cppbox.py (search order boxbackend.sharplib_candidates(): MAGPIE_SHARPLIB,
else ../sharplib/build next to this repository; MAGPIE_SHARPLIB=0 turns it off). A library of the right
sharp_version() without the RAW exports (built before them) is used for the box backend as before and this
module falls back to numpy.

Inputs the C++ path does not take (a mosaic that is not integer, an argument the library rejects) go to the
numpy reference as well, so results never depend on which path ran except for rounding.
"""

import ctypes, math

import numpy as np

from field import rawfeat as _ref

RAWFEAT_VERSION = 1
E_ARG, E_SMALL = -1, -3

MARGIN, OB_ROW_PAD, ob_cols = _ref.MARGIN, _ref.OB_ROW_PAD, _ref.ob_cols
noise_a = _ref.noise_a
plane_offsets = _ref.plane_offsets
box_window = _ref.box_window

_d = ctypes.c_double


class RawFeat(ctypes.Structure):
    """sharp_rawfeat of include/sharp.h, SHARP_RAWFEAT_VERSION 1"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('width', ctypes.c_int),
        ('height', ctypes.c_int),
        ('lum_r2post', _d),
        ('lum_z2_log10', _d),
        ('z_b2', _d),
        ('z_ref', _d),
        ('s_b2', _d),
        ('s_ref', _d),
        ('r2', _d),
        ('n_b2', _d),
        ('n_ref', _d),
        ('mean', _d * 4),
        ('noise', _d * 4),
        ('a', _d),
        ('w2', _d),
        ('fft_ms', _d),
        ('total_ms', _d),
        ('reserved', _d * 8),
    ]


_lib = None
_tried = False
reason = ''  # why the C++ path is off ('' when it is on)


def _load():
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        from field import cppbox

        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: use numpy
        lib, cppbox = None, None
        reason = f'libsharp load failed: {e}'
    if lib is None:
        reason = reason or f'libsharp not available: {cppbox.error if cppbox else "?"}'
        return None
    if not hasattr(lib, 'sharp_rawfeat_version'):
        reason = f'{cppbox.path} has no RAW feature API (built before sharp_raw_lum_features)'
        return None
    try:
        lib.sharp_rawfeat_version.restype = ctypes.c_int
        v = int(lib.sharp_rawfeat_version())
        if v != RAWFEAT_VERSION:
            reason = f'{cppbox.path} has RAW feature API version {v}; this code needs {RAWFEAT_VERSION}'
            return None
        u16p, d4 = ctypes.POINTER(ctypes.c_uint16), _d * 4
        lib.sharp_raw_lum_features.restype = ctypes.c_int
        lib.sharp_raw_lum_features.argtypes = [
            u16p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_ssize_t,
            ctypes.c_int,
            d4,
            d4,
            _d,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(RawFeat),
        ]
        lib.sharp_raw_ob_variance.restype = ctypes.c_int
        lib.sharp_raw_ob_variance.argtypes = [u16p, ctypes.c_int, ctypes.c_int, ctypes.c_ssize_t, ctypes.c_int, d4]
    except (OSError, AttributeError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """the C++ path is in use (libsharp loaded with the RAW feature API)"""
    return _load() is not None


def backend():
    """'cpp' or 'numpy'"""
    return 'cpp' if available() else 'numpy'


def _cfa(ph, origin):
    (rr, rc) = plane_offsets(ph, origin)[0]
    return (rr << 1) | rc


def _u16_view(a):
    """(array, pointer, row stride in elements) of a 2-D uint16 mosaic with unit column stride, or None"""
    a = np.asarray(a)
    if a.ndim != 2 or a.dtype != np.uint16:
        return None
    if a.strides[1] != a.itemsize or a.strides[0] % a.itemsize:
        a = np.ascontiguousarray(a)
    return a, a.ctypes.data_as(ctypes.POINTER(ctypes.c_uint16)), a.strides[0] // a.itemsize


def ob_variances(ob, ph, origin=(0, 0)):
    """read-noise variance of the R, G1, G2, B planes of an optical-black strip (column means removed)"""
    lib = _load()
    v = _u16_view(ob) if lib is not None else None
    if v is not None:
        a, ptr, stride = v
        out = (_d * 4)()
        rc = lib.sharp_raw_ob_variance(ptr, a.shape[1], a.shape[0], stride, _cfa(ph, origin), out)
        if rc == 0:
            return [float(x) for x in out]
    return _ref.ob_variances(ob, ph, origin)


def _nan(H, W):
    nan = float('nan')
    return dict(lum_r2post=nan, lum_z2_log10=nan, z_B2=nan, z_REF=nan, S_B2=nan, S_REF=nan, r2=nan, H=H, W=W)


def lum_features(win, ph, black, ob, iso, origin=(0, 0), threads=1):
    """lum_r2post, lum_z2_log10 and diagnostics of one RAW window; arguments and result as
    field/rawfeat.lum_features. threads: 1 = the calling thread, 0 = up to 4 (one per CFA plane, large
    windows only), n = up to min(n, 4); ignored by the numpy fallback."""
    lib = _load()
    v = _u16_view(win) if lib is not None else None
    if v is None:
        return _ref.lum_features(win, ph, black, ob, iso, origin)
    a, ptr, stride = v
    cfa = _cfa(ph, origin)
    blk = np.broadcast_to(np.asarray(black, float), (4,))
    obv = list(ob) if np.ndim(ob) == 1 and len(ob) == 4 else ob_variances(ob, ph, origin)
    try:
        isof = float(iso)
    except (TypeError, ValueError):
        isof = math.nan
    f = RawFeat()
    rc = lib.sharp_raw_lum_features(
        ptr,
        a.shape[1],
        a.shape[0],
        stride,
        cfa,
        (_d * 4)(*blk),
        (_d * 4)(*(float(x) for x in obv)),
        isof,
        None,
        int(threads),
        ctypes.byref(f),
    )
    if rc == E_SMALL:
        return _nan(f.height, f.width)
    if rc != 0:
        return _ref.lum_features(win, ph, black, obv, iso, origin)
    return dict(
        lum_r2post=f.lum_r2post,
        lum_z2_log10=f.lum_z2_log10,
        z_B2=f.z_b2,
        z_REF=f.z_ref,
        S_B2=f.s_b2,
        S_REF=f.s_ref,
        r2=f.r2,
        H=f.height,
        W=f.width,
    )


def raw_features(path, box, iso, threads=1):
    """lum_features of a CR3's AF box (x0, y0, x1, y1 in embedded-JPEG px), read with rawpy (optional
    dependency); same as field/rawfeat.raw_features with the C++ path when available"""
    import rawpy

    with rawpy.imread(path) as r:
        s = r.sizes
        pat = np.asarray(r.raw_pattern)
        desc = r.color_desc.decode()
        ph = np.empty((2, 2), np.int8)
        for y in range(2):
            for x in range(2):
                ph[(y + s.top_margin) % 2, (x + s.left_margin) % 2] = 'RGBG'.index(desc[pat[y, x]])
        raw = r.raw_image
        oc, blk, note, _ = _ref.measure_frame(
            lambda a, b, c, d: raw[b:d, a:c],
            path,
            s.left_margin,
            s.top_margin,
            s.raw_height,
            ph,
            [float(v) for v in r.black_level_per_channel],
        )
        (sx0, sy0, sx1, sy1), (oy0, oy1) = box_window(
            box, s.crop_left_margin, s.crop_top_margin, s.raw_width, s.raw_height
        )
        win = raw[sy0:sy1, sx0:sx1].copy()
        if oc is None:
            raise ValueError(f'no optical-black strip: {note}')
        ob = raw[oy0:oy1, oc[0] : oc[1]].copy()
    black = (blk[0], blk[1], blk[3], blk[2])  # measure_frame: R, G, B, G2 -> R, G1, G2, B
    obv = ob_variances(ob, ph, (oc[0], oy0))
    return lum_features(win, ph, black, obv, iso, origin=(sx0, sy0), threads=threads)
