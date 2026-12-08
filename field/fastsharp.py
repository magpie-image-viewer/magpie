# SPDX-License-Identifier: GPL-3.0-or-later
"""Faster sharp.measures: the same box_* / ring_* values with the per-pixel pass compiled.

sharp.measures(y, box) loops over 64-row stripes in numpy (local range, gradients, masks,
concatenation, Laplacian). field/native/boxkern.c (bk_sharp_pass) does that pass in one go and
returns the same candidate arrays; the statistics (_top_ratio: partition, median, direction bins)
are sharp.py's own code on them, so the es / mb values are identical. box_lapn / ring_lapn sum
the squared Laplacian in float64 where numpy sums float32 pairwise: equal to ~1e-7 relative.
Without the library (fastbox.available False) this is sharp.measures.
"""

import ctypes
import numpy as np
from . import fastbox, sharp
from .sharp import FLOORS, K_RANGE, _stripes, _top_ratio

_P = fastbox._p


native_dirs = True  # the direction-bin medians run in boxkern (bk_dir_medians); False: the numpy code


def _dir_medians_np(m2, r, gx, gy, i):
    """the median ratio per direction bin of the selected edges i (NaN below 15 edges), numpy"""
    ratio = np.sqrt(m2[i]) / r[i]
    g = np.stack([gx[i], gy[i]], 1)
    bins = ((np.degrees(np.arctan2(g[:, 1], g[:, 0])) % 180 + 22.5) // 45).astype(int) % 4
    return [float(np.median(ratio[bins == j])) if (bins == j).sum() >= 15 else float('nan') for j in range(4)]


def measures(y, box, budget=600_000):
    """sharp.measures"""
    lib = fastbox._lib
    if lib is None:
        return sharp.measures(y, box, budget)
    integral = np.asarray(y).dtype == np.uint8
    y = np.asarray(y, np.float32)
    H, W = y.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(1, x0), max(1, y0), min(W - 1, x1), min(H - 1, y1)
    nan = float('nan')
    out = {f'{r}_es{f}': nan for r in ('box', 'ring') for f in FLOORS}
    out.update(
        box_mb=nan,
        box_mb_dir=nan,
        box_es_dirs='',
        box_lapn=nan,
        ring_lapn=nan,
        box_mean=nan,
        box_std=nan,
        box_px=max(0, x1 - x0) * max(0, y1 - y0),
    )
    if x1 - x0 < 16 or y1 - y0 < 16 or min(H, W) < 24:
        return out
    y = fastbox._f32(y)
    st = np.asarray(_stripes(H, W, budget), np.int32).reshape(-1)
    cap = sum(b - a for a, b in _stripes(H, W, budget)) * max(W - 4, 0)
    m2, r, gx, gy = (np.empty(cap, np.float32) for _ in range(4))
    inb = np.empty(cap, np.uint8)
    lap = np.zeros(4, np.float64)
    n = lib.bk_sharp_pass(
        _P(y, fastbox._F),
        H,
        W,
        y.strides[0] // 4,
        _P(st, fastbox._IP),
        len(st) // 2,
        x0,
        y0,
        x1,
        y1,
        K_RANGE // 2 + 3,
        float(FLOORS[0]),
        K_RANGE,
        _P(m2, fastbox._F),
        _P(r, fastbox._F),
        _P(inb, fastbox._U),
        _P(gx, fastbox._F),
        _P(gy, fastbox._F),
        cap,
        _P(lap, fastbox._D),
    )
    if n < 0:
        raise RuntimeError(f'bk_sharp_pass failed ({n})')
    fl = np.asarray(FLOORS, np.float32)
    es = np.empty(2 * len(FLOORS), np.float64)
    idx = np.empty(max(n, 1), np.int32)
    nidx = ctypes.c_int(0)
    rc = lib.bk_top_ratios(
        _P(m2, fastbox._F),
        _P(r, fastbox._F),
        _P(inb, fastbox._U),
        n,
        _P(fl, fastbox._F),
        len(FLOORS),
        FLOORS.index(40),
        float(sharp.MIN_EDGES / sharp.TOP),
        float(1 - sharp.TOP),
        _P(es, fastbox._D),
        _P(idx, fastbox._IP),
        ctypes.byref(nidx),
    )
    if rc:
        raise RuntimeError(f'bk_top_ratios failed ({rc})')
    for j, f in enumerate(FLOORS):
        out[f'box_es{f}'], out[f'ring_es{f}'] = float(es[2 * j]), float(es[2 * j + 1])
    if np.isfinite(es[2 * FLOORS.index(40)]):
        # direction bins exactly as sharp._top_ratio, on the selected box edges at floor 40
        i = idx[: nidx.value]
        if native_dirs and hasattr(lib, 'bk_dir_medians'):
            pm = np.empty(4, np.float64)
            if (
                lib.bk_dir_medians(
                    _P(m2, fastbox._F),
                    _P(r, fastbox._F),
                    _P(gx, fastbox._F),
                    _P(gy, fastbox._F),
                    _P(i, fastbox._IP),
                    len(i),
                    15,
                    _P(pm, fastbox._D),
                )
                == 0
            ):
                per = [float(v) for v in pm]
            else:
                per = _dir_medians_np(m2, r, gx, gy, i)
        else:
            per = _dir_medians_np(m2, r, gx, gy, i)
        if np.isfinite(per).sum() >= 3:
            p = np.array(per)
            out['box_mb'] = float(1 - np.nanmin(p) / np.nanmax(p))
            out['box_mb_dir'] = float((0, 45, 90, 135)[int(np.nanargmin(p))])
            out['box_es_dirs'] = ' '.join(f'{v:.3f}' for v in per)
    yb = y[y0:y1, x0:x1]
    n_all, n_b = y.size, yb.size
    if integral:  # integer grey levels: float64 sums are exact, any order gives numpy's value
        S = np.empty(4, np.float64)
        lib.bk_sums(_P(y, fastbox._F), H, W, y.strides[0] // 4, x0, y0, x1, y1, _P(S, fastbox._D))
        s1, s2, b1, b2 = (float(v) for v in S)
        out['box_mean'], out['box_std'] = sharp.exact_mean_std(b1, b2, n_b)
    else:
        out['box_mean'], out['box_std'] = float(yb.mean()), float(yb.std())
        s1, s2 = float(y.sum(dtype=np.float64)), float((y.astype(np.float64) ** 2).sum())
        b1, b2 = float(yb.sum(dtype=np.float64)), float((yb.astype(np.float64) ** 2).sum())
    rstd = float(np.sqrt(max((s2 - b2) / max(n_all - n_b, 1) - ((s1 - b1) / max(n_all - n_b, 1)) ** 2, 0)))
    if lap[1]:
        out['box_lapn'] = float(np.sqrt(lap[0] / lap[1]) / max(out['box_std'], 1))
    if lap[3] > 256:
        out['ring_lapn'] = float(np.sqrt(lap[2] / lap[3]) / max(rstd, 1))
    return out
