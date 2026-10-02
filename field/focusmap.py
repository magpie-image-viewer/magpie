# SPDX-License-Identifier: GPL-3.0-or-later
"""Whole-frame focus map (display only): where in the frame the image is in focus, in rough chunks.

The AF-box bands say how sharp the AF box (or the subject) is. The focus map answers a different question:
is the sharpest part of the frame somewhere else? The full-size embedded JPEG is decoded (luma only) and cut
into a grid of square chunks (CHUNK px of the full-size frame, default 512). Each chunk is measured on its
own, like an AF box:

  cpp     the C++ sharpness library (sharp_measure_u8, field/cppbox.py) on every chunk: the library's
          contrast-model p (the box-only p of the cpp backend), es_c50, es_n50 and tiles_c. The chunks are
          measured in a thread pool (ctypes releases the GIL).
  numpy   without the library: focus_abs's fa2 box p (tile75 and hf_snr of every chunk with the chunk's own
          noise sigma; no outline blur). Slower and a different scale, so the page says which backend ran.

A chunk without a qualifying edge tile has no p (drawn as empty). Nothing here feeds a band, a cache or
a rating: the map is computed on demand for one frame (GET /api/focusmap) and never stored in a row, so
CACHE_V and MODEL_V do not change.

features(fm, afbox, subjects) derives the summary numbers the viewer shows with the map: the p of the chunk
the AF box centre falls in, the sharpest chunk's p and its distance from the AF box, and which share of the
sharp chunks (p >= SHARP_P) lies on the AF box or on a subject box.
"""

import math, os, threading, time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from field import tjdec

CHUNK = 512  # chunk side, px of the full-size frame
MIN_TILES = 1  # a chunk needs this many qualifying 160 px tiles (tiles_c) for a p
SHARP_P = 0.5  # a chunk with p >= SHARP_P counts as sharp
THREADS = min(8, os.cpu_count() or 1)
_pool = None
_pool_lock = threading.Lock()


def _executor():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(THREADS, thread_name_prefix='focusmap')
        return _pool


def backend():
    """(name, reason): 'cpp' when the C++ library loads, else 'numpy'"""
    from field import boxbackend, cppbox

    if os.environ.get('MAGPIE_SHARPLIB', '').strip() == '0':
        return 'numpy', 'C++ library disabled (MAGPIE_SHARPLIB=0); numpy fallback'
    if cppbox.load(boxbackend.sharplib_candidates() if cppbox._lib is None else None) is not None:
        return 'cpp', f'C++ library {cppbox.path}'
    return 'numpy', f'C++ library not available ({cppbox.error}); numpy fallback'


def grid(W, H, chunk=CHUNK):
    """chunk boxes (x0, y0, x1, y1) row by row, and (cols, rows); the last row / column holds the remainder"""
    xs, ys = list(range(0, W, chunk)), list(range(0, H, chunk))
    if len(xs) > 1 and W - xs[-1] < chunk // 2:  # a thin remainder joins its neighbour
        xs.pop()
    if len(ys) > 1 and H - ys[-1] < chunk // 2:
        ys.pop()
    xe, ye = xs[1:] + [W], ys[1:] + [H]
    return [(x0, y0, x1, y1) for y0, y1 in zip(ys, ye) for x0, x1 in zip(xs, xe)], (len(xs), len(ys))


def _measure_cpp(img, boxes, iso):
    from field import cppbox

    def one(b):
        rc, f = cppbox.measure_u8(img, b, iso)
        if rc != 0:
            return (math.nan, math.nan, math.nan, 0)
        return (f.p_sharp, f.es_c50, f.es_n50, f.tiles_c)

    return list(_executor().map(one, boxes))


def _measure_numpy(img, boxes, iso):
    from field import focus_abs

    y = img.astype(np.float32)
    H, W = y.shape
    m = 32

    def one(b):
        x0, y0, x1, y1 = b
        ox, oy = max(0, x0 - m) & ~1, max(0, y0 - m) & ~1
        c = y[oy : min(H, y1 + m), ox : min(W, x1 + m)]
        lb = (x0 - ox, y0 - oy, x1 - ox, y1 - oy)
        t75, n = focus_abs.tile75(c, lb)
        sn = focus_abs.noise_sigma(c)
        hf = focus_abs.hf_snr(c[lb[1] : lb[3], lb[0] : lb[2]], sn)
        p = focus_abs.p_sharp(t75, hf, iso) if n else math.nan
        return (p, t75, math.nan, n)

    return list(_executor().map(one, boxes))


def decode(jpg):
    """full-size luma of the embedded JPEG (uint8); PIL when libjpeg-turbo is missing"""
    if tjdec.available:
        return tjdec.decode_gray(jpg)
    import io
    from PIL import Image

    return np.asarray(Image.open(io.BytesIO(jpg)).convert('L'))


def compute(jpg, iso, chunk=CHUNK, name=None, img=None):
    """the focus map of one frame: dict(W, H, chunk, cols, rows, boxes, p, es_c, es_n, tiles, backend, reason,
    decode_ms, measure_ms). p / es_c / es_n / tiles are lists in the order of boxes (row by row); p is None
    where the chunk has fewer than MIN_TILES qualifying tiles"""
    t0 = time.perf_counter()
    if img is None:
        img = decode(jpg)
    t1 = time.perf_counter()
    H, W = img.shape
    boxes, (cols, rows) = grid(W, H, chunk)
    if name is None:
        name, reason = backend()
    else:
        reason = 'requested'
    try:
        iso = float(iso)
        iso = iso if math.isfinite(iso) and iso > 0 else 0.0
    except (TypeError, ValueError):
        iso = 0.0
    vals = _measure_cpp(img, boxes, iso) if name == 'cpp' else _measure_numpy(img, boxes, iso or 1600.0)
    t2 = time.perf_counter()
    fin = lambda v: None if v is None or not math.isfinite(v) else float(v)
    p = [fin(v[0]) if v[3] >= MIN_TILES else None for v in vals]
    return dict(
        W=W,
        H=H,
        chunk=chunk,
        cols=cols,
        rows=rows,
        boxes=boxes,
        p=p,
        es_c=[fin(v[1]) for v in vals],
        es_n=[fin(v[2]) for v in vals],
        tiles=[int(v[3]) for v in vals],
        backend=name,
        reason=reason,
        decode_ms=round((t1 - t0) * 1e3, 1),
        measure_ms=round((t2 - t1) * 1e3, 1),
    )


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def features(fm, afbox=None, subjects=None, win=None):
    """summary of a focus map against the AF box (x0, y0, x1, y1, full-size px) and subject boxes ({name: box}):
      p_max       p of the sharpest chunk; i_max its index; d_max the distance (px) from the AF box centre to
                  that chunk's centre, d_rel the same in chunk sides
      p_af        p of the chunk the AF box centre falls in (win: a measured window instead, the caller's)
      gap         p_max - p_af
      n_sharp     chunks with p >= SHARP_P
      f_af        share of the sharp chunks' area that touches the AF box grown by half a chunk
      f_<name>    share of the sharp chunks' area inside subject box <name>
    NaN where not defined (no AF box, no p)"""
    nan = math.nan
    p = np.array([nan if v is None else v for v in fm['p']], float)
    boxes = fm['boxes']
    out = dict(
        p_max=nan, i_max=-1, d_max=nan, d_rel=nan, p_af=nan, gap=nan, n_sharp=int(np.sum(p >= SHARP_P)), f_af=nan
    )
    if np.isfinite(p).any():
        i = int(np.nanargmax(p))
        out.update(p_max=float(p[i]), i_max=i)
    cx = cy = None
    if afbox is not None:
        cx, cy = (afbox[0] + afbox[2]) / 2, (afbox[1] + afbox[3]) / 2
        k = next((j for j, b in enumerate(boxes) if b[0] <= cx < b[2] and b[1] <= cy < b[3]), None)
        if win is not None:
            out['p_af'] = win
        elif k is not None and np.isfinite(p[k]):
            out['p_af'] = float(p[k])
        if out['i_max'] >= 0:
            b = boxes[out['i_max']]
            out['d_max'] = float(math.hypot((b[0] + b[2]) / 2 - cx, (b[1] + b[3]) / 2 - cy))
            out['d_rel'] = out['d_max'] / fm['chunk']
        if math.isfinite(out['p_max']) and math.isfinite(out['p_af']):
            out['gap'] = out['p_max'] - out['p_af']
    sharp = [b for b, v in zip(boxes, p) if v >= SHARP_P]
    area = float(sum((b[2] - b[0]) * (b[3] - b[1]) for b in sharp))
    if area > 0:
        if afbox is not None:
            h = fm['chunk'] / 2
            g = (afbox[0] - h, afbox[1] - h, afbox[2] + h, afbox[3] + h)
            out['f_af'] = sum((b[2] - b[0]) * (b[3] - b[1]) for b in sharp if _overlap(b, g) > 0) / area
        for name, sb in (subjects or {}).items():
            out['f_' + name] = sum(_overlap(b, sb) for b in sharp) / area if sb is not None else nan
    else:
        for name in subjects or {}:
            out['f_' + name] = nan
    return out


def as_json(fm, feats=None):
    """the reply of GET /api/focusmap: the grid without the chunk boxes (the page rebuilds them)"""
    out = {
        k: fm[k]
        for k in (
            'W',
            'H',
            'chunk',
            'cols',
            'rows',
            'p',
            'es_c',
            'tiles',
            'backend',
            'reason',
            'decode_ms',
            'measure_ms',
        )
    }
    out['xs'] = sorted({b[0] for b in fm['boxes']}) + [fm['W']]
    out['ys'] = sorted({b[1] for b in fm['boxes']}) + [fm['H']]
    if feats is not None:
        out['features'] = {k: (None if isinstance(v, float) and not math.isfinite(v) else v) for k, v in feats.items()}
    return out
