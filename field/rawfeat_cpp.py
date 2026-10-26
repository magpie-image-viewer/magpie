# SPDX-License-Identifier: GPL-3.0-or-later
"""RAW fine-detail features (lum_r2post, lum_z2_log10) through the C++ library, with field/rawfeat.py as fallback.

Same functions, arguments and results as field/rawfeat.py (the numpy reference): plane_offsets,
ob_variances, lum_features, box_window, raw_features. When libsharp (repository sharplib) loads and exports
the RAW feature API (sharp_raw_lum_features), the transforms and band sums run in C++
(pocketfft on the half-resolution CFA planes, double precision); otherwise every call goes to field/rawfeat.py.
The two agree to float32 precision of the numpy reference (about 1e-6).

The library is loaded through field/cppbox.py (search order boxbackend.sharplib_candidates(): MAGPIE_SHARPLIB,
else ../sharplib/build next to this repository; MAGPIE_SHARPLIB=0 is an error). A library of the right
ABI without the RAW exports (built before them) is used for the box backend as before and this
module falls back to numpy.

Inputs the C++ path does not take (a mosaic that is not integer, an argument the library rejects) go to the
numpy reference as well, so results never depend on which path ran except for rounding.
"""

import ctypes, math, warnings

import numpy as np

from field import imgapi
from field import rawfeat as _ref

E_SMALL = imgapi.IC_E_SMALL

MARGIN, OB_ROW_PAD, ob_cols = _ref.MARGIN, _ref.OB_ROW_PAD, _ref.ob_cols
plane_offsets = _ref.plane_offsets
box_window = _ref.box_window

_d = ctypes.c_double


class RawFeat(ctypes.Structure):
    """sharp_rawfeat of include/sharp/rawfeat.h (SHARP_RAWFEAT_VERSION 1)"""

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


class RawGatedCross(ctypes.Structure):
    """sharp_raw_gated_cross of include/sharp/rawcross.h (SHARP_RAWCROSS_VERSION 1)"""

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
        ('gamma', _d),
        ('mask_px', ctypes.c_int),
        ('fallback', ctypes.c_int),
        ('mean', _d * 4),
        ('noise', _d * 4),
        ('a', _d),
        ('w2', _d),
        ('w4', _d),
        ('fft_ms', _d),
        ('total_ms', _d),
        ('reserved', _d * 8),
    ]


class ObParams(ctypes.Structure):
    """sharp_ob_params of include/sharp/rawfeat.h (the constants of field/rawfeat.py, which stays their owner)"""

    _fields_ = [
        ('inset0', ctypes.c_int32),
        ('inset1', ctypes.c_int32),
        ('min_w', ctypes.c_int32),
        ('guard', ctypes.c_int32),
        ('scan_past', ctypes.c_int32),
        ('ref0', ctypes.c_int32),
        ('ref1', ctypes.c_int32),
        ('black_min_w', ctypes.c_int32),
        ('block', ctypes.c_int32),
        ('band_min', ctypes.c_int32),
        ('settle_k', _d),
        ('step_min', _d),
    ]


class ObMeasure(ctypes.Structure):
    """sharp_ob_measure of include/sharp/rawfeat.h (SHARP_OB_MEASURE_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int32),
        ('kind', ctypes.c_int32),
        ('why', ctypes.c_int32),
        ('has_black', ctypes.c_int32),
        ('has_cols', ctypes.c_int32),
        ('cols', ctypes.c_int32 * 2),
        ('black_cols', ctypes.c_int32 * 2),
        ('edge', ctypes.c_int32),
        ('skip', ctypes.c_int32),
        ('black', _d * 4),
        ('reserved', _d * 4),
    ]


_lib = None
_tried = False
reason = ''  # why the C++ path is off ('' when it is on)
gated_reason = ''  # why the gated cross path is off ('' when it is on); the rest of the C++ path stays on
_GATED_VERSION = 1  # SHARP_RAWCROSS_VERSION of include/sharp/rawcross.h
_GATED_STRUCT_ID = 40  # SHARP_STRUCT_RAW_GATED_CROSS of include/sharp/core.h (a library from before it answers 0)
_gated_size_known = False  # the library reports the size of its gated struct, so no guard bytes are needed
_GUARD = 64  # guard bytes behind the result struct, used only with a library that has no size for it
_GUARD_BYTE = 0xA5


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
    if not hasattr(lib, 'sharp_raw_lum_features'):
        reason = f'{cppbox.path} has no RAW feature API (sharp_raw_lum_features)'
        return None
    try:
        imgapi.check_struct(lib, 'sharp', 20, RawFeat)  # RAWFEAT
        P, d4, i32 = ctypes.POINTER, _d * 4, ctypes.c_int32
        lib.sharp_raw_lum_features.restype = i32
        lib.sharp_raw_lum_features.argtypes = [
            P(imgapi.IcImage),
            i32,
            d4,
            d4,
            _d,
            ctypes.c_void_p,
            i32,
            P(RawFeat),
        ]
        lib.sharp_raw_ob_variance.restype = i32
        lib.sharp_raw_ob_variance.argtypes = [P(imgapi.IcImage), i32, d4]
        if hasattr(lib, 'sharp_raw_empty_target'):
            lib.sharp_raw_empty_target.restype = i32
            lib.sharp_raw_empty_target.argtypes = [
                P(imgapi.IcImage),
                i32,
                d4,
                P(imgapi.IcImage),
                P(EmptyTarget),
            ]
            globals()['has_empty_target'] = True
        if hasattr(lib, 'sharp_raw_mosaic_gated_cross'):
            lib.sharp_raw_mosaic_gated_cross.restype = i32
            lib.sharp_raw_mosaic_gated_cross.argtypes = [
                P(imgapi.IcImage),
                i32,
                d4,
                d4,
                _d,
                ctypes.c_void_p,
                P(imgapi.IcBox),
                P(ctypes.c_uint8),
                ctypes.c_ssize_t,
                P(RawGatedCross),
            ]
            _check_gated_size(lib)
        if hasattr(lib, 'sharp_raw_ob_measure'):
            try:  # a struct mismatch turns off this export only (the Dark Strip stays numpy)
                imgapi.check_struct(lib, 'sharp', 54, ObParams)  # OB_PARAMS
                imgapi.check_struct(lib, 'sharp', 55, ObMeasure)  # OB_MEASURE
                lib.sharp_raw_ob_measure.restype = i32
                lib.sharp_raw_ob_measure.argtypes = [P(imgapi.IcImage), i32, i32, P(ObParams), P(ObMeasure)]
                globals()['has_ob_measure'] = True
            except imgapi.ImgError:
                pass
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


has_ob_measure = False  # the loaded library has sharp_raw_ob_measure (set by _load)
native_ob = True  # switch: the Dark Strip (measure_rows) through the library when it has the export


def _ob_params():
    R = _ref
    return ObParams(
        R.OB_INSET[0],
        R.OB_INSET[1],
        R.OB_MIN_W,
        R.OB_GUARD,
        R.OB_SCAN_PAST,
        R.OB_REF[0],
        R.OB_REF[1],
        R.OB_BLACK_MIN_W,
        R.OB_BLOCK,
        R.OB_BAND_MIN,
        float(R.OB_SETTLE_K),
        float(R.OB_STEP_MIN),
    )


def ob_why_text(code, lm, edge, black_cols):
    """the text rawfeat.ob_measure gives for a SHARP_OB_WHY_* code (6, 7: the facade's no-margin and failed-call codes)"""
    R = _ref
    if code == 5:
        n = (black_cols[1] if black_cols else 0) - R.OB_INSET[0]
        return (
            f'the dark area ends at column {edge}: {n} columns, too narrow for the {R.OB_MIN_W}-column read-noise strip'
        )
    return {
        0: '',
        1: f'the left margin ({lm} columns) is too narrow for a {R.OB_MIN_W}-column dark strip',
        2: 'the pixels read do not cover the left margin',
        3: 'the left margin does not hold a flat dark level near its inner edge',
        4: f'the dark area ends at column {edge}: too narrow for a black level',
        6: 'the file has no left margin to measure',
        7: 'the margin could not be measured (the library call failed)',
    }.get(int(code), f'dark strip code {code}')


def _band_native(m, y0, ph, lm, ptag):
    """rawfeat._band through sharp_raw_ob_measure: (ob_measure result dict, rows left out), or None when the library
    path does not apply (no export, a mosaic it does not take, a call that fails); the caller then runs the numpy one"""
    lib = _load()
    if lib is None or not (has_ob_measure and native_ob) or int(lm) <= 0:
        return None
    v = _u16_view(m)
    if v is None:
        return None
    _a, im = v
    o = ObMeasure()
    if lib.sharp_raw_ob_measure(
        ctypes.byref(im), _cfa(ph, (0, y0)), int(lm), ctypes.byref(_ob_params()), ctypes.byref(o)
    ):
        return None
    lm = int(lm)
    kind = ('', 'narrow', 'unmeasurable')[o.kind]
    edge = int(o.edge) if o.edge >= 0 else None
    black = tuple(float(b) for b in o.black) if o.has_black else None
    bc = (int(o.black_cols[0]), int(o.black_cols[1])) if o.has_black else None
    why = ob_why_text(o.why, lm, edge, bc)
    tag_dev = (
        None if black is None or ptag is None else float(np.abs(np.asarray(black) - np.asarray(ptag, float)).max())
    )
    res = dict(
        cols=(int(o.cols[0]), int(o.cols[1])) if o.has_cols else None,
        black=black,
        black_cols=bc,
        edge=edge,
        tag_dev=tag_dev,
        kind=kind,
        why=why,
    )
    return res, int(o.skip)


def measure_rows(m, y0, path, lm, ph, tag):
    """rawfeat.measure_rows with the Dark Strip measured in the library (sharp_raw_ob_measure, the same numbers); the
    numpy reference when the library path does not apply. Arguments and result as rawfeat.measure_rows"""
    tagged = np.asarray(tag, np.float32)
    ptag = (tagged[0], tagged[1], tagged[3], tagged[2])
    got = _band_native(m, y0, ph, lm, ptag)
    if got is None:
        return _ref.measure_rows(m, y0, path, lm, ph, tag)
    return _ref._digest(got[0], got[1], tagged, lm, path)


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
    """(array, IcImage) of a 2-D uint16 mosaic with unit column stride, or None"""
    a = np.asarray(a)
    if a.ndim != 2 or a.dtype != np.uint16:
        return None
    if a.strides[1] != a.itemsize or a.strides[0] % a.itemsize:
        a = np.ascontiguousarray(a)
    return a, imgapi.view(a, imgapi.IC_CFA_RGGB)[0]


class EmptyTarget(ctypes.Structure):
    """sharp_empty_target of include/sharp/rawfeat.h"""

    _fields_ = [
        ('version', ctypes.c_int32),
        ('nb', ctypes.c_int32 * 3),
        ('s', _d * 3),
        ('n_px', _d),
        ('kappa', _d),
        ('m', _d),
    ]


has_empty_target = False  # the loaded library has sharp_raw_empty_target (set by _load)


def empty_target(win, ph, origin, black, mask=None):
    """the Empty Target reading of one target window (field/emptytarget.py measure, same arguments and dict, to rounding): the
    dict; None when the rule abstains (window under 32 green-plane px a side, mask too small or not covering 32 x 32 px);
    False when the library lacks the export or the arguments do not fit it, so the caller reads with numpy"""
    lib = _load()
    if lib is None or not has_empty_target:
        return False
    v = _u16_view(win)
    if v is None:
        return False
    a, im = v
    mk = None
    if mask is not None:
        mk = np.ascontiguousarray(np.asarray(mask, bool), np.uint8)
        mim = imgapi.view(mk, imgapi.IC_GREY)[0]
    blk = (_d * 4)(*[float(x) for x in black])
    out = EmptyTarget()
    rc = lib.sharp_raw_empty_target(
        ctypes.byref(im), _cfa(ph, origin), blk, ctypes.byref(mim) if mk is not None else None, ctypes.byref(out)
    )
    if rc == imgapi.IC_E_SMALL:
        return None
    if rc != 0:
        return False
    return dict(
        S=[float(x) for x in out.s],
        nb=[int(x) for x in out.nb],
        N=int(out.n_px),
        kappa=float(out.kappa),
        m=float(out.m),
    )


def ob_variances(ob, ph, origin=(0, 0)):
    """read-noise variance of the R, G1, G2, B planes of an optical-black strip (column means removed)"""
    lib = _load()
    v = _u16_view(ob) if lib is not None else None
    if v is not None:
        a, im = v
        out = (_d * 4)()
        rc = lib.sharp_raw_ob_variance(ctypes.byref(im), _cfa(ph, origin), out)
        if rc == 0:
            return [float(x) for x in out]
    return _ref.ob_variances(ob, ph, origin)


class _Noise(ctypes.Structure):
    """sharp_raw_noise of include/sharp/rawfeat.h: n entries of iso (strictly increasing) and a"""

    _fields_ = [('n', ctypes.c_int), ('iso', ctypes.POINTER(_d)), ('a', ctypes.POINTER(_d))]


def noise_table(a):
    """(sharp_raw_noise, keepalive) for the library's noise argument: the one-entry table (ISO 1, slope a) that makes
    the library's a(ISO) the frame's own slope a; the library has no table of its own"""
    iso = (_d * 1)(1.0)
    av = (_d * 1)(float(a))
    t = _Noise(1, ctypes.cast(iso, ctypes.POINTER(_d)), ctypes.cast(av, ctypes.POINTER(_d)))
    return t, (iso, av)


def _nan(H, W):
    nan = float('nan')
    return dict(lum_r2post=nan, lum_z2_log10=nan, z_B2=nan, z_REF=nan, S_B2=nan, S_REF=nan, r2=nan, H=H, W=W)


def _ok(a):
    try:
        return math.isfinite(float(a)) and float(a) > 0
    except (TypeError, ValueError):
        return False


def lum_features(win, ph, black, ob, a, origin=(0, 0), threads=1, mark_exact=False):
    """lum_r2post, lum_z2_log10 and diagnostics of one RAW window; arguments and result as
    field/rawfeat.lum_features. threads: 1 = the calling thread, 0 = up to 4 (one per CFA plane, large
    windows only), n = up to min(n, 4); ignored by the numpy fallback. a: the frame's noise slope (field/framenoise.py);
    NaN or non-positive gives NaN features. The result also carries the sums that do not depend on a (n_B2, n_REF,
    mean, ob, w2, as field/rawfeat.lum_features), for rawfeat.lum_from_sums. mark_exact: the C++ result carries
    mean_exact True (its plane means are the exact integer plane sums less black, rawgate.plane_means' numbers)."""
    lib = _load()
    v = _u16_view(win) if lib is not None else None
    if v is None:
        return _ref.lum_features(win, ph, black, ob, a, origin)
    _mosaic, im = v  # the contiguous mosaic keeps im's buffer alive; a stays the noise slope
    cfa = _cfa(ph, origin)
    blk = np.broadcast_to(np.asarray(black, float), (4,))
    obv = list(ob) if np.ndim(ob) == 1 and len(ob) == 4 else ob_variances(ob, ph, origin)
    f = RawFeat()
    tab, _keep = noise_table(a if _ok(a) else 1.0)  # the sums do not depend on a: a bad a is NaN-ed below
    rc = lib.sharp_raw_lum_features(
        ctypes.byref(im),
        cfa,
        (_d * 4)(*blk),
        (_d * 4)(*(float(x) for x in obv)),
        1.0,
        ctypes.byref(tab),
        int(threads),
        ctypes.byref(f),
    )
    if rc == E_SMALL:
        return _nan(f.height, f.width)
    if rc != 0:
        return _ref.lum_features(win, ph, black, obv, a, origin)
    out = dict(
        lum_r2post=f.lum_r2post,
        lum_z2_log10=f.lum_z2_log10,
        z_B2=f.z_b2,
        z_REF=f.z_ref,
        S_B2=f.s_b2,
        S_REF=f.s_ref,
        r2=f.r2,
        H=f.height,
        W=f.width,
        n_B2=f.n_b2,
        n_REF=f.n_ref,
        mean=[float(m) for m in f.mean],
        ob=[float(v) for v in obv],
        w2=f.w2,
    )
    if mark_exact:
        out['mean_exact'] = True
    if not _ok(a):
        out.update(lum_r2post=math.nan, lum_z2_log10=math.nan, z_B2=math.nan, z_REF=math.nan, r2=math.nan)
    return out


def raw_features(path, box, a, threads=1):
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
    return lum_features(win, ph, black, obv, a, origin=(sx0, sy0), threads=threads)


def _check_gated_size(lib):
    """compare the library's size of sharp_raw_gated_cross with the mirror; a mismatch switches the gated cross off, the
    rest of the C++ path stays on. A library built before the id existed answers 0: that is unknown, and the guard bytes
    behind the result struct stay as the check for it."""
    global _gated_size_known
    f = lib.sharp_struct_size
    f.restype = ctypes.c_size_t
    f.argtypes = [ctypes.c_int32]
    have, want = f(_GATED_STRUCT_ID), ctypes.sizeof(RawGatedCross)
    _gated_size_known = have != 0
    if have not in (0, want):
        _disable_gated(f'RawGatedCross mirror size {want}, library size {have}')


def _disable_gated(why):
    """switch the gated cross off for this process after a struct mismatch; the other C++ features stay on"""
    global gated_reason
    gated_reason = why
    warnings.warn(f'RAW Edge Gated Cross disabled: {why}', RuntimeWarning, stacklevel=3)


def _gated_off(win, ph, black, ob, a, origin):
    """the result of raw_gated_cross when the gated path is off: the ungated features with the fallback flag set"""
    obv = ob if np.ndim(ob) == 1 and len(ob) == 4 else ob_variances(ob, ph, origin)
    base = lum_features(win, ph, black, obv, a, origin)
    return dict(base, raw_gated=False, raw_gamma=1.0, raw_mask_px=0, fallback=1, w4=math.nan)


def raw_gated_cross(win, ph, black, ob, a, origin=(0, 0), zone=None, mask=None):
    """RAW Edge Gated Cross (Spike S2) through sharp_raw_mosaic_gated_cross.
    zone: (x0, y0, x1, y1) in sensor window pixels, or None (defaults to whole AF zone).
    mask: 2-D uint8 array (half-res or full-res) or None.
    Returns dict(lum_r2post, lum_z2_log10, z_B2, z_REF, S_B2, S_REF, r2, H, W, n_B2, n_REF,
    raw_gated, raw_gamma, raw_mask_px, fallback, mean, ob, w2, w4, fft_ms, total_ms).
    Falls back to lum_features if the library has no raw_mosaic_gated_cross."""
    lib = _load()
    v = _u16_view(win) if lib is not None else None
    if v is None or not hasattr(lib, 'sharp_raw_mosaic_gated_cross'):
        base = lum_features(win, ph, black, ob, a, origin)
        return dict(base, raw_gated=False, raw_gamma=1.0, raw_mask_px=0, fallback=1, w4=math.nan)
    a_arr, im = v
    cfa = _cfa(ph, origin)
    blk = np.broadcast_to(np.asarray(black, float), (4,))
    obv = list(ob) if np.ndim(ob) == 1 and len(ob) == 4 else ob_variances(ob, ph, origin)
    if gated_reason:
        return _gated_off(win, ph, black, ob, a, origin)
    # a library without a size for this struct: the result lives in a buffer with guard bytes behind it
    guard = 0 if _gated_size_known else _GUARD
    gbuf = ctypes.create_string_buffer(ctypes.sizeof(RawGatedCross) + guard)
    ctypes.memset(ctypes.byref(gbuf, ctypes.sizeof(RawGatedCross)), _GUARD_BYTE, guard)
    f = RawGatedCross.from_buffer(gbuf)
    tab, _keep = noise_table(a if _ok(a) else 1.0)

    z_box = None
    if zone is not None:
        z_box = imgapi.IcBox(int(zone[0]), int(zone[1]), int(zone[2]), int(zone[3]))

    m_ptr = None
    m_stride = 0
    _m_keep = None
    if mask is not None:
        m_arr = np.ascontiguousarray(mask, dtype=np.uint8)
        H, W = win.shape[:2]
        if m_arr.shape == (H // 2, W // 2):
            m_arr = np.repeat(np.repeat(m_arr, 2, axis=0), 2, axis=1)
        _m_keep = m_arr
        m_ptr = m_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8))
        m_stride = m_arr.shape[1] if m_arr.ndim > 1 else m_arr.shape[0]

    rc = lib.sharp_raw_mosaic_gated_cross(
        ctypes.byref(im),
        cfa,
        (_d * 4)(*blk),
        (_d * 4)(*(float(x) for x in obv)),
        1.0,
        ctypes.byref(tab),
        ctypes.byref(z_box) if z_box is not None else None,
        m_ptr,
        m_stride,
        ctypes.byref(f),
    )
    tail = gbuf.raw[ctypes.sizeof(RawGatedCross) :]
    if tail != bytes([_GUARD_BYTE]) * guard or (rc in (0, E_SMALL) and f.version != _GATED_VERSION):
        _disable_gated(
            f'RawGatedCross mirror does not match the library struct (version {f.version}, guard intact: {tail == bytes([_GUARD_BYTE]) * guard})'
        )
        return _gated_off(win, ph, black, ob, a, origin)
    if rc == E_SMALL:
        return dict(_nan(f.height, f.width), raw_gated=False, raw_gamma=1.0, raw_mask_px=0, fallback=1, w4=math.nan)
    if rc != 0:
        base = _ref.lum_features(win, ph, black, obv, a, origin)
        return dict(base, raw_gated=False, raw_gamma=1.0, raw_mask_px=0, fallback=1, w4=math.nan)
    out = dict(
        lum_r2post=f.lum_r2post,
        lum_z2_log10=f.lum_z2_log10,
        z_B2=f.z_b2,
        z_REF=f.z_ref,
        S_B2=f.s_b2,
        S_REF=f.s_ref,
        r2=f.r2,
        H=f.height,
        W=f.width,
        n_B2=f.n_b2,
        n_REF=f.n_ref,
        raw_gated=bool(f.fallback == 0),
        raw_gamma=float(f.gamma),
        raw_mask_px=int(f.mask_px),
        fallback=int(f.fallback),
        mean=[float(m) for m in f.mean],
        ob=[float(v) for v in obv],
        w2=f.w2,
        w4=f.w4,
        fft_ms=f.fft_ms,
        total_ms=f.total_ms,
    )
    if not _ok(a):
        out.update(lum_r2post=math.nan, lum_z2_log10=math.nan, z_B2=math.nan, z_REF=math.nan, r2=math.nan)
    return out
