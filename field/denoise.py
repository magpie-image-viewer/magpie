# SPDX-License-Identifier: GPL-3.0-or-later
"""The library view's denoised RAW panel: the cross-channel Wiener denoiser of libsharp (sharp_raw_denoise_grey,
repository sharplib) on the RAW Bayer window of the analysed region, on the grey levels of the RAW grey crop.

Display only: the panel shows what the frame's fine detail looks like with the sensor noise taken out. Nothing
here feeds a score, a level, a cache version or the stored rows.

The window follows the library view's analysed region (x0, y0, w, h in embedded-JPEG px, libview.info): the
region plus 32 px each side (the denoiser reconstructs only pixels at least 32 px from its window edge), origin
rounded down to even, sides rounded up to multiples of 32 (at least 64); the part outside the RAW's JPEG crop area
is mirrored. One decode covers the window's rows from the optical-black columns (rawcrop.info ob, measured by rawfeat.measure_frame) to the
window's right edge, as libview.raw_features does, so the read-noise variance comes from the same rows. The
denoised grey is linear; it goes onto the grey levels of the RAW grey crop above it (field/rawcrop.tone_curve,
the same fit the RAW grey uses against the JPEG), so the two panels differ in noise, not in brightness.

No numpy fallback: the library view needs libsharp anyway, and a numpy copy of the filter (two FFT passes per
64 px tile) would only cover a library built before the denoiser, at several times the cost.

Threads: THREADS per call (at most 4) and at most CONCURRENT calls at once, so a busy viewer does not take every
core. The output is bit-identical at every thread count.
"""

import ctypes, io, math, threading, time

import numpy as np
from PIL import Image

from field import cpus, framenoise, imgapi, rawcrop, rawfeat_cpp

TILE, HOP = 64, 32
THREADS = min(4, cpus.usable())
CONCURRENT = 2
LABEL = 'RAW · denoised (cross-channel Wiener, display only)'
E_SMALL = imgapi.IC_E_SMALL

_d = ctypes.c_double
_sem = threading.BoundedSemaphore(CONCURRENT)


class Unavailable(Exception):
    """the panel cannot be made for this frame; str() says why"""


class DnInfo(ctypes.Structure):
    """sharp_dn_info of include/sharp/denoise.h (SHARP_DENOISE_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('width', ctypes.c_int),
        ('height', ctypes.c_int),
        ('tiles_x', ctypes.c_int),
        ('tiles_y', ctypes.c_int),
        ('threads', ctypes.c_int),
        ('kappa', _d),
        ('kappa_used', _d),
        ('ring_p', _d * 16),
        ('ring_c', _d * 16),
        ('ring_c12', _d * 16),
        ('ring_w', _d * 16),
        ('a', _d),
        ('stats_ms', _d),
        ('filter_ms', _d),
        ('total_ms', _d),
        ('reserved', _d * 8),
    ]


_lib = None
_tried = False
reason = ''  # why the panel is off ('' when it is on)


def _load():
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        from field import cppbox

        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: no panel
        lib, cppbox = None, None
        reason = f'libsharp load failed: {e}'
    if lib is None:
        reason = reason or f'libsharp not available: {cppbox.error if cppbox else "?"}'
        return None
    if not hasattr(lib, 'sharp_raw_denoise_grey'):
        reason = 'this libsharp has no RAW denoiser (sharp_raw_denoise_grey)'
        return None
    try:
        imgapi.check_struct(lib, 'sharp', 21, DnInfo)  # DN_INFO
        d4, P, i32 = _d * 4, ctypes.POINTER, ctypes.c_int32
        lib.sharp_raw_denoise_grey.restype = i32
        lib.sharp_raw_denoise_grey.argtypes = [
            P(imgapi.IcImage),
            i32,
            d4,
            d4,
            d4,
            _d,
            ctypes.c_void_p,
            ctypes.c_void_p,
            i32,
            P(imgapi.IcImage),
            P(DnInfo),
        ]
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'libsharp: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """libsharp loaded with the RAW denoiser"""
    return _load() is not None


def window(path, region):
    """the denoiser's input for the JPEG-pixel region (x0, y0, x1, y1) of a CR3: dict(win (uint16, contiguous),
    cfa, black, gain, ob, a (the frame's noise slope, Frame Noise: measured on the frame, field/framenoise.py), sl (the region inside the output), origin (sensor px), backend, decode_ms)"""
    t0 = time.perf_counter()
    try:
        inf = rawcrop.info(path)
    except rawcrop.Unavailable as e:
        raise Unavailable(f'RAW decode: {e}')
    cl, ct, cw, chh = inf['crop']
    W, H = inf['sensor']
    ph = inf['ph']
    x0, y0, x1, y1 = (int(v) for v in region)
    if not (0 <= x0 < x1 <= cw and 0 <= y0 < y1 <= chh):
        raise Unavailable(f'the region {tuple(region)} lies outside the RAW crop {cw} x {chh}')
    sx0, sy0 = x0 + cl, y0 + ct
    ex0, ey0 = (sx0 - HOP) & ~1, (sy0 - HOP) & ~1
    mx, my = sx0 - ex0, sy0 - ey0
    w, h = x1 - x0, y1 - y0
    Lx = max(TILE, -(-(mx + w + HOP) // HOP) * HOP)
    Ly = max(TILE, -(-(my + h + HOP) // HOP) * HOP)
    cx0, cy0 = max(ex0, cl), max(ey0, ct)
    cx1, cy1 = min(ex0 + Lx, cl + cw, W), min(ey0 + Ly, ct + chh, H)
    if inf['ob'] is None:
        raise Unavailable(
            'RAW decode: no optical-black strip (' + (inf['ob_note'] or 'the RAW reports no usable left margin') + ')'
        )
    o0, o1 = inf['ob']
    X0, X1 = min(cx0, o0), max(cx1, o1)
    try:
        m = rawcrop.sensor(path, X0, cy0, X1, cy1)
    except rawcrop.Unavailable as e:
        raise Unavailable(f'RAW decode: {e}')
    blk = m[:, cx0 - X0 : cx1 - X0]
    pad = ((cy0 - ey0, ey0 + Ly - cy1), (cx0 - ex0, ex0 + Lx - cx1))
    if any(p for pp in pad for p in pp):
        blk = np.pad(blk, pad, mode='reflect')
    blk = np.ascontiguousarray(blk, np.uint16)
    obv = rawfeat_cpp.ob_variances(m[:, o0 - X0 : o1 - X0], ph, (o0, cy0))
    try:
        a = framenoise.measure_file(path, inf)['a']
    except RuntimeError as e:  # no Frame Noise in the sharplib build
        raise Unavailable(str(e))
    if not (math.isfinite(a) and a > 0):
        raise Unavailable('the frame has no usable noise estimate (too few tiles of flat signal)')
    rr = [(r, c) for r in range(2) for c in range(2) if ph[(ey0 + r) % 2, (ex0 + c) % 2] == 0][0]
    wb = np.asarray(inf['wb'], np.float64)[:3]
    wb = wb / wb[1]
    return dict(
        win=blk,
        cfa=(rr[0] << 1) | rr[1],
        black=tuple(float(v) for v in inf['black']),
        gain=(float(wb[0]), 1.0, 1.0, float(wb[2])),
        ob=tuple(float(v) for v in obv),
        a=a,
        sl=(slice(my, my + h), slice(mx, mx + w)),
        origin=(ex0, ey0),
        backend=inf['backend'],
        decode_ms=1e3 * (time.perf_counter() - t0),
    )


def grey(wd, threads=THREADS):
    """(linear float32 denoised grey of the window wd (window()), DnInfo)"""
    lib = _load()
    if lib is None:
        raise Unavailable(reason)
    a = wd['win']
    h, w = a.shape
    out = np.empty((h, w), np.float32)
    info = DnInfo()
    d4 = _d * 4
    tab, _keep = rawfeat_cpp.noise_table(wd['a'])
    win, _k1 = imgapi.view(a, imgapi.IC_CFA_RGGB)
    dst, _k2 = imgapi.view(out)
    with _sem:
        rc = lib.sharp_raw_denoise_grey(
            ctypes.byref(win),
            wd['cfa'],
            d4(*wd['black']),
            d4(*wd['gain']),
            d4(*wd['ob']),
            1.0,
            ctypes.byref(tab),
            None,
            int(threads),
            ctypes.byref(dst),
            ctypes.byref(info),
        )
    if rc == E_SMALL:
        raise Unavailable('the RAW window is too small for the denoiser')
    if rc != 0:
        raise Unavailable(f'sharp_raw_denoise_grey failed ({rc})')
    return out, info


def panel(path, region, ref, threads=THREADS):
    """uint8 denoised grey of the JPEG-pixel region (x0, y0, x1, y1) of a CR3 on the grey levels of ref (the RAW
    grey crop of the same region, same shape) -> (array, ms dict: decode, denoise, tone, total)"""
    t0 = time.perf_counter()
    wd = window(path, region)
    t1 = time.perf_counter()
    y, info = grey(wd, threads)
    t2 = time.perf_counter()
    y = y[wd['sl']]
    ref = np.asarray(ref)
    if y.shape != ref.shape:
        raise Unavailable(f'the denoised region is {y.shape}, the grey crop {ref.shape}')
    try:
        xp, fp = rawcrop.tone_curve(y, ref)
    except rawcrop.Unavailable as e:
        raise Unavailable(str(e))
    g = np.clip(np.rint(np.interp(y, xp, fp)), 0, 255).astype(np.uint8)
    t3 = time.perf_counter()
    return g, dict(
        decode=1e3 * (t1 - t0),
        denoise=1e3 * (t2 - t1),
        tone=1e3 * (t3 - t2),
        total=1e3 * (t3 - t0),
        threads=info.threads,
        kappa=info.kappa,
    )


def render_grey(res, path):
    """uint8 grey array of the denoised panel of a libview result (the analysed region of res, on its RAW grey
    crop), made on first request and then kept with the result (res['denoise_g'], timings in res['denoise_ms'])"""
    with res['lock']:
        g = res.get('denoise_g')
    if g is not None:
        return g
    if res.get('dec') != 'raw':
        raise Unavailable('the denoised panel needs the RAW decode')
    d, R = res['dbg'], res['R']
    x0, y0 = R[0] + d['x0'], R[1] + d['y0']
    g, ms = panel(path, (x0, y0, x0 + d['w'], y0 + d['h']), d['crop'])
    with res['lock']:
        res['denoise_g'] = g
        res['denoise_ms'] = {k: round(v, 1) if isinstance(v, float) else v for k, v in ms.items()}
    return g


def render(res, path):
    """PNG bytes of the denoised panel of a libview result (render_grey), kept with the result
    (res['png']['denoise'])"""
    with res['lock']:
        png = res['png'].get('denoise')
    if png is not None:
        return png
    buf = io.BytesIO()
    Image.fromarray(render_grey(res, path), 'L').save(buf, 'PNG', compress_level=1)
    png = buf.getvalue()
    with res['lock']:
        res['png']['denoise'] = png
    return png
