# SPDX-License-Identifier: GPL-3.0-or-later
"""Frame Noise: the noise model var = a m + b of one RAW frame, and the fallback chain that gives every frame an a.

The slope a (DN^2 of variance per DN of signal above black, per green plane) is measured by the C++ library
(sharp_raw_noise_frame, repository sharplib) from a band of the frame's own mosaic: the quincunx residual of the two
green planes in 32 x 32 plane-pixel tiles, the lower quartile of the tile variance per mean bin, a weighted slope through
the origin after the read-noise variance b of the Dark Strip is taken off. The AF window plus 64 sensor px is left
out, so the subject's own texture never enters. There is no table of cameras, lenses or ISO values: a comes from the
frame or from the other frames of the folder.

Chain (resolve), per frame, first step that applies:
  1 frame   the frame's own a, when it is finite and positive, has at least MIN_BINS bins, its texture reading contam
            is at least CONTAM_MIN, and the relative standard error of the predicted variance at the AF window's
            mean is <= SE_MAX
  2 pool    the median a of the step-1 frames with the same key (camera model, ISO, bit depth, shutter mode, compression,
            f-number rounded to the nearest third stop). When the key has no step-1 frame, the pool of the nearest f-number
            with the same other key parts, scaled by sqrt(frame's Dark Strip b_g / median b_g of that pool); the step is
            still STEP_POOL (raw_step 2). Compression is lossless against C-RAW (the Quality tag; lossless b runs 1.6-2.3 %
            above C-RAW). The key has no drive mode and no finer aperture tag.
  3 slope   the median a / ISO of all step-1 frames of the same (camera model, bit depth), times the frame's ISO
  4 none    no a: the frame has no RAW readings (it is scored from the JPEG features alone)
The read variance b of a frame is always its own Dark Strip (there is no b without a strip); a frame whose row has no noise
columns is measured from its file by file_line.
Why the f-number is in the key: the camera applies a digital gain that follows the recorded f-number (aperture A/B
capture, notes/eagle/2026-10-15-aperture-ab.md): the read variance b relative to f/4 and slower is 1.187 at f/1.4, 1.167
at f/1.6, 1.135 at f/1.8, 1.104 at f/2, 1.073 at f/2.2, 1.043 at f/2.5, 1.029 at f/2.8, 1.027 at f/3.2, 1.021 at f/3.5
(ISO 12800), and a scales by about the square root of that (0 to 1.4 % below it). A pool over several apertures would
give a frame an a that is off by up to 13 % at f/2 against f/4. Dual Pixel RAW (about 1.88 x b of the same frame with it
off) belongs in the key too, but the maker-note reader (field/fastmeta.py, crxfast) does not return DualPixelRaw yet, so
the key lacks it. Step 3 (the slope a / ISO, keyed on camera model and bit depth) is unchanged and inherits the
f-number error. The scaled fallback of step 2 carries the 0 to 1.4 % residual of sqrt(b ratio).
The gate is the frame's own measurement, not its ISO. contam is the library's reading of how far texture reaches into
the lower quartile of the tile variances (the median over the mean bins of the q10 / q25 ratio, over its white-noise
value): the lower quartile of a textured frame is biased high, and its tile variances spread more than noise does, so
contam falls below 1. On the 850-frame study set and 20 cross-body samples (the median a of each frame's (model, ISO,
bits, shutter) pool as the reference) contam >= 0.97 keeps 1 of 24 frames whose a is more than 10 % above the pool
median and rejects 39 of 826 good ones; the old rule (ISO >= 800) kept all 24 and rejected 37 good ones. The step is
stored with each frame.

The library is loaded through field/cppbox.py. An older build without the export leaves `available()` False and
`reason` says to rebuild sharplib; the RAW readings are then off.
"""

import ctypes, math

import numpy as np

from field import imgapi

CONTAM_MIN = 0.97  # step 1: smallest texture reading (NoiseFrame.contam); below it texture has reached the quartile
SE_MAX = 0.05  # step 1: largest relative standard error of the predicted variance at the window mean
MIN_BINS = 3  # step 1: fewest mean bins in the fit
LINE_SE_MAX = 0.25  # line_ok: largest a_se / a of the own slope that still gives the reference-exposure noise when the chain has no slope (the frames that need it measure 0.04 to 0.11)
EXCLUDE_PX = 64  # sensor px around the AF window left out of the tiles
STEP_FRAME, STEP_POOL, STEP_SLOPE, STEP_NONE = 1, 2, 3, 4  # stored as raw_step: a number keeps its meaning
STEP_NAMES = {STEP_FRAME: 'frame', STEP_POOL: 'pool', STEP_SLOPE: 'slope', STEP_NONE: 'none'}
SYM = 'sharp_raw_noise_frame'  # sharplib also exports sharp_raw_noise_frame2, the slope refined (each bin re-read from the mean-free ratio v / (a m + b); the first estimator reads a 1 to 4 % low on a wide range of tile means). It is not used yet: a larger a strengthens the Box Shrink, the Box Edges reading falls a little and the level's Box Edges line, fitted on readings made with this slope, then reads frames softer (eye rule 20/26 in the gate of 2026-11-11); switch only together with a refit of that line (docs/STATUS.md open item 17)
STRUCT_ID = 34  # SHARP_STRUCT_NOISE_FRAME of include/sharp/core.h

_d = ctypes.c_double


class NoiseFrame(ctypes.Structure):
    """sharp_noise_frame of include/sharp/rawfeat.h (SHARP_NOISE_FRAME_VERSION 1; sharp_raw_noise_frame2 fills the same struct with version 2)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('status', ctypes.c_int),
        ('n_tiles', ctypes.c_int),
        ('n_bins', ctypes.c_int),
        ('a', _d),
        ('a_se', _d),
        ('resid', _d),
        ('contam', _d),
        ('b_g', _d),
        ('m_lo', _d),
        ('m_hi', _d),
        ('total_ms', _d),
        ('reserved', _d * 4),
    ]


_lib = None
_tried = False
reason = ''  # why the estimator is off ('' when it is on)


def _load():
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        from field import cppbox

        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: off
        lib, cppbox = None, None
        reason = f'libsharp load failed: {e}'
    if lib is None:
        reason = reason or f'libsharp not available: {cppbox.error if cppbox else "?"}'
        return None
    if not hasattr(lib, SYM):
        reason = f'{cppbox.path} has no Frame Noise ({SYM}): rebuild sharplib (see docs/getting-started/INSTALL.md)'
        return None
    try:
        imgapi.check_struct(lib, 'sharp', STRUCT_ID, NoiseFrame)
        P, d4, i32 = ctypes.POINTER, _d * 4, ctypes.c_int32
        fn = getattr(lib, SYM)
        fn.restype = i32
        fn.argtypes = [P(imgapi.IcImage), i32, d4, _d, d4, P(i32), P(NoiseFrame)]
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'{cppbox.path}: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """the library exports Frame Noise (sharp_raw_noise_frame)"""
    return _load() is not None


def estimate(band, cfa, black, white, ob_var, exclude=None):
    """the noise slope a of one frame from a band of its mosaic.

    band     uint16 Bayer mosaic (rows may be strided, pixels within a row contiguous): 1024 sensor rows above and
             through the AF window, the lit columns from the left margin on (an even column and row)
    cfa      CFA phase of band[0, 0]: (red_row << 1) | red_col
    black    black level (R, G1, G2, B), DN; white: the white level, DN
    ob_var   read-noise variance per plane (R, G1, G2, B), DN^2, from rawfeat_cpp.ob_variances (the Dark Strip)
    exclude  None or (x0, y0, x1, y1) in plane px (half the sensor px) from band[0, 0]: tiles that touch it are left out

    Returns dict(a, a_se, n_tiles, n_bins, status, resid, contam, b_g, m_lo, m_hi, ms); a is NaN when status is not 0
    (1 fewer than 8 usable tiles, 2 fewer than 2 bins) or the band is smaller than 66 x 66 plane px. Raises RuntimeError
    when the library has no Frame Noise (reason says why) or rejects the arguments."""
    lib = _load()
    if lib is None:
        raise RuntimeError(reason)
    a = np.asarray(band)
    if a.dtype != np.uint16 or a.ndim != 2:
        raise ValueError('estimate: the band must be a 2-D uint16 mosaic')
    if a.strides[1] != a.itemsize or a.strides[0] % a.itemsize:
        a = np.ascontiguousarray(a)
    im = imgapi.view(a, imgapi.IC_CFA_RGGB)[0]
    ex = None if exclude is None else (ctypes.c_int32 * 4)(*[int(v) for v in exclude])
    out = NoiseFrame()
    rc = getattr(lib, SYM)(
        ctypes.byref(im),
        int(cfa),
        (_d * 4)(*[float(v) for v in np.broadcast_to(np.asarray(black, float), (4,))]),
        float(white),
        (_d * 4)(*[float(v) for v in ob_var]),
        ex,
        ctypes.byref(out),
    )
    if rc not in (0, imgapi.IC_E_SMALL):
        raise RuntimeError(f'{SYM} failed ({rc})')
    return dict(
        a=out.a,
        a_se=out.a_se,
        n_tiles=out.n_tiles,
        n_bins=out.n_bins,
        status=out.status,
        resid=out.resid,
        contam=out.contam,
        b_g=out.b_g,
        m_lo=out.m_lo,
        m_hi=out.m_hi,
        ms=out.total_ms,
    )


def exclusion(sx0, sy0, sx1, sy1, xa, by0):
    """the AF window (sensor px, half-open) plus EXCLUDE_PX on every side, as the plane-px rectangle of a band whose first
    pixel is sensor (xa, by0), for estimate(exclude=...)"""
    e = EXCLUDE_PX
    return ((sx0 - e - xa) // 2, (sy0 - e - by0) // 2, (sx1 + e - xa) // 2, (sy1 + e - by0) // 2)


def rel_se(r):
    """relative standard error of the predicted variance a m_w + b at the AF window's mean m_w; inf when undefined.
    r: dict with a, a_se, m_w, b_g"""
    try:
        den = r['a'] * r['m_w'] + r['b_g']
        return r['a_se'] * r['m_w'] / den if math.isfinite(den) and den > 0 else math.inf
    except (KeyError, TypeError):
        return math.inf


def own_ok(r):
    """step 1 applies to this frame's own estimate. r: dict with a, a_se, n_bins, contam, m_w, b_g"""
    try:
        return bool(
            math.isfinite(float(r['a']))
            and float(r['a']) > 0
            and int(r['n_bins']) >= MIN_BINS
            and float(r['contam']) >= CONTAM_MIN  # NaN fails
            and rel_se(r) <= SE_MAX
        )
    except (KeyError, TypeError, ValueError):
        return False


def line_ok(r):
    """the frame's own slope is good enough for the reference-exposure noise (rawgate.sn_ref_of), a scalar that follows sqrt(a m + b_G):
    a finite and above 0, at least MIN_BINS mean bins, a_se / a at most LINE_SE_MAX. It does not ask for own_ok's texture and
    window-mean tests, which guard the edge and detail readings. r: dict with a, a_se, n_bins"""
    try:
        a = float(r['a'])
        return bool(
            math.isfinite(a) and a > 0 and int(r['n_bins']) >= MIN_BINS and float(r['a_se']) / a <= LINE_SE_MAX
        )  # NaN a_se fails
    except (KeyError, TypeError, ValueError):
        return False


def _third(n):
    """the f-number n rounded to the nearest third stop, as an integer index round(6 log2 n) (f/4 is 12, f/2 is 6); None when n
    is missing or not a positive finite number"""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return None
    return int(round(6 * math.log2(n))) if math.isfinite(n) and n > 0 else None


def _craw(q):
    """True for C-RAW, False for another known Quality text (lossless RAW), None when the Quality tag is missing"""
    if not isinstance(q, str) or not q.strip():
        return None
    return 'craw' in q.lower().replace('-', '').replace(' ', '')


def _base(r):
    """the key of a frame without its f-number"""
    return (r.get('model'), r.get('iso'), r.get('shutter'), r.get('nbits'), _craw(r.get('quality')))


def _key(r):
    """the pool key: camera model, ISO, shutter mode, bit depth, compression (r['quality']) and the third-stop f-number (r['fnum'])"""
    return _base(r) + (_third(r.get('fnum')),)


def _scaled(r, by_f):
    """the a of the nearest f-number pool of the same other key parts, scaled by sqrt(b_g of the frame / median b_g of that
    pool); NaN when there is no such pool or a b_g is not finite and positive. by_f: {third stop: [(a, b_g), ...]}"""
    try:
        b = float(r['b_g'])
    except (KeyError, TypeError, ValueError):
        return math.nan
    if not (math.isfinite(b) and b > 0) or not by_f:
        return math.nan
    f = _third(r.get('fnum'))
    best = max(by_f, key=lambda g: len(by_f[g])) if f is None else None
    if f is not None:  # nearest f-number; the larger pool, then the wider one, on a tie
        cand = [g for g in by_f if g is not None]
        if not cand:
            return math.nan
        best = min(cand, key=lambda g: (abs(g - f), -len(by_f[g]), g))
    rows = by_f[best]
    bs = [x[1] for x in rows if math.isfinite(x[1]) and x[1] > 0]
    if not bs:
        return math.nan
    return float(np.median([x[0] for x in rows])) * math.sqrt(b / float(np.median(bs)))


def resolve(recs):
    """the a each frame uses, and the chain step that gave it.

    recs: list of dicts (one per frame with RAW data) with iso, model, shutter, nbits, quality, fnum, a, a_se, n_bins, contam, m_w,
    b_g; a is NaN for a frame whose estimate failed. Returns (a_used float array, step int array), steps STEP_*; a is NaN at
    STEP_NONE. The chain is described in the module docstring; pools and slopes use the step-1 frames of the list only."""
    ok = [own_ok(r) for r in recs]
    pools, slopes, scaled = {}, {}, {}
    for r, o in zip(recs, ok):
        if o:
            pools.setdefault(_key(r), []).append(float(r['a']))
            try:
                b = float(r['b_g'])
            except (KeyError, TypeError, ValueError):
                b = math.nan
            scaled.setdefault(_base(r), {}).setdefault(_third(r.get('fnum')), []).append((float(r['a']), b))
            if float(r['iso']) > 0:
                slopes.setdefault((r.get('model'), r.get('nbits')), []).append(float(r['a']) / float(r['iso']))
    pool_med = {k: float(np.median(v)) for k, v in pools.items()}
    slope_med = {k: float(np.median(v)) for k, v in slopes.items()}
    a_used = np.full(len(recs), np.nan)
    step = np.full(len(recs), STEP_NONE, int)
    for i, (r, o) in enumerate(zip(recs, ok)):
        if o:
            a_used[i], step[i] = float(r['a']), STEP_FRAME
            continue
        k = _key(r)
        if k in pool_med:  # the frame itself is not in the pool (it is not step 1)
            a_used[i], step[i] = pool_med[k], STEP_POOL
            continue
        v = _scaled(
            r, scaled.get(_base(r))
        )  # no pool at this f-number: another f-number's pool, scaled by the b_g ratio
        if math.isfinite(v) and v > 0:
            a_used[i], step[i] = v, STEP_POOL
        elif (r.get('model'), r.get('nbits')) in slope_med:
            try:
                a_used[i], step[i] = slope_med[(r.get('model'), r.get('nbits'))] * float(r['iso']), STEP_SLOPE
            except (TypeError, ValueError):
                pass
    return a_used, step


_file_cache = {}  # path -> estimate dict, for measure_file


def measure_file(path, inf=None):
    """the Frame Noise estimate of a CR3 on its own, for a caller that has no AF window or folder (the denoiser): a
    1024-row band through the middle of the crop, the lit columns from the left margin on, nothing left out. Same
    dict as estimate(); cached per path (the file's size and modification time are part of the key). inf: the frame's
    rawcrop.info (measured, with the Dark Strip), read here when not given. Raises RuntimeError like estimate(), and
    field.rawcrop.Unavailable when the frame cannot be decoded."""
    import os

    from field import rawcrop, rawfeat_cpp

    try:
        st = os.stat(path)
        key = (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _file_cache:
        return _file_cache[key]
    inf = inf or rawcrop.info(path)
    if inf['ob'] is None:
        raise rawcrop.Unavailable('no optical-black strip: ' + str(inf['ob_note']))
    cl, ct, cw, ch = inf['crop']
    W, H = inf['sensor']
    o0, o1 = inf['ob']
    y0 = max(0, min((ct + ch // 2 - 512) & ~1, (H - 1024) & ~1))
    y1 = min(H, y0 + 1024) & ~1
    m = rawcrop.sensor(path, 0, y0, (cl + cw) & ~1, y1)
    xa = (cl + 2) & ~1
    obv = rawfeat_cpp.ob_variances(m[:, o0:o1], inf['ph'], (o0, y0))
    red = rawfeat_cpp.plane_offsets(inf['ph'], (xa, y0))[0]
    res = estimate(m[:, xa:], (red[0] << 1) | red[1], inf['black'], float(inf['white']), obv)
    if key is not None:
        if len(_file_cache) > 64:
            _file_cache.clear()
        _file_cache[key] = res
    return res


_line_cache = {}  # path key -> (a, b_g, why), for file_line


def file_line(path):
    """(a, b_g, why) of a frame measured from its own file (measure_file), for a caller whose row has no noise columns (a frame
    that never went through the analysis pass, or whose RAW step failed). b_g is the Dark Strip variance of the green plane
    G1 of the frame itself; a is the estimate's slope when it passes own_ok, else NaN (the caller then has no noise line of
    its own: it takes a from other frames of the folder or goes without a RAW reading). Both are NaN with the reason in why
    when the library, the frame or its strip cannot be read; why is None otherwise. Never a constant of a camera body. The
    result, a failure too, is kept per file (size and modification time in the key), so a table that is applied again does
    not decode the frame again."""
    import os

    from field import rawcrop

    try:
        st = os.stat(path)
        key = (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _line_cache:
        return _line_cache[key]
    try:
        est = measure_file(path)
        try:
            b = float(est['b_g'])
        except (KeyError, TypeError, ValueError):
            b = math.nan
        if math.isfinite(b) and b > 0:
            res = (float(est['a']) if own_ok(est) else math.nan), b, None
        else:
            res = math.nan, math.nan, 'the frame has no usable Dark Strip reading'
    except (RuntimeError, rawcrop.Unavailable, OSError, ValueError) as e:
        res = math.nan, math.nan, str(e)
    if key is not None:
        if len(_line_cache) > 4096:
            _line_cache.clear()
        _line_cache[key] = res
    return res
