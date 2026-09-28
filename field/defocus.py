# SPDX-License-Identifier: GPL-3.0-or-later
"""Defocus Map (proposed): a map of the blur sigma around an AF box, from the C++ library (libsharp,
repository r52-sharplib, sharp_defocus_map_u8), through the same library handle as the box backend
(field/cppbox.py).

Prototype binding. Nothing in the viewer or af_field.py calls it yet; it serves research scripts and a
later "Defocus map" overlay. See notes/defocus-map-spike.md for the method and the measurements.

- defocus_map(gray): the blur sigma per cell of STEP x STEP px (NaN where the region shows no evidence:
  flat sky, smooth plumage, or strong blur). Pixel units are the natural unit for separating the subject
  from the background; to_mm() converts to a distance from the focus plane with the thin-lens model.
- subject_rgb(rgb, box, sigma): the Camera subject finder with the defocus cue (sharp_subject_dfx_rgb).

Every call returns None when the library or the call is missing, so callers fall back cleanly.
"""
import ctypes, math

import numpy as np

_i, _f = ctypes.c_int, ctypes.c_float
STEP = 4                          # the library's default cell size (px)
SUBJECT_PRM = (3.0, 1.0, 0.3, 0.7, 25.0, 0.0)   # w, a, pw, lo, hi, gate of the defocus cue (spike's best)


class Params(ctypes.Structure):
    _fields_ = [('noise_sigma', _f), ('step', _i), ('max_level', _i), ('snr_min', _f), ('fill_ss', _f),
                ('fill_sr', _f), ('fill_iters', _i), ('conf_k', _f), ('s_max', _f), ('s_min_coarse', _f),
                ('min_neigh', _i), ('noise_q', _f), ('method', _i), ('rr_win', _i), ('rr_amin', _f),
                ('rr_lo', _f), ('rr_hi', _f)]


class Info(ctypes.Structure):
    _fields_ = [('gw', _i), ('gh', _i), ('points', _i), ('points_level', _i * 6), ('noise_sigma', _f),
                ('noise_level', _f * 6), ('ms', _f)]


class _Subject(ctypes.Structure):
    _fields_ = [('x0', _i), ('y0', _i), ('x1', _i), ('y1', _i), ('conf', _f), ('area', _i), ('ms', _f)]


_lib = None
_state = None


def _load():
    global _lib, _state
    if _state is not None:
        return _lib
    from field import cppbox
    lib = cppbox.load()
    if lib is None or not hasattr(lib, 'sharp_defocus_map_u8'):
        _state = (cppbox.error or 'libsharp not found') if lib is None else 'libsharp has no sharp_defocus_map_u8'
        return None
    P, vp, st = ctypes.POINTER, ctypes.c_void_p, ctypes.c_ssize_t
    lib.sharp_defocus_params_default.restype = None
    lib.sharp_defocus_params_default.argtypes = [P(Params)]
    lib.sharp_defocus_map_u8.restype = _i
    lib.sharp_defocus_map_u8.argtypes = [vp, _i, _i, st, P(Params), vp, vp, vp, P(Info)]
    if hasattr(lib, 'sharp_subject_dfx_rgb'):
        lib.sharp_subject_dfx_rgb.restype = _i
        lib.sharp_subject_dfx_rgb.argtypes = [vp, _i, _i, st, _i * 4, vp, _i, _i, _f * 6, P(_Subject), vp]
    _lib, _state = lib, ''
    return lib


def available():
    return _load() is not None


def library_status():
    _load()
    return _state or ''


def defocus_map(gray, dense=False, **kw):
    """gray: 2-D uint8. Returns (sigma, info): sigma is float32 (gh, gw), blur sigma in px per cell, NaN
    where unmeasured (dense=True: the edge-aware filled map instead, which the spike found worse); info is
    a dict (ms, noise_sigma, points). None when the library lacks the call."""
    lib = _load()
    if lib is None:
        return None
    g = np.ascontiguousarray(gray, np.uint8)
    h, w = g.shape
    p = Params()
    lib.sharp_defocus_params_default(ctypes.byref(p))
    for k, v in kw.items():
        setattr(p, k, v)
    gw, gh = w, h
    for _ in range(int(round(math.log2(p.step)))):
        gw //= 2
        gh //= 2
    if gw < 1 or gh < 1:
        return None
    out = np.full((gh, gw), np.nan, np.float32)
    inf = Info()
    args = (out.ctypes.data, None, None) if dense else (None, None, out.ctypes.data)
    rc = lib.sharp_defocus_map_u8(g.ctypes.data, w, h, g.strides[0], ctypes.byref(p), *args, ctypes.byref(inf))
    if rc != 0:
        return None
    return out, dict(ms=inf.ms, noise_sigma=inf.noise_sigma, points=inf.points)


def to_mm(sigma, floor_px, f_mm, n, focus_mm, pitch_mm):
    """|distance from the focus plane| (mm, first order, thin lens) for blur sigma (px): the blur circle
    c = 4 sqrt(sigma^2 - floor^2) pitch, and |d| = s c / K with K = f^2 / (N (s - f)). floor_px is the
    in-focus blur floor (calibrated per lens and aperture; the diffraction Airy sigma 0.42 lambda N / pitch
    alone is 3-5 times too small for in-camera JPEGs)."""
    se = np.sqrt(np.maximum(np.asarray(sigma, np.float64) ** 2 - floor_px ** 2, 0.0))
    k = f_mm ** 2 / (n * (focus_mm - f_mm))
    return focus_mm * 4.0 * se * pitch_mm / k


def subject_rgb(rgb, box, sigma, prm=SUBJECT_PRM):
    """the Camera finder with the defocus cue. rgb: (h, w, 3) uint8; box: (x0, y0, x1, y1) px in rgb;
    sigma: a Defocus Map covering rgb (any cell size). Returns (mask bool (h, w), conf) or None."""
    lib = _load()
    if lib is None or not hasattr(lib, 'sharp_subject_dfx_rgb'):
        return None
    a = np.ascontiguousarray(rgb, np.uint8)
    h, w = a.shape[:2]
    s = np.ascontiguousarray(sigma, np.float32)
    b = (_i * 4)(*[int(round(v)) for v in box])
    mask = np.zeros((h, w), np.uint8)
    out = _Subject()
    rc = lib.sharp_subject_dfx_rgb(a.ctypes.data, w, h, a.strides[0], b, s.ctypes.data, s.shape[1], s.shape[0],
                                   (_f * 6)(*prm), ctypes.byref(out), mask.ctypes.data)
    if rc != 0:
        return None
    return mask > 0, float(out.conf)
