# SPDX-License-Identifier: GPL-3.0-or-later
"""Faster focus_abs box features: the same fa_* values from compiled whole-feature kernels.

focus_abs.measure(y, box, iso) spends most of its time on numpy temporaries (full-window float64
blurs, masks, fancy indexing). field/native/boxkern.c computes the same per-pixel quantities only
where they are used, with the same arithmetic; this module wraps it with the focus_abs API:

  measure(y, box, iso)      same dict as focus_abs.measure (fa_tile75 ... fa_level)
  tile_values(y, box, sel)  focus_abs.tile_values
  outline_points(y, box, sn), outline_blur(y, box, sn, sel)
  noise_sigma(y), hf_snr(yb, sn, mb)

Differences from focus_abs: none by construction for tile_values, outline_points and hf_snr
(bit-identical per-pixel values, same quantile/median rules); noise_sigma sums each block's
residual in plain float64 order instead of numpy's pairwise order (relative difference ~1e-15).
analysis-scripts/pyopt/check_fastbox.py compares both on the 837-frame manifest.

The library is field/native/libboxkern.so (Linux), libboxkern.dylib (macOS) or boxkern.dll (Windows),
also under field/native/build/, or the path in MAGPIE_FASTBOX; MAGPIE_FASTBOX=0 disables it. Without
it every function here calls focus_abs, so the results are the same, only slower.
"""

import ctypes, os, sys
import numpy as np
from . import focus_abs as fa, native, sharp

_HERE = os.path.dirname(os.path.abspath(__file__))
_lib = None
reason = ''


def _candidates():
    env = os.environ.get('MAGPIE_FASTBOX', '')
    if env == '0':
        return []
    if env:
        return [env]
    names = {'win32': ['boxkern.dll'], 'darwin': ['libboxkern.dylib', 'libboxkern.so']}.get(
        sys.platform, ['libboxkern.so']
    )
    d = os.path.join(_HERE, 'native')
    return [os.path.join(d, sub, n) for sub in ('', 'build', os.path.join('build', 'Release')) for n in names]


_D = ctypes.POINTER(ctypes.c_double)
_F = ctypes.POINTER(ctypes.c_float)
_U = ctypes.POINTER(ctypes.c_ubyte)
_IP = ctypes.POINTER(ctypes.c_int)
_I = ctypes.c_int
_DB = ctypes.c_double


def _load():
    global _lib, reason
    for p in _candidates():
        if not os.path.isfile(p):
            continue
        try:
            lib = ctypes.CDLL(p)
            lib.bk_version.restype = _I
            lib.bk_tile_values.argtypes = [
                _F,
                _I,
                _I,
                _I,
                _I,
                _I,
                _I,
                _I,
                _D,
                _I,
                _F,
                _U,
                _I,
                _DB,
                ctypes.c_float,
                _I,
                _I,
                _D,
                _I,
            ]
            lib.bk_outline.argtypes = [
                _F,
                _I,
                _I,
                _I,
                _I,
                _I,
                _I,
                _I,
                _D,
                _I,
                _D,
                _I,
                _D,
                _I,
                _DB,
                _DB,
                _DB,
                _DB,
                _DB,
                _IP,
                _IP,
                _D,
                _D,
                _D,
                _D,
                _U,
                _I,
            ]
            lib.bk_noise_hb.argtypes = [_F, _I, _I, _I, _D, _I, _U, _D]
            lib.bk_local_range_f32.argtypes = [_F, _I, _I, _I, _I, _F]
            lib.bk_sharp_pass.argtypes = [
                _F,
                _I,
                _I,
                _I,
                _IP,
                _I,
                _I,
                _I,
                _I,
                _I,
                _I,
                ctypes.c_float,
                _I,
                _F,
                _F,
                _U,
                _F,
                _F,
                _I,
                _D,
            ]
            lib.bk_top_ratios.argtypes = [_F, _F, _U, _I, _F, _I, _I, _DB, _DB, _D, _IP, _IP]
            lib.bk_sums.argtypes = [_F, _I, _I, _I, _I, _I, _I, _I, _D]
            lib.bk_sums.restype = None
            for f in (
                'bk_tile_values',
                'bk_outline',
                'bk_noise_hb',
                'bk_local_range_f32',
                'bk_sharp_pass',
                'bk_top_ratios',
            ):
                getattr(lib, f).restype = _I
            if hasattr(lib, 'bk_dir_medians'):  # newer export: fastsharp.measures falls back to numpy without it
                lib.bk_dir_medians.argtypes = [_F, _F, _F, _F, _IP, _I, _I, _D]
                lib.bk_dir_medians.restype = _I
            if hasattr(lib, 'bk_blur_incr'):  # newer export: an older build still loads without it
                lib.bk_blur_incr.argtypes = [_F, _F, _I, _I, _IP, _I, _IP, _I, _I, _F, _F]
                lib.bk_blur_incr.restype = _I
            _lib, reason = lib, p
            return
        except (OSError, AttributeError) as e:
            reason = f'{p}: {e}'
    if not reason:
        reason = 'disabled (MAGPIE_FASTBOX=0)' if os.environ.get('MAGPIE_FASTBOX') == '0' else 'not built'


_load()
available = _lib is not None


def _p(a, t):
    return a.ctypes.data_as(t)


def blur_incr(S, Wt, steps, ks, lag_full):
    """blurmeter.rate's noise floor nz (n,) and increment variances D (n, len(steps), len(ks)), both float32 and
    bit-identical to its numpy code, from the stacked tiles S and Wt (n, t, t) -> (nz, D), or None when the kernel
    is missing (an older build) or refuses the input"""
    if _lib is None or not hasattr(_lib, 'bk_blur_incr') or S.ndim != 3 or S.shape != Wt.shape:
        return None
    n, t = S.shape[0], S.shape[1]
    if S.shape[2] != t:
        return None
    S = np.ascontiguousarray(S, np.float32)
    Wt = np.ascontiguousarray(Wt, np.float32)
    st = np.ascontiguousarray(steps, np.int32).reshape(-1)
    kk = np.ascontiguousarray(ks, np.int32)
    nz = np.empty(n, np.float32)
    D = np.empty((n, len(steps), len(ks)), np.float32)
    rc = _lib.bk_blur_incr(
        _p(S, _F), _p(Wt, _F), n, t, _p(st, _IP), len(steps), _p(kk, _IP), len(ks), int(lag_full), _p(nz, _F), _p(D, _F)
    )
    return (nz, D) if rc == 0 else None


def _f32(y):
    """float32 2-D with unit column stride (row stride may be larger: views are passed as is)"""
    y = np.asarray(y, np.float32)
    if y.ndim != 2 or y.strides[1] != 4 or y.strides[0] % 4:
        y = np.ascontiguousarray(y)
    return y


_K = {}


def _taps(s):
    if s not in _K:
        k, r = fa._gkernel(s)
        _K[s] = (np.ascontiguousarray(k, np.float64), r)
    return _K[s]


def local_range(y, k=sharp.K_RANGE):
    """sharp.local_range(y, k) (same values: max / min are exact) as a contiguous float32 array"""
    y = _f32(y)
    if _lib is None or y.shape[0] < 2 or y.shape[1] < 2:
        return np.ascontiguousarray(sharp.local_range(np.ascontiguousarray(y), k), np.float32)
    out = np.empty(y.shape, np.float32)
    rc = _lib.bk_local_range_f32(_p(y, _F), y.shape[0], y.shape[1], y.strides[0] // 4, int(k), _p(out, _F))
    if rc:
        raise RuntimeError(f'bk_local_range_f32 failed ({rc})')
    return out


_lrange = local_range


def tile_values(y, box, sel=None):
    """focus_abs.tile_values"""
    if _lib is None:
        return fa.tile_values(y, box, sel)
    yw, bw, sw, (ox, oy) = fa._window(y, box, sel)
    return [(tx + ox, ty + oy, v) for tx, ty, v in _tile_values(yw, bw, sw)]


def _tile_values(y, box, sel=None):
    x0, y0, x1, y1 = box
    y = _f32(y)
    H, W = y.shape
    if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
        return fa._tile_values(y, box, sel)
    lr = _lrange(y)
    s = None if sel is None else np.ascontiguousarray(sel, np.uint8)
    k, r = _taps(1.5)
    T = fa.TILE
    nmax = (-(-(y1 - y0) // T) + 1) * (-(-(x1 - x0) // T) + 1)
    out = np.empty(3 * nmax, np.float64)
    n = _lib.bk_tile_values(
        _p(y, _F),
        H,
        W,
        y.strides[0] // 4,
        x0,
        y0,
        x1,
        y1,
        _p(k, _D),
        r,
        _p(lr, _F),
        None if s is None else _p(s, _U),
        T,
        fa.COH,
        float(fa.FLOOR),
        400,
        fa.MIN_EDGE_PX,
        _p(out, _D),
        nmax,
    )
    if n < 0:
        raise RuntimeError(f'bk_tile_values failed ({n})')
    return [(int(out[3 * i]), int(out[3 * i + 1]), float(out[3 * i + 2])) for i in range(n)]


def tile75(y, box, tv=None):
    return fa.tile75(y, box, tile_values(y, box) if tv is None else tv)


def outline_points(y, box, sn):
    """focus_abs.outline_points"""
    if _lib is None:
        return fa.outline_points(y, box, sn)
    yw, bw, _, (ox, oy) = fa._window(y, box)
    P = _outline_points(yw, bw, sn)
    if P is not None and (ox or oy):
        P['ey'] = P['ey'] + oy
        P['ex'] = P['ex'] + ox
    return P


def _outline_points(y, box, sn):
    if not np.isfinite(sn):
        return None
    y = _f32(y)
    H, W = y.shape
    x0, y0, x1, y1 = box
    # the box as slicing y clips it (focus_abs: rows = np.arange(H)[y0:y1])
    r0, r1 = range(H)[y0:y1][:1], range(H)[y0:y1][-1:]
    c0, c1 = range(W)[x0:x1][:1], range(W)[x0:x1][-1:]
    if not r0 or not c0:
        return None
    by0, by1, bx0, bx1 = r0[0], r1[0] + 1, c0[0], c1[0] + 1
    kf, rf = _taps(fa.OB_SF)
    kc, rc = _taps(fa.OB_SC)
    kt, rt = _taps(3)
    noise_c = 2 * sn**2 / (4 * np.pi * fa.OB_SF**4)
    amp = max(fa.OB_AMIN, 8 * sn)
    nmax = (by1 - by0) * (bx1 - bx0)
    ey, ex = np.empty(nmax, np.int32), np.empty(nmax, np.int32)
    nx, ny, sb, w = (np.empty(nmax, np.float64) for _ in range(4))
    k = np.empty(nmax, np.uint8)
    n = _lib.bk_outline(
        _p(y, _F),
        H,
        W,
        y.strides[0] // 4,
        bx0,
        by0,
        bx1,
        by1,
        _p(kf, _D),
        rf,
        _p(kc, _D),
        rc,
        _p(kt, _D),
        rt,
        noise_c,
        amp,
        float(fa.OB_SF**2),
        float(fa.OB_SC**2),
        fa.OB_RSTEP,
        _p(ey, _IP),
        _p(ex, _IP),
        _p(nx, _D),
        _p(ny, _D),
        _p(sb, _D),
        _p(w, _D),
        _p(k, _U),
        nmax,
    )
    if n < 0:
        raise RuntimeError(f'bk_outline failed ({n})')
    if n < fa.OB_MIN_N:
        return None
    return dict(
        ey=ey[:n].astype(np.intp),
        ex=ex[:n].astype(np.intp),
        nx=nx[:n],
        ny=ny[:n],
        sb=sb[:n],
        w=w[:n],
        k=k[:n].astype(bool),
    )


def outline_blur(y, box, sn, sel=None):
    """focus_abs.outline_blur"""
    P = outline_points(y, box, sn)
    return fa.outline_stat(P, None if (P is None or sel is None) else sel[P['ey'], P['ex']])


def noise_sigma(y):
    """focus_abs.noise_sigma: residual std only for the flattest quarter of the unclipped 16 px blocks"""
    if _lib is None:
        return fa.noise_sigma(y)
    y = _f32(y)
    H, W = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    if H < 32 or W < 32:
        return float('nan')
    ok = fa.unclipped_blocks(y, H, W)
    if not ok.any():
        return float('nan')
    rb = local_range(y)[:H, :W].reshape(H // 16, 16, W // 16, 16).mean((1, 3))
    q = ok & (rb <= np.quantile(rb[ok], 0.25))
    pick = np.ascontiguousarray(q, np.uint8)
    hb = np.zeros(q.shape, np.float64)
    k, r = _taps(1.0)
    rc = _lib.bk_noise_hb(_p(y, _F), y.shape[0], y.shape[1], y.strides[0] // 4, _p(k, _D), r, _p(pick, _U), _p(hb, _D))
    if rc:
        raise RuntimeError(f'bk_noise_hb failed ({rc})')
    s = float(np.median(hb[q]) / 0.62)
    return s if s > 0 else float('nan')


_HF = {}


def _hf_consts(t):
    if t not in _HF:
        win = np.outer(np.hanning(t), np.hanning(t))
        f = np.fft.fftfreq(t)
        rad = np.hypot(f[:, None], f[None, :])
        band = (rad >= fa.HF_BAND[0]) & (rad < fa.HF_BAND[1])
        _HF[t] = (win, band, (np.hanning(t) ** 2).sum() ** 2)
    return _HF[t]


def hf_snr(yb, sn, mb=None):
    """focus_abs.hf_snr with all tiles in one batched FFT (same per-tile values and order)"""
    t = 128
    H, W = yb.shape
    if H < t or W < t or not np.isfinite(sn):
        return float('nan')
    win, band, norm = _hf_consts(t)
    tiles = []
    for i in range(0, H - t + 1, t):
        for j in range(0, W - t + 1, t):
            if mb is not None and mb[i : i + t, j : j + t].mean() < fa.HF_MASK_FILL:
                continue
            a = yb[i : i + t, j : j + t]
            tiles.append((a - a.mean()) * win)
    if not tiles:
        return float('nan')
    a = np.stack(tiles)
    pw = np.abs(np.fft.fft2(a)) ** 2
    P = 0.0
    for v in pw:
        P += float(v[band].mean())
    return float(np.log((P / len(tiles)) / (sn**2 * norm)))


def measure(y, box, iso):
    """focus_abs.measure with the kernels above"""
    y = np.asarray(y, np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
    out = dict(
        fa_tile75=float('nan'),
        fa_tiles=0,
        fa_sn=float('nan'),
        fa_hf=float('nan'),
        fa_ob=float('nan'),
        fa_obn=0,
        fa_p=float('nan'),
        fa_level='nodata',
    )
    if x1 - x0 < 32 or y1 - y0 < 32:
        return out
    b = (x0, y0, x1, y1)
    out['fa_tile75'], out['fa_tiles'] = tile75(y, b)
    out['fa_sn'] = noise_sigma(y)
    out['fa_hf'] = hf_snr(y[y0:y1, x0:x1], out['fa_sn'])
    out['fa_ob'], out['fa_obn'] = outline_blur(y, b, out['fa_sn'])
    out['fa_p'], out['fa_level'] = fa.classify(
        out['fa_tile75'], out['fa_tiles'], out['fa_hf'], out['fa_sn'], out['fa_ob'], out['fa_obn']
    )
    return out
