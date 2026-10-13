# SPDX-License-Identifier: GPL-3.0-or-later
"""The two sharplib exports of Burst Registration (field/regdetail.py): sharp_raw_mosaic_green_detail (the Green Detail
reading of a Bayer window, include/sharp/greendetail.h) and sharp_match_part (the part matcher, include/sharp/matchpart.h).
There is no numpy fallback: a libsharp without the exports (or none) leaves `available()` False with the reason in
`reason`, and Burst Registration is off for that run. The numpy oracles are notes/eagle/proto/2026-10-15-rgd-reference.py
(Green Detail) and field/pairs.py match_part. The library is loaded through field/cppbox.py, like field/rawfeat_cpp.py."""

import ctypes

import numpy as np

from field import imgapi, rawfeat_cpp

_d = ctypes.c_double
GD_STRUCT_ID = 41  # SHARP_STRUCT_RAW_GREEN_DETAIL of include/sharp/core.h
MP_STRUCT_ID = 42  # SHARP_STRUCT_MATCH_PART
GD_VERSION = 1  # SHARP_GREENDETAIL_VERSION
MP_VERSION = 1  # SHARP_MATCHPART_VERSION
GD_OK = 0  # SHARP_GD_OK: gd_z is valid

_lib = None
_tried = False
reason = ''  # why available() is False ('' when it is True)


class GreenDetail(ctypes.Structure):
    """sharp_raw_green_detail of include/sharp/greendetail.h (SHARP_GREENDETAIL_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('state', ctypes.c_int),
        ('tiles', ctypes.c_int),
        ('tiles_total', ctypes.c_int),
        ('gd_z', _d),
        ('e_s', _d),
        ('var_hp', _d),
        ('ok_share', _d),
        ('total_ms', _d),
        ('reserved', _d * 4),
    ]


class MatchPart(ctypes.Structure):
    """sharp_match_part_result of include/sharp/matchpart.h (SHARP_MATCHPART_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('iy', ctypes.c_int),
        ('ix', ctypes.c_int),
        ('edge', ctypes.c_int),
        ('ncc', _d),
        ('ceil', _d),
        ('score', _d),
        ('total_ms', _d),
        ('reserved', _d * 4),
    ]


def _load():
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        from field import cppbox

        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: the term is off
        reason = f'libsharp load failed: {e}'
        return None
    if lib is None:
        reason = f'libsharp not available: {cppbox.error}'
        return None
    for name in ('sharp_raw_mosaic_green_detail', 'sharp_match_part'):
        if not hasattr(lib, name):
            reason = f'{cppbox.path} has no {name} (a library from before Burst Registration)'
            return None
    try:
        imgapi.check_struct(lib, 'sharp', GD_STRUCT_ID, GreenDetail)
        imgapi.check_struct(lib, 'sharp', MP_STRUCT_ID, MatchPart)
        P, i32, d2, d4 = ctypes.POINTER, ctypes.c_int32, _d * 2, _d * 4
        lib.sharp_raw_mosaic_green_detail.restype = i32
        lib.sharp_raw_mosaic_green_detail.argtypes = [P(imgapi.IcImage), i32, d4, _d, _d, _d, i32, P(GreenDetail)]
        lib.sharp_match_part.restype = i32
        lib.sharp_match_part.argtypes = [
            P(_d), i32, i32, ctypes.c_ssize_t, P(_d), i32, i32, ctypes.c_ssize_t, d2, d2, _d, P(MatchPart),
        ]  # fmt: skip
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """libsharp loaded with both exports and struct sizes that match"""
    return _load() is not None


def green_detail(win, ph, origin, black, a, b, white, margin):
    """Green Detail of a uint16 Bayer mosaic window through sharp_raw_mosaic_green_detail. win: 2-D uint16 (a slice of a
    larger window is fine); ph, origin: the CFA phase (rawcrop.info()['ph']) and the window's (x, y) on the sensor;
    black: levels in plane order R, G1, G2, B; a, b: the noise line var = a m + b; white: the white level (<= 0: no
    clipping rule); margin: plane px cut off every side after filtering. Returns dict(gd_z, E_S, var_hp, ok_share, tiles)
    or None when the library gives no reading (no noise model, fewer than 4 tiles); raises ImgError on a bad call"""
    lib = _load()
    if lib is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, reason)
    win = np.asarray(win)
    if win.strides[1] != win.itemsize:
        win = np.ascontiguousarray(win)
    im = imgapi.view(win, imgapi.IC_CFA_RGGB)[0]
    out = GreenDetail()
    rc = lib.sharp_raw_mosaic_green_detail(
        ctypes.byref(im),
        rawfeat_cpp._cfa(ph, origin),
        (_d * 4)(*(float(x) for x in black)),
        float(a),
        float(b),
        float(white),
        int(margin),
        ctypes.byref(out),
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_raw_mosaic_green_detail')
    if out.state != GD_OK:
        return None
    return dict(gd_z=out.gd_z, E_S=out.e_s, var_hp=out.var_hp, ok_share=out.ok_share, tiles=out.tiles)


def match_part(T, B, nT, nB, sigma=2.0):
    """sharp_match_part: find the template T (th x tw) in the search plane B (black-subtracted green planes, DN); nT, nB:
    their (a, b) noise lines; sigma: low-pass sigma in plane px. Same result as field/pairs.py match_part ->
    dict(iy, ix, ncc, ceil, score, edge)"""
    lib = _load()
    if lib is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, reason)
    T, B = np.asarray(T, np.float64), np.asarray(B, np.float64)
    if T.strides[1] != 8:
        T = np.ascontiguousarray(T)
    if B.strides[1] != 8:
        B = np.ascontiguousarray(B)
    out = MatchPart()
    rc = lib.sharp_match_part(
        T.ctypes.data_as(ctypes.POINTER(_d)),
        T.shape[0],
        T.shape[1],
        T.strides[0] // 8,
        B.ctypes.data_as(ctypes.POINTER(_d)),
        B.shape[0],
        B.shape[1],
        B.strides[0] // 8,
        (_d * 2)(float(nT[0]), float(nT[1])),
        (_d * 2)(float(nB[0]), float(nB[1])),
        float(sigma),
        ctypes.byref(out),
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_match_part')
    return dict(iy=out.iy, ix=out.ix, ncc=out.ncc, ceil=out.ceil, score=out.score, edge=bool(out.edge))
