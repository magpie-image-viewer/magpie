# SPDX-License-Identifier: GPL-3.0-or-later
"""Spectral Cutoff (proposed): the highest frequency at which the two green planes of the target still share signal
(field/rawgate.py stores it as raw_cx and raw_cut; display only, no weight in any score). The reading is the library's
sharp_raw_cutoff (include/sharp/rawcutoff.h): the phase-corrected G1 x G2 cross spectrum on the half plane, 40 radial bins to
0.25 cycles per sensor px, z = sum Re X / sqrt(sum Im X^2) per bin, the first run of z >= 3 from bin 2 with the crossing
interpolated (cut_i). There is no numpy fallback of the runtime: a libsharp without the export leaves `available()` False
with the reason in `reason`, and the frame has no cutoff. The numpy oracle is notes/eagle/proto/2026-10-20-cutoff-spec-ref.py
cut_i_reading; analysis-scripts/ and the check tools compare against it. The window rule (a centred square of side
min(480, even floor of the short side) sensor px, a minimum side by ISO) is `square`, the same for the reading and for the
area the Library View outlines. The library is loaded through field/cppbox.py, like field/rgdlib.py."""

import ctypes
import math

import numpy as np

from field import imgapi, rawfeat_cpp

_d = ctypes.c_double
STRUCT_ID = 49  # SHARP_STRUCT_RAW_CUTOFF of include/sharp/core.h
VERSION = 1  # SHARP_RAWCUTOFF_VERSION
BINS = 40  # SHARP_CUT_BINS: radial bins over 0 .. 0.25 cycles per sensor px
ST_OK, ST_NO_SIGNAL, ST_TOO_SMALL = 0, 1, 2  # SHARP_CUT_*
MAX_SIDE = 480  # sensor px: the cap of the window side (the judged pair crop of the evaluation)
MIN_SIDE_LO, MIN_SIDE_HI = 160, 240  # sensor px: the smallest side at ISO <= ISO_SPLIT and above it
ISO_SPLIT = 6400  # the spec names 160 px for ISO <= 6400 and 240 px for ISO >= 12800; the stops between take the larger
Z_MIN, K0, F_MAX = 3.0, 2, 0.25  # the rule applied to the stored S and V (as the library and the numpy oracle)
F_COARSE = (
    0.03  # cycles per sensor px: upper edge of the coarse band of coarse_z (blur up to D ~ 8 px does not reach it)
)

_lib = None
_tried = False
reason = ''  # why available() is False ('' when it is True)


class Result(ctypes.Structure):
    """sharp_raw_cutoff_result of include/sharp/rawcutoff.h (SHARP_RAWCUTOFF_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('state', ctypes.c_int),
        ('run_bins', ctypes.c_int),
        ('bins', ctypes.c_int),
        ('cut_i', _d),
        ('cut_run', _d),
        ('z_max', _d),
        ('z_low', _d),
        ('S', _d * BINS),
        ('V', _d * BINS),
        ('z', _d * BINS),
        ('n', ctypes.c_int32 * BINS),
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
    except Exception as e:  # noqa: BLE001 - any loader failure means: no cutoff
        reason = f'libsharp load failed: {e}'
        return None
    if lib is None:
        reason = f'libsharp not available: {cppbox.error}'
        return None
    if not hasattr(lib, 'sharp_raw_cutoff'):
        reason = f'{cppbox.path} has no sharp_raw_cutoff (a library from before the Spectral Cutoff)'
        return None
    try:
        imgapi.check_struct(lib, 'sharp', STRUCT_ID, Result)
        P, i32 = ctypes.POINTER, ctypes.c_int32
        lib.sharp_raw_cutoff.restype = i32
        lib.sharp_raw_cutoff.argtypes = [
            P(imgapi.IcImage),
            i32,
            _d * 4,
            _d,
            _d,
            P(ctypes.c_uint8),
            ctypes.c_ssize_t,
            P(Result),
        ]
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """libsharp loaded with sharp_raw_cutoff and a struct size that matches"""
    return _load() is not None


def min_side(iso):
    """the smallest window side, sensor px, for a frame of that ISO (NaN or None: the larger minimum)"""
    ok = isinstance(iso, (int, float)) and math.isfinite(iso) and iso <= ISO_SPLIT
    return MIN_SIDE_LO if ok else MIN_SIDE_HI


def square(h, w, iso):
    """(side, oy, ox) of the cutoff window inside a RAW window of h x w sensor px, or None when it is under the minimum side.
    side: min(MAX_SIDE, the shorter side rounded down to even); oy, ox: the even offset of the centred square (even, so the
    Bayer phase of the square is that of the window). iso: the frame's ISO (NaN or None: the larger minimum)"""
    side = min(MAX_SIDE, 2 * (min(h, w) // 2))
    if side < min_side(iso):
        return None
    return side, 2 * ((h - side) // 4), 2 * ((w - side) // 4)


def read(win, ph, origin, black, iso, a=math.nan, b=math.nan):
    """the Spectral Cutoff reading of the centred square of a uint16 Bayer window through sharp_raw_cutoff. win: the 2-D mosaic
    of the target window (rawgate's window); ph, origin: the CFA phase (rawcrop.info()['ph']) and the window's (x, y) on the
    sensor; black: levels in plane order R, G1, G2, B; iso: the frame's ISO (the minimum side). a, b: the noise line (the
    library does not use it). Returns dict(side, cut (cut_i, cycles per sensor px), state, run, S, V (40 floats each),
    z (40), ms), or None when the window is under the minimum side; raises ImgError on a bad call or a missing export"""
    lib = _load()
    if lib is None:
        raise imgapi.ImgError(imgapi.IC_E_ARG, reason)
    win = np.asarray(win)
    sq = square(win.shape[0], win.shape[1], iso)
    if sq is None:
        return None
    side, oy, ox = sq
    sub = np.ascontiguousarray(win[oy : oy + side, ox : ox + side])
    im = imgapi.view(sub, imgapi.IC_CFA_RGGB)[0]
    out = Result()
    rc = lib.sharp_raw_cutoff(
        ctypes.byref(im),
        rawfeat_cpp._cfa(ph, (origin[0] + ox, origin[1] + oy)),
        (_d * 4)(*(float(x) for x in black)),
        float(a),
        float(b),
        None,
        0,
        ctypes.byref(out),
    )
    imgapi.check(lib, 'sharp', rc, 'sharp_raw_cutoff')
    if out.state == ST_TOO_SMALL:
        return None
    return dict(
        side=side,
        cut=out.cut_i,
        state=out.state,
        run=out.run_bins,
        S=list(out.S),
        V=list(out.V),
        z=list(out.z),
        ms=out.total_ms,
    )


def cut_of(S, V):
    """(cut_i, state) of 40 stored bin sums by the library's rule: z = S / sqrt(max(V, 1e-30)); the first run of z >= 3 from bin 2;
    the crossing to 3 interpolated linearly between the last bin that passes and the first that fails. state 'floor' when bin 2
    already fails (cut_i = half the centre of bin 2), 'pinned' when the run reaches the last bin (0.25), else 'ok'. This is the
    numpy oracle's function (notes/eagle/proto/2026-10-20-cutoff-spec-ref.py cut_i_reading) for a Python-side rule change"""
    S, V = np.asarray(S, float), np.asarray(V, float)
    z = S / np.sqrt(np.maximum(V, 1e-30))
    df = F_MAX / BINS
    fc = (np.arange(BINS) + 0.5) * df
    j = K0
    while j < BINS and z[j] >= Z_MIN:
        j += 1
    if j == K0:
        return float(fc[K0] / 2), 'floor'
    if j == BINS:
        return F_MAX, 'pinned'
    t = (z[j - 1] - Z_MIN) / max(z[j - 1] - z[j], 1e-12)
    return float(fc[j - 1] + t * df), 'ok'


def coarse_z(cx):
    """log10 of the coarse-band detection z of a stored cross spectrum cx (unpack()'s dict, or any dict with S and V): the summed S of the
    bins with centre below F_COARSE over the root of their summed V (the imaginary part carries no signal, so the denominator is the noise
    alone). The cutoff's content-to-noise reference of the level v3 content term (field/levelv3.py). None for no spectrum or a band with
    no positive signal"""
    if not cx:
        return None
    S, V = np.asarray(cx['S'], float), np.asarray(cx['V'], float)
    m = (np.arange(BINS) + 0.5) * (F_MAX / BINS) < F_COARSE
    z = float(np.sum(S[m])) / math.sqrt(max(float(np.sum(V[m])), 1e-30))
    return math.log10(z) if z > 0 else None


def pack(rd, masked=False):
    """read()'s dict as one string for the row column raw_cx: the window side, the mask flag (1: the square lies in a mask
    ROI's bounding box and was not masked), then S_0..S_39 and V_0..V_39 ('' for None). The rule is applied at score time"""
    if not rd:
        return ''
    v = [rd['side'], 1 if masked else 0, *rd['S'], *rd['V']]
    return ','.join(repr(float(x)) for x in v)


def unpack(text):
    """pack() back to dict(side, masked, S, V), or None when the text is missing or malformed"""
    try:
        v = [float(x) for x in str(text).split(',')]
    except ValueError:
        return None
    if len(v) != 2 + 2 * BINS or not all(math.isfinite(x) for x in v):
        return None
    return dict(side=int(v[0]), masked=bool(v[1]), S=v[2 : 2 + BINS], V=v[2 + BINS :])
