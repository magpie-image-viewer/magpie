# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal ctypes binding to the system libjpeg-turbo 3 TurboJPEG API (no pip package).

decode_gray(jpg, region=None, scale=1) -> uint8 array of the luma (Y) plane only.
  - Grayscale output from a YCbCr JPEG makes libjpeg skip the chroma IDCT,
    upsampling and colour conversion (Huffman decoding still covers all
    components), so a full-size gray decode is ~2x faster than RGB.
  - region=(x0, y0, x1, y1) in (scaled) image pixels: only that region is
    decompressed (tj3SetCroppingRegion). Rows below the region are never
    touched; rows above are entropy-decoded but not IDCT'd; columns outside it
    are entropy-decoded only. x0 is aligned down to the iMCU width; the
    returned array is cut back to exactly the requested region.
  - scale: DCT-domain downscale 1, 2, 4 or 8 (1/scale size), almost free.
  - fast_gray: an optional exact grey crop decoder function(jpg, (x0, y0, x1, y1)) -> uint8 array or None, set by
    field/cppbox.py when sharplib has sharp_jpeg_luma_u8 (it parses the rows above the crop 2-3x faster).
    decode_gray uses it for a full-scale region of at most a quarter of the image; the pixels are the same
    as turbojpeg's, and a None result (a stream it does not support) falls back to turbojpeg.
  - lib_decode: an optional decoder function(jpg, (x0, y0, x1, y1), scale, gray) -> uint8 array or None, set by
    field/cppbox.py when sharplib has sharp_jpeg_decode. The region is in full-resolution pixels (the scaled
    region times scale, clipped to the image). decode() tries it first, for grey and RGB, any scale and region;
    the library does the iMCU snapping and the crop and uses its luma crop decoder for small grey crops, so it
    covers what fast_gray does (cppbox still sets fast_gray, which then only serves a stream lib_decode refused).
    The pixels are the same as the code below gives; a None result falls back to it.
Returns None if the library is missing (the caller falls back to PIL).
"""

import ctypes, ctypes.util, threading
import numpy as np

TJINIT_DECOMPRESS = 1
TJPARAM_SUBSAMP, TJPARAM_JPEGWIDTH, TJPARAM_JPEGHEIGHT = 4, 5, 6
TJPF_RGB, TJPF_GRAY = 0, 6
MCU_W = {0: 8, 1: 16, 2: 16, 3: 8, 4: 8, 5: 32, 6: 8, 7: 32, 8: 16}


class _Region(ctypes.Structure):
    _fields_ = [('x', ctypes.c_int), ('y', ctypes.c_int), ('w', ctypes.c_int), ('h', ctypes.c_int)]


class _Scale(ctypes.Structure):
    _fields_ = [('num', ctypes.c_int), ('denom', ctypes.c_int)]


_lib = None
for name in ('libturbojpeg.so.0', ctypes.util.find_library('turbojpeg') or ''):
    try:
        _lib = ctypes.CDLL(name)
        _lib.tj3Init  # TurboJPEG 3 API present?
        break
    except (OSError, AttributeError):
        _lib = None
if _lib is not None:
    _lib.tj3Init.restype = ctypes.c_void_p
    _lib.tj3Init.argtypes = [ctypes.c_int]
    _lib.tj3Destroy.argtypes = [ctypes.c_void_p]
    _lib.tj3GetErrorStr.restype = ctypes.c_char_p
    _lib.tj3GetErrorStr.argtypes = [ctypes.c_void_p]
    _lib.tj3Get.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _lib.tj3DecompressHeader.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    _lib.tj3SetScalingFactor.argtypes = [ctypes.c_void_p, _Scale]
    _lib.tj3SetCroppingRegion.argtypes = [ctypes.c_void_p, _Region]
    _lib.tj3Decompress8.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
    ]

available = _lib is not None
_tls = threading.local()
fast_gray = None  # see the module docstring
lib_decode = None  # see the module docstring


def _handle():
    h = getattr(_tls, 'h', None)
    if h is None:
        h = _tls.h = _lib.tj3Init(TJINIT_DECOMPRESS)
    return h


def _drop():
    """destroy this thread's handle after a failed call: a handle that met a damaged JPEG keeps its state (Huffman
    tables, cropping region) and then fails or misreads the next, good JPEG of the same worker"""
    h = getattr(_tls, 'h', None)
    _tls.h = None
    if h is not None:
        _lib.tj3Destroy(h)


def header(jpg):
    """-> (width, height, subsamp)"""
    h = _handle()
    if _lib.tj3DecompressHeader(h, jpg, len(jpg)):
        msg = _lib.tj3GetErrorStr(h).decode()
        _drop()
        raise ValueError(msg)
    return _lib.tj3Get(h, TJPARAM_JPEGWIDTH), _lib.tj3Get(h, TJPARAM_JPEGHEIGHT), _lib.tj3Get(h, TJPARAM_SUBSAMP)


def decode(jpg, region=None, scale=1, gray=True):
    try:
        return _decode(jpg, region, scale, gray)
    except ValueError:
        _drop()
        raise


def _decode(jpg, region, scale, gray):
    h = _handle()
    W, H, ss = header(jpg)
    sw, sh = -(-W // scale), -(-H // scale)
    if region is None:
        x0, y0, x1, y1 = 0, 0, sw, sh
    else:
        x0, y0, x1, y1 = (int(round(v)) for v in region)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(sw, x1), min(sh, y1)
        if x1 <= x0 or y1 <= y0:
            return np.zeros((0, 0), np.uint8)
    if lib_decode is not None:
        out = lib_decode(jpg, (x0 * scale, y0 * scale, min(x1 * scale, W), min(y1 * scale, H)), scale, gray)
        if out is not None:
            return out
    if _lib.tj3SetScalingFactor(h, _Scale(1, scale)):
        raise ValueError(_lib.tj3GetErrorStr(h).decode())
    if region is not None:
        # the faster exact decoder for small crops (large ones: turbojpeg's SIMD IDCT wins)
        if gray and scale == 1 and fast_gray is not None and 4 * (x1 - x0) * (y1 - y0) <= W * H:
            out = fast_gray(jpg, (x0, y0, x1, y1))
            if out is not None:
                return out
    mw = max(1, MCU_W.get(ss, 16) // scale)
    ax = x0 - x0 % mw
    cropped = (ax, y0, x1, y1) != (0, 0, sw, sh)
    r = _Region(ax, y0, x1 - ax, y1 - y0) if cropped else _Region(0, 0, 0, 0)
    if _lib.tj3SetCroppingRegion(h, r):
        raise ValueError(_lib.tj3GetErrorStr(h).decode())
    ch = 1 if gray else 3
    out = np.empty((y1 - y0, x1 - ax, ch), np.uint8)
    rc = _lib.tj3Decompress8(h, jpg, len(jpg), out.ctypes.data, out.strides[0], TJPF_GRAY if gray else TJPF_RGB)
    if cropped:
        _lib.tj3SetCroppingRegion(h, _Region(0, 0, 0, 0))
    if rc:
        msg = _lib.tj3GetErrorStr(h).decode()
        if 'warning' not in msg.lower() and 'extraneous' not in msg.lower():
            raise ValueError(msg)
    out = out[:, x0 - ax :]
    return out[..., 0] if gray else out


def decode_gray(jpg, region=None, scale=1):
    return decode(jpg, region, scale, True)
