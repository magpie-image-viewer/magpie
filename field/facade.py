# SPDX-License-Identifier: GPL-3.0-or-later
"""The imgcore facade (libimgcore_facade, imgcore's facade/ project): one library over crxfast and sharplib with coarse
calls on owned buffers. Optional: every caller falls back to its own Python path when the facade is off.

Today the RAW read of the first pass goes through it (raw_read: rawgate._noise_read in one call: window geometry, one
decode from sensor column 0, the Dark Strip, the read-noise variances and Frame Noise). The decoded read stays with the
frame (one frame per process), so a later read inside it, the AF box -> subject box switch, decodes nothing (about 2 ms
instead of about 50). The numbers equal the Python path's.

Loading. MAGPIE_FACADE names the library file or its build folder (0 turns the facade off); without it the build folder
facade/build of the imgcore checkout (MAGPIE_IMGCORE, else the one next to this repository) is tried, where launch.py
builds it. The facade links crxfast and sharplib; it is used
only when it shares the very instances this process loaded (imc_linked_symbol against the addresses of our own
crxfast_open and sharp_abi_version: on Linux and macOS the loader reuses a library already loaded under the same
soname, so the facade is loaded after cppbox and rawcrop loaded theirs). Otherwise it stays off and reason says why,
because a crxfast handle of one instance cannot be used by another.
"""

import ctypes as C
import logging
import math
import os
import sys
import threading
import weakref
from pathlib import Path

import numpy as np

from field import imgapi, paths

log = logging.getLogger(__name__)
ABI = 0  # IMC_ABI_VERSION this binding speaks (unstable)
_lock = threading.Lock()
_lib = None
_tried = False
reason = 'not loaded yet'
_last = None  # weakref to the frame whose read the facade keeps
enabled = True  # switch: the first pass uses the facade when it loads (MAGPIE_FACADE=0 turns it off)

WIDEN = 1  # IMC_RAW_WIDEN
OUTSIDE, NO_STRIP = 1, 2  # imc_raw_read_result.why


class RawParams(C.Structure):
    """imc_raw_params of facade.h (IMC_RAW_PARAMS_VERSION 1)"""

    _fields_ = [
        ('version', C.c_int32),
        ('margin', C.c_int32),
        ('ob_row_pad', C.c_int32),
        ('band_top', C.c_int32),
        ('band_rows', C.c_int32),
        ('band_lead', C.c_int32),
        ('rb_margin', C.c_int32),
        ('rb_min', C.c_int32),
        ('pad', C.c_int32),
        ('shrink_margin', C.c_int32),
        ('exclude_px', C.c_int32),
        ('ob_inset', C.c_int32 * 2),
        ('ob_min_w', C.c_int32),
        ('ob_guard', C.c_int32),
        ('ob_scan_past', C.c_int32),
        ('ob_ref', C.c_int32 * 2),
        ('ob_black_min_w', C.c_int32),
        ('ob_block', C.c_int32),
        ('ob_band_min', C.c_int32),
        ('ob_settle_k', C.c_double),
        ('ob_step_min', C.c_double),
        ('reserved', C.c_int32 * 8),
    ]


class RawRead(C.Structure):
    """imc_raw_read_result of facade.h (IMC_RAW_READ_VERSION 1)"""

    _fields_ = [
        ('version', C.c_int32),
        ('why', C.c_int32),
        ('window', C.c_int32 * 4),
        ('ob_rows', C.c_int32 * 2),
        ('band', C.c_int32 * 2),
        ('read', C.c_int32 * 4),
        ('x1', C.c_int32),
        ('widened', C.c_int32),
        ('ob_cols', C.c_int32 * 2),
        ('ob_kind', C.c_int32),
        ('ob_why', C.c_int32),
        ('ob_has_black', C.c_int32),
        ('ob_edge', C.c_int32),
        ('ob_skip', C.c_int32),
        ('ob_black_cols', C.c_int32 * 2),
        ('black_measured', C.c_int32),
        ('black', C.c_double * 4),
        ('ob_black', C.c_double * 4),
        ('obv', C.c_double * 4),
        ('band_cfa', C.c_int32),
        ('nf_status', C.c_int32),
        ('nf_tiles', C.c_int32),
        ('nf_bins', C.c_int32),
        ('nf_a', C.c_double),
        ('nf_a_se', C.c_double),
        ('nf_resid', C.c_double),
        ('nf_contam', C.c_double),
        ('nf_b_g', C.c_double),
        ('nf_m_lo', C.c_double),
        ('nf_m_hi', C.c_double),
        ('nf_ms', C.c_double),
        ('ms_decode', C.c_double),
        ('ms_noise', C.c_double),
        ('decoded', C.c_int32),
        ('reserved', C.c_int32 * 7),
    ]


class JpegRead(C.Structure):
    """imc_jpeg_result of facade.h (IMC_JPEG_READ_VERSION 1)"""

    _fields_ = [
        ('version', C.c_int32),
        ('rc', C.c_int32),
        ('decoded', C.c_int32),
        ('n_q', C.c_int32),
        ('es_q75', C.c_float * 8),
        ('pct', C.c_double * 16),
        ('ms_decode', C.c_double),
        ('ms_measure', C.c_double),
        ('reserved', C.c_int32 * 8),
    ]


jpeg_ok = False  # the loaded facade has imc_jpeg_read (the JPEG side of the first pass in one call)


def _names():
    return {'win32': ['imgcore_facade.dll'], 'darwin': ['libimgcore_facade.dylib']}.get(
        sys.platform, ['libimgcore_facade.so']
    )


def candidates():
    """facade library files to try, in order (MAGPIE_FACADE, else <imgcore checkout>/facade/build); [] when it is 0"""
    v = os.environ.get('MAGPIE_FACADE', '').strip()
    if v == '0':
        return []
    if v:
        p = Path(v).expanduser()
        if not p.is_dir():
            return [p]
        dirs = [p, p / 'build', p / 'build' / 'Release']
    else:  # the build launch.py makes: <MAGPIE_IMGCORE or ../imgcore>/facade/build
        ic = os.environ.get('MAGPIE_IMGCORE', '').strip()
        base = (Path(ic).expanduser() if ic else paths.repo_root().parent / 'imgcore') / 'facade'
        dirs = [base / 'build', base / 'build' / 'Release']
    return [d / n for d in dirs for n in _names()]


def _addr(fn):
    return C.cast(fn, C.c_void_p).value


def _params():
    from field import framenoise, rawcrop, rawfeat, rawgate

    R = rawfeat
    p = RawParams()
    p.version = 1
    p.margin, p.ob_row_pad, p.band_top = R.MARGIN, R.OB_ROW_PAD, R.OB_BAND_TOP
    p.band_rows, p.band_lead = R.OB_BAND_ROWS, R.OB_BAND_LEAD
    p.rb_margin, p.rb_min, p.pad, p.shrink_margin = rawgate.RB_MARGIN, 32, rawcrop.PAD, rawcrop.SHRINK_MARGIN
    p.exclude_px = framenoise.EXCLUDE_PX
    p.ob_inset[0], p.ob_inset[1] = R.OB_INSET
    p.ob_min_w, p.ob_guard, p.ob_scan_past = R.OB_MIN_W, R.OB_GUARD, R.OB_SCAN_PAST
    p.ob_ref[0], p.ob_ref[1] = R.OB_REF
    p.ob_black_min_w, p.ob_block, p.ob_band_min = R.OB_BLACK_MIN_W, R.OB_BLOCK, R.OB_BAND_MIN
    p.ob_settle_k, p.ob_step_min = float(R.OB_SETTLE_K), float(R.OB_STEP_MIN)
    return p


def _load():
    """the facade library, or None (reason says why); loaded once per process, after crxfast and sharplib"""
    global _lib, _tried, reason
    with _lock:
        if _tried:
            return _lib
        _tried = True
        from field import cppbox, rawcrop

        crx, sharp = rawcrop._crxfast(), cppbox.load()
        if crx is None or sharp is None:
            reason = 'crxfast or sharplib is not loaded'
            return None
        cands = candidates()
        if not cands:
            reason = 'off (MAGPIE_FACADE=0)'
            return None
        why = []
        for p in cands:
            if not p.is_file():
                continue
            try:
                lib = C.CDLL(str(p))
                lib.imc_abi_version.restype = C.c_int32
                if lib.imc_abi_version() != ABI:
                    why.append(f'{p}: ABI {lib.imc_abi_version()}, binding {ABI}')
                    continue
                for n in (
                    'imc_raw_read',
                    'imc_frame_adopt',
                    'imc_linked_symbol',
                    'imc_frame_band',
                    'imc_frame_drop_band',
                ):
                    if not hasattr(lib, n):
                        raise AttributeError(f'no {n} (an older facade build)')
                lib.imc_check.restype = C.c_int32
                lib.imc_last_error.restype = C.c_char_p
                if lib.imc_check():
                    why.append(f'{p}: {lib.imc_last_error().decode(errors="replace")}')
                    continue
                lib.imc_linked_symbol.restype = C.c_void_p
                lib.imc_linked_symbol.argtypes = [C.c_int32]
                if lib.imc_linked_symbol(0) != _addr(crx.crxfast_open) or lib.imc_linked_symbol(1) != _addr(
                    sharp.sharp_abi_version
                ):
                    why.append(f'{p}: links other crxfast / sharplib instances than this process loaded')
                    continue
                P = C.POINTER
                lib.imc_frame_adopt.restype = C.c_int32
                lib.imc_frame_adopt.argtypes = [C.c_void_p, P(C.c_void_p)]
                lib.imc_close.restype = None
                lib.imc_close.argtypes = [C.c_void_p]
                lib.imc_raw_read.restype = C.c_int32
                lib.imc_raw_read.argtypes = [
                    C.c_void_p,
                    P(RawParams),
                    P(imgapi.IcBox),
                    C.c_uint32,
                    C.c_int32,
                    P(RawRead),
                ]
                lib.imc_frame_band.restype = C.c_int32
                lib.imc_frame_band.argtypes = [C.c_void_p, P(C.c_void_p), P(imgapi.IcBox)]
                lib.imc_buf_view.restype = C.c_int32
                lib.imc_buf_view.argtypes = [C.c_void_p, P(imgapi.IcImage)]
                lib.imc_buf_release.restype = None
                lib.imc_frame_drop_band.restype = None
                lib.imc_frame_drop_band.argtypes = [C.c_void_p]
                lib.imc_buf_release.argtypes = [C.c_void_p]
                if hasattr(lib, 'imc_jpeg_read') and hasattr(lib, 'imc_frame_jpeg'):
                    lib.imc_jpeg_read.restype = C.c_int32
                    lib.imc_jpeg_read.argtypes = [
                        C.c_void_p,
                        C.c_char_p,
                        C.c_size_t,
                        P(imgapi.IcBox),
                        P(imgapi.IcBox),
                        C.c_float,
                        P(C.c_int32),
                        C.c_int32,
                        P(C.c_double),
                        C.c_int32,
                        C.c_void_p,
                        C.c_size_t,
                        P(JpegRead),
                    ]
                    lib.imc_frame_jpeg.restype = C.c_int32
                    lib.imc_frame_jpeg.argtypes = [C.c_void_p, P(C.c_void_p), P(imgapi.IcBox)]
                    globals()['jpeg_ok'] = True
                _lib, reason = lib, str(p)
                globals()['_P'] = _params()
                log.info('imgcore facade: on (%s)', p)
                return lib
            except (OSError, AttributeError) as e:
                why.append(f'{p}: {e}')
        reason = '; '.join(why) or 'not built (' + ', '.join(str(c) for c in cands[:1]) + ')'
        log.info('imgcore facade: off (%s)', reason)
        return None


def available():
    """the facade is loaded and shares this process's crxfast and sharplib"""
    return enabled and _load() is not None


def close(handle):
    """close an adopted frame (rawcrop._CrxFrame.__del__, before its crxfast handle closes)"""
    if _lib is not None and handle:
        _lib.imc_close(handle)


class _Buf:
    """a numpy view of an imc_buf: the reference is released when the last array over it goes"""

    def __init__(self, lib, b):
        self.lib, self.b = lib, b
        im = imgapi.IcImage()
        if lib.imc_buf_view(b, C.byref(im)):
            raise RuntimeError('imc_buf_view failed')
        es = {imgapi.IC_U16: 2, imgapi.IC_U8: 1}.get(im.pixel)
        if es is None:
            raise RuntimeError('imc_buf_view: not a uint8 or uint16 buffer')
        self.__array_interface__ = dict(
            shape=(im.height, im.width),
            typestr='<u2' if es == 2 else '|u1',
            data=(im.data, True),
            strides=(im.stride * es, es),
            version=3,
        )

    def __del__(self):
        if self.b:
            self.lib.imc_buf_release(self.b)
            self.b = None


def _adopt(lib, frame):
    """the facade frame over rawcrop's crxfast frame (kept on it, closed with it), or None"""
    h = getattr(frame, '_imc', None)
    if h is None:
        hp = C.c_void_p()
        if lib.imc_frame_adopt(C.c_void_p(frame.h), C.byref(hp)):
            return None
        h = frame._imc = hp.value
    return h


def jpeg_read(frame, jpg, region, box, iso, tiles, qs):
    """the JPEG side of the first pass through imc_jpeg_read on a crxfast frame (rawcrop._CrxFrame): the grey decode of
    region (image px), Box Edges on box (region px) at the tile sizes tiles and the percentiles qs of box -> (crop, rc,
    features, es_q75 list, percentiles list) with crop the read-only uint8 grey of region (the frame keeps it, so a later
    box inside it decodes nothing) and features a cppbox.Features; None when the facade cannot serve it (the caller decodes
    and measures with the separate calls, the same numbers)"""
    from field import cppbox

    lib = _load()
    if lib is None or not (enabled and jpeg_ok):
        return None
    h = _adopt(lib, frame)
    if h is None:
        return None
    f = cppbox.Features()
    r = JpegRead()
    tl = (C.c_int32 * len(tiles))(*tiles)
    ql = (C.c_double * len(qs))(*[float(v) for v in qs])
    rg, bx = imgapi.box(*region), imgapi.box(*box)
    iso = float(iso) if iso is not None and math.isfinite(float(iso)) else 0.0
    if lib.imc_jpeg_read(
        h,
        jpg,
        len(jpg),
        C.byref(rg),
        C.byref(bx),
        iso,
        tl,
        len(tiles),
        ql,
        len(qs),
        C.byref(f),
        C.sizeof(f),
        C.byref(r),
    ):
        return None
    b, rect = C.c_void_p(), imgapi.IcBox()
    if lib.imc_frame_jpeg(h, C.byref(b), C.byref(rect)) or not b.value:
        return None
    a = np.asarray(_Buf(lib, b.value))
    a.flags.writeable = False
    crop = a[region[1] - rect.y0 : region[3] - rect.y0, region[0] - rect.x0 : region[2] - rect.x0]
    return crop, int(r.rc), f, [float(v) for v in r.es_q75[: len(tiles)]], [float(v) for v in r.pct[: len(qs)]]


def raw_read(frame, box, widen, threads):
    """rawgate._noise_read's read of a crxfast frame (rawcrop._CrxFrame, whose decode lock the caller holds): -> (RawRead,
    read) with read the decoded uint16 mosaic of RawRead.read (sensor column 0, row read[1]; read only), or None when the
    facade cannot serve it (the caller runs its own path). box: the AF box in image px"""
    lib = _load()
    if lib is None or not enabled:
        return None
    global _last
    h = getattr(frame, '_imc', None)
    prev = _last() if _last is not None else None
    if prev is not None and prev is not frame and getattr(prev, '_imc', None):
        lib.imc_frame_drop_band(prev._imc)  # one kept read per process: the memory of one band, not of every open frame
    _last = weakref.ref(frame)
    if h is None:
        h = _adopt(lib, frame)
        if h is None:
            return None
    r = RawRead()
    bx = imgapi.box(*box)
    if lib.imc_raw_read(h, C.byref(_P), C.byref(bx), WIDEN if widen else 0, int(threads), C.byref(r)):
        return None
    b, rect = C.c_void_p(), imgapi.IcBox()
    if r.why == OUTSIDE:
        return r, None
    if lib.imc_frame_band(h, C.byref(b), C.byref(rect)) or not b.value:
        return None
    a = np.asarray(_Buf(lib, b.value))
    a.flags.writeable = False
    # the frame's read may be larger than this call's (a reused one): cut it to this call's read
    a = a[r.read[1] - rect.y0 : r.read[3] - rect.y0, : r.read[2]]
    return r, a
