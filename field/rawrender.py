# SPDX-License-Identifier: GPL-3.0-or-later
"""The RAW view of a CR3 frame (experimental): the whole JPEG area rendered from the sensor data instead of the
embedded camera JPEG, for the viewer's full-image source switch (GET /api/full?r=raw|rawp|rawv|rawpv).

full_jpeg(path, pruned, view_pass=False, tone='exp') -> JPEG bytes (quality JPEG_QUALITY): the RAW over the JPEG's area (the
sensor crop of rawcrop.info), same pixel size and orientation as the camera JPEG. Raises rawcrop.Unavailable (str()
says why) for a file that is not a CR3 or that rawcrop cannot read.

The pipeline (docs/viewer/ALGORITHMS.md, "RAW view render"):

  1. the Bayer mosaic of the crop (full decode, or the pruned decode that skips the Level 0 high-frequency
     subbands, about 3 x faster and softer), black level subtracted per colour, camera white balance applied, scaled
     by 1 / (white - mean black);
  2. highlight clip: the white-balanced mosaic is clipped to 1.0 before the demosaic, so a channel that saturated
     does not leave a coloured fringe, and the result is clamped to 0..1 after the matrix;
  3. Malvar-He-Cutler demosaic (rawcrop._demosaic), camera RGB -> linear sRGB matrix (rawcrop info rgb_cam);
  4. one fixed tone curve, applied to each linear channel through a LUT. The default is the Exposure Tone
     (lut_exposure(), tone 'exp'): grey = 275 v / (v + 1), v = (y / 0.1058) ** 1.10, with y the linear level (1.0 = the
     white level after white balance), so the frame is as bright as the camera exposed it: a dark subject stays dark and a
     bright sky does not clip. The older Matched Tone (lut(), tone 'std') is a global gain EXPOSURE_K, a soft highlight
     shoulder that reaches 1.0 at the white level, then the sRGB gamma; EXPOSURE_K was fitted once so that the median grey
     of the render matches the camera JPEG's across the noise bands (analysis-scripts/rawview/calib_k.py). Neither curve
     looks at the frame or uses the camera JPEG; both are display only (no score or box reading uses them).

No lens correction (vignetting, distortion, chromatic aberration), no colour grading. No denoise and no sharpening,
unless view_pass is set: then the finished RGB8 frame goes through the view pass (field/viewpass.py, "View Pass" in the
algorithms doc) before the encode: chroma noise reduction, light luma noise reduction and a cored unsharp mask for the
full decode, the chroma step alone for the pruned decode.

Two implementations with the same maths: the crxfast library's crxfast_render (C++, several threads), used when the
loaded library exports it, and a numpy fallback in row strips (slow: several seconds). Both take the same LUT.

JPEG encode: when the loaded library exports crxfast_encode_jpeg (built with libjpeg), the RGB array is encoded by it:
restart segments of one MCU row each, encoded on JPEG_THREADS threads (PIL's encoder holds the GIL, so Python threads
do not scale) and joined into one baseline 4:2:0 JPEG, no copy of the array. The decoded pixels are identical to the
PIL encode at JPEG_QUALITY; the file is about 0.03 % larger (the restart markers and the DRI). Otherwise, or when
that call fails, PIL encodes in one pass.
"""

import ctypes as C
import io
import os
import threading

import numpy as np
from PIL import Image

from field import cpus, imgapi, rawcrop, viewpass

LUT_N = 16384  # CRXFAST_RENDER_LUT_N: entries of the tone LUT (linear 0..1 -> sRGB 8 bit)
EXPOSURE_K = 1.74  # global exposure gain in front of the shoulder (set by analysis-scripts/rawview/calib_k.py)
N_EXP = 1.10  # Exposure Tone: contrast of the log-logistic curve (notes/eagle/proto/2026-10-20-jl-exposure-tone.py)
C_EXP = 0.1058  # Exposure Tone: linear level that lands at TOP_EXP / 2
TOP_EXP = 275.0  # Exposure Tone: asymptote in grey levels; 255 is reached at y = 1.07, above the white level
TONES = ('exp', 'std')  # the tones of render(): the Exposure Tone (default) and the older Matched Tone
KNEE = 0.8  # linear level (after the gain) where the highlight shoulder starts
JPEG_QUALITY = 92  # quality of the JPEG the viewer receives
STRIP = 256  # rows per strip of the numpy fallback (bounds its memory)
RENDER_LOCK = threading.Lock()  # one render at a time: it takes every core and a few hundred MB

JPEG_THREADS = min(16, cpus.usable())  # threads of crxfast_encode_jpeg (it takes no lock: the render is done)

_R = {'ready': False}  # the crxfast_render binding, set up once
_J = {'ready': False}  # the crxfast_encode_jpeg binding, set up once

# Dual-illuminant camera-to-sRGB calibration matrices (Illuminant A 2856K and D65 6504K):
# Maps white-balanced camera RGB to linear sRGB. Under warm tungsten/indoor lighting (low Kelvin),
# M_A subtracts less green and maintains red luminance, preventing the olive/green cast of a static D65 matrix.
_RGB_CAM_A = np.array(
    [[1.7494, -0.7521, 0.0030], [-0.1954, 1.2270, -0.0317], [-0.0067, 0.0358, 0.9708]], dtype=np.float32
)
_RGB_CAM_D65 = np.array(
    [[1.5943, -0.6238, 0.0295], [-0.1738, 1.6337, -0.4599], [-0.0171, -0.4444, 1.4615]], dtype=np.float32
)


def render_rgb_cam(wb, fallback):
    """Interpolate camera RGB -> linear sRGB matrix between Illuminant A (2856K) and D65 (6504K) based on the
    white balance ratio r = wb[0] / wb[2] (R_gain / B_gain). Falls back to fallback when wb is missing or invalid."""
    if wb is None or len(wb) < 3 or wb[2] <= 0:
        return np.asarray(fallback, np.float32)
    r = float(wb[0] / wb[2])
    # r ~ 0.54 at 3200K tungsten, ~ 0.90 at 4200K, >= 1.10 at 5200K+ daylight
    t = float(np.clip(0.55 * (1.10 - r) / (1.10 - 0.54), 0.0, 0.55))
    if t <= 0.0:
        return np.asarray(fallback, np.float32)
    return (t * _RGB_CAM_A + (1.0 - t) * _RGB_CAM_D65).astype(np.float32)


class _RenderParams(C.Structure):
    """crxfast_render_params of crxfast.h: the field order and types must match"""

    _fields_ = [
        ('plane_mask', C.c_int32),
        ('threads', C.c_int32),
        ('black', C.c_float * 4),
        ('white', C.c_float),
        ('wb', C.c_float * 3),
        ('rgb_cam', C.c_float * 9),
        ('lut', C.c_void_p),
    ]


def lut(k=None):
    """the tone LUT: LUT_N uint8 entries, entry i = sRGB 8 bit of the linear level i / (LUT_N - 1). The linear level
    is multiplied by k (default EXPOSURE_K), levels above KNEE then roll off along 1 - (1 - u) ** a, which keeps the
    slope of 1 at the knee and ends at exactly 1.0 for the white level (u = 0..1 from the knee to k), then the sRGB
    gamma. k <= 1: no shoulder, the gain only (the white level then stays at k)."""
    k = EXPOSURE_K if k is None else float(k)
    t = k * np.arange(LUT_N, dtype=np.float64) / (LUT_N - 1)
    if k > 1.0:
        a = (k - KNEE) / (1.0 - KNEE)  # the slope ratio that keeps the slope at the knee 1
        u = np.clip((t - KNEE) / (k - KNEE), 0.0, 1.0)
        t = np.where(t > KNEE, KNEE + (1.0 - KNEE) * (1.0 - (1.0 - u) ** a), t)
    t = np.clip(t, 0.0, 1.0)
    v = np.where(t <= 0.0031308, 12.92 * t, 1.055 * np.power(t, 1 / 2.4) - 0.055)
    return np.clip(np.rint(255 * v), 0, 255).astype(np.uint8)


def lut_exposure(ev=0.0):
    """the Exposure Tone LUT: LUT_N uint8 entries, entry i = grey of the linear level y = i / (LUT_N - 1) by
    grey = TOP_EXP v / (v + 1), v = (y * 2^ev / C_EXP) ** N_EXP, rounded and clipped to 0..255. It reads no statistic of the
    frame: a level is as bright as the camera exposed it. It is applied to each colour channel. ev: physical exposure
    compensation in stops (e.g. +1.0 doubles linear levels)."""
    gain = 2.0 ** float(ev or 0.0)
    y = (np.arange(LUT_N, dtype=np.float64) / (LUT_N - 1)) * gain
    v = np.power(y / C_EXP, N_EXP)
    return np.clip(np.rint(TOP_EXP * v / (v + 1.0)), 0, 255).astype(np.uint8)


def _binding(lib):
    """True when lib exports crxfast_render (its argument types are set once)"""
    if not _R['ready']:
        _R['ready'] = True
        _R['ok'] = hasattr(lib, 'crxfast_render')
        if _R['ok']:
            try:
                imgapi.check_struct(lib, 'crxfast', 3, _RenderParams)  # CRXFAST_STRUCT_RENDER_PARAMS
            except imgapi.ImgError:
                _R['ok'] = False  # a library with another layout of the params: use the numpy fallback
                return False
            lib.crxfast_render.restype = C.c_int32
            lib.crxfast_render.argtypes = [
                C.c_void_p,
                C.POINTER(imgapi.IcBox),
                C.POINTER(_RenderParams),
                C.POINTER(imgapi.IcImage),
            ]
    return _R['ok']


def _check_crop(m):
    """the crop (left, top, width, height) of metadata m, checked against the sensor with the demosaic margin"""
    cl, ct, cw, ch = m['crop']
    W, H = m['sensor']
    if cl < rawcrop.PAD or ct < rawcrop.PAD or cl + cw + rawcrop.PAD > W or ct + ch + rawcrop.PAD > H:
        raise rawcrop.Unavailable('the JPEG area reaches the edge of the sensor data')
    return cl, ct, cw, ch


def _linear_strips(path, pruned):
    """yield (y0, rgb): float32 linear sRGB (h x w x 3, clamped to 0..1) of the crop rows y0 .. y0 + h, the highlight
    clip and the demosaic of the numpy fallback, one strip of STRIP rows at a time"""
    m = rawcrop.info(path)
    cl, ct, cw, ch = _check_crop(m)
    pad = rawcrop.PAD
    mask = 15 | rawcrop.PRUNE_HF if pruned else 15
    f, win = rawcrop._window(path, cl - pad, ct - pad, cl + cw + pad, ct + ch + pad, plane_mask=mask)
    b = np.asarray(m['black'], np.float32)  # info() order R, G1, G2, B (G1: the green of the red rows)
    wb = np.asarray(m['wb'], np.float32)
    M = render_rgb_cam(wb, m['rgb_cam'])
    ph = m['ph']
    for y0 in range(0, ch, STRIP):
        y1 = min(y0 + STRIP, ch)
        ys, xs = np.arange(ct + y0 - pad, ct + y1 + pad) % 2, np.arange(cl - pad, cl + cw + pad) % 2
        cfa = ph[ys[:, None], xs[None, :]]
        red_row = (ph == 0).any(1)[ys][:, None]  # the rows that hold red: their greens are G1
        plane = np.where(cfa == 1, np.where(red_row, 1, 2), np.where(cfa == 0, 0, 3))  # CRX plane R, G1, G2, B
        bk = b[plane]
        mm = np.maximum(win[y0 : y1 + 2 * pad].astype(np.float32) - bk, 0) * (wb[cfa] / (m['white'] - bk))
        np.minimum(mm, 1.0, out=mm)  # highlight clip, before the demosaic
        r, g, bl = rawcrop._demosaic(mm, cfa)
        rgb = np.stack([r, g, bl], -1) @ M.T
        yield y0, np.clip(rgb, 0.0, 1.0, out=rgb)


def _render_numpy(path, pruned, tone):
    """RGB8 array (crop height x width x 3) of the numpy fallback"""
    m = rawcrop.info(path)
    _, _, cw, ch = _check_crop(m)
    out = np.empty((ch, cw, 3), np.uint8)
    for y0, rgb in _linear_strips(path, pruned):
        out[y0 : y0 + rgb.shape[0]] = tone[np.rint(rgb * (LUT_N - 1)).astype(np.intp)]
    return out


def _render_crx(f, lib, tone, pruned):
    """RGB8 array of crxfast_render on the open crxfast frame f"""
    m = rawcrop.info(f.path)  # measures the dark strip first: it takes the frame's decode lock itself
    cl, ct, cw, ch = _check_crop(m)
    p = _RenderParams()
    p.plane_mask = 15 | rawcrop.PRUNE_HF if pruned else 15
    p.threads = rawcrop.THREADS
    for i, v in enumerate(m['black']):
        p.black[i] = v
    p.white = m['white']
    for i, v in enumerate(m['wb']):
        p.wb[i] = v
    M = render_rgb_cam(m['wb'], m['rgb_cam'])
    for i, v in enumerate(M.ravel()):
        p.rgb_cam[i] = v
    p.lut = tone.ctypes.data
    out = np.empty((ch, cw, 3), np.uint8)
    im, _ = imgapi.view(out)
    with f.dec:
        r = lib.crxfast_render(f.h, C.byref(imgapi.box(cl, ct, cl + cw, ct + ch)), C.byref(p), C.byref(im))
    if r:
        raise rawcrop.Unavailable(f'crxfast_render failed: {rawcrop._crx_err(lib)}')
    return out


def render(path, pruned, view_pass=False, tone='exp', ev=0.0):
    """RGB8 array (JPEG height x width x 3) of the RAW view of path, with view_pass through the view pass, in the tone
    'exp' (Exposure Tone, the default) or 'std' (the older Matched Tone); ev: exposure compensation in stops;
    raises rawcrop.Unavailable"""
    if not path.lower().endswith('.cr3'):
        raise rawcrop.Unavailable('not a CR3 file')
    tone = lut_exposure(ev=ev) if tone == 'exp' else lut()
    with RENDER_LOCK:
        f = rawcrop._frame(path)
        lib = rawcrop._crxfast()
        if isinstance(f, rawcrop._CrxFrame) and lib is not None and _binding(lib):
            rgb = _render_crx(f, lib, tone, pruned)
        else:
            rgb = _render_numpy(path, pruned, tone)
            lib = None
        if view_pass:
            viewpass.apply(rgb, pruned, rawcrop.info(path)['iso'], lib)
        return rgb


def _jpeg_binding(lib):
    """True when lib exports crxfast_encode_jpeg and crxfast_free (their argument types are set once)"""
    if not _J['ready']:
        _J['ready'] = True
        _J['ok'] = hasattr(lib, 'crxfast_encode_jpeg') and hasattr(lib, 'crxfast_free')
        if _J['ok']:
            lib.crxfast_encode_jpeg.restype = C.c_int32
            lib.crxfast_encode_jpeg.argtypes = [
                C.POINTER(imgapi.IcImage),
                C.c_int32,
                C.c_int32,
                C.c_int32,
                C.POINTER(C.POINTER(C.c_uint8)),
                C.POINTER(C.c_size_t),
            ]
            lib.crxfast_free.restype = None
            lib.crxfast_free.argtypes = [C.c_void_p]
    return _J['ok']


def _encode_crx(lib, rgb):
    """JPEG bytes of the RGB array from crxfast_encode_jpeg, or None when the call fails"""
    im, _ = imgapi.view(rgb)
    buf, n = C.POINTER(C.c_uint8)(), C.c_size_t(0)
    if lib.crxfast_encode_jpeg(C.byref(im), JPEG_QUALITY, JPEG_THREADS, 0, C.byref(buf), C.byref(n)):
        return None
    try:
        return C.string_at(buf, n.value)
    finally:
        lib.crxfast_free(buf)


def full_jpeg(path, pruned, view_pass=False, tone='exp', ev=0.0):
    """JPEG bytes (quality JPEG_QUALITY) of the RAW view of path: the full decode, or with pruned the pruned one, with
    view_pass after the view pass; ev: exposure compensation in stops.
    Raises rawcrop.Unavailable when the file is not a CR3 or cannot be rendered (str() says why)."""
    rgb = render(os.fspath(path), bool(pruned), bool(view_pass), tone, ev=ev)
    lib = rawcrop._crxfast()
    if lib is not None and _jpeg_binding(lib):
        jpg = _encode_crx(lib, rgb)
        if jpg is not None:
            return jpg
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, 'JPEG', quality=JPEG_QUALITY)
    return buf.getvalue()
