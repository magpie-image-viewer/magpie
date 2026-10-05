# SPDX-License-Identifier: GPL-3.0-or-later
"""Point carry spike, round 5: refine H3 (RESEARCH, THROWAWAY; not imported by the runtime). Protocol, tables and caveats:
notes/2026-10-06-h3-refine.md. Rounds 1 to 4: point_eval.py ... point_eval4.py (this file reuses them and changes no default
of them; the round 2 to 4 caches and the round 3 results pickle are read only).

User brief: "let's try to refine H3". H3 = H3_r4_b4_n3_s32: the H2 prediction (pan + blend of the KLT local median vector
within 4 % of the width and the mean of the last 3 residuals), then a 128 px NCC patch search of +-32 (1/2 grey px) with the
seed-template drift correction. One click per target, long run forward, never reseeded. This file re-implements the step
as class H5 with one option group per refinement idea and the default options reproduce H3 bit for bit (checked by
the `check` stage against results3.pkl):
  V1 tmpl     template policy: working template W blended slowly on confident frames, snapshot bank, best of bank vs last,
              confidence gates NCC score and peak ratio (two ratio definitions)
  V2 feat     appearance: NCC on gradient magnitude / vector / unit orientation / ternary census, or a blend with grey
  V3 ms       coarse-to-fine search (1/8, then 1/4, then 1/2 grey) with a wider radius, Gaussian motion prior
  V4 sim      local similarity fit of the KLT tracks near the dot, optional warp of the template
  V5 patch    patch side 64 .. 256
  V6 prior    motion prior weight on the NCC map, sub-pixel peak variants
  V7 fbchk    forward-backward self check of the patch match, fall back to the KLT prediction
  V8 dis      disagreement with an independent M2 (KLT) track widens the search and uses the seed bank
Stages: check, ratio, run, report, timing, strips. Environment: MAGPIE_SHARPLIB (not needed here: every cache exists).
Raws and the labels are read only.
"""

import argparse
import json
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import point_eval as pe  # noqa: E402
import point_eval2 as p2  # noqa: E402
import point_eval3 as p3  # noqa: E402

BASE = 'H3_r4_b4_n3_s32'  # the H3 config of round 3 (the baseline of every paired difference)
PAD = 2  # border of a cropped window kept for the gradient and census transforms
RATIO_EXCL = 4  # old peak-ratio exclusion radius (1/2 px): round 2 / 3
RATIO_EXCL_FAR = 16  # the wider exclusion of the "far" ratio (1/2 px)

DEFAULT = dict(
    s=128,  # patch side (1/2 grey px)
    R=32,  # search radius (1/2 grey px)
    rad=4,  # KLT radius (% width)
    hmode='b4',  # H2 blend mode
    N=3,  # residual history
    feat='grey',  # grey | mag | vec | ori | cen
    beta=0.0,  # weight of the feature map when blended with grey (feat != grey); 1 = feature only
    smin=0.6,  # seed acceptance score (SEED_MIN)
    prior=0.0,  # Gaussian prior sigma on the NCC map (1/2 px), 0 = none
    sub='par',  # par | none | par2d
    prim='last',  # primary template: last | W
    sec=('seed',),  # secondary templates looked for near the primary result: seed, last, W, bank
    alpha=0.0,  # W blend weight on a confident frame (0 = no W)
    tau=0.7,  # confidence: score at least this
    rho=0.0,  # confidence: peak ratio at least this (0 = not used)
    rkind='far',  # ratio kind: old | far
    nbank=0,  # snapshot bank size (seed excluded), 0 = off
    every=5,  # snapshot spacing (steps)
    Rf=8,  # fine search radius after the coarse levels (1/2 px)
    ms=(),  # coarse levels ((factor, radius at that level), ...), coarse first
    msprior=0.0,  # Gaussian prior sigma on the first coarse map (1/2 px)
    msseed=0,  # the coarse level also tries the seed template
    sim=0,  # local similarity fit (0 = median translation)
    simrad=8,  # KLT radius of the similarity fit (% width)
    simmin=5,  # tracks needed for the similarity fit
    warp=0,  # warp the template by the fitted similarity
    fbr=0.0,  # forward-backward limit (1/2 px), 0 = off
    fbm='pred',  # fallback of a failed check: pred | klt
    dis=0.0,  # disagreement with M2 (% width) that widens the search, 0 = off
    disR=64,  # wide search radius (1/2 px)
    dism='wide',  # wide | bank
    disreset=0,  # restart M2 at the point after a confident wide match
)


def cname(cfg):
    """-> the name of a config: the options that differ from DEFAULT, sorted ('H3' when none)"""
    d = [f'{k}={cfg[k]}'.replace(' ', '') for k in sorted(cfg) if cfg[k] != DEFAULT[k]]
    return 'H5[' + ','.join(d) + ']' if d else 'H5[]'


def mk(**kw):
    """-> a config dict: DEFAULT with the keywords applied"""
    bad = set(kw) - set(DEFAULT)
    assert not bad, bad
    return {**DEFAULT, **kw}


# ---- features and the multi-channel NCC ------------------------------------------------------------------------


def _sobel(a):
    """-> (gx, gy) Sobel responses of the padded window a (h + 4, w + 4) on its inner (h + 2, w + 2) pixels"""
    gx = (a[:-2, 2:] + 2 * a[1:-1, 2:] + a[2:, 2:]) - (a[:-2, :-2] + 2 * a[1:-1, :-2] + a[2:, :-2])
    gy = (a[2:, :-2] + 2 * a[2:, 1:-1] + a[2:, 2:]) - (a[:-2, :-2] + 2 * a[:-2, 1:-1] + a[:-2, 2:])
    return gx, gy


def tfm(a, kind):
    """-> (C, h, w) float32 feature channels of the padded grey window a (h + 2 PAD, w + 2 PAD), as float32"""
    a = np.asarray(a, np.float32)
    n = PAD
    if kind == 'grey':
        return a[None, n:-n, n:-n]
    if (
        kind == 'cen'
    ):  # ternary census: sign of (neighbour - centre) beyond a dead band of 3 grey levels, 8 neighbours at 2 px
        h, w = a.shape[0] - 2 * n, a.shape[1] - 2 * n
        c = a[n : n + h, n : n + w]
        ch = []
        for dy, dx in ((-2, -2), (-2, 0), (-2, 2), (0, -2), (0, 2), (2, -2), (2, 0), (2, 2)):
            d = a[n + dy : n + dy + h, n + dx : n + dx + w] - c
            ch.append(np.where(d > 3.0, 1.0, np.where(d < -3.0, -1.0, 0.0)))
        return np.stack(ch).astype(np.float32)
    gx, gy = _sobel(a)
    gx, gy = gx[1:-1, 1:-1], gy[1:-1, 1:-1]  # inner (h, w)
    if kind == 'mag':
        return np.hypot(gx, gy)[None].astype(np.float32)
    if kind == 'vec':
        return np.stack([gx, gy]).astype(np.float32)
    if kind == 'ori':  # unit orientation with a soft floor so a flat area gives ~0
        m = np.hypot(gx, gy) + 16.0
        return np.stack([gx / m, gy / m]).astype(np.float32)
    raise ValueError(kind)


FEAT_TV = {
    'mag': 0.25,
    'vec': 0.25,
    'ori': 0.0004,
    'cen': 0.05,
}  # texture floor: window variance per pixel (all channels)


def _mapsc(reg, temps, s, R, tv):
    """-> one joint normalised cross-correlation map ((2R + 1)^2) of the multi-channel region reg (C, s + 2R, s + 2R)
    against each multi-channel template (C, s, s): the correlation summed over channels over the root of the template and
    window energies (a vector NCC; for C = 1 it is pe._maps). Windows with a variance below tv x s^2 score 0."""
    C = reg.shape[0]
    n2 = s * s
    m = 2 * R + 1
    var = 0.0
    for c in range(C):
        r = reg[c].astype(np.float64)
        ii = np.zeros((r.shape[0] + 1, r.shape[1] + 1))
        ii[1:, 1:] = np.cumsum(np.cumsum(r, 0), 1)
        sq = np.zeros_like(ii)
        sq[1:, 1:] = np.cumsum(np.cumsum(r**2, 0), 1)

        def box(a):
            return a[s : s + m, s : s + m] - a[0:m, s : s + m] - a[s : s + m, 0:m] + a[0:m, 0:m]

        var = var + box(sq) - box(ii) ** 2 / n2
    ok = var > n2 * tv
    den = np.sqrt(np.maximum(var, 1e-9))
    RF = [np.fft.rfft2(reg[c]) for c in range(C)]
    out = []
    for T in temps:
        Tz = T - T.mean((1, 2), keepdims=True)
        tn = float(np.sqrt((Tz.astype(np.float64) ** 2).sum()))
        acc = 0.0
        for c in range(C):
            acc = acc + RF[c] * np.conj(np.fft.rfft2(Tz[c], s=reg.shape[1:]))
        cross = np.fft.irfft2(acc, s=reg.shape[1:])[:m, :m]
        out.append(np.where(ok & (tn > 1e-6), cross / (tn * den + 1e-9), 0.0))
    return out


def _peak2(m, box, sub):
    """-> (u, v, score) of the maximum of m (inside box) with the sub-pixel fit sub: par (round 2's per-axis parabola),
    none, par2d (3 x 3 paraboloid, the full Hessian)"""
    if sub == 'par':
        return pe._peak(m, box)
    if box is None:
        i = int(np.argmax(m))
        u, v = divmod(i, m.shape[1])
    else:
        u0, u1, v0, v1 = box
        sub_ = m[u0:u1, v0:v1]
        i = int(np.argmax(sub_))
        u, v = divmod(i, sub_.shape[1])
        u, v = u + u0, v + v0
    sc = float(m[u, v])
    if sub == 'none' or not (0 < u < m.shape[0] - 1 and 0 < v < m.shape[1] - 1):
        return float(u), float(v), sc
    z = m[u - 1 : u + 2, v - 1 : v + 2]
    gu, gv = 0.5 * (z[2, 1] - z[0, 1]), 0.5 * (z[1, 2] - z[1, 0])
    huu, hvv = z[2, 1] - 2 * z[1, 1] + z[0, 1], z[1, 2] - 2 * z[1, 1] + z[1, 0]
    huv = 0.25 * (z[2, 2] - z[2, 0] - z[0, 2] + z[0, 0])
    det = huu * hvv - huv * huv
    if det <= 1e-12 or huu >= 0:
        return float(u), float(v), sc
    du = float(np.clip(-(hvv * gu - huv * gv) / det, -0.5, 0.5))
    dv = float(np.clip(-(-huv * gu + huu * gv) / det, -0.5, 0.5))
    return u + du, v + dv, sc


def _block(a, f):
    """-> a (h, w) window averaged over f x f blocks (h, w multiples of f)"""
    if f == 1:
        return a
    h, w = a.shape
    return a.reshape(h // f, f, w // f, f).mean((1, 3))


def _warp(img, c, pc, a, b, s):
    """-> the s x s template of img (float32 window, `c` the integer window centre in img coordinates, a pixel grid centred on
    the integer point c) sampled at pc + M^-1 (g - pc), M = [[a, -b], [b, a]], g the grid: the old appearance as it looks after
    the similarity about the dot. Bilinear, edges repeated."""
    n = a * a + b * b
    Mi = np.array([[a, b], [-b, a]]) / n
    o = s // 2
    gy, gx = np.mgrid[0:s, 0:s]
    gx = gx + (c[0] - o) - pc[0]
    gy = gy + (c[1] - o) - pc[1]
    sx = pc[0] + Mi[0, 0] * gx + Mi[0, 1] * gy
    sy = pc[1] + Mi[1, 0] * gx + Mi[1, 1] * gy
    return _bilinear(img, sx, sy)


def _bilinear(img, sx, sy):
    """-> img sampled at the float coordinates (sx, sy), edges repeated; img is a 2-D array in full-window coordinates"""
    H, W = img.shape
    x0 = np.floor(sx).astype(int)
    y0 = np.floor(sy).astype(int)
    fx, fy = (sx - x0).astype(np.float32), (sy - y0).astype(np.float32)
    x0c, x1c = np.clip(x0, 0, W - 1), np.clip(x0 + 1, 0, W - 1)
    y0c, y1c = np.clip(y0, 0, H - 1), np.clip(y0 + 1, 0, H - 1)
    return (
        img[y0c, x0c] * (1 - fx) * (1 - fy)
        + img[y0c, x1c] * fx * (1 - fy)
        + img[y1c, x0c] * (1 - fx) * fy
        + img[y1c, x1c] * fx * fy
    )


def sim_fit(ctx, k, k1, p, rad, nmin):
    """-> (p1, a, b, n) the similarity fit of the KLT tracks alive in both frames within rad (full px) of p: x' = xbar' +
    M (x - xbar), M = [[a, -b], [b, a]] (scale clipped 0.9 .. 1.1, rotation 0.3 rad), two trimming passes (residual up to
    max(0.002 w, 2.5 x median)); p1 = the dot through the fit. None when fewer than nmin tracks or the tracks spread
    under 0.4 % of the width (the rotation is then not determined)."""
    x0, y0, x1, y1 = ctx.kx[:, k], ctx.ky[:, k], ctx.kx[:, k1], ctx.ky[:, k1]
    ok = np.isfinite(x0) & np.isfinite(x1)
    ok &= (x0 - p[0]) ** 2 + (y0 - p[1]) ** 2 <= rad * rad
    if ok.sum() < nmin:
        return None
    A = np.stack([x0[ok], y0[ok]], 1)
    B = np.stack([x1[ok], y1[ok]], 1)
    keep = np.ones(len(A), bool)
    for it in range(3):
        Ak, Bk = A[keep], B[keep]
        if len(Ak) < nmin:
            return None
        ma, mb = Ak.mean(0), Bk.mean(0)
        da, db = Ak - ma, Bk - mb
        den = float((da**2).sum())
        if np.sqrt(den / len(Ak)) < 0.004 * ctx.w:
            return None
        a = float((da * db).sum() / den)
        b = float((da[:, 0] * db[:, 1] - da[:, 1] * db[:, 0]).sum() / den)
        sc = np.hypot(a, b)
        rot = np.arctan2(b, a)
        sc = float(np.clip(sc, 0.9, 1.1))
        rot = float(np.clip(rot, -0.3, 0.3))
        a, b = sc * np.cos(rot), sc * np.sin(rot)
        M = np.array([[a, -b], [b, a]])
        res = np.hypot(*(B - (mb + (A - ma) @ M.T)).T)
        lim = max(0.002 * ctx.w, 2.5 * float(np.median(res[keep])))
        keep = res <= lim
    return mb + M @ (np.asarray(p, float) - ma), float(a), float(b), int(keep.sum())


# ---- the tracker -------------------------------------------------------------------------------------------------


class H5:
    """H3 with option groups (see the module header). The default config is H3_r4_b4_n3_s32: every default path calls the
    same numpy code as round 2 (pe._crop, pe._maps, pe._peak) so the carried points are identical.

    One step from the point p in frame k to frame k1: the H2 prediction (pan translation + blend of the local KLT vector
    and the residual history) is the centre of the search; the template cut at p in frame k (`last`) is matched in a window
    of radius R; the seed template is looked for within SEED_NEAR of that result and replaces it when it scores at least
    smin and within SEED_GAP of the primary. The options change the template set (V1), the appearance (V2), the search
    (V3), the prediction (V4), the patch (V5), the map weights and peak fit (V6), a forward-backward check (V7) and a
    disagreement trigger (V8). Returns (point, fb or NaN, score) and keeps st['ratio'] (the old ratio, AUX), st['ratio_far']."""

    def __init__(self, cfg=None):
        self.c = dict(DEFAULT if cfg is None else cfg)
        self.name = cname(self.c)
        self.diag = False  # keep the peak ratios per step (st)

    # -- the template material
    def start(self, ctx, k0, p0):
        c = self.c
        s = c['s']
        pc = p0 / ctx.s2
        ci = (int(round(pc[0])), int(round(pc[1])))
        o = s // 2
        seed = pe._crop(ctx.g2[k0], ci[0] - o - PAD, ci[1] - o - PAD, s + 2 * PAD, s + 2 * PAD)
        st = dict(
            seed=seed,
            seed_frac=pc - np.array(ci),
            W=seed.astype(np.float32).copy() if c['alpha'] > 0 else None,
            W_frac=(pc - np.array(ci)).copy(),
            bank=[],  # (padded window, frac) snapshots, oldest first
            nstep=0,
            last_snap=-(10**9),
            hist=[],
            m2=np.array(p0, float),
            ratio=np.nan,
            ratio_far=np.nan,
        )
        return st

    def aux(self, st):
        return st.get('ratio', np.nan)

    def _feat(self, win, kind):
        return tfm(win, kind)

    def _maps(self, region_pad, temps_pad, s, R):
        """-> NCC maps of the padded region against the padded templates (the blend of grey and the feature when set)"""
        c = self.c
        kind = c['feat']
        if kind == 'grey':
            reg = region_pad[PAD:-PAD, PAD:-PAD]
            return pe._maps(reg, [t[PAD:-PAD, PAD:-PAD] for t in temps_pad], s, R)
        tv = FEAT_TV[kind]
        mf = _mapsc(tfm(region_pad, kind), [tfm(t, kind) for t in temps_pad], s, R, tv)
        if c['beta'] >= 1.0:
            return mf
        mg = pe._maps(region_pad[PAD:-PAD, PAD:-PAD], [t[PAD:-PAD, PAD:-PAD] for t in temps_pad], s, R)
        b = c['beta']
        return [(1.0 - b) * g + b * f for g, f in zip(mg, mf)]

    # -- the prediction
    def predict(self, ctx, st, k, p, dirn):
        """-> (prediction full px, p1k full px (the KLT point), the similarity (a, b) or None). H2 mode b: pan + a blend of the
        local KLT residual and the residual history (p3.h2_predict3 with the Pan Diff translation); with c['sim'] the local
        vector is the dot carried through a similarity fit of the tracks within simrad."""
        c = self.c
        k1 = k + dirn
        if not c['sim']:
            pr = p3.h2_predict3(ctx, st, k, p, dirn, c['rad'] / 100.0, c['hmode'], c['N'], False)[0]
            return pr, None, None
        pan = ctx.step_pt(k, dirn, p, False) - p
        f = sim_fit(ctx, k, k1, p, c['simrad'] / 100.0 * ctx.w, c['simmin'])
        p1k, fb, n = pe.m2_step(ctx, k, p, dirn, c['rad'] / 100.0 * ctx.w)
        ab = None
        if f is not None:
            p1k, a, b, _ = f
            ab = (a, b)
            n = max(n, c['simmin'])
        hist = st['hist']
        prior = np.mean(hist[-c['N'] :], 0) if hist else None
        if n >= pe.MIN_TRACKS:
            loc = (p1k - p) - pan
            if prior is None or c['hmode'] == 'f':
                res = loc
            else:
                wl = n / (n + float(c['hmode'][1:]))
                res = wl * loc + (1.0 - wl) * prior
        else:
            res = prior if prior is not None else np.zeros(2)
        return p + pan + res, p1k, ab

    # -- one step
    def step(self, ctx, st, k, p, dirn):
        c = self.c
        s, o = c['s'], c['s'] // 2
        R = c['R'] if not c['ms'] else c['Rf']
        k1 = k + dirn
        pc = p / ctx.s2
        ci = (int(round(pc[0])), int(round(pc[1])))
        pred_full, p1k, ab = self.predict(ctx, st, k, p, dirn)
        pred = pred_full / ctx.s2
        # the last template (cut at the dot in frame k), optionally warped by the local similarity
        if c['warp'] and ab is not None:
            big = pe._crop(ctx.g2[k], ci[0] - o - PAD - 16, ci[1] - o - PAD - 16, s + 2 * PAD + 32, s + 2 * PAD + 32)
            cc = (o + PAD + 16, o + PAD + 16)  # centre of the window in `big`
            pcw = np.array([cc[0] + (pc[0] - ci[0]), cc[1] + (pc[1] - ci[1])])
            Tl = _warp(big, cc, pcw, ab[0], ab[1], s + 2 * PAD)
        else:
            Tl = pe._crop(ctx.g2[k], ci[0] - o - PAD, ci[1] - o - PAD, s + 2 * PAD, s + 2 * PAD)
        # M2 shadow and the disagreement flag (V8)
        wide = False
        if c['dis'] > 0:
            d = float(np.hypot(*(p - st['m2']))) * 100.0 / ctx.w
            wide = d > c['dis']
        if c['dis'] > 0:
            st['m2'] = pe.m2_step(ctx, k, st['m2'], dirn, 0.04 * ctx.w)[0]
        # the coarse levels (V3): refine the centre of the search
        if c['ms']:
            pred = self._coarse(ctx, st, k, k1, ci, pc, pred, Tl)
        Rs = c['disR'] if wide else R
        q = (int(round(pred[0])), int(round(pred[1])))
        region = pe._crop(
            ctx.g2[k1], q[0] - Rs - o - PAD, q[1] - Rs - o - PAD, s + 2 * Rs + 2 * PAD, s + 2 * Rs + 2 * PAD
        )
        # template set: name -> (padded window, frac)
        fl = pc - np.array(ci)
        T = {'last': (Tl, fl), 'seed': (st['seed'], st['seed_frac'])}
        if st['W'] is not None:
            T['W'] = (st['W'], st['W_frac'])
        names = list(T)
        for i, (wb, fb_) in enumerate(st['bank']):
            T[f'b{i}'] = (wb, fb_)
        use = [c['prim']] + [n for n in c['sec'] if n != c['prim']]
        sec = []
        for n in use[1:]:
            if n == 'bank':
                sec += [f'b{i}' for i in range(len(st['bank']))]
            elif n in T:
                sec.append(n)
        if wide and c['dism'] == 'bank':
            sec = [n for n in names if n != c['prim']] + [f'b{i}' for i in range(len(st['bank']))]
        order = [c['prim']] + sec
        maps = self._maps(region, [T[n][0] for n in order], s, Rs)
        raw0 = maps[0]
        sig = c['prior'] or (Rs / 2.0 if wide else 0.0)
        if sig > 0:
            yy, xx = np.mgrid[-Rs : Rs + 1, -Rs : Rs + 1]
            wgt = np.exp(-((yy - (pred[1] - q[1])) ** 2 + (xx - (pred[0] - q[0])) ** 2) / (2.0 * sig * sig))
            wmaps = [m_ * wgt for m_ in maps]
        else:
            wmaps = maps
        sub = c['sub']
        if wide and c['dism'] == 'bank':
            # best of all templates by the weighted peak, no near-primary rule
            best = None
            for ti, n in enumerate(order):
                ry, rx, _ = _peak2(wmaps[ti], None, sub)
                scr = float(maps[ti][int(round(ry)), int(round(rx))])
                if best is None or scr > best[3]:
                    best = (ti, ry, rx, scr)
            ti, ry, rx, sc = best
            newc = np.array([q[0] - Rs + rx, q[1] - Rs + ry], float)
            if order[ti] == 'last':
                pn = pc + (newc - np.array(ci, float))
            else:
                pn = newc + T[order[ti]][1]
            score = sc
            ry0, rx0 = ry, rx
            m_ = maps[ti]
        else:
            ry, rx, sc = _peak2(wmaps[0], None, sub)
            sc = float(raw0[int(round(ry)), int(round(rx))]) if sig > 0 else sc
            newc = np.array([q[0] - Rs + rx, q[1] - Rs + ry], float)
            if c['prim'] == 'last':
                pn = pc + (newc - np.array(ci, float))
            else:
                pn = newc + T[c['prim']][1]
            score = sc
            bestsc = -1.0
            for ti in range(1, len(order)):
                n = order[ti]
                row, col, sc2 = _peak2(
                    maps[ti],
                    (
                        max(0, int(round(ry - pe.SEED_NEAR))),
                        min(2 * Rs + 1, int(round(ry + pe.SEED_NEAR)) + 1),
                        max(0, int(round(rx - pe.SEED_NEAR))),
                        min(2 * Rs + 1, int(round(rx + pe.SEED_NEAR)) + 1),
                    ),
                    sub,
                )
                if sc2 >= c['smin'] and sc2 >= sc - pe.SEED_GAP and sc2 > bestsc:
                    bestsc = sc2
                    if n == 'last':
                        pn = pc + (np.array([q[0] - Rs + col, q[1] - Rs + row], float) - np.array(ci, float))
                    else:
                        pn = np.array([q[0] - Rs + col, q[1] - Rs + row], float) + T[n][1]
                    score = sc2
            ry0, rx0 = ry, rx
            m_ = maps[0]
        # the peak ratios of the primary (diagnostic and V1 gates)
        need = self.diag or c['rho'] > 0
        if need:
            mm = m_.copy()
            iy, ix = int(round(ry0)), int(round(rx0))
            for key, ex in (('ratio', RATIO_EXCL), ('ratio_far', RATIO_EXCL_FAR)):
                m2 = mm.copy()
                m2[max(0, iy - ex) : iy + ex + 1, max(0, ix - ex) : ix + ex + 1] = -1.0
                st[key] = float(mm[iy, ix]) / max(float(m2.max()), 0.01)
        else:
            st['ratio'] = np.nan
        # the forward-backward self check (V7)
        fbv = np.nan
        if c['fbr'] > 0:
            cn = (int(round(pn[0])), int(round(pn[1])))
            Tb = pe._crop(ctx.g2[k1], cn[0] - o, cn[1] - o, s, s)
            predb = pn - (pred - pc)
            qb = (int(round(predb[0])), int(round(predb[1])))
            Rb = pe.BACK_R
            regb = pe._crop(ctx.g2[k], qb[0] - Rb - o, qb[1] - Rb - o, s + 2 * Rb, s + 2 * Rb)
            rr, cc, _ = pe._peak(pe._maps(regb, [Tb], s, Rb)[0])
            pb = np.array([qb[0] - Rb + cc, qb[1] - Rb + rr], float) + (pn - np.array(cn, float))
            fbv = float(np.hypot(*(pb - pc)))
            if fbv > c['fbr']:
                if c['fbm'] == 'klt' and p1k is not None:
                    pn = p1k / ctx.s2
                elif c['fbm'] == 'klt':
                    pn = pe.m2_step(ctx, k, p, dirn, c['rad'] / 100.0 * ctx.w)[0] / ctx.s2
                else:
                    pn = pred.copy()
        # the template bank (V1): update on a confident frame
        st['nstep'] += 1
        if c['alpha'] > 0 or c['nbank'] > 0:
            ratio = st['ratio_far'] if c['rkind'] == 'far' else st['ratio']
            conf = score >= c['tau'] and (c['rho'] <= 0 or ratio >= c['rho'])
            if conf:
                cn = (int(round(pn[0])), int(round(pn[1])))
                nw = pe._crop(ctx.g2[k1], cn[0] - o - PAD, cn[1] - o - PAD, s + 2 * PAD, s + 2 * PAD)
                nf = pn - np.array(cn, float)
                if c['alpha'] > 0:
                    a = c['alpha']
                    st['W'] = ((1.0 - a) * st['W'] + a * nw).astype(np.float32)
                    st['W_frac'] = (1.0 - a) * st['W_frac'] + a * nf
                if c['nbank'] > 0 and st['nstep'] - st['last_snap'] >= c['every']:
                    st['bank'].append((nw, nf))
                    st['bank'] = st['bank'][-c['nbank'] :]
                    st['last_snap'] = st['nstep']
        if wide and c['disreset'] and score >= 0.8:
            st['m2'] = pn * ctx.s2
        st['hist'].append((pn * ctx.s2 - p) - (ctx.step_pt(k, dirn, p, False) - p))
        return pn * ctx.s2, fbv * ctx.s2 if np.isfinite(fbv) else np.nan, score

    # -- V3
    def _coarse(self, ctx, st, k, k1, ci, pc, pred, Tl):
        """-> the refined centre of the fine search (1/2 px): NCC at the coarse levels c['ms'] ((factor, radius at the level),
        coarse first) on block-averaged greys, each level searching around the previous result; the first level weights the
        map by a Gaussian of c['msprior'] around the prediction"""
        c = self.c
        s, o = c['s'], c['s'] // 2
        centre = pred.copy()
        for li, (f, Rl) in enumerate(c['ms']):
            sl = s // f
            Rh = Rl * f
            q = (int(round(centre[0])), int(round(centre[1])))
            region = pe._crop(ctx.g2[k1], q[0] - Rh - o, q[1] - Rh - o, s + 2 * Rh, s + 2 * Rh)
            reg = _block(region, f)
            temps = [_block(Tl[PAD:-PAD, PAD:-PAD], f)]
            if c['msseed']:
                temps.append(_block(st['seed'][PAD:-PAD, PAD:-PAD], f))
            maps = pe._maps(reg, temps, sl, Rl)
            if li == 0 and c['msprior'] > 0:
                yy, xx = np.mgrid[-Rl : Rl + 1, -Rl : Rl + 1]
                dy = yy * f - (pred[1] - q[1])
                dx = xx * f - (pred[0] - q[0])
                wgt = np.exp(-(dx * dx + dy * dy) / (2.0 * c['msprior'] ** 2))
                wm = [m_ * wgt for m_ in maps]
            else:
                wm = maps
            pk = [pe._peak(m_) for m_ in wm]
            j = int(np.argmax([pk_[2] for pk_ in pk]))
            ry, rx, _ = pk[j]
            newc = np.array([q[0] - Rh + f * rx, q[1] - Rh + f * ry], float)
            if j == 0:
                centre = pc + (newc - np.array(ci, float))
            else:
                centre = newc + st['seed_frac']
        return centre


def build5(name, cfgs):
    """-> a tracker of the config named name in the dict cfgs {name: config}"""
    return H5(cfgs[name])


def carry5(ctx, trk, k0, p0, dirn=1, diag=False):
    """-> (P (m, 2), FB (m,), SC (m,), AUX (m,), AUX2 (m,), ms per step) of tracker trk seeded at frame k0 with p0, forward to the
    end of the burst (never reseeded)"""
    nsteps = (ctx.n - 1 - k0) if dirn > 0 else k0
    P = np.full((nsteps + 1, 2), np.nan)
    FB, SC, AUX, AUX2 = (np.full(nsteps + 1, np.nan) for _ in range(4))
    P[0] = p0
    trk.diag = diag
    st = trk.start(ctx, k0, p0)
    p = np.array(p0, float)
    t0 = time.perf_counter()
    for j in range(nsteps):
        p, fb, sc = trk.step(ctx, st, k0 + dirn * j, p, dirn)
        P[j + 1], FB[j + 1], SC[j + 1], AUX[j + 1], AUX2[j + 1] = p, fb, sc, st['ratio'], st.get('ratio_far', np.nan)
    dt = (time.perf_counter() - t0) * 1000.0 / max(nsteps, 1)
    return P, FB, SC, AUX, AUX2, dt


# ---- the config families ---------------------------------------------------------------------------------------
# One family per variant. Every family holds the default config (H3 itself), so a leave-one-burst-out pick can choose "no
# change". Grids are small (the brief: at most about 50 per variant) to limit the selection optimism of 8 bursts.


def fam_v1(rho_far):
    """V1 template policy. rho_far: the peak-ratio threshold (far ratio) tried; the old-ratio gate is added to show why
    round 3's ratio gate never fired"""
    F = [mk()]
    for al in (0.1, 0.3, 1.0):  # W as an extra secondary
        for ta in (0.7, 0.85):
            for rh in (0.0, 1.15, rho_far):
                F.append(mk(alpha=al, tau=ta, rho=rh, sec=('seed', 'W')))
    for al in (0.1, 0.3):  # W as the primary, the last template and the seed as secondaries
        for ta in (0.7, 0.85):
            for rh in (0.0, 1.15, rho_far):
                F.append(mk(prim='W', sec=('seed', 'last'), alpha=al, tau=ta, rho=rh))
    for rh in (1.02, 1.05):  # the round 3 ratio (old) as the gate
        F.append(mk(alpha=0.3, tau=0.7, rho=rh, rkind='old', sec=('seed', 'W')))
    for nb in (2, 4):  # snapshot bank
        for ev in (5, 10):
            for ta in (0.7, 0.85):
                F.append(mk(nbank=nb, every=ev, tau=ta, sec=('seed', 'bank')))
    for ta in (0.7, 0.85):
        F.append(mk(alpha=0.3, nbank=3, every=5, tau=ta, sec=('seed', 'W', 'bank')))
    return F


def fam_v2():
    """V2 appearance"""
    F = [mk()]
    for ft in ('mag', 'vec', 'ori', 'cen'):
        for be in (1.0, 0.5):
            for sm in (0.6, 0.4):
                F.append(mk(feat=ft, beta=be, smin=sm))
    for be in (0.3, 0.7):
        F.append(mk(feat='vec', beta=be))
    return F


def fam_v3():
    """V3 coarse-to-fine search"""
    F = [mk()]
    for rc in (16, 24, 32):  # radius at 1/8: 64, 96, 128 (1/2 px)
        for pr in (0.0, 24.0, 48.0):
            for sd in (0, 1):
                F.append(mk(ms=((4, rc), (2, 4)), Rf=8, msprior=pr, msseed=sd))
    for rc in (16, 24, 32):
        F.append(mk(ms=((4, rc),), Rf=8, msprior=24.0))
    for R_ in (64, 96):  # direct wide search (no pyramid), for the cost and the false-peak comparison
        for pr in (0.0, 24.0):
            F.append(mk(R=R_, prior=pr))
    return F


def fam_v4():
    """V4 local similarity"""
    F = [mk()]
    for sr in (4, 8, 12):
        for sm in (4, 8):
            for wp in (0, 1):
                F.append(mk(sim=1, simrad=sr, simmin=sm, warp=wp))
    return F


def fam_v5():
    """V5 patch size"""
    F = [mk()]
    for s_ in (64, 96, 160, 192, 256):
        F.append(mk(s=s_))
    for s_ in (96, 192):
        F.append(mk(s=s_, R=48))
    return F


def fam_v6():
    """V6 motion prior on the NCC map and sub-pixel peak"""
    F = [mk()]
    for sg in (8, 12, 16, 24, 32, 48):
        F.append(mk(prior=float(sg)))
    for sb in ('none', 'par2d'):
        F.append(mk(sub=sb))
    for sg in (16, 32):
        F.append(mk(prior=float(sg), sub='par2d'))
    return F


def fam_v7():
    """V7 forward-backward self check"""
    F = [mk()]
    for fr in (2.0, 4.0, 8.0, 16.0):
        for fm in ('pred', 'klt'):
            F.append(mk(fbr=fr, fbm=fm))
    return F


COMBO_EXTRA = [  # the options that did not hurt on their own (round 5 single-variant results), tried on top of a small patch
    {},
    dict(sim=1, simmin=8, simrad=4, warp=1),  # V4
    dict(dis=3.0, disR=96, disreset=1),  # V8
    dict(dis=5.0, disR=96, disreset=1),  # V8
    dict(alpha=0.3, sec=('seed', 'W'), tau=0.85),  # V1
    dict(feat='ori', beta=0.5),  # V2
    dict(sim=1, simmin=8, simrad=4, warp=1, dis=3.0, disR=96, disreset=1),  # V4 + V8
    dict(sim=1, simmin=8, simrad=4, warp=1, alpha=0.3, sec=('seed', 'W'), tau=0.85),  # V4 + V1
]


def fam_c():
    """C: combination grid. Patch size 64..112 with the extras above (plus H3 and two search radii of s=96)"""
    F = [mk()]
    for s_ in (64, 80, 96, 112):
        for ex in COMBO_EXTRA:
            F.append(mk(s=s_, **ex))
    for r_ in (24, 40):
        F.append(mk(s=96, R=r_))
    return F


def fam_v8():
    """V8 disagreement trigger"""
    F = [mk()]
    for d in (1.0, 2.0, 3.0, 5.0):
        for dr in (64, 96):
            for dm in ('wide', 'bank'):
                for rs in (0, 1):
                    F.append(mk(dis=d, disR=dr, dism=dm, disreset=rs))
    return F


def families(a):
    """-> {family: [config, ...]} (V1 needs the far-ratio threshold from the ratio stage)"""
    thr = 1.15
    pth = os.path.join(a.out, 'ratio_stats.json')
    if os.path.exists(pth):
        thr = json.load(open(pth))['rho_far_median']
    return {
        'V1': fam_v1(round(thr, 2)),
        'V2': fam_v2(),
        'V3': fam_v3(),
        'V4': fam_v4(),
        'V5': fam_v5(),
        'V6': fam_v6(),
        'V7': fam_v7(),
        'V8': fam_v8(),
        'C': fam_c(),
    }


# ---- the runs ----------------------------------------------------------------------------------------------------


def run_burst5(args):
    """-> {(burst, target): {name: (P, FB, SC, AUX, AUX2, ms per step)}} of the configs on the round 3 long-run seeds of a
    burst (every target seeded at its first visible truth row, forward, never reseeded)"""
    root, root3, labels, burst, cfgs, diag = args
    ctx = p3.Ctx3(root, root3, burst)
    tgs = p3.load_targets(labels, {burst: ctx.n})
    out = {}
    for (b, t), tg in tgs.items():
        if b != burst:
            continue
        k0 = int(tg.f[tg.vis][0])
        p0 = tg.c[tg.at(k0)].copy()
        out[(b, t)] = {n: carry5(ctx, H5(c), k0, p0, 1, diag) for n, c in cfgs}
    return out


def pool_run(a, cfgs, diag=False, bursts=None):
    """-> {(burst, target): {name: result}} merged over the bursts, one process per burst (at most --jobs)"""
    from multiprocessing import Pool

    ns = p3.burst_frames(a.root)
    bs = bursts or sorted(ns)
    items = [(n, c) for n, c in cfgs.items()]
    with Pool(min(len(bs), a.jobs)) as pool:
        res = pool.map(run_burst5, [(a.root, a.root3, a.labels, b, items, diag) for b in bs], chunksize=1)
    merged = {}
    for r in res:
        merged.update(r)
    return merged


def cfg_dict(fams):
    """-> {name: config} over all the families (the default appears once)"""
    out = {}
    for F in fams.values():
        for c in F:
            out[cname(c)] = c
    return out


def check(a):
    """the default config of H5 against round 3's H3_r4_b4_n3_s32 on every run: the maximum point difference (full px)"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    t0 = time.perf_counter()
    res = pool_run(a, {cname(mk()): mk()})
    worst = 0.0
    for rec in recs:
        key = (rec['burst'], rec['target'])
        P5 = res[key][cname(mk())][0]
        P3 = rec['m'][BASE][0]
        assert P5.shape == P3.shape, (key, P5.shape, P3.shape)
        d = np.nanmax(np.abs(P5 - P3)) if np.isfinite(P3).any() else 0.0
        same_nan = np.array_equal(np.isfinite(P5), np.isfinite(P3))
        worst = max(worst, d)
        print(f'{key[0]:22s} t{key[1]} frames {len(P5):3d} max |dP| {d:.3e} nan pattern equal {same_nan}')
    print(f'worst {worst:.3e} full px over {len(recs)} runs, {time.perf_counter() - t0:.0f} s')


def ratio_stage(a):
    """peak-ratio diagnostic on the H3 long runs: the round 3 (old, exclusion +-4 half px) and the far (+-16 half px) ratio
    against the visible-row error; AUC to separate good (<1 % width) rows from bad (>= 3 %), distribution, and the far-ratio
    median of the good rows (the V1 gate threshold) -> OUT/ratio_stats.json"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    res = pool_run(a, {cname(mk()): mk()}, diag=True)
    old, far, err, bs, sc = [], [], [], [], []
    for rec in recs:
        P, FB, SC, A1, A2, _ = res[(rec['burst'], rec['target'])][cname(mk())]
        e = p3.err_of(rec, P)
        sel = np.where(rec['lab'] & rec['vis'])[0]
        sel = sel[sel >= 1]
        old += list(A1[sel])
        far += list(A2[sel])
        sc += list(SC[sel])
        err += list(e[sel])
        bs += [rec['burst']] * len(sel)
    old, far, err, sc, bs = map(np.array, (old, far, err, sc, bs))
    ok = np.isfinite(old) & np.isfinite(far)
    good, bad = (err < 1.0) & ok, (err >= 3.0) & ok
    use = good | bad
    L = [f'rows {int(ok.sum())}: good (<1 %) {int(good.sum())}, bad (>=3 %) {int(bad.sum())}']
    for nm, v in (('ratio old (excl 4)', old), ('ratio far (excl 16)', far), ('NCC score', sc)):
        au = p2.boot_auc(v[use], good[use], bs[use])
        L.append(
            f'  {nm:20s} AUC good vs bad {au[0]:.3f} [{au[1]:.3f}, {au[2]:.3f}]  median good {np.median(v[good]):.3f}'
            f' bad {np.median(v[bad]):.3f}  share < 1.02: {100 * (v < 1.02).mean():.1f} %  share < 1.05: {100 * (v < 1.05).mean():.1f} %'
        )
    L.append(
        f'  old ratio quantiles 5/25/50/75/95: {np.round(np.percentile(old[ok], [5, 25, 50, 75, 95]), 3).tolist()}'
    )
    L.append(
        f'  far ratio quantiles 5/25/50/75/95: {np.round(np.percentile(far[ok], [5, 25, 50, 75, 95]), 3).tolist()}'
    )
    print('\n'.join(L))
    with open(os.path.join(a.out, 'ratio_stats.json'), 'w') as f:
        json.dump(dict(rho_far_median=float(np.median(far[good])), rho_old_median=float(np.median(old[good]))), f)
    with open(os.path.join(a.out, 'ratio.txt'), 'w') as f:
        f.write('\n'.join(L) + '\n')


def run_stage(a):
    """run the families (--fam V1,V2 ... or all) -> OUT/res_<family>.pkl {(burst, target): {config name: result}}"""
    fams = families(a)
    sel = a.fam.split(',') if a.fam else sorted(fams)
    for fn in sel:
        t0 = time.perf_counter()
        cfgs = cfg_dict({fn: fams[fn]})
        res = pool_run(a, cfgs)
        with open(os.path.join(a.out, f'res_{fn}.pkl'), 'wb') as f:
            pickle.dump(res, f)
        print(f'{fn}: {len(cfgs)} configs, {len(res)} runs, {time.perf_counter() - t0:.0f} s', flush=True)


def load_all(a, extra=()):
    """-> (recs with every variant result merged into rec['m'], {family: [config names]}, {name: config}) from
    results3.pkl and the res_*.pkl files (plus the stems in extra)"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    fams = families(a)
    names, cfgs = {}, {}
    for fn in list(fams) + list(extra):
        pth = os.path.join(a.out, f'res_{fn}.pkl')
        if not os.path.exists(pth):
            continue
        with open(pth, 'rb') as f:
            res = pickle.load(f)
        for rec in recs:
            rec['m'].update(res[(rec['burst'], rec['target'])])
        names[fn] = sorted(res[next(iter(res))])
        if fn in fams:
            cfgs.update(cfg_dict({fn: fams[fn]}))
    return recs, names, cfgs


def rec_block(R, labels, X, base):
    """recovery after occlusion (as point_eval3.recovery_block) paired against column base"""
    bs, dl = p3.episodes(R, X)
    if len(dl) == 0:
        return ['recovery: no episodes']
    rec = (dl <= p3.REC_WITHIN).astype(float)
    nev = (~np.isfinite(dl)).astype(float)
    est, bb = p2.boot(rec, bs, dict(r=lambda X: X.mean(0)))
    est2, bb2 = p2.boot(nev, bs, dict(r=lambda X: X.mean(0)))
    jb = labels.index(base)
    L = [
        f'recovery after occlusion: {len(dl)} episodes in {len(np.unique(bs))} bursts; recovered = back within {p3.LOST_AT:g} % of '
        f'the width on a visible row at most {p3.REC_WITHIN} frames after the first visible row'
    ]
    for j, nm in enumerate(labels):
        row = (
            f'  {nm:9s} recovered {p2.f_ci(est["r"], bb["r"], j, scale=100)} % median delay {np.median(dl[:, j]):.1f}'
            f' never {p2.f_ci(est2["r"], bb2["r"], j, scale=100)} %'
        )
        if j != jb:
            row += f' | d {p2.f_pair(est["r"], bb["r"], j, jb, scale=100)} {p3.signs(-dl, bs, j, jb, -p3.REC_WITHIN - 0.5)}'
        L.append(row)
    return L


def tol_block(R, labels, X, base):
    """hit within BOX_TOL x box diagonal (as point_eval3.box_block) paired against column base"""
    m = R.vis & np.isfinite(R.tol)
    if not m.any():
        return []
    Z = X[m] / R.tol[m][:, None]
    est, bs = p2.boot(Z, R.burst[m], dict(h=p2.hit(1.0)))
    jb = labels.index(base)
    L = [f'hit within {p3.BOX_TOL:g} x box diagonal (rows {int(m.sum())}; bursts {sorted(set(R.burst[m]))})']
    for j, nm in enumerate(labels):
        row = f'  {nm:9s} {p2.f_ci(est["h"], bs["h"], j, scale=100)} %'
        if j != jb:
            row += f' | d {p2.f_pair(est["h"], bs["h"], j, jb, scale=100)} {p3.signs(Z, R.burst[m], j, jb, 1.0)}'
        L.append(row)
    return L


def gain(R, X, ja, jb, mask):
    """-> (d hit@3 in points, lo, hi) of column ja minus jb over the rows in mask, burst bootstrap"""
    est, bs = p2.boot(X[mask][:, [ja, jb]], R.burst[mask], dict(h=p2.hit(3.0)))
    d = bs['h'][:, 0] - bs['h'][:, 1]
    lo, hi = np.percentile(d, [2.5, 97.5])
    return 100 * (est['h'][0] - est['h'][1]), 100 * lo, 100 * hi


def variant_cols(R, fams, base=BASE):
    """-> (labels, X held-out, XI in-sample, picks {family: (lobo, in-sample)}): H3 fixed, then per family the LOBO pick
    (V#[L]) and the in-sample pick (V#[i])"""
    labels, X, XI, picks = ['H3'], [R.col(base)], [R.col(base)], {}
    for fn, nm in fams.items():
        lobo, ins = p3.choose3(R, nm, R.vis)
        picks[fn] = (lobo, ins)
        labels += [fn + '[L]', fn + '[i]']
        X += [p3.lobo_col(R, lobo), R.col(ins)]
        XI += [R.col(ins), R.col(ins)]
    return labels, np.stack(X, 1), np.stack(XI, 1), picks


def report_stage(a):
    """the long-run tables of every variant against H3 -> OUT/report5.txt"""
    recs, fams, cfgs = load_all(a)
    ns = p3.burst_frames(a.root)
    tgs = p3.load_targets(a.labels, ns)
    diag = p3.box_diag(tgs)
    names = [BASE] + sorted({n for v in fams.values() for n in v if n != BASE})
    R = p3.Rows(recs, names, diag)
    L = [
        'H3 refinement report (round 5). Truth: the user labels (src user + prop_ok). Baseline H3 = '
        f'{BASE}. [L] = leave-one-burst-out pick of the family, [i] = in-sample pick.'
    ]
    L += p3.count_block(a, R, recs, tgs)
    L.append(
        'configs searched per family: '
        + ', '.join(f'{fn} {len(v)}' for fn, v in fams.items())
        + f' (total {len(names)} unique)'
    )
    labels, X, XI, picks = variant_cols(R, fams)
    L.append('')
    L += p3.table_block(
        'LONG RUN, held-out picks, headline rows (src user + prop_ok, visible)', R, labels, X, R.vis, 'H3'
    )
    L.append('')
    L += p3.table_block('LONG RUN, in-sample picks', R, labels, XI, R.vis, 'H3', ' (optimistic)')
    L.append('')
    L += p3.table_block('LONG RUN, held-out picks, src=user only', R, labels, X, R.vis & (R.src == 'user'), 'H3')
    L.append('')
    L += p3.survival_block(R, labels, X)
    L.append('')
    L += rec_block(R, labels, X, 'H3')
    L.append('')
    L += tol_block(R, labels, X, 'H3')
    L.append('')
    L.append('DECISION: LOBO paired hit@3 gain over H3, 95 % burst CI (clear of 0 = replaces H3)')
    gains = {}
    for fn in fams:
        j = labels.index(fn + '[L]')
        g = gain(R, X, j, 0, R.vis)
        gains[fn] = g
        L.append(f'  {fn}: {g[0]:+.1f} [{g[1]:+.1f}, {g[2]:+.1f}] -> {"CLEAR" if g[1] > 0 else "not clear"}')
    best = max(gains, key=lambda k: gains[k][0])
    L.append(f'best by LOBO gain: {best}')
    L.append('')
    L.append('PER BURST hit@3 % (rows) held-out: H3 and the families')
    for b in R.bursts:
        m = (R.burst == b) & R.vis
        L.append(
            f'  {b:22s} n {int(m.sum()):4d} '
            + ' '.join(
                f'{lb} {100 * (X[m][:, j] < 3).mean():5.1f}'
                for j, lb in enumerate(labels)
                if lb.endswith('[L]') or lb == 'H3'
            )
        )
    L.append('')
    L.append('LOBO picks (held-out burst: config); in-sample pick last')
    for fn, (lobo, ins) in picks.items():
        L.append(f'  {fn}: ' + ', '.join(f'{b.split("-")[0]}: {c}' for b, c in lobo.items()) + f' | in-sample {ins}')
    L.append('')
    L.append('EVERY CONFIG (headline rows, in-sample): hit@1 % / hit@3 % / median % width / d hit@3 vs H3 [CI]')
    j0 = R.ix[BASE]
    for fn, nm in fams.items():
        L.append(f' {fn}')
        for n in nm:
            e = R.col(n)[R.vis]
            g = gain(R, R.E, R.ix[n], j0, R.vis) if n != BASE else (0.0, 0.0, 0.0)
            L.append(
                f'  {n:60s} {100 * (e < 1).mean():5.1f} {100 * (e < 3).mean():5.1f} {np.median(e):6.2f}  {g[0]:+5.1f} [{g[1]:+5.1f}, {g[2]:+5.1f}]'
            )
    txt = '\n'.join(L) + '\n'
    with open(os.path.join(a.out, 'report5.txt'), 'w') as f:
        f.write(txt)
    print(txt)


TIME_CFGS = [  # (label, config): H3 and the most useful option of every variant
    ('H3 (s128 r32)', mk()),
    ('V5 s=96', mk(s=96)),
    ('V5 s=64', mk(s=64)),
    ('V1 W secondary', mk(alpha=0.3, sec=('seed', 'W'), tau=0.85)),
    ('V1 bank 4', mk(nbank=4, every=5, sec=('seed', 'bank'))),
    ('V2 grey+ori', mk(feat='ori', beta=0.5)),
    ('V2 grey+vec', mk(feat='vec', beta=0.5)),
    ('V2 grey+census', mk(feat='cen', beta=0.5)),
    ('V3 coarse-to-fine 1/8,1/4,1/2', mk(ms=((4, 24), (2, 4)), Rf=8, msprior=24.0)),
    ('V3 direct R=96', mk(R=96)),
    ('V4 similarity + warp', mk(sim=1, simmin=8, simrad=4, warp=1)),
    ('V6 prior 32 + par2d', mk(prior=32.0, sub='par2d')),
    ('V7 forward-backward', mk(fbr=8.0)),
    ('V8 disagreement wide', mk(dis=3.0, disR=96, disreset=1)),
    ('C s=96 + sim + warp', mk(s=96, sim=1, simmin=8, simrad=4, warp=1)),
]


def timing_stage(a):
    """per-step cost (ms, numpy, KLT excluded: its tracks are cached) of the option configs, one process, three bursts,
    median over the runs of the per-run ms per step, best of three repeats; the load average is printed"""
    ns = p3.burst_frames(a.root)
    L = [f'load average at start {os.getloadavg()}']
    ctxs = {b: p3.Ctx3(a.root, a.root3, b) for b in ('crow-ground-0930', 'soccer-0613', 'reeds-two-birds-0705')}
    tg = {b: p3.load_targets(a.labels, {b: ns[b]}) for b in ctxs}
    H = [(lab, c) for lab, c in TIME_CFGS]
    L.append(
        'config, median over runs of the ms per step (best of three repeats; the 1/2 grey frames and KLT tracks come from the cache)'
    )
    for lab, c in H:
        best = []
        for rep in range(3):
            v = []
            for b, ctx in ctxs.items():
                for (bb, t), g in tg[b].items():
                    if bb != b:
                        continue
                    k0 = int(g.f[g.vis][0])
                    v.append(carry5(ctx, H5(c), k0, g.c[g.at(k0)].copy(), 1, False)[5])
            best.append(float(np.median(v)))
        L.append(f'  {lab:34s} {min(best):6.2f} ms  (repeats {", ".join(f"{x:.2f}" for x in best)})')
    L.append(f'load average at end {os.getloadavg()}')
    txt = '\n'.join(L) + '\n'
    with open(os.path.join(a.out, 'timing5.txt'), 'w') as f:
        f.write(txt)
    print(txt)


STRIP_JOBS5 = (('tern-flight-0807', 2), ('wagtail-flight-0503', 2), ('soccer-0613', 2), ('reeds-two-birds-0705', 2))
STRIP_BEST = {'s=96': mk(s=96), 's=64': mk(s=64)}  # the best candidates (labels for the strips)


def strips_stage(a):
    """one PNG per STRIP_JOBS5 entry in OUT/strips5: the one-click long run of the target, every 3rd frame, a crop around the
    user's item (green circle = the user's label, dark green = prop_ok). H3 blue, patch 96 (the best candidate) red, patch 64
    orange (box targets: boxes at the seed size)"""
    from PIL import Image, ImageDraw

    recs, _, _ = load_all(a)
    os.makedirs(os.path.join(a.out, 'strips5'), exist_ok=True)
    meth = [(BASE, 'H3', (90, 120, 255))] + [
        (cname(c), 'H3 ' + lab, col) for (lab, c), col in zip(STRIP_BEST.items(), ((255, 60, 60), (255, 150, 0)))
    ]
    for b, t in STRIP_JOBS5:
        cand = [r for r in recs if r['burst'] == b and r['target'] == t]
        if not cand:
            print('no run', b, t)
            continue
        r = cand[0]
        ctx = p3.Ctx3(a.root, a.root3, b)
        tb0 = r['truthbox'][0]
        size0 = (tb0[2] - tb0[0], tb0[3] - tb0[1]) if r['kind'] == 'box' and np.isfinite(tb0[0]) else None
        box = size0 is not None
        cells, last = [], np.array([np.nan, np.nan])
        for j in range(0, len(r['frames']), p3.STRIP_STEP):
            k = int(r['frames'][j])
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                last = tru
            if not np.isfinite(last[0]):
                continue
            half = (0.85 * max(size0) if box else 0.02 * ctx.w * 2.2) / ctx.s2
            ci, cj = int(round(last[0] / ctx.s2)), int(round(last[1] / ctx.s2))
            hh = int(max(32, half))
            img = pe._crop(ctx.g2[k], ci - hh, cj - hh, 2 * hh, 2 * hh)
            sc = p3.STRIP_PX / (2 * hh)
            im = (
                Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
                .convert('RGB')
                .resize((p3.STRIP_PX, p3.STRIP_PX), Image.BILINEAR)
            )
            d = ImageDraw.Draw(im)

            def xy(p):
                return ((p[0] / ctx.s2 - (ci - hh)) * sc, (p[1] / ctx.s2 - (cj - hh)) * sc)

            def mark(p, col):
                x, y = xy(p)
                if box:
                    d.rectangle(
                        [
                            *xy((p[0] - size0[0] / 2, p[1] - size0[1] / 2)),
                            *xy((p[0] + size0[0] / 2, p[1] + size0[1] / 2)),
                        ],
                        outline=col,
                        width=2,
                    )
                else:
                    d.line([(x - 7, y), (x + 7, y)], fill=col, width=2)
                    d.line([(x, y - 7), (x, y + 7)], fill=col, width=2)

            for nm, _, col in meth:
                p = r['m'][nm][0][j]
                if np.isfinite(p[0]):
                    mark(p, col)
            if np.isfinite(tru[0]):
                gc = (0, 255, 0) if r['src'][j] == 'user' else (0, 130, 0)
                if box:
                    tb = r['truthbox'][j]
                    d.rectangle([*xy(tb[:2]), *xy(tb[2:])], outline=gc, width=3)
                else:
                    x, y = xy(tru)
                    d.ellipse([x - 10, y - 10, x + 10, y + 10], outline=gc, width=3)
            d.text(
                (4, 4),
                f'f{k} {"vis" if r["vis"][j] else ("occl" if r["lab"][j] else "-")} {r["src"][j]}',
                fill=(255, 255, 255),
            )
            cells.append(im)
        per_row = 5
        rows = [cells[i : i + per_row] for i in range(0, len(cells), per_row)]
        sheet = Image.new('RGB', (p3.STRIP_PX * per_row, p3.STRIP_PX * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for cj_, im in enumerate(row):
                sheet.paste(im, (cj_ * p3.STRIP_PX, 18 + ri * p3.STRIP_PX))
        d = ImageDraw.Draw(sheet)
        d.text((4, 3), f'{b} t{t} ({"box" if box else "dot"}) green = user item;', fill=(0, 255, 0))
        x = 330
        for _, lab, col in meth:
            d.text((x, 3), lab, fill=col)
            x += 7 * len(lab) + 12
        out = os.path.join(a.out, 'strips5', f'{b}-t{t}.png')
        sheet.save(out)
        print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=['check', 'ratio', 'run', 'report', 'timing', 'strips'])
    ap.add_argument('--labels', required=True, help='scratch snapshot of points.csv')
    ap.add_argument('--root', required=True, help='round 1 / 2 scratch folder with cache/ (read only)')
    ap.add_argument('--root3', required=True, help='round 3 scratch folder: results3.pkl, cache3 (read only)')
    ap.add_argument('--out', required=True, help='round 5 scratch folder')
    ap.add_argument('--fam', default='', help='comma list of families (run) or a result file stem (report)')
    ap.add_argument('--jobs', type=int, default=8, help='processes (at most 8)')
    a = ap.parse_args()
    assert a.jobs <= 8
    os.makedirs(a.out, exist_ok=True)
    STAGES[a.stage](a)


STAGES = {
    'check': check,
    'ratio': ratio_stage,
    'run': run_stage,
    'report': report_stage,
    'timing': timing_stage,
    'strips': strips_stage,
}

if __name__ == '__main__':
    main()
