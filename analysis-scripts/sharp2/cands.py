"""Candidate focus measures for the sharpness v2 study (analysis only; the chosen one is
re-implemented in analysis-scripts/fieldlib/sharp2.py).

All take y = grey crop (float32), box = (x0, y0, x1, y1) in crop pixels, and return a dict.
Widths are 10-90 % edge widths in full-resolution pixels (w = 2.563 b for a Gaussian-blurred
step of sigma b).

  old(y, box)                      field/sharp.py es25/40/60 (unchanged code)
  ratio(y, box, ss, gate, ...)     prototype: |grad| / local range at gated top-10 % pixels of
                                   the sigma-ss smoothed crop, deconvolved by ss
  ratio_adapt(y, box, gate, lvl)   same, ss = smallest of a ladder that brings the gradient noise
                                   sg below lvl grey levels / px
  scale(y, box, ladder, gate)      scale-space fit: at NMS edge points, 1/G_s^2 is linear in s^2
                                   for a Gaussian edge (G_s = A / sqrt(2 pi (b^2 + s^2))); fit per
                                   point over the scales where G_s >= gate * sg_s
  fit(y, box, sp, sref, gate, R)   edge-profile fit: at NMS edge points of the sigma-sref gradient,
                                   the profile along the gradient (+-R px, sigma-sp smoothed image)
                                   is fitted with c + a * Phi((t - t0) / b) by a grid over (t0, b)
                                   with closed-form (c, a); b deconvolved by sp; fits with
                                   R^2 < r2min or amplitude < gate * noise are rejected.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import math, os, sys
import numpy as np

REPO = PATHS.REPO
sys.path.insert(0, REPO)
from field import sharp as S  # noqa: E402

K = 2.563  # 10-90 % width / Gaussian sigma
BUDGET = 250_000  # max box pixels measured (evenly spread row bands above that)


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


def grad(a):
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:-1] = 0.5 * (a[:, 2:] - a[:, :-2])
    gy[1:-1, :] = 0.5 * (a[2:, :] - a[:-2, :])
    return gx, gy


def mad(v):
    v = np.asarray(v, np.float32).ravel()
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def bands(y, box, ctx, budget=BUDGET):
    """yield (sub, mask) pieces: sub = image rows/cols with ctx px of context, mask = box pixels
    to measure in sub; boxes larger than budget px are measured on evenly spread 64-row bands"""
    H, W = y.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    bw, bh = x1 - x0, y1 - y0
    if bw < 8 or bh < 8:
        return
    if bw * bh <= budget:
        rows = [(y0, y1)]
    else:
        n = -(-bh // 64)
        keep = max(1, min(n, budget // max(bw * 64, 1)))
        step = n / keep
        rows = [(y0 + int(i * step) * 64, min(y1, y0 + int(i * step) * 64 + 64)) for i in range(keep)]
    for a, b in rows:
        ra, rb = max(0, a - ctx), min(H, b + ctx)
        ca, cb = max(0, x0 - ctx), min(W, x1 + ctx)
        sub = y[ra:rb, ca:cb]
        m = np.zeros(sub.shape, bool)
        m[a - ra : b - ra, x0 - ca : x1 - ca] = True
        # never measure the outermost 2 px of the crop
        m[:2, :] = m[-2:, :] = False
        m[:, :2] = m[:, -2:] = False
        yield sub, m


def old(y, box):
    o = S.measures(y, box)
    return {k: o[k] for k in ('box_es25', 'box_es40', 'box_es60')}


# ---------------------------------------------------------------- prototype (ratio)
def ratio(y, box, ss=2.5, gate=4.0, kr=41, floor_min=20.0, k_floor=10.0, top=0.10, min_edges=30):
    ctx = kr // 2 + int(3 * ss) + 4
    M, Rg, GX = [], [], []
    for sub, m in bands(y, box, ctx):
        ys = gblur(sub, ss)
        gx, gy = grad(ys)
        rng = S.local_range(ys, kr)
        M.append(np.sqrt(gx * gx + gy * gy)[m])
        Rg.append(rng[m])
        GX.append(gx[m])
    side = max(box[2] - box[0], box[3] - box[1], 1)
    out = dict(w=np.nan, cov=0.0, sg=np.nan, ss=ss)
    if not M:
        return out
    m, rng, gx = np.concatenate(M), np.concatenate(Rg), np.concatenate(GX)
    sg = mad(gx)
    floor = max(floor_min, k_floor * sg * 2)
    sel = (rng >= floor) & (m >= gate * sg)
    out.update(sg=sg, cov=float(sel.sum()) / side)
    v = m[sel]
    if v.size < min_edges / top:
        return out
    thr = np.quantile(v, 1 - top)
    s2 = sel & (m >= thr)
    es = float(np.median(m[s2] / rng[s2]))
    bm = 1 / (es * math.sqrt(2 * math.pi))
    out['w'] = K * math.sqrt(max(bm * bm - ss * ss, 0.25))
    return out


LADDER = (0.8, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0)


def ratio_adapt(y, box, gate=4.0, lvl=1.2, ladder=LADDER):
    """smallest ss in the ladder with gradient noise sg(ss) <= lvl (sg measured as MAD of gx)"""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    # noise probe on the box (+ context) only, cheap: sg for each ss
    ss_use = ladder[-1]
    for ss in ladder:
        sgs = []
        for sub, m in bands(y, box, int(3 * ss) + 4, budget=60_000):
            gx, _ = grad(gblur(sub, ss))
            sgs.append(gx[m])
        if not sgs:
            break
        if mad(np.concatenate(sgs)) <= lvl:
            ss_use = ss
            break
    o = ratio(y, box, ss=ss_use, gate=gate)
    return o


# ---------------------------------------------------------------- NMS edge points
def nms_points(gx, gy, m, mask, thr):
    """non-maximum suppression along the quantised gradient direction; returns flat indices"""
    H, W = m.shape
    ang = (np.degrees(np.arctan2(gy, gx)) + 180.0) % 180.0
    q = (((ang + 22.5) // 45).astype(np.int8)) % 4  # 0: x, 1: 45, 2: y, 3: 135
    ok = mask & (m >= thr)
    ok[0, :] = ok[-1, :] = False
    ok[:, 0] = ok[:, -1] = False
    yy, xx = np.nonzero(ok)
    d = q[yy, xx]
    dx = np.array([1, 1, 0, -1], np.int64)[d]
    dy = np.array([0, 1, 1, 1], np.int64)[d]
    mv = m[yy, xx]
    keep = (mv >= m[yy + dy, xx + dx]) & (mv > m[yy - dy, xx - dx])
    return yy[keep], xx[keep]


def bilinear(a, py, px):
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


def basis(R, bmin=0.3, bmax=12.0, nb=40, t0max=1.5, t0step=0.25):
    """normalised, centred erf profiles on a (b, t0) grid; F is (nb * nt, 2R+1), b-major.
    rng = visible range (max - min) of each unnormalised profile / its norm, so that
    z * rng = visible step amplitude inside the +-R window"""
    key = (R, bmin, bmax, nb, t0max, t0step)
    if key not in _BASIS:
        t = np.arange(-R, R + 1, dtype=np.float64)
        bs = np.geomspace(bmin, bmax, nb)
        t0s = np.arange(-t0max, t0max + 1e-9, t0step)
        erf = np.vectorize(math.erf)
        F = np.zeros((nb, len(t0s), len(t)), np.float32)
        RG = np.zeros((nb, len(t0s)), np.float32)
        for i, b in enumerate(bs):
            for k, t0 in enumerate(t0s):
                f = 0.5 * (1 + erf((t - t0) / (b * math.sqrt(2))))
                fc = f - f.mean()
                n = math.sqrt((fc * fc).sum())
                if n > 1e-6:
                    F[i, k] = fc / n
                    RG[i, k] = (f.max() - f.min()) / n
        _BASIS[key] = (F.reshape(nb * len(t0s), -1), bs, len(t0s), RG.ravel(), t)
    return _BASIS[key]


def fit(
    y,
    box,
    sp=1.0,
    sref=2.0,
    gate=4.0,
    R=10,
    r2min=0.85,
    maxpts=3000,
    seed=0,
    return_points=False,
    refine=True,
    wsharp=6.0,
    tang=0,
):
    """sref: one detection scale or a tuple (union of the NMS points of each scale).
    tang: half-length (px) of averaging along the edge tangent: the profile at each point is the mean
    of 2 * tang + 1 parallel profiles 1 px apart (noise drops, the across-edge width does not change)"""
    srefs = sref if isinstance(sref, (tuple, list)) else (sref,)
    ctx = R + int(3 * max(sp, *srefs)) + 6 + int(tang)
    F, bs, nt, RG, t = basis(R)
    offs = np.arange(-int(tang), int(tang) + 1, dtype=np.float64)
    nb = len(bs)
    dlog = math.log(bs[1] / bs[0])
    pieces = list(bands(y, box, ctx))
    side = max(box[2] - box[0], box[3] - box[1], 1)
    out = dict(
        w=np.nan, w25=np.nan, w10=np.nan, wamp=np.nan, n=0, cov=0.0, cov_sharp=0.0, sg=np.nan, sn=np.nan, rej=np.nan
    )
    if not pieces:
        return out
    rng = np.random.default_rng(seed)
    P, n_pts, sg_all, sn_all = [], 0, [], []
    for sub, m in pieces:
        pts = {}
        for k, s_ in enumerate(srefs):
            yr = gblur(sub, s_)
            gx, gy = grad(yr)
            sg = mad(gx[m])
            if k == 0:
                sg_all.append(sg)
            mm = np.sqrt(gx * gx + gy * gy)
            py, px = nms_points(gx, gy, mm, m, gate * sg)
            for a_, b_, ux, uy in zip(py, px, gx[py, px] / mm[py, px], gy[py, px] / mm[py, px]):
                pts.setdefault((a_, b_), (ux, uy))
        yp = gblur(sub, sp) if sp > 0 else sub
        lap = (yp[1:-1, 2:] + yp[1:-1, :-2] - 2 * yp[1:-1, 1:-1])[m[1:-1, 1:-1]]
        sn_all.append(mad(lap) / math.sqrt(6))
        if pts:
            kk = np.array(list(pts.keys()))
            uu = np.array(list(pts.values()), np.float64)
            P.append((yp, kk[:, 0], kk[:, 1], uu[:, 0], uu[:, 1]))
            n_pts += len(kk)
    out['sg'] = float(np.median(sg_all))
    out['sn'] = float(np.median(sn_all))
    sn = out['sn']
    B_, A_, N_ = [], [], 0
    for yp, py, px, ux, uy in P:
        if n_pts > maxpts:
            k = int(maxpts * len(py) / n_pts) + 1
            i = rng.choice(len(py), min(k, len(py)), replace=False)
            py, px, ux, uy = py[i], px[i], ux[i], uy[i]
        # tangent v = (-uy, ux); samples at p + t u + o v, averaged over o
        qy = py[:, None, None] + uy[:, None, None] * t[None, None, :] + ux[:, None, None] * offs[None, :, None]
        qx = px[:, None, None] + ux[:, None, None] * t[None, None, :] - uy[:, None, None] * offs[None, :, None]
        prof = bilinear(yp, qy, qx).mean(1).astype(np.float32)
        pc = prof - prof.mean(1, keepdims=True)
        syy = (pc * pc).sum(1)
        Z = pc @ F.T
        j = Z.argmax(1)
        ar = np.arange(len(j))
        z = Z[ar, j]
        r2 = np.where(syy > 0, z * z / np.maximum(syy, 1e-9), 0)
        ib, it = j // nt, j % nt
        lb = np.log(bs[ib])
        if refine:
            Z3 = Z.reshape(len(j), nb, nt)
            inner = (ib > 0) & (ib < nb - 1)
            zm = Z3[ar, np.clip(ib - 1, 0, nb - 1), it]
            zp = Z3[ar, np.clip(ib + 1, 0, nb - 1), it]
            den = zm - 2 * z + zp
            dl = np.where(inner & (den < 0), 0.5 * (zm - zp) / np.where(den < 0, den, -1), 0.0)
            lb = lb + np.clip(dl, -0.5, 0.5) * dlog
        bfit = np.exp(lb)
        amp = z * RG[j]
        ok = (z > 0) & (r2 >= r2min) & (amp >= gate * max(sn, 0.5))
        B_.append(np.sqrt(np.maximum(bfit[ok] ** 2 - sp * sp, 0.09)))
        A_.append(amp[ok])
        N_ += len(j)
    b = np.concatenate(B_) if B_ else np.zeros(0)
    a = np.concatenate(A_) if A_ else np.zeros(0)
    out['n'] = int(b.size)
    out['rej'] = float(1 - b.size / N_) if N_ else np.nan
    scale_n = n_pts / max(N_, 1)
    out['cov'] = float(b.size * scale_n / side)
    if b.size >= 15:
        w = K * b
        out['w'] = float(np.median(w))
        out['w25'] = float(np.percentile(w, 25))
        out['w10'] = float(np.percentile(w, 10))
        o = np.argsort(w)
        cw = np.cumsum(a[o])
        out['wamp'] = float(w[o][np.searchsorted(cw, cw[-1] / 2)])
        out['cov_sharp'] = float((w <= wsharp).sum() * scale_n / side)
    if return_points:
        out['_w'] = K * b
        out['_a'] = a
    return out


# ---------------------------------------------------------------- scale-space fit
def scale(y, box, ladder=(1.0, 1.5, 2.0, 3.0, 4.0), sref=2.0, gate=4.0, min_edges=15):
    ctx = int(3 * max(ladder)) + 6
    side = max(box[2] - box[0], box[3] - box[1], 1)
    out = dict(w=np.nan, w25=np.nan, n=0, cov=0.0)
    BB = []
    for sub, m in bands(y, box, ctx):
        G, SG = {}, {}
        for s in ladder:
            gx, gy = grad(gblur(sub, s))
            G[s] = np.sqrt(gx * gx + gy * gy)
            SG[s] = mad(gx[m])
        gx, gy = grad(gblur(sub, sref))
        mm = np.sqrt(gx * gx + gy * gy)
        py, px = nms_points(gx, gy, mm, m, gate * mad(gx[m]))
        if not len(py):
            continue
        s2 = np.array(ladder) ** 2
        Gv = np.stack([G[s][py, px] for s in ladder], 1)  # N x L
        use = Gv >= gate * np.array([SG[s] for s in ladder])[None, :]
        inv = 1.0 / np.maximum(Gv, 1e-6) ** 2
        # weighted LS of inv = alpha + beta s^2 over usable scales (needs >= 2)
        wts = use.astype(np.float64)
        n = wts.sum(1)
        sx = (wts * s2).sum(1)
        sy = (wts * inv).sum(1)
        sxx = (wts * s2 * s2).sum(1)
        sxy = (wts * s2 * inv).sum(1)
        den = n * sxx - sx * sx
        beta = np.where(den > 0, (n * sxy - sx * sy) / np.where(den > 0, den, 1), np.nan)
        alpha = (sy - beta * sx) / np.maximum(n, 1)
        ok = (n >= 2) & (beta > 0)
        b2 = alpha[ok] / beta[ok]
        BB.append(np.sqrt(np.clip(b2, 0.09, 400)))
    if BB:
        b = np.concatenate(BB)
        out['n'] = int(b.size)
        out['cov'] = float(b.size / side)
        if b.size >= min_edges:
            out['w'] = float(K * np.median(b))
            out['w25'] = float(K * np.percentile(b, 25))
    return out
