# SPDX-License-Identifier: GPL-3.0-or-later
"""Grey crops of a CR3 frame made from the RAW sensor data instead of the embedded JPEG (the library view's RAW
decode switch, field/libview.py).

grey(path, R, ref) -> uint8 array: the luma of the RAW over the JPEG-pixel region R = (x0, y0, x1, y1), with the
grey levels of ref (the embedded JPEG's grey crop of the same region), so the C++ library's grey-level gates and
noise model read it on the same scale while the detail, and the grain, come from the sensor:

  1. the Bayer mosaic of R (plus 2 px for the demosaic), from the RAW's sensor crop: a JPEG pixel (x, y) is the
     sensor pixel (x + crop_left, y + crop_top), checked on park1 frames by correlation;
  2. black level subtracted, camera white balance applied, Malvar-He-Cutler demosaic (5 x 5 linear filters),
     the camera-to-sRGB matrix, linear luma Y = 0.299 R + 0.587 G + 0.114 B;
  3. a tone curve fitted on the frame itself: the median JPEG grey of 4 x 4 block means per block-mean luma bin
     (64 equal-count bins, made monotonic), so the curve is the camera's rendering of this region and not a
     generic gamma. Block means keep the grain out of the fit (a fit on single noisy pixels would flatten the
     curve), and the curve is then applied to the single pixels, so the grain and the fine detail stay the RAW's.

Backends, first available: rawpy (LibRaw; unpacks the whole frame, about 130 ms, and keeps the last frame so the
box and subject views of one frame decode it once). A faster windowed CRX decoder can be added in _backend().
"""
import os, threading

import numpy as np

try:
    import rawpy
except ImportError:             # optional: the switch then says why it cannot decode
    rawpy = None

PAD = 2                         # demosaic margin (the Malvar-He-Cutler filters are 5 x 5)
BINS = 64                       # tone-curve bins
BLOCK = 4                       # block size of the tone-curve fit


class Unavailable(Exception):
    """the RAW crop cannot be made; str() says why"""


def available():
    """(ok, message)"""
    if rawpy is None:
        return False, 'the RAW decode needs the rawpy package (pip install rawpy)'
    return True, f'rawpy {rawpy.__version__} (LibRaw {".".join(map(str, rawpy.libraw_version))})'


_lock = threading.Lock()
_last = {}                      # the last decoded frame: key, mosaic, colour index, metadata


XYZ_RGB = np.array([[0.412453, 0.357580, 0.180423], [0.212671, 0.715160, 0.072169],
                    [0.019334, 0.119193, 0.950227]])      # linear sRGB (D65) -> XYZ


def _rgb_cam(cam_xyz):
    """camera RGB (white balanced) -> linear sRGB, from the camera's XYZ -> camera matrix, as LibRaw builds it
    (rows of camera <- sRGB normalised to 1, so white stays white); identity when the matrix is missing"""
    cam_rgb = cam_xyz @ XYZ_RGB
    s = cam_rgb.sum(1, keepdims=True)
    if not np.all(np.abs(s) > 1e-6):
        return np.eye(3, dtype=np.float32)
    return np.linalg.inv(cam_rgb / s).astype(np.float32)


def _frame(path):
    """the decoded RAW of path (cached, one frame): dict(raw, cfa, black, wb, rgb_cam, crop)"""
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    with _lock:
        if _last.get('key') == key:
            return _last
        ok, why = available()
        if not ok:
            raise Unavailable(why)
        try:
            with rawpy.imread(path) as r:
                s = r.sizes
                raw = r.raw_image.copy()
                pat = np.asarray(r.raw_pattern)
                desc = r.color_desc.decode()
                black = np.asarray(r.black_level_per_channel, np.float32)
                wb = np.asarray(r.camera_whitebalance, np.float32)
                rgb_cam = _rgb_cam(np.asarray(r.rgb_xyz_matrix, np.float64)[:3])
                white = float(r.white_level)
        except Exception as e:          # rawpy raises its own LibRaw error types
            raise Unavailable(f'the RAW could not be decoded ({type(e).__name__}: {e})')
        if not s.crop_width or not s.crop_height:
            raise Unavailable('the RAW has no sensor crop for the JPEG (not an R5 II CR3?)')
        # colour of each 2 x 2 phase: raw_pattern is given from the visible area's origin
        ph = np.empty((2, 2), np.int8)
        for y in range(2):
            for x in range(2):
                ph[(y + s.top_margin) % 2, (x + s.left_margin) % 2] = 'RGBG'.index(desc[pat[y, x]]) \
                    if desc[pat[y, x]] in 'RGB' else -1
        if sorted(ph.ravel().tolist()) != [0, 1, 1, 2]:
            raise Unavailable(f'unexpected colour filter pattern {desc} {pat.tolist()}')
        if not np.all(wb[:3] > 0):
            wb = np.array([2.0, 1.0, 1.5, 1.0], np.float32)
        _last.clear()
        _last.update(key=key, raw=raw, ph=ph, black=black, white=white, wb=wb[:3] / wb[1], rgb_cam=rgb_cam,
                     crop=(s.crop_left_margin, s.crop_top_margin, s.crop_width, s.crop_height))
        return _last


def _conv(a, taps):
    """sum of w * a shifted by (dy, dx) over taps ((dy, dx, w), ...), on the interior (PAD cut off each side)"""
    h, w = a.shape[0] - 2 * PAD, a.shape[1] - 2 * PAD
    out = np.zeros((h, w), np.float32)
    for dy, dx, wt in taps:
        out += wt * a[PAD + dy:PAD + dy + h, PAD + dx:PAD + dx + w]
    return out


# Malvar, He, Cutler (2004), weights / 8. G at R or B; R at G in an R row (and B at G in a B row); R at G in a
# B row (and B at G in an R row); R at B (and B at R).
_P4 = ((-1, 0), (1, 0), (0, -1), (0, 1))
_P4D = ((-1, -1), (-1, 1), (1, -1), (1, 1))
_G_AT_RB = [(0, 0, 4 / 8)] + [(dy, dx, 2 / 8) for dy, dx in _P4] + [(2 * dy, 2 * dx, -1 / 8) for dy, dx in _P4]
_C_AT_G_ROW = ([(0, 0, 5 / 8), (0, -1, 4 / 8), (0, 1, 4 / 8), (0, -2, -1 / 8), (0, 2, -1 / 8),
                (-2, 0, 0.5 / 8), (2, 0, 0.5 / 8)] + [(dy, dx, -1 / 8) for dy, dx in _P4D])
_C_AT_G_COL = [(dx, dy, w) for dy, dx, w in _C_AT_G_ROW]
_C_AT_C = [(0, 0, 6 / 8)] + [(dy, dx, 2 / 8) for dy, dx in _P4D] + [(2 * dy, 2 * dx, -1.5 / 8) for dy, dx in _P4]


def _demosaic(m, cfa):
    """Malvar-He-Cutler demosaic of the white-balanced mosaic m (h + 2 PAD, w + 2 PAD) with colour index cfa
    (0 R, 1 G, 2 B, same shape) -> (R, G, B) float32 arrays of the interior"""
    c = cfa[PAD:-PAD, PAD:-PAD]
    ri = np.any(cfa == 0, axis=1)[PAD:-PAD]     # rows that hold red
    rrow = ri[:, None] & (c == 1)               # green pixels in a red row
    brow = ~ri[:, None] & (c == 1)              # green pixels in a blue row
    ctr = m[PAD:-PAD, PAD:-PAD]
    g_rb, c_g_row, c_g_col, c_c = (_conv(m, t) for t in (_G_AT_RB, _C_AT_G_ROW, _C_AT_G_COL, _C_AT_C))
    G = np.where(c == 1, ctr, g_rb)
    R = np.select([c == 0, rrow, brow], [ctr, c_g_row, c_g_col], c_c)
    B = np.select([c == 2, brow, rrow], [ctr, c_g_row, c_g_col], c_c)
    return R, G, B


def luma(path, R):
    """linear luma (float32, about 0..1) of the RAW over the JPEG-pixel region R = (x0, y0, x1, y1)"""
    f = _frame(path)
    cl, ct, cw, chh = f['crop']
    x0, y0, x1, y1 = R
    if not (0 <= x0 < x1 <= cw and 0 <= y0 < y1 <= chh):
        raise Unavailable(f'the region {R} lies outside the RAW crop {cw} x {chh}')
    raw = f['raw']
    sx0, sy0, sx1, sy1 = x0 + cl - PAD, y0 + ct - PAD, x1 + cl + PAD, y1 + ct + PAD
    H, W = raw.shape
    if sx0 < 0 or sy0 < 0 or sx1 > W or sy1 > H:
        raise Unavailable('the region reaches the edge of the sensor data')
    ys, xs = np.arange(sy0, sy1) % 2, np.arange(sx0, sx1) % 2
    cfa = f['ph'][ys[:, None], xs[None, :]]
    m = raw[sy0:sy1, sx0:sx1].astype(np.float32)
    black = f['black'][:3][cfa]                    # per-colour black (the two greens share one here)
    gain = f['wb'][cfa] / (f['white'] - f['black'].mean())
    m = np.maximum(m - black, 0) * gain
    r, g, b = _demosaic(m, cfa)
    M = f['rgb_cam']
    wy = np.array([0.299, 0.587, 0.114], np.float32) @ M      # luma weights of camera RGB via sRGB
    return wy[0] * r + wy[1] * g + wy[2] * b


def tone_curve(y, ref):
    """monotonic (xp, fp) mapping linear luma y onto the grey levels of ref (same shape), fitted on BLOCK x BLOCK
    block means per equal-count luma bin"""
    h, w = (y.shape[0] // BLOCK) * BLOCK, (y.shape[1] // BLOCK) * BLOCK
    if h == 0 or w == 0:
        raise Unavailable('the region is too small for the tone fit')
    yb = y[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).mean((1, 3)).ravel()
    jb = ref[:h, :w].astype(np.float32).reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).mean((1, 3)).ravel()
    o = np.argsort(yb, kind='stable')
    yb, jb = yb[o], jb[o]
    n = len(yb)
    k = max(1, min(BINS, n // 8))
    edges = np.linspace(0, n, k + 1).astype(int)
    xp = np.array([np.median(yb[a:b]) for a, b in zip(edges[:-1], edges[1:])], np.float64)
    fp = np.array([np.median(jb[a:b]) for a, b in zip(edges[:-1], edges[1:])], np.float64)
    fp = np.maximum.accumulate(fp)
    xp = np.maximum.accumulate(xp) + np.arange(k) * 1e-9        # strictly increasing for np.interp
    return xp, fp


def grey(path, R, ref):
    """uint8 grey crop of the RAW over the JPEG-pixel region R, on the grey scale of ref (the JPEG's grey crop of
    R, same shape)"""
    y = luma(path, R)
    if y.shape != ref.shape:
        raise Unavailable(f'the RAW crop is {y.shape}, the JPEG crop {ref.shape}')
    xp, fp = tone_curve(y, ref)
    return np.clip(np.rint(np.interp(y, xp, fp)), 0, 255).astype(np.uint8)
