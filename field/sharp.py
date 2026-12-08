# SPDX-License-Identifier: GPL-3.0-or-later
"""No-reference focus measures on the grey (luma) crop around the AF box.

Main measure: edge steepness `es`.
  At the strongest-gradient pixels of a region (top 10 %), |grad| divided by
  the local grey-level range (max - min in a ~21 px window). For a step edge of
  any contrast blurred over w px this is ~1/w, so `es` reads as an inverse edge
  width in pixels; it does not depend on exposure or on the contrast of the
  content, and the monitor pixel grid / sensor noise (small local range) are
  excluded by a floor on the local range: es25 / es40 / es60 use only edges
  with >= 25 / 40 / 60 grey levels of local range. The burst stage picks one
  floor per burst (the highest that most frames support) so frames stay
  comparable. On the R5 II embedded JPEG, an in-focus edge gives es ~0.2
  (width ~5 px), 2-3 DOF units off ~0.13, > 3 DOF ~0.10 (screen validation).

Direction bins: es of the edges whose gradient points along 0 / 45 / 90 / 135
  deg (0 = image x). Defocus widens edges of every orientation; motion blur
  only those whose gradient is along the motion. mb = 1 - min/max over the bins
  (needs >= 15 edges per bin); mb_dir = the bin with the widest edges = the
  motion direction.

Also: lapn (RMS Laplacian / grey std, af_bird.py's measure), grey mean / std.

Regions: `box` = the AF box; `ring` = the box grown by 0.5 x its larger side
on each side (capped at 400 px), minus the box. Boxes larger than 1200 px are
measured on their central 1200 x 1200 px.
"""

import math
import numpy as np
from . import native

FLOORS = (25, 40, 60)
K_RANGE = 21  # local-range window, full-res px
TOP = 0.10  # share of strongest-gradient pixels used
MIN_EDGES = 30
RING, RING_PX, MAX_BOX = 0.5, 400, 1200


def _bin2(a):
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    a = a[:h, :w]
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def _run(a, k, axis, fn):
    """running max/min over a centred window of k samples (edges clamped), by doubling"""
    r = k // 2
    n = a.shape[axis]
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r, k - 1 - r)
    cur = np.pad(a, pad, mode='edge')
    w = 1
    while w * 2 <= k:
        L = cur.shape[axis]
        cur = fn(cur.take(range(0, L - w), axis=axis), cur.take(range(w, L), axis=axis))
        w *= 2
    if w < k:
        L = cur.shape[axis]
        rem = k - w
        cur = fn(cur.take(range(0, L - rem), axis=axis), cur.take(range(rem, L), axis=axis))
    return cur.take(range(0, n), axis=axis)


def local_range(y, k=K_RANGE):
    """max - min over ~k x k, computed on the 2x2-binned image (4x cheaper) and
    expanded back to full size (compiled kernel when field/native is built, same result)"""
    if native.check():
        r = native.local_range(y, k)
        if r is not None:
            return r
    return _local_range_np(y, k)


def _local_range_np(y, k=K_RANGE):
    b = _bin2(y)
    kb = max(3, k // 2 | 1)
    r = _run(_run(b, kb, 0, np.maximum), kb, 1, np.maximum) - _run(_run(b, kb, 0, np.minimum), kb, 1, np.minimum)
    r = np.repeat(np.repeat(r, 2, 0), 2, 1)
    H, W = y.shape
    if r.shape != (H, W):
        r = np.pad(r, ((0, H - r.shape[0]), (0, W - r.shape[1])), mode='edge')
    return r


def region(box, W, H):
    """decode region (x0, y0, x1, y1) for a box: the box (central MAX_BOX px of a
    very large one) plus the ring margin, clipped to the image"""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    x0, x1 = max(x0, cx - MAX_BOX / 2), min(x1, cx + MAX_BOX / 2)
    y0, y1 = max(y0, cy - MAX_BOX / 2), min(y1, cy + MAX_BOX / 2)
    m = min(RING * max(x1 - x0, y1 - y0), RING_PX) + 2
    R = (int(max(0, x0 - m)), int(max(0, y0 - m)), int(np.ceil(min(W, x1 + m))), int(np.ceil(min(H, y1 + m))))
    return R, (x0, y0, x1, y1)


def _stripes(H, W, budget):
    """row stripes [a, b) of 64 rows covering <= budget pixels, evenly spread"""
    n = -(-H // 64)
    keep = max(1, min(n, budget // max(W * 64, 1)))
    step = n / keep
    return [(int(i * step) * 64, min(H, int(i * step) * 64 + 64)) for i in range(keep)]


def _top_ratio(m2, r, sel, dirs=None):
    v = m2[sel]
    if v.size < MIN_EDGES / TOP:
        return float('nan'), None
    k = int((1 - TOP) * (v.size - 1))
    thr = np.partition(v, k)[k]
    s = sel & (m2 >= thr)
    ratio = np.sqrt(m2[s]) / r[s]
    per = None
    if dirs is not None:
        g = dirs[s]
        bins = ((np.degrees(np.arctan2(g[:, 1], g[:, 0])) % 180 + 22.5) // 45).astype(int) % 4
        per = [float(np.median(ratio[bins == j])) if (bins == j).sum() >= 15 else float('nan') for j in range(4)]
    return float(np.median(ratio)), per


def _level_sums(a):
    """sum and sum of squares of a uint8 array as float64, from its 256-bin histogram (integer arithmetic, exact; below
    2^53 for any frame, so equal to numpy's float64 sums whatever the order, without the float64 copy of the array)"""
    h = np.bincount(a.ravel(), minlength=256)
    v = np.arange(256, dtype=np.int64)
    return float(h @ v), float(h @ (v * v))


def exact_mean_std(b1, b2, n):
    """exact mean and population SD of n grey levels (within ~1e-7 of numpy's float32 mean and std, which depend on
    the summation order) from their exact integer sum b1 and sum of squares b2: b1 / n and sqrt(n * b2 - b1 ** 2) / n
    with the numerator in integers, correctly rounded once (web/engine/frame.cpp computes the same doubles)"""
    b1, b2 = int(b1), int(b2)
    return b1 / n, math.sqrt(max(n * b2 - b1 * b1, 0)) / n


def measures(y, box, budget=600_000):
    """y: grey crop (2-D uint8/float) of the decode region; box in crop pixels.
    -> dict: box_es25/40/60, ring_es25/40/60, box_es_dirs, box_mb, box_mb_dir,
    box_lapn, ring_lapn, box_mean, box_std, box_px. Regions larger than
    `budget` pixels are measured on evenly spread 64-row stripes."""
    y_in = np.asarray(y)
    integral = y_in.dtype == np.uint8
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
    c = K_RANGE // 2 + 3  # context rows for the range window and gradients
    M2, R, IN, D, LB, LR = [], [], [], [], [0.0, 0], [0.0, 0]
    for a, b in _stripes(H, W, budget):
        a0, b0 = max(0, a - c), min(H, b + c)
        ys = y[a0:b0]
        gx = np.zeros_like(ys)
        gy = np.zeros_like(ys)
        gx[:, 1:-1] = 0.5 * (ys[:, 2:] - ys[:, :-2])
        gy[1:-1, :] = 0.5 * (ys[2:, :] - ys[:-2, :])
        rng = local_range(ys)
        lo, hi = max(a - a0, 2), min(b - a0, b0 - a0 - 2, H - 2 - a0)
        if hi <= lo:
            continue
        sl = (slice(lo, hi), slice(2, W - 2))
        rr = rng[sl]
        cand = rr >= FLOORS[0]
        gxs, gys = gx[sl][cand], gy[sl][cand]
        M2.append(gxs * gxs + gys * gys)
        R.append(rr[cand])
        rows = np.arange(lo, hi)[:, None] + a0
        cols = np.arange(2, W - 2)[None, :]
        IN.append(((rows >= y0) & (rows < y1) & (cols >= x0) & (cols < x1))[cand])
        D.append(np.stack([gxs, gys], 1))
        # Laplacian energy for lapn
        lap = 4 * ys[1:-1, 1:-1] - ys[:-2, 1:-1] - ys[2:, 1:-1] - ys[1:-1, :-2] - ys[1:-1, 2:]
        l2 = lap[lo - 1 : hi - 1] ** 2
        rws = np.arange(lo, hi)[:, None] + a0
        cls = np.arange(1, W - 1)[None, :]
        ib = (rws >= y0) & (rws < y1) & (cls >= x0) & (cls < x1)
        LB[0] += float(l2[ib].sum())
        LB[1] += int(ib.sum())
        LR[0] += float(l2[~ib].sum())
        LR[1] += int((~ib).sum())
    if not M2:
        return out
    m2, r, inb, dirs = (np.concatenate(v) for v in (M2, R, IN, D))
    for f in FLOORS:
        ok = r >= f
        e, per = _top_ratio(m2, r, ok & inb, dirs if f == 40 else None)
        out[f'box_es{f}'] = e
        out[f'ring_es{f}'] = _top_ratio(m2, r, ok & ~inb)[0]
        if per is not None and np.isfinite(per).sum() >= 3:
            p = np.array(per)
            out['box_mb'] = float(1 - np.nanmin(p) / np.nanmax(p))
            out['box_mb_dir'] = float((0, 45, 90, 135)[int(np.nanargmin(p))])  # widest edges: gradient along the motion
            out['box_es_dirs'] = ' '.join(f'{v:.3f}' for v in per)
    yb = y[y0:y1, x0:x1]
    n_all, n_b = y.size, yb.size
    if integral:  # grey levels: exact integer sums from the histogram equal numpy's float64 sums in any order
        s1, s2 = _level_sums(y_in)
        b1, b2 = _level_sums(y_in[y0:y1, x0:x1])
        out['box_mean'], out['box_std'] = exact_mean_std(b1, b2, n_b)
    else:
        out['box_mean'], out['box_std'] = float(yb.mean()), float(yb.std())
        s1, s2 = float(y.sum(dtype=np.float64)), float((y.astype(np.float64) ** 2).sum())
        b1, b2 = float(yb.sum(dtype=np.float64)), float((yb.astype(np.float64) ** 2).sum())
    rstd = float(np.sqrt(max((s2 - b2) / max(n_all - n_b, 1) - ((s1 - b1) / max(n_all - n_b, 1)) ** 2, 0)))
    if LB[1]:
        out['box_lapn'] = float(np.sqrt(LB[0] / LB[1]) / max(out['box_std'], 1))
    if LR[1] > 256:
        out['ring_lapn'] = float(np.sqrt(LR[0] / LR[1]) / max(rstd, 1))
    return out
