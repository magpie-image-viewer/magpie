# SPDX-License-Identifier: GPL-3.0-or-later
"""Defocus Map and Defocus Cue (proposed), from the C++ library (libsharp, repository sharplib), through
the same library handle as the box backend (field/cppbox.py).

- defocus_map(gray): the blur sigma per cell of STEP x STEP px (NaN where the region shows no evidence:
  flat sky, smooth plumage, or strong blur; sharp_defocus_map_u8). Pixel units are the natural unit for
  separating the subject from the background; to_mm() converts to a distance from the focus plane with the
  thin-lens model.
- region_map(rgb, sc): the map of a region decode at DCT scale sc, in full-resolution px (what the cue needs).
- make_cue(sigma, rect): the sharp_defocus_cue struct for the
  Crawl Tracker's crawl step (field/track.py), with the library's measured defaults.

Every call returns None when the library or the call is missing, so callers fall back to the colour-only
finder. See notes/defocus-map-spike.md and notes/defocus-wire.md for the method and the measurements.
"""

import ctypes, math

import numpy as np

from field import imgapi

_i, _f = ctypes.c_int, ctypes.c_float
STEP = 4  # the library's default cell size (px)
CUE_SC_MAX = 2  # the cue runs on region decodes of DCT scale <= this (coarser: colour only)


class Params(ctypes.Structure):
    _fields_ = [
        ('noise_sigma', _f),
        ('step', _i),
        ('max_level', _i),
        ('snr_min', _f),
        ('fill_ss', _f),
        ('fill_sr', _f),
        ('fill_iters', _i),
        ('conf_k', _f),
        ('s_max', _f),
        ('s_min_coarse', _f),
        ('min_neigh', _i),
        ('noise_q', _f),
        ('method', _i),
        ('rr_win', _i),
        ('rr_amin', _f),
        ('rr_lo', _f),
        ('rr_hi', _f),
        ('rr_gsnr', _f),
    ]


class Info(ctypes.Structure):
    _fields_ = [
        ('gw', _i),
        ('gh', _i),
        ('points', _i),
        ('points_level', _i * 6),
        ('noise_sigma', _f),
        ('noise_level', _f * 6),
        ('ms', _f),
    ]


class Cue(ctypes.Structure):
    """sharp_defocus_cue (include/sharp/defocus.h)"""

    _fields_ = [
        ('map', ctypes.c_void_p),
        ('dw', _i),
        ('dh', _i),
        ('rect', _f * 4),
        ('w', _f),
        ('a', _f),
        ('pw', _f),
        ('lo', _f),
        ('hi', _f),
        ('flat', _f),
        ('margin', _f),
        ('found', _f),
    ]


_lib = None
_state = None  # None: not probed; '' ok; else why the calls are missing


def _load():
    global _lib, _state
    if _state is not None:
        return _lib
    from field import cppbox

    lib = cppbox.load()
    if lib is None:
        _state = cppbox.error or 'libsharp not found'
        return None
    need = ('sharp_defocus_map', 'sharp_defocus_cue_default', 'sharp_subject_dfx_rgb', 'sharp_crawl_at_dfx')
    if not all(hasattr(lib, n) for n in need):
        _state = f'{cppbox.path} has no Defocus Cue calls (sharp_defocus_cue_default); rebuild sharplib'
        return None
    try:
        for sid, cls in ((10, Params), (28, Info), (29, Cue)):  # DEFOCUS_PARAMS, DEFOCUS_INFO, DEFOCUS_CUE
            imgapi.check_struct(lib, 'sharp', sid, cls)
    except imgapi.ImgError as e:
        _state = f'{cppbox.path}: {e}; rebuild sharplib'
        return None
    P, fp = ctypes.POINTER, ctypes.POINTER(_f)
    lib.sharp_defocus_params_default.restype = _i
    lib.sharp_defocus_params_default.argtypes = [P(Params)]
    lib.sharp_defocus_map.restype = _i
    lib.sharp_defocus_map.argtypes = [P(imgapi.IcImage), P(Params), fp, fp, fp, P(Info)]
    lib.sharp_defocus_cue_default.restype = _i
    lib.sharp_defocus_cue_default.argtypes = [P(Cue)]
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
    imgapi.check(lib, 'sharp', lib.sharp_defocus_params_default(ctypes.byref(p)), 'sharp_defocus_params_default')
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
    fp = ctypes.POINTER(_f)
    op = out.ctypes.data_as(fp)
    args = (op, None, None) if dense else (None, None, op)
    im, _keep = imgapi.view(g)
    if lib.sharp_defocus_map(ctypes.byref(im), ctypes.byref(p), *args, ctypes.byref(inf)) != 0:
        return None  # region too small for the grid
    return out, dict(ms=inf.ms, noise_sigma=inf.noise_sigma, points=inf.points)


def to_mm(sigma, floor_px, f_mm, n, focus_mm, pitch_mm):
    """|distance from the focus plane| (mm, first order, thin lens) for blur sigma (px): the blur circle
    c = 4 sqrt(sigma^2 - floor^2) pitch, and |d| = s c / K with K = f^2 / (N (s - f)). floor_px is the
    in-focus blur floor (calibrated per lens and aperture; the diffraction Airy sigma 0.42 lambda N / pitch
    alone is 3-5 times too small for in-camera JPEGs)."""
    se = np.sqrt(np.maximum(np.asarray(sigma, np.float64) ** 2 - floor_px**2, 0.0))
    k = f_mm**2 / (n * (focus_mm - f_mm))
    return focus_mm * 4.0 * se * pitch_mm / k


def gray_of(rgb):
    """the 8-bit luma of an (h, w, 3) uint8 RGB array (BT.601 weights, fixed point with rounding: the grey the
    measurements in notes/defocus-wire.md used)"""
    a = np.asarray(rgb, np.uint32)
    return ((a[..., 0] * 4899 + a[..., 1] * 9617 + a[..., 2] * 1868 + 8192) >> 14).astype(np.uint8)


def region_map(rgb, sc):
    """the sparse Defocus Map of a region decode rgb ((h, w, 3) uint8) at DCT scale sc, sigma in full-res px
    (the decode's sigma times sc) -> (sigma float32 (gh, gw), ms) or None (library missing, region too small)"""
    r = defocus_map(gray_of(rgb))
    if r is None:
        return None
    sig, info = r
    if sc != 1:
        sig *= np.float32(sc)
    return sig, float(info['ms'])


def make_cue(sigma, rect=None):
    """the sharp_defocus_cue for sigma (float32 (dh, dw), full-res px, NaN = unmeasured) with the library's
    defaults; rect: (x0, y0, x1, y1) in the finder image's px that the map covers (None: the whole image).
    Keep the returned sigma array alive while the cue is used: the struct points into it. -> (Cue, sigma) or
    None."""
    lib = _load()
    if lib is None or sigma is None:
        return None
    s = np.ascontiguousarray(sigma, np.float32)
    c = Cue()
    imgapi.check(lib, 'sharp', lib.sharp_defocus_cue_default(ctypes.byref(c)), 'sharp_defocus_cue_default')
    c.map, c.dh, c.dw = s.ctypes.data, s.shape[0], s.shape[1]
    if rect is not None:
        c.rect = (_f * 4)(*[float(v) for v in rect])
    return c, s
