# SPDX-License-Identifier: GPL-3.0-or-later
"""The view pass of the RAW view (experimental): a light denoise and sharpening pass on the finished RGB8 frame, run
before the JPEG encode (docs/viewer/ALGORITHMS.md, "View Pass").

apply(rgb, pruned, iso, lib) -> the luma noise scale s that was used. The array is changed in place. Two
implementations with the same maths: the crxfast library's crxfast_viewpass (C++, several threads), used when the
loaded library exports it, and a numpy port of the prototype (whole-array: slow, over a minute per 45 MP frame, and memory
hungry).

In JPEG full-range BT.601 YCbCr:
  1. chroma noise reduction: guided filter of Cb and Cr with Y as the guide, at half resolution (fast guided filter,
     the statistics on the quarter grid), box radius 1 where s < 5, 2 where s >= 5, eps = (3 s)^2;
  2. luma noise reduction, only where s >= 3: self-guided filter of Y, radius 1, eps = s^2, blended with weight 0.25;
  3. unsharp mask of Y: Gaussian sigma 0.8, amount 0.5, the detail d cored as d^3 / (d^2 + (2 s)^2).
s is measured on the frame for a full decode (robust high-pass estimate of Y), limited to CAP_K times the ISO fallback
s_from_iso. The pruned decode has no high band to measure it from: it gets the chroma step only, with s = s_from_iso.
"""

import ctypes as C

import numpy as np

from field import imgapi, rawcrop

CAP_K = 1.3  # a measured s is limited to this multiple of s_from_iso (a frame of mostly fine texture reads high)
FLAG_CHROMA, FLAG_LUMA, FLAG_SHARPEN = 1, 2, 4  # CRXFAST_VIEWPASS_*

_V = {'ready': False}  # the crxfast_viewpass binding, set up once


class _Params(C.Structure):
    """crxfast_viewpass_params of crxfast.h: the field order and types must match"""

    _fields_ = [('flags', C.c_int32), ('threads', C.c_int32), ('sigma', C.c_float), ('sigma_cap', C.c_float)]


def s_from_iso(iso):
    """fallback luma noise scale (8-bit output units, flat mid tones) from the ISO, fitted on six R5 Mark II frames
    (ISO 400-12800, full decode, the RAW view's tone LUT): s = 1.8 (ISO / 400) ^ 0.53. Body- and tone-specific: used
    where the frame gives no estimate (the pruned decode) and as the cap of a measured s. None (unknown ISO) reads as
    ISO 400."""
    return 1.8 * (max(iso or 400, 100) / 400.0) ** 0.53


def _binding(lib):
    """True when lib exports crxfast_viewpass (its argument types are set once)"""
    if not _V['ready']:
        _V['ready'] = True
        _V['ok'] = hasattr(lib, 'crxfast_viewpass')
        if _V['ok']:
            try:
                imgapi.check_struct(lib, 'crxfast', 5, _Params)  # CRXFAST_STRUCT_VIEWPASS_PARAMS
            except imgapi.ImgError:
                _V['ok'] = False
                return False
            lib.crxfast_viewpass.restype = C.c_int32
            lib.crxfast_viewpass.argtypes = [C.POINTER(imgapi.IcImage), C.POINTER(_Params), C.POINTER(C.c_float)]
    return _V['ok']


def apply(rgb, pruned, iso, lib=None):
    """run the view pass in place on the uint8 H x W x 3 array rgb; pruned: chroma step only, s from the ISO. Returns
    the s used. lib: the loaded crxfast library or None (numpy port)."""
    s_iso = s_from_iso(iso)
    flags = FLAG_CHROMA if pruned else FLAG_CHROMA | FLAG_LUMA | FLAG_SHARPEN
    sigma, cap = (s_iso, 0.0) if pruned else (-1.0, CAP_K * s_iso)
    if lib is not None and _binding(lib):
        im, _ = imgapi.view(rgb)
        p, s = _Params(flags, rawcrop.THREADS, sigma, cap), C.c_float(0)
        r = lib.crxfast_viewpass(C.byref(im), C.byref(p), C.byref(s))
        imgapi.check(lib, 'crxfast', r, 'crxfast_viewpass')
        return float(s.value)
    return _view_pass_np(rgb, flags, None if sigma < 0 else sigma, cap)


# ---------------------------------------------------------------- numpy port of the prototype (notes/eagle/proto)
# The prototype's operations in its order, float32; the output equals crxfast_viewpass's to the last bit on tests.


def _rgb_to_ycc(rgb8):
    f = rgb8.astype(np.float32)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = -0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 0.5 * r - 0.418688 * g - 0.081312 * b
    return y, cb, cr


def _ycc_to_rgb8(y, cb, cr, out):
    out[..., 0] = np.clip(np.rint(y + 1.402 * cr), 0, 255)
    out[..., 1] = np.clip(np.rint(y - 0.344136 * cb - 0.714136 * cr), 0, 255)
    out[..., 2] = np.clip(np.rint(y + 1.772 * cb), 0, 255)


def _box(a, r):
    """mean over a (2r + 1) x (2r + 1) window, edges replicated (running sums in float64)"""
    p = np.pad(a.astype(np.float64), r, mode='edge')
    c = np.cumsum(p, 0)
    c = np.concatenate([np.zeros((1, c.shape[1])), c], 0)
    v = c[2 * r + 1 :] - c[: -2 * r - 1]
    c = np.cumsum(v, 1)
    c = np.concatenate([np.zeros((c.shape[0], 1)), c], 1)
    h = c[:, 2 * r + 1 :] - c[:, : -2 * r - 1]
    return (h / (2 * r + 1) ** 2).astype(np.float32)


def _gauss_taps(sigma, radius):
    x = np.arange(-radius, radius + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    return (k / k.sum()).astype(np.float32)


def _sep_conv(a, taps):
    r = len(taps) // 2
    p = np.pad(a, ((r, r), (0, 0)), mode='edge')
    v = sum(taps[i] * p[i : i + a.shape[0]] for i in range(len(taps)))
    p = np.pad(v, ((0, 0), (r, r)), mode='edge')
    return sum(taps[i] * p[:, i : i + a.shape[1]] for i in range(len(taps))).astype(np.float32)


def _estimate_noise(y, step=8):
    """robust std (8-bit units) of white-ish luma noise: Y minus the mean of its 4 neighbours at distance 2, on every
    step-th row from row 2, centres between 8 and 247, MAD to sigma with the Gaussian factor and the filter gain 1.118"""
    idx = np.arange(2, y.shape[0] - 2, step)
    if idx.size == 0 or y.shape[1] < 5:
        return 0.0
    rows, up, dn = y[idx], y[idx - 2], y[idx + 2]
    c = rows[:, 2:-2]
    nb = 0.25 * (up[:, 2:-2] + dn[:, 2:-2] + rows[:, :-4] + rows[:, 4:])
    r = (c - nb).ravel()
    r = r[(c.ravel() > 8) & (c.ravel() < 247)]
    if r.size == 0:
        return 0.0
    return float(1.4826 * np.median(np.abs(r - np.median(r))) / 1.118)


def _half(a):
    """2 x 2 mean (an odd last row and column dropped)"""
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    a = a[:h, :w]
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def _up2(a, shape):
    """bilinear x2 upsample of a 2 x 2-mean image to shape (the prototype's taps, edge rows and columns included)"""
    H, W = shape
    ys, xs = (np.arange(H) - 0.5) / 2.0, (np.arange(W) - 0.5) / 2.0
    y0 = np.clip(np.floor(ys).astype(int), 0, a.shape[0] - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, a.shape[1] - 1)
    y1, x1 = np.clip(y0 + 1, 0, a.shape[0] - 1), np.clip(x0 + 1, 0, a.shape[1] - 1)
    fy = np.clip(ys - np.floor(ys), 0, 1)[:, None].astype(np.float32)
    fx = np.clip(xs - np.floor(xs), 0, 1)[None, :].astype(np.float32)
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    return (top * (1 - fy) + bot * fy).astype(np.float32)


def _guided(guide, src, r, eps):
    """He et al. guided filter, box radius r"""
    mI, mp = _box(guide, r), _box(src, r)
    a = (_box(guide * src, r) - mI * mp) / (_box(guide * guide, r) - mI * mI + eps)
    b = mp - a * mI
    return _box(a, r) * guide + _box(b, r)


def _guided_fast(guide, src, r, eps):
    """fast guided filter (He and Sun 2015): statistics on the 2 x 2 mean grid, a and b upsampled bilinearly"""
    gs, ss = _half(guide), _half(src)
    mI, mp = _box(gs, r), _box(ss, r)
    a = (_box(gs * ss, r) - mI * mp) / (_box(gs * gs, r) - mI * mI + eps)
    b = mp - a * mI
    return _up2(_box(a, r), guide.shape) * guide + _up2(_box(b, r), guide.shape)


def _view_pass_np(rgb8, flags, s, cap):
    """the pass on an RGB8 array in place; s None = measure (limited to cap when cap > 0); returns s"""
    y, cb, cr = _rgb_to_ycc(rgb8)
    if s is None:
        s = _estimate_noise(y)
        if cap > 0:
            s = min(s, cap)
    s_eff = max(s, 0.5)
    h, w = y.shape
    if flags & FLAG_CHROMA and h >= 4 and w >= 4:
        yh, eps = _half(y), (3.0 * s_eff) ** 2
        r = 1 if s < 5.0 else 2
        cb = _up2(_guided_fast(yh, _half(cb), r, eps), y.shape)
        cr = _up2(_guided_fast(yh, _half(cr), r, eps), y.shape)
    if flags & FLAG_LUMA and s >= 3.0:
        y = y + 0.25 * (_guided(y, y, 1, s * s) - y)
    if flags & FLAG_SHARPEN:
        d = y - _sep_conv(y, _gauss_taps(0.8, 2))
        d = d * (d * d) / (d * d + (2.0 * s_eff) ** 2 + 1e-12)
        y = y + 0.5 * d
    _ycc_to_rgb8(y, cb, cr, rgb8)
    return float(s)
