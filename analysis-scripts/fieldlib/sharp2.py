"""Edge-width focus measure for the AF box (local edge-profile fitting), plus a verdict rule.

Status (SHARPNESS-V2.md): on the screen set with known focus error this measure is noise- and
contrast-invariant and beats sharp.py `es` under low contrast and defocused clutter, but on the user's own
park1 field ratings (anchor2) sharp.py box_es60 separates sharp from slight/soft better (AUC 0.83 vs 0.72
for w_at25, paired difference -0.11 [-0.22, -0.01]). So es stays the primary field score; this module is
the fallback where es is NaN (too little local contrast) and an absolute-pixel diagnostic. rate() encodes
that. sharp.py and af_field.py are unchanged.

focus(y, box) -> dict
  y    grey (luma) crop around the box, 2-D uint8/float (af_field decode region: sharp.region)
  box  (x0, y0, x1, y1) in crop pixels

Method, per box (boxes over BUDGET px are measured on evenly spread 64-row bands):
  1. Edge points: non-maximum suppression of the gradient magnitude of the crop smoothed with
     Gaussian sigma 2 and 4 px (union of both scales; the coarse scale finds wide, low-contrast
     edges that drown in noise at the fine scale). A point is kept if its gradient is >= GATE x the
     robust gradient noise of that scale (1.4826 MAD of d/dx over the box, which includes texture,
     so the gate is conservative).
  2. Profile: across the edge (along the gradient direction), +-R px, sampled on the crop smoothed
     with sigma SP = 1 px (removes the monitor pixel grid / demosaic moire), and averaged over
     2*TANG+1 parallel profiles 1 px apart along the edge. Averaging along the edge lowers the
     noise ~3x without widening the edge.
  3. Fit: c + a Phi((t - t0) / b) by a grid over (b, t0) with closed-form (c, a), refined by a
     parabola in log b. b is deconvolved by SP: b = sqrt(b_fit^2 - SP^2). Rejected: R^2 < R2MIN
     (texture, lines, neighbouring edges), a <= 0, visible amplitude < GATE x pixel noise.
  4. Summary over accepted points: 10-90 % width w = 2.563 b in full-resolution pixels.

Output keys
  w_at25    PRIMARY width statistic: the width reached by the sharpest 0.25 box side of edge length
            (widths sorted ascending, points scaled back to edge length); NaN if the box has less
            accepted edge than that (min MIN_EDGES points). Absolute in edge length, so defocused
            background elsewhere in the box does not move it ('is any part sharp').
  w_at50, w_at100  same at 0.5 / 1.0 box side
  w_s10     median width of the strongest 10 % of edge points by amplitude
  w         median width of all accepted edge points (fails on field boxes with defocused background)
  w25, w10  25th / 10th percentile width
  wamp      amplitude-weighted median width
  n         accepted edge points (after subsampling to <= MAXPTS profiles)
  cov       accepted edge length / box side (NMS points = 1 per px of edge)
  cov_sharp edge length with w <= W_SHARP px / box side
  sn        pixel noise of the SP-smoothed crop (grey levels; MAD of the 2nd difference / sqrt 6)
  sg        gradient noise at sigma 2 (grey levels / px), used by the gate
  rej       share of fitted profiles rejected

rate(o, es) -> (verdict, lean, basis); verdicts sharp / soft / thin-evidence / cannot-tell, see its docstring.

Calibrated on the screen raws (RF50 f/1.4, ISO 800-2000, with real park1 ISO 3200-12800 noise injected,
low-contrast and clutter stress). Widths depend on the optics (field in-focus widths are ~2x the screen's);
cuts need a per-optics field reference, see SHARPNESS-V2.md. numpy only.
"""

import math
import numpy as np

K = 2.563  # 10-90 % width / Gaussian sigma
SP = 1.0  # profile smoothing (px)
SREF = (2.0, 4.0)  # detection scales (px)
GATE = 4.0  # detection / amplitude gate in noise units
R = 14  # profile half-length (px)
TANG = 6  # half-length of averaging along the edge (px)
TSTEP = 1  # step of the parallel profiles (px)
R2MIN = 0.95  # minimum R^2 of the erf fit
MIN_EDGES = 15
MAXPTS = 3000
BUDGET = 250_000  # max box pixels measured
W_SHARP = 6.0  # width (px) counted as sharp evidence in cov_sharp
ES_CUT = 0.187  # sharp.py box_es60 cut: Youden-optimal in (|err| <= 1 DOF/2) vs out (> 2) on screen dev, clean
W_CUT = 3.27  # w_at25 cut (px), same calibration; used only where es is NaN
B_GRID = (0.3, 12.0, 40)
T0_MAX, T0_STEP = 1.5, 0.25


def gblur(a, s):
    """separable Gaussian blur, reflect padding"""
    if s <= 0:
        return a
    r = int(3 * s) + 1
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k /= k.sum()
    p = np.pad(a, ((r, r), (0, 0)), mode='reflect')
    o = k[0] * p[0 : a.shape[0]]
    for i in range(1, 2 * r + 1):
        o += k[i] * p[i : i + a.shape[0]]
    p = np.pad(o, ((0, 0), (r, r)), mode='reflect')
    o = k[0] * p[:, 0 : a.shape[1]]
    for i in range(1, 2 * r + 1):
        o += k[i] * p[:, i : i + a.shape[1]]
    return o


def _grad(a):
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:-1] = 0.5 * (a[:, 2:] - a[:, :-2])
    gy[1:-1, :] = 0.5 * (a[2:, :] - a[:-2, :])
    return gx, gy


def _mad(v):
    v = np.asarray(v, np.float32).ravel()
    return float(1.4826 * np.median(np.abs(v - np.median(v)))) if v.size else float('nan')


def _bands(y, box, ctx, budget=BUDGET):
    """(sub-image with ctx px of context, mask of the box pixels to measure) pieces"""
    H, W = y.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    bw, bh = x1 - x0, y1 - y0
    if bw < 8 or bh < 8:
        return []
    if bw * bh <= budget:
        rows = [(y0, y1)]
    else:
        n = -(-bh // 64)
        keep = max(1, min(n, budget // max(bw * 64, 1)))
        step = n / keep
        rows = [(y0 + int(i * step) * 64, min(y1, y0 + int(i * step) * 64 + 64)) for i in range(keep)]
    out = []
    for a, b in rows:
        ra, rb = max(0, a - ctx), min(H, b + ctx)
        ca, cb = max(0, x0 - ctx), min(W, x1 + ctx)
        sub = y[ra:rb, ca:cb]
        m = np.zeros(sub.shape, bool)
        m[a - ra : b - ra, x0 - ca : x1 - ca] = True
        m[:2, :] = m[-2:, :] = False
        m[:, :2] = m[:, -2:] = False
        out.append((sub, m))
    return out


def _nms(gx, gy, mag, mask, thr):
    """non-maximum suppression along the quantised gradient direction -> (rows, cols)"""
    ang = (np.degrees(np.arctan2(gy, gx)) + 180.0) % 180.0
    q = (((ang + 22.5) // 45).astype(np.int8)) % 4
    ok = mask & (mag >= thr)
    ok[0, :] = ok[-1, :] = False
    ok[:, 0] = ok[:, -1] = False
    yy, xx = np.nonzero(ok)
    d = q[yy, xx]
    dx = np.array([1, 1, 0, -1], np.int64)[d]
    dy = np.array([0, 1, 1, 1], np.int64)[d]
    mv = mag[yy, xx]
    keep = (mv >= mag[yy + dy, xx + dx]) & (mv > mag[yy - dy, xx - dx])
    return yy[keep], xx[keep]


def _bilinear(a, py, px):
    H, W = a.shape
    px = np.clip(px, 0, W - 1.001)
    py = np.clip(py, 0, H - 1.001)
    x0 = np.floor(px).astype(np.int64)
    y0 = np.floor(py).astype(np.int64)
    fx = px - x0
    fy = py - y0
    return (
        a[y0, x0] * (1 - fx) * (1 - fy)
        + a[y0, x0 + 1] * fx * (1 - fy)
        + a[y0 + 1, x0] * (1 - fx) * fy
        + a[y0 + 1, x0 + 1] * fx * fy
    )


_BASIS = {}


def _basis(r):
    """normalised, centred erf profiles on the (b, t0) grid (b-major rows), the visible range of
    each profile per unit projection, the b values, number of t0 values and the sample positions"""
    if r not in _BASIS:
        t = np.arange(-r, r + 1, dtype=np.float64)
        bs = np.geomspace(*B_GRID)
        t0s = np.arange(-T0_MAX, T0_MAX + 1e-9, T0_STEP)
        erf = np.vectorize(math.erf)
        F = np.zeros((len(bs), len(t0s), len(t)), np.float32)
        RG = np.zeros((len(bs), len(t0s)), np.float32)
        for i, b in enumerate(bs):
            for k, t0 in enumerate(t0s):
                f = 0.5 * (1 + erf((t - t0) / (b * math.sqrt(2))))
                fc = f - f.mean()
                nrm = math.sqrt((fc * fc).sum())
                if nrm > 1e-6:
                    F[i, k] = fc / nrm
                    RG[i, k] = (f.max() - f.min()) / nrm
        _BASIS[r] = (F.reshape(len(bs) * len(t0s), -1), RG.ravel(), bs, len(t0s), t)
    return _BASIS[r]


def focus(
    y,
    box,
    sp=SP,
    sref=SREF,
    gate=GATE,
    r=R,
    tang=TANG,
    r2min=R2MIN,
    maxpts=MAXPTS,
    seed=0,
    return_points=False,
    tstep=TSTEP,
):
    """edge-width focus measure of the box; see the module docstring for the keys"""
    y = np.asarray(y, np.float32)
    srefs = tuple(sref) if isinstance(sref, (tuple, list)) else (sref,)
    ctx = r + int(3 * max(sp, *srefs)) + 6 + int(tang)
    F, RG, bs, nt, t = _basis(r)
    nb = len(bs)
    dlog = math.log(bs[1] / bs[0])
    offs = np.arange(-int(tang), int(tang) + 1, int(tstep), dtype=np.float64)
    nan = float('nan')
    out = dict(
        w=nan,
        w25=nan,
        w10=nan,
        wamp=nan,
        n=0,
        cov=0.0,
        cov_sharp=0.0,
        sn=nan,
        sg=nan,
        rej=nan,
        w_at25=nan,
        w_at50=nan,
        w_at100=nan,
        w_s10=nan,
    )
    pieces = _bands(y, box, ctx)
    if not pieces:
        return out
    side = max(box[2] - box[0], box[3] - box[1], 1)
    rng = np.random.default_rng(seed)
    P, n_pts, sgs, sns = [], 0, [], []
    for sub, m in pieces:
        pts = {}
        for k, s in enumerate(srefs):
            gx, gy = _grad(gblur(sub, s))
            sg = _mad(gx[m])
            if k == 0:
                sgs.append(sg)
            mag = np.sqrt(gx * gx + gy * gy)
            py, px = _nms(gx, gy, mag, m, gate * sg)
            mv = mag[py, px]
            for a_, b_, ux, uy in zip(py.tolist(), px.tolist(), (gx[py, px] / mv).tolist(), (gy[py, px] / mv).tolist()):
                pts.setdefault((a_, b_), (ux, uy))
        yp = gblur(sub, sp) if sp > 0 else sub
        lap = (yp[1:-1, 2:] + yp[1:-1, :-2] - 2 * yp[1:-1, 1:-1])[m[1:-1, 1:-1]]
        sns.append(_mad(lap) / math.sqrt(6))
        if pts:
            kk = np.array(list(pts.keys()))
            uu = np.array(list(pts.values()), np.float64)
            P.append((yp, kk[:, 0], kk[:, 1], uu[:, 0], uu[:, 1]))
            n_pts += len(kk)
    out['sg'] = float(np.median(sgs))
    out['sn'] = float(np.median(sns))
    amp_min = gate * max(out['sn'], 0.5)
    Bs, As, n_fit = [], [], 0
    for yp, py, px, ux, uy in P:
        if n_pts > maxpts:
            k = min(len(py), int(maxpts * len(py) / n_pts) + 1)
            i = rng.choice(len(py), k, replace=False)
            py, px, ux, uy = py[i], px[i], ux[i], uy[i]
        # samples at p + t u + o v (u = gradient direction, v = edge tangent), averaged over o
        qy = py[:, None, None] + uy[:, None, None] * t[None, None, :] + ux[:, None, None] * offs[None, :, None]
        qx = px[:, None, None] + ux[:, None, None] * t[None, None, :] - uy[:, None, None] * offs[None, :, None]
        prof = _bilinear(yp, qy, qx).mean(1).astype(np.float32)
        pc = prof - prof.mean(1, keepdims=True)
        syy = (pc * pc).sum(1)
        Z = pc @ F.T
        j = Z.argmax(1)
        ar = np.arange(len(j))
        z = Z[ar, j]
        r2 = np.where(syy > 0, z * z / np.maximum(syy, 1e-9), 0)
        ib, it = j // nt, j % nt
        Z3 = Z.reshape(len(j), nb, nt)
        zm = Z3[ar, np.clip(ib - 1, 0, nb - 1), it]
        zp = Z3[ar, np.clip(ib + 1, 0, nb - 1), it]
        den = zm - 2 * z + zp
        inner = (ib > 0) & (ib < nb - 1) & (den < 0)
        dl = np.where(inner, 0.5 * (zm - zp) / np.where(inner, den, -1), 0.0)
        bfit = np.exp(np.log(bs[ib]) + np.clip(dl, -0.5, 0.5) * dlog)
        amp = z * RG[j]
        ok = (z > 0) & (r2 >= r2min) & (amp >= amp_min)
        Bs.append(np.sqrt(np.maximum(bfit[ok] ** 2 - sp * sp, 0.09)))
        As.append(amp[ok])
        n_fit += len(j)
    b = np.concatenate(Bs) if Bs else np.zeros(0)
    a = np.concatenate(As) if As else np.zeros(0)
    out['n'] = int(b.size)
    out['rej'] = float(1 - b.size / n_fit) if n_fit else nan
    per_fit = n_pts / max(n_fit, 1)  # profiles were subsampled: scale counts back to edge length
    out['cov'] = float(b.size * per_fit / side)
    if b.size >= MIN_EDGES:
        w = K * b
        out['w'] = float(np.median(w))
        out['w25'] = float(np.percentile(w, 25))
        out['w10'] = float(np.percentile(w, 10))
        o = np.argsort(w)
        cw = np.cumsum(a[o])
        out['wamp'] = float(w[o][np.searchsorted(cw, cw[-1] / 2)])
        out['cov_sharp'] = float((w <= W_SHARP).sum() * per_fit / side)
        k = max(MIN_EDGES, int(round(0.1 * w.size)))
        out['w_s10'] = float(np.median(w[np.argsort(-a)[:k]]))
        ws = w[o]
        for L, key in ((0.25, 'w_at25'), (0.5, 'w_at50'), (1.0, 'w_at100')):
            k = max(MIN_EDGES, int(math.ceil(L * side / max(per_fit, 1e-9))))
            out[key] = float(ws[k - 1]) if w.size >= k else nan
    if return_points:
        out['_w'] = K * b
        out['_a'] = a
        out['_per_fit'] = per_fit
        out['_side'] = side
    return out


def rate(o, es):
    """verdict for one frame.
    o   focus() output for the AF box, es  field/sharp.py measures()['box_es60'] of the same box.
    -> (verdict, lean, basis)
      'sharp' / 'soft'   es >= / < ES_CUT (es decides whenever it exists; lean = verdict)
      'thin-evidence'    es is NaN (under 60 grey levels of local contrast in the box, e.g. a dark bird in
                         shade), but the edge fit found >= MIN_EDGES edge points with a w_at25; lean =
                         'sharp' if w_at25 <= W_CUT else 'soft'. Screen-calibrated only; the width cut does
                         not transfer to the field (SHARPNESS-V2.md), so treat the lean as a hint.
      'cannot-tell'      neither measure available (empty / flat box, too few fit-able edges); lean None.
    """
    if es is not None and np.isfinite(es):
        v = 'sharp' if es >= ES_CUT else 'soft'
        return v, v, 'es'
    w = o.get('w_at25', float('nan'))
    if np.isfinite(w):
        return 'thin-evidence', ('sharp' if w <= W_CUT else 'soft'), 'w_at25'
    return 'cannot-tell', None, 'none'
