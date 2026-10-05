# SPDX-License-Identifier: GPL-3.0-or-later
"""Point and box carry spike, round 4: grid motion segmentation (RESEARCH, THROWAWAY; not imported by the runtime).
Protocol, tables and caveats: notes/2026-10-05-point-track-spike4.md. Rounds 1 to 3: point_eval.py, point_eval2.py,
point_eval3.py (this file reuses all three and changes no default of them; the round 3 results pickle is read only).

The user's words: "I'm not gonna have many clicks between images in the real bursts ... how hard is it to set a grid of
pixels on the image and check which ones move uniformly and which ones do not?". Method G, one click per target:
  1. a dense grid of KLT tracks (sharplib sharp_klt_* with a small `cell`, forward-backward checked by the library),
  2. per step k -> k + 1 the background is a RANSAC affine fitted in numpy; the residual of a point is its motion minus
     the background prediction; "moving" = residual above max(K x sigma of the inlier residuals, a floor),
  3. the moving points are grouped (connected components over position + residual-motion similarity edges, numpy),
  4. the user's dot is attached to the group nearest to it at the seed (none near: it is a background target), the group
     identity is kept over steps by track id overlap, a vanished group is coasted with its last residual velocity for
     N frames and then re-attached to the nearest moving group (G-reacq); the dot moves by a fit of its group's points
     (whole group, or weighted by the distance to the dot; translation or similarity),
  5. G+H3: the patch search of H3 (NCC on the 1/2 grey, patch 128, radius 32) centred on G's prediction,
  6. boxes: the group's fit moves the box centre (and scales it, S models); the group's bounding box is a free subject box.

Stages (python analysis-scripts/track/point_eval4.py STAGE --labels CSV --root R2 --root3 R3 --out OUT): dense (KLT grid
tracks, cache4), seg (background + moving mask + groups per step, cache4), run (all G configs on the round 3 long-run
rows, results4.pkl), report (tables -> report4.txt), timing, images. R2 = round 1/2 scratch folder, R3 = round 3 scratch
folder (read only: klt_aff.npz, results3.pkl). Environment: MAGPIE_SHARPLIB. Raws and the labels are read only.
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

DENS = (
    16,
    8,
)  # KLT grid cell side, 1/4 grey px (the library's bucket: one track per bucket); the minimum it allows is 8
KS = (3.0, 6.0)  # moving threshold = max(K x sigma of the inlier residuals, FLOOR)
FLOOR = 0.0003  # floor of the moving threshold, share of the image width (about 0.6 px of the 1/4 grey)
T0 = 0.0006  # RANSAC inlier threshold, share of the image width
NA, NT = 200, 100  # RANSAC hypotheses: affine (3 points) and translation (1 point)
DET_MIN = 1.0e4  # affine sample: least |det| of [x y 1] over the three points (px^2), skips near-collinear samples
MIN_PTS = 10  # background fit: points needed, else the round 3 affine of the step is used and nothing is called moving
LINK = 2.2  # group edge: positions closer than this many grid cells (as the library's blob link)
VREL = 0.35  # group edge: residual vectors closer than max(threshold, VREL x the larger residual)
MING = 3  # a group has at least this many points, smaller components are noise
MINOV = 2  # identity: a group at the next step with at least this many members of the old one is the same group
RE_R = 0.08  # re-attach: nearest moving group within this share of the width of the predicted point
SEED_RS = (3.0, 8.0, 100.0)  # seed: a group whose nearest point is within this % of the width of the dot (100: any)
COAST_N = (3, 0)  # frames coasted before the re-attach is tried (0 here means never: written n0)
SIGS = (0, 3, 6)  # dot fit: 0 = the whole group, else Gaussian weight sigma of the distance to the dot, % of the width
MODELS = ('T', 'S')  # dot fit: translation or similarity
SCALE_CLIP = (0.9, 1.1)  # similarity: limits of the scale change per step
H3_NAME = 'H3_r4_b4_n3_s32'  # the round 3 in-sample H3 config
GH_R = 32  # G+H3 patch search radius, 1/2 grey px (as H3_s32)
BOOT = 2000


# ---- the dense KLT grid -------------------------------------------------------------------------------------


def dense_one(args):
    root, out, burst, dens = args
    o = os.path.join(out, 'cache4', burst)
    f = os.path.join(o, f'dense_c{dens}.npz')
    if os.path.exists(f):
        return burst, dens, 'cached'
    os.makedirs(o, exist_ok=True)
    g4 = np.ascontiguousarray(np.load(os.path.join(root, 'cache', burst, 'g4.npy')))
    t0 = time.perf_counter()
    x, y, bg, ms = pe.klt_run(g4, None, dict(cell=dens, reduce=2))
    wall = (time.perf_counter() - t0) * 1000 / len(g4)
    both = np.isfinite(x[:, :-1]) & np.isfinite(x[:, 1:])
    np.savez(f, x=x, y=y, ms=ms, wall_ms=wall, npairs=both.sum(0))
    return (
        burst,
        dens,
        f'{x.shape[0]} tracks, {both.sum(0).mean():.0f} pairs/step, {ms:.0f} ms/frame lib, {wall:.0f} wall',
    )


def dense_stage(a):
    from multiprocessing import Pool

    ns = p3.burst_frames(a.root)
    jobs = [(a.root, a.out, b, d) for b in ns for d in DENS if not a.only or b in a.only.split(',')]
    with Pool(a.jobs) as pool:
        for r in pool.imap_unordered(dense_one, jobs):
            print(*r, flush=True)


# ---- the segmentation (background affine, moving mask, groups) -----------------------------------------------


def affine_ls(P0, P1):
    """-> the least-squares affine (2, 3) mapping P0 (n, 2) to P1"""
    X = np.hstack([P0, np.ones((len(P0), 1))])
    M = np.linalg.lstsq(X, P1, rcond=None)[0]
    return M.T


def apply_aff(M, P):
    return P @ M[:, :2].T + M[:, 2]


def ransac_bg(P0, P1, t0, rng):
    """-> (affine (2, 3), inlier mask) of the dominant motion: NA affine and NT translation hypotheses scored by the
    inlier count at t0 px, then three least-squares refits on the inliers"""
    m0 = len(P0)
    if m0 > 3000:  # score the hypotheses on a random subset, refit on all
        sub = rng.choice(m0, 3000, replace=False)
        Ms, _ = ransac_bg(P0[sub], P1[sub], t0, rng)
        res = np.hypot(*(P1 - apply_aff(Ms, P0)).T)
        inl = res < t0
        M = affine_ls(P0[inl], P1[inl]) if inl.sum() >= 6 else Ms
        for _ in range(2):
            res = np.hypot(*(P1 - apply_aff(M, P0)).T)
            inl = res < t0
            if inl.sum() < 6:
                break
            M = affine_ls(P0[inl], P1[inl])
        res = np.hypot(*(P1 - apply_aff(M, P0)).T)
        return M, res < t0
    m = m0
    D = P1 - P0
    ti = rng.integers(0, m, NT)
    cnt_t = (np.hypot(D[None, :, 0] - D[ti, None, 0], D[None, :, 1] - D[ti, None, 1]) < t0).sum(1)
    jt = int(np.argmax(cnt_t))
    best_c, best_M = int(cnt_t[jt]), np.array([[1.0, 0, D[ti[jt], 0]], [0, 1.0, D[ti[jt], 1]]])
    idx = rng.integers(0, m, (NA, 3))
    X3 = np.concatenate([P0[idx], np.ones((NA, 3, 1))], 2)
    ok = np.abs(np.linalg.det(X3)) > DET_MIN
    if ok.any():
        Mt = np.linalg.solve(X3[ok], P1[idx][ok])  # (h, 3, 2)
        Xa = np.hstack([P0, np.ones((m, 1))])
        pred = np.einsum('mk,hkc->hmc', Xa, Mt)
        cnt = (np.hypot(pred[..., 0] - P1[None, :, 0], pred[..., 1] - P1[None, :, 1]) < t0).sum(1)
        ja = int(np.argmax(cnt))
        if cnt[ja] > best_c:
            best_c, best_M = int(cnt[ja]), Mt[ja].T
    M = best_M
    for _ in range(3):
        res = np.hypot(*(P1 - apply_aff(M, P0)).T)
        inl = res < t0
        if inl.sum() < 6:
            break
        M = affine_ls(P0[inl], P1[inl])
    res = np.hypot(*(P1 - apply_aff(M, P0)).T)
    return M, res < t0


def components(P, V, rg, dv_abs, vrel):
    """-> (m,) component label (0 .. ) of the graph whose nodes are the points P (m, 2) with the residual vectors V and
    whose edges join points closer than rg whose residual vectors differ by at most max(dv_abs, vrel x the larger)"""
    m = len(P)
    nv = np.hypot(*V.T)
    # spatial hash: cells of side rg, candidates from the 9 neighbour cells
    cx = np.floor(P[:, 0] / rg).astype(np.int64)
    cy = np.floor(P[:, 1] / rg).astype(np.int64)
    key = (cx + 1) * 100003 + (cy + 1)
    order = np.argsort(key, kind='stable')
    ks = key[order]
    ei, ej = [], []
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            tk = key + dx * 100003 + dy
            lo = np.searchsorted(ks, tk, 'left')
            hi = np.searchsorted(ks, tk, 'right')
            cnt = hi - lo
            ii = np.repeat(np.arange(m), cnt)
            off = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
            jj = order[np.repeat(lo, cnt) + off]
            keep = ii < jj
            ii, jj = ii[keep], jj[keep]
            d2 = ((P[ii] - P[jj]) ** 2).sum(1)
            dv = np.hypot(*(V[ii] - V[jj]).T)
            lim = np.maximum(dv_abs, vrel * np.maximum(nv[ii], nv[jj]))
            ok = (d2 <= rg * rg) & (dv <= lim)
            ei.append(ii[ok])
            ej.append(jj[ok])
    ei, ej = np.concatenate(ei), np.concatenate(ej)
    lab = np.arange(m)
    while True:
        new = lab.copy()
        np.minimum.at(new, ei, lab[ej])
        np.minimum.at(new, ej, lab[ei])
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    return lab


def segment_step(x0, y0, x1, y1, w, spacing, K, ctx, k, rng):
    """-> the segmentation dict of the step k -> k + 1 from the tracks alive in both frames (positions full px): ids,
    P0, D (displacement), lab (-1 background, -2 moving noise, >= 0 group), M (background affine (2, 3) full px), ok
    (own fit made), thr (full px), sigma, ninl, group stats"""
    alive = np.isfinite(x0) & np.isfinite(x1)
    ids = np.nonzero(alive)[0].astype(np.int32)
    P0 = np.stack([x0[ids], y0[ids]], 1).astype(np.float64)
    P1 = np.stack([x1[ids], y1[ids]], 1).astype(np.float64)
    D = P1 - P0
    seg = dict(k=k, ids=ids, P0=P0.astype(np.float32), D=D.astype(np.float32), n=len(ids))
    if len(ids) < MIN_PTS:
        seg.update(ok=False, M=ctx.A[k].copy(), lab=np.full(len(ids), -1, np.int16), thr=np.nan, sigma=np.nan, ninl=0)
        seg['groups'] = []
        return seg
    M, inl = ransac_bg(P0, P1, T0 * w, rng)
    res_v = P1 - apply_aff(M, P0)
    res = np.hypot(*res_v.T)
    if inl.sum() < MIN_PTS:
        seg.update(ok=False, M=ctx.A[k].copy(), lab=np.full(len(ids), -1, np.int16), thr=np.nan, sigma=np.nan)
        seg['ninl'] = int(inl.sum())
        seg['groups'] = []
        return seg
    sigma = float(np.median(res[inl])) / 1.177
    thr = max(K * sigma, FLOOR * w)
    mov = res > thr
    lab = np.full(len(ids), -1, np.int16)
    groups = []
    if mov.sum() >= MING:
        mi = np.nonzero(mov)[0]
        comp = components(P0[mi], res_v[mi], LINK * spacing, thr, VREL)
        u, inv, cnt = np.unique(comp, return_inverse=True, return_counts=True)
        order = np.argsort(-cnt, kind='stable')
        rank = np.empty(len(u), int)
        rank[order] = np.arange(len(u))
        gl = np.where(cnt[inv] >= MING, rank[inv], -2)
        # renumber the kept groups 0 .. G - 1 by size
        kept = sorted({int(v) for v in gl if v >= 0})
        remap = {v: i for i, v in enumerate(kept)}
        gl = np.array([remap.get(int(v), -2) if v >= 0 else -2 for v in gl], np.int16)
        lab[mi] = gl
        for g in range(len(kept)):
            sel = lab == g
            groups.append(dict(n=int(sel.sum()), c=P0[sel].mean(0), r=res_v[sel].mean(0)))
    seg.update(ok=True, M=M, lab=lab, thr=float(thr), sigma=sigma, ninl=int(inl.sum()), groups=groups)
    return seg


def seg_one(args):
    root, root3, out, burst, dens, K = args
    f = os.path.join(out, 'cache4', burst, f'seg_c{dens}_k{K:g}.pkl')
    if os.path.exists(f):
        return burst, dens, K, 'cached'
    ctx = p3.Ctx3(root, root3, burst)
    z = np.load(os.path.join(out, 'cache4', burst, f'dense_c{dens}.npz'))
    s = ctx.w / np.load(os.path.join(root, 'cache', burst, 'g4.npy'), mmap_mode='r').shape[2]
    x, y = z['x'].astype(np.float64) * s, z['y'].astype(np.float64) * s
    spacing = dens * s
    segs, ts = [], []
    for k in range(ctx.n - 1):
        t0 = time.perf_counter()
        segs.append(
            segment_step(
                x[:, k], y[:, k], x[:, k + 1], y[:, k + 1], ctx.w, spacing, K, ctx, k, np.random.default_rng(k)
            )
        )
        ts.append((time.perf_counter() - t0) * 1000)
    with open(f, 'wb') as fh:
        pickle.dump(dict(segs=segs, ms=ts, spacing=spacing), fh)
    mv = np.mean([(sg['lab'] != -1).mean() for sg in segs if sg['n']])
    return burst, dens, K, f'steps {len(segs)}, moving share {100 * mv:.1f} %, seg {np.median(ts):.1f} ms/step'


def seg_stage(a):
    from multiprocessing import Pool

    ns = p3.burst_frames(a.root)
    jobs = [
        (a.root, a.root3, a.out, b, d, k) for b in ns for d in DENS for k in KS if not a.only or b in a.only.split(',')
    ]
    with Pool(a.jobs) as pool:
        for r in pool.imap_unordered(seg_one, jobs):
            print(*r, flush=True)


# ---- the context and the trackers ---------------------------------------------------------------------------


class Ctx4(p3.Ctx3):
    """Ctx3 plus the cached segmentations {(dens, K): (list of step dicts, grid spacing full px)}"""

    def __init__(self, root, root3, out, burst):
        super().__init__(root, root3, burst)
        self.out, self.segs = out, {}

    def seg(self, dens, K):
        if (dens, K) not in self.segs:
            with open(os.path.join(self.out, 'cache4', self.burst, f'seg_c{dens}_k{K:g}.pkl'), 'rb') as f:
                z = pickle.load(f)
            self.segs[(dens, K)] = (z['segs'], z['spacing'])
        return self.segs[(dens, K)]


def parse(name):
    """-> (kind, dens, K, model, sigma, seedR, N) of 'G_d16_k3_T0_s3_n3' / 'GH_...' (n0: never re-attach)"""
    f = name.split('_')
    return f[0], int(f[1][1:]), float(f[2][1:]), f[3][0], int(f[3][1:]), float(f[4][1:]), int(f[5][1:])


def g_names(kind):
    out = []
    for d in DENS:
        for K in KS:
            for m in MODELS:
                for sg in SIGS:
                    for sr in SEED_RS:
                        for n in COAST_N:
                            out.append(f'{kind}_d{d}_k{K:g}_{m}{sg}_s{sr:g}_n{n}')
    return out


def fit_move(p, P0, D, model, sig, w, spacing):
    """-> (new point, scale, spread) of the dot p moved by the group points P0 with displacements D: the whole group
    (sig 0, median translation or similarity) or weighted by a Gaussian of the distance to the dot (sig % of the width,
    weighted mean or similarity); spread = median distance of the displacements from the fitted translation, % width"""
    n = len(P0)
    if sig > 0:
        d2 = ((P0 - p) ** 2).sum(1)
        wt = np.exp(-d2 / (2.0 * (sig / 100.0 * w) ** 2))
        if wt.sum() < 1e-9:
            wt = np.ones(n)
    else:
        wt = np.ones(n)
    wt = wt / wt.sum()
    tr = np.median(D, 0) if sig == 0 else wt @ D
    spread = float(np.median(np.hypot(*(D - tr).T))) * 100.0 / w
    if model == 'S' and n >= 3:
        P1 = P0 + D
        c, c1 = wt @ P0, wt @ P1
        z, z1 = (P0 - c) @ [1, 1j], (P1 - c1) @ [1, 1j]
        den = float((wt * np.abs(z) ** 2).sum())
        if den > (0.5 * spacing) ** 2:
            aa = complex((wt * np.conj(z) * z1).sum() / den)
            sc = float(np.clip(abs(aa), *SCALE_CLIP))
            aa = aa / max(abs(aa), 1e-9) * sc
            zz = aa * complex(p[0] - c[0], p[1] - c[1])
            return c1 + np.array([zz.real, zz.imag]), sc, spread
    return p + tr, 1.0, spread


class GCore:
    """the dot's group, its identity over steps and the prediction (shared by G and G+H3). The state lives in the dict st:
    S (track ids of the group at the last step, None = a background target), coast (frames since the group vanished),
    vres (last residual velocity, full px), log (per step: dict)."""

    def __init__(self, name):
        self.kind, self.dens, self.K, self.model, self.sig, self.seedR, self.N = parse(name)

    def start(self, ctx, k0, p0):
        segs, sp = ctx.seg(self.dens, self.K)
        st = dict(S=None, coast=0, vres=np.zeros(2), log=[], k0=k0, gid=-1)
        if k0 < len(segs):
            sg = segs[k0]
            g = self._nearest_group(sg, p0, self.seedR / 100.0 * ctx.w)
            if g is not None:
                st['S'] = sg['ids'][sg['lab'] == g].copy()
                st['gid'] = g
        st['seed_mode'] = 'grp' if st['S'] is not None else 'bg'
        return st

    @staticmethod
    def _nearest_group(sg, p, rmax):
        best, bd = None, rmax
        for g in range(len(sg['groups'])):
            m = sg['lab'] == g
            d = float(np.sqrt(((sg['P0'][m] - p) ** 2).sum(1).min()))
            if d <= bd:
                best, bd = g, d
        return best

    def predict(self, ctx, st, k, p):
        """-> (predicted point full px, info dict) for the step k -> k + 1; updates the identity state"""
        segs, sp = ctx.seg(self.dens, self.K)
        if k >= len(segs):
            return ctx.step_pt(k, 1, p, True), dict(size=np.nan, scale=1.0, gid=-1, spread=np.nan, mode='bg', bbox=None)
        sg = segs[k]
        M = sg['M']
        bgp = M[:, :2] @ p + M[:, 2]
        st['bgp'] = bgp
        if st['S'] is None:
            return bgp, dict(size=np.nan, scale=1.0, gid=-1, spread=np.nan, mode='bg', bbox=None)
        g = None
        if len(sg['groups']):
            lab = sg['lab']
            sel = lab >= 0
            inS = np.isin(sg['ids'], st['S']) & sel
            if inS.any():
                ov = np.bincount(lab[inS], minlength=len(sg['groups']))
                if ov.max() >= MINOV:
                    g = int(np.argmax(ov))
        if g is None:
            st['coast'] += 1
            if self.N > 0 and st['coast'] > self.N and len(sg['groups']):
                g = self._nearest_group(sg, bgp + st['vres'], RE_R * ctx.w)
                if g is not None:
                    st['reacq'] = st.get('reacq', 0) + 1
        if g is None:
            return bgp + st['vres'], dict(size=0, scale=1.0, gid=-1, spread=np.nan, mode='coast', bbox=None)
        st['coast'] = 0
        m = sg['lab'] == g
        st['S'] = sg['ids'][m].copy()
        P0, D = sg['P0'][m].astype(np.float64), sg['D'][m].astype(np.float64)
        pn, sc, spread = fit_move(p, P0, D, self.model, self.sig, ctx.w, sp)
        h = 0.5 * sp
        bb = [P0[:, 0].min() - h, P0[:, 1].min() - h, P0[:, 0].max() + h + 0, P0[:, 1].max() + h]
        # the box is the group's extent in frame k; shift it to frame k + 1 by the group's median displacement
        mt = np.median(D, 0)
        bb = [bb[0] + mt[0], bb[1] + mt[1], bb[2] + mt[0], bb[3] + mt[1]]
        return pn, dict(size=int(m.sum()), scale=sc, gid=g, spread=spread, mode='grp', bbox=bb)

    def commit(self, st, p, pn):
        """the refined result pn of the step from p: the coast velocity of the next step is the residual of this one"""
        if 'bgp' in st:
            st['vres'] = pn - st['bgp']


class GTrack:
    """method G: the prediction of GCore is the result"""

    def __init__(self, name):
        self.core = GCore(name)

    def start(self, ctx, k0, p0):
        return self.core.start(ctx, k0, p0)

    def aux(self, st):
        return st['coast']

    def step(self, ctx, st, k, p, dirn):
        pn, info = self.core.predict(ctx, st, k, p)
        self.core.commit(st, p, pn)
        st['log'].append(info)
        return pn, np.nan, float(info['size'])


class GH3(pe.M3):
    """method G+H3: the patch (128, mode d, radius GH_R) searched around G's prediction"""

    def __init__(self, name):
        super().__init__(128, GH_R, 'd')
        self.core = GCore(name)

    def start(self, ctx, k0, p0):
        st = super().start(ctx, k0, p0)
        st['g'] = self.core.start(ctx, k0, p0)
        return st

    def predict(self, ctx, st, k, p, dirn):
        pg, info = self.core.predict(ctx, st['g'], k, p)
        st['info'] = info
        return pg / ctx.s2

    def step(self, ctx, st, k, p, dirn):
        pn, fb, sc = super().step(ctx, st, k, p, dirn)
        self.core.commit(st['g'], p, pn)
        st['g']['log'].append(st['info'])
        return pn, fb, sc

    def aux(self, st):
        return st['g']['coast']


def build4(name):
    if name.startswith('GH_'):
        return GH3(name)
    if name.startswith('G_'):
        return GTrack(name)
    return p3.build3(name)


def carry4(ctx, name, k0, p0):
    """-> (P, FB, SC, AUX, g) of the G method `name` seeded at k0 with p0 (full px) over the frames k0 .. n - 1; g holds the
    per-frame group stats: size, scale (cumulative), gid, spread, mode, bbox (m, 4) of the free box, the seed mode"""
    tk = build4(name)
    st = tk.start(ctx, k0, p0)
    nst = ctx.n - 1 - k0
    P = np.full((nst + 1, 2), np.nan)
    FB, SC, AUX = (np.full(nst + 1, np.nan) for _ in range(3))
    P[0] = p0
    p = np.array(p0, float)
    for j in range(nst):
        p, fb, sc = tk.step(ctx, st, k0 + j, p, 1)
        P[j + 1], FB[j + 1], SC[j + 1], AUX[j + 1] = p, fb, sc, tk.aux(st)
    log = (st['g'] if 'g' in st else st)['log']
    m = nst + 1
    g = dict(
        size=np.full(m, np.nan),
        scale=np.ones(m),
        gid=np.full(m, -1),
        spread=np.full(m, np.nan),
        bbox=np.full((m, 4), np.nan),
    )
    g['mode'] = np.zeros(m, np.int8)  # 0 bg, 1 group, 2 coast
    cs = 1.0
    for j, inf in enumerate(log):
        g['size'][j + 1] = inf['size']
        cs *= inf['scale']
        g['scale'][j + 1] = cs
        g['gid'][j + 1] = inf['gid']
        g['spread'][j + 1] = inf['spread']
        g['mode'][j + 1] = {'bg': 0, 'grp': 1, 'coast': 2}[inf['mode']]
        if inf['bbox'] is not None:
            g['bbox'][j + 1] = inf['bbox']
    g['seed_group'] = (st['g'] if 'g' in st else st)['seed_mode'] == 'grp'
    g['reacq'] = (st['g'] if 'g' in st else st).get('reacq', 0)
    return P, FB, SC, AUX, g


# ---- the long runs ------------------------------------------------------------------------------------------


def run_burst4(args):
    root, root3, out, burst, names, recs3 = args
    ctx = Ctx4(root, root3, out, burst)
    res = []
    for rec in recs3:
        if rec['burst'] != burst:
            continue
        k0 = rec['k0']
        p0 = rec['truth'][0].copy()
        d = {}
        for nm in names:
            d[nm] = carry4(ctx, nm, k0, p0)
        res.append(((burst, rec['target']), d))
    print(burst, len(res), 'runs', flush=True)
    return res


def run_stage(a):
    from multiprocessing import Pool

    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs3 = pickle.load(f)
    bursts = sorted({r['burst'] for r in recs3})
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    names = g_names('G') + g_names('GH')
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        res = pool.map(run_burst4, [(a.root, a.root3, a.out, b, names, recs3) for b in bursts], chunksize=1)
    out = {k: v for rr in res for k, v in rr}
    with open(os.path.join(a.out, a.result), 'wb') as f:
        pickle.dump(out, f)
    print(f'{len(out)} runs, {len(names)} methods, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the report ---------------------------------------------------------------------------------------------


def load_all(a):
    """-> (recs with the G results merged into rec['m'] and rec['g'], names)"""
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        recs = pickle.load(f)
    with open(os.path.join(a.out, a.result), 'rb') as f:
        res = pickle.load(f)
    gn = g_names('G') + g_names('GH')
    for r in recs:
        d = res.get((r['burst'], r['target']))
        if d is None:
            continue
        r['g'] = {}
        for nm in gn:
            P, FB, SC, AUX, g = d[nm]
            r['m'][nm] = (P, FB, SC, AUX)
            r['g'][nm] = g
    return recs, p3.all_names3() + gn


def columns4(R):
    """-> (labels, X held-out, XI in-sample, picks) the round 3 columns plus G[L] and GH[L]; oracle over all of them"""
    labels, X, XI, picks = p3.columns(R)
    X, XI = X[:, :-1], XI[:, :-1]  # drop the round 3 oracle, rebuilt below
    labels = labels[:-1]
    X, XI = [X], [XI]
    for fam, nm in (('G', 'G[L]'), ('GH', 'GH[L]')):
        lobo, ins = p3.choose3(R, g_names(fam), R.vis)
        picks[fam] = (lobo, ins)
        labels.append(nm)
        X.append(p3.lobo_col(R, lobo)[:, None])
        XI.append(R.col(ins)[:, None])
    X, XI = np.hstack(X), np.hstack(XI)
    labels.append('oracle')
    X = np.hstack([X, X.min(1, keepdims=True)])
    XI = np.hstack([XI, XI.min(1, keepdims=True)])
    return labels, X, XI, picks


def burst_table(R, labels, X, cols):
    L = ['PER BURST (visible scored rows; hit@1 / hit@3 % / median error % width), held-out picks']
    head = f'  {"burst":22s} {"rows":>5s} ' + ' | '.join(f'{c:>22s}' for c in cols)
    L.append(head)
    jc = [labels.index(c) for c in cols]
    for b in R.bursts:
        m = (R.burst == b) & R.vis
        if not m.any():
            continue
        cells = []
        for j in jc:
            e = X[m, j]
            cells.append(f'{100 * (e < 1).mean():5.1f} /{100 * (e < 3).mean():5.1f} /{np.median(e):6.2f}')
        L.append(f'  {b:22s} {int(m.sum()):5d} ' + ' | '.join(f'{c:>22s}' for c in cells))
    return L


def seg_stats(a, ns):
    """-> report lines: per burst and density/K the share of points called moving, in groups, groups per step, points per
    step, background fit made"""
    L = [
        'MOVING MASK (median over steps of the share of the grid points called moving / in a group of at least '
        f'{MING}, groups per step, points per step, steps with an own background fit)'
    ]
    for dens in DENS:
        for K in KS:
            L.append(f' grid cell {dens} (1/4 grey px), K {K:g}:')
            allv = []
            for b in sorted(ns):
                f = os.path.join(a.out, 'cache4', b, f'seg_c{dens}_k{K:g}.pkl')
                if not os.path.exists(f):
                    continue
                z = pickle.load(open(f, 'rb'))
                sg = [s for s in z['segs'] if s['n']]
                mv = np.array([(s['lab'] != -1).mean() for s in sg])
                gp = np.array([(s['lab'] >= 0).mean() for s in sg])
                ng = np.array([len(s['groups']) for s in sg])
                npt = np.array([s['n'] for s in sg])
                okf = np.mean([s['ok'] for s in z['segs']])
                allv.append((mv, gp))
                L.append(
                    f'  {b:22s} moving {100 * np.median(mv):5.1f} %, grouped {100 * np.median(gp):5.1f} %, groups {np.median(ng):4.1f},'
                    f' points {np.median(npt):6.0f}, own bg fit {100 * okf:5.1f} % of steps'
                )
    return L


def dim_table(R, fam):
    """-> report lines: in-sample long-run hit@3 / hit@1 averaged over the configs of family fam per value of each config
    dimension"""
    names = g_names(fam)
    h3 = np.array([(R.col(n)[R.vis] < 3).mean() * 100 for n in names])
    h1 = np.array([(R.col(n)[R.vis] < 1).mean() * 100 for n in names])
    P = [parse(n) for n in names]
    L = [f'{fam} DIMENSIONS (mean over the configs with that value of in-sample hit@3 / hit@1 %)']
    for lab, ix in (
        ('grid cell', 1),
        ('K', 2),
        ('model', 3),
        ('seed radius %', 5),
        ('coast N (0 = never re-attach)', 6),
    ):
        vals = sorted({(p[ix] if ix != 3 else p[3]) for p in P})
        L.append(
            f'  {lab}: '
            + ', '.join(
                f'{v}: {h3[[i for i, p in enumerate(P) if p[ix] == v]].mean():.1f} / {h1[[i for i, p in enumerate(P) if p[ix] == v]].mean():.1f}'
                for v in vals
            )
        )
    vals = sorted({p[4] for p in P})
    L.append(
        '  weight sigma % (0 = whole group): '
        + ', '.join(
            f'{v}: {h3[[i for i, p in enumerate(P) if p[4] == v]].mean():.1f} / {h1[[i for i, p in enumerate(P) if p[4] == v]].mean():.1f}'
            for v in vals
        )
    )
    o = np.lexsort((-h1, -h3))[:10]
    L.append('  top 10 configs (in-sample): ' + '; '.join(f'{names[i]} {h3[i]:.1f}/{h1[i]:.1f}' for i in o))
    L.append(
        f'  best {h3.max():.1f}, mean {h3.mean():.1f}, worst {h3.min():.1f}; H3 baseline in-sample {100 * (R.col(H3_NAME)[R.vis] < 3).mean():.1f} / {100 * (R.col(H3_NAME)[R.vis] < 1).mean():.1f}'
    )
    return L


def seed_block(recs, picks):
    """-> report lines: how often the dot found a group at the seed, re-attachments, per held-out pick"""
    L = [
        'SEED AND IDENTITY (in-sample G pick and GH pick): runs whose dot found a group at the seed; steps in coast; re-attachments'
    ]
    for fam in ('G', 'GH'):
        nm = picks[fam][1]
        n_g = sum(1 for r in recs if r['g'][nm]['seed_group'])
        coast = np.mean([(r['g'][nm]['mode'][1:] == 2).mean() for r in recs])
        bgm = np.mean([(r['g'][nm]['mode'][1:] == 0).mean() for r in recs])
        L.append(
            f'  {fam} {nm}: group at seed {n_g}/{len(recs)} runs; mean share of steps coasting {100 * coast:.1f} %, in background mode {100 * bgm:.1f} %; re-attachments {sum(r["g"][nm]["reacq"] for r in recs)}'
        )
    return L


def iou(a, b):
    """-> IoU of boxes (n, 4) a and b"""
    ix = np.clip(np.minimum(a[:, 2], b[:, 2]) - np.maximum(a[:, 0], b[:, 0]), 0, None)
    iy = np.clip(np.minimum(a[:, 3], b[:, 3]) - np.maximum(a[:, 1], b[:, 1]), 0, None)
    inter = ix * iy
    ua = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1]) + (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1]) - inter
    return inter / np.maximum(ua, 1e-9)


def box_iou_block(recs, R, picks):
    """-> report lines: box targets, visible rows after the seed: IoU against the user's box of (a) the carried box (seed
    size, centre by the method, scale accumulated by the method) for H3 (fixed size) and the G / GH picks, (b) the group's
    bounding box (the free subject box) of the G pick"""
    rows = {
        'H3 (fixed size)': [],
        'G in-sample pick': [],
        'GH in-sample pick': [],
        'G pick, fixed size': [],
        'free box (G pick group bbox)': [],
        'free box (GH pick group bbox)': [],
    }
    bursts = []
    nm = {'G': picks['G'][1], 'GH': picks['GH'][1]}
    for r in recs:
        if r['kind'] != 'box':
            continue
        tb = r['truthbox']
        sz = np.array([tb[0, 2] - tb[0, 0], tb[0, 3] - tb[0, 1]])
        sel = np.where(r['vis'] & np.isfinite(tb[:, 0]))[0]
        sel = sel[sel >= 1]

        def box_from(P, sc):
            return np.stack(
                [
                    P[:, 0] - sz[0] * sc / 2,
                    P[:, 1] - sz[1] * sc / 2,
                    P[:, 0] + sz[0] * sc / 2,
                    P[:, 1] + sz[1] * sc / 2,
                ],
                1,
            )

        one = np.ones(len(r['frames']))
        rows['H3 (fixed size)'].append(iou(box_from(r['m'][H3_NAME][0], one)[sel], tb[sel]))
        rows['G in-sample pick'].append(iou(box_from(r['m'][nm['G']][0], r['g'][nm['G']]['scale'])[sel], tb[sel]))
        rows['GH in-sample pick'].append(iou(box_from(r['m'][nm['GH']][0], r['g'][nm['GH']]['scale'])[sel], tb[sel]))
        rows['G pick, fixed size'].append(iou(box_from(r['m'][nm['G']][0], one)[sel], tb[sel]))
        for key, fam in (('free box (G pick group bbox)', 'G'), ('free box (GH pick group bbox)', 'GH')):
            gb = r['g'][nm[fam]]['bbox'][sel]
            v = np.where(np.isfinite(gb[:, 0]), iou(np.nan_to_num(gb), tb[sel]), 0.0)
            rows[key].append(v)
        bursts.append((r['burst'], r['target'], len(sel)))
    L = [
        f'BOX TARGETS: IoU with the user box on visible rows after the seed ({sum(n for _, _, n in bursts)} rows, runs {bursts}); median and share of rows with IoU >= 0.5 (the free box counts frames with no group as IoU 0)'
    ]
    for k, v in rows.items():
        x = np.concatenate(v)
        L.append(f'  {k:32s} median IoU {np.median(x):.3f}, IoU>=0.5 {100 * (x >= 0.5).mean():5.1f} %')
    return L


def lost_g(recs, R, picks, X, labels):
    """-> report lines: AUC (burst bootstrap CI) of the group features for the error of G[L] and of H3[L] being at least
    LOST_AT % width on visible rows. Features: coast (the dot's group vanished: coasting steps so far, 0/1 flag), group
    size (low = lost), spread of the group's displacements (high = lost), disagreement with the H3[L] pick (log % width)"""
    v = R.vis
    L = []
    for tgt, lab in (('G[L]', 'G[L]'), ('H3[L]', 'H3[L]')):
        lost = X[:, labels.index(lab)] >= p3.LOST_AT
        F = np.full((len(R.burst), 5), np.nan)
        for i in range(len(R.burst)):
            rec = recs[R.run[i]]
            j = R.j[i]
            nm = picks['G'][0][R.burst[i]]
            g = rec['g'][nm]
            F[i, 0] = float(g['mode'][j] == 2)
            F[i, 1] = np.log(1.0 + (g['size'][j] if np.isfinite(g['size'][j]) else 0.0))
            F[i, 2] = g['spread'][j]
            nh = picks['H3'][0][R.burst[i]]
            F[i, 3] = np.log(0.01 + np.hypot(*(rec['m'][nm][0][j] - rec['m'][nh][0][j])) * 100.0 / rec['w'])
            F[i, 4] = float(np.sum(g['mode'][1 : j + 1] == 2))  # coasting steps so far
        L.append(
            f'LOST SCORE G: target = error >= {p3.LOST_AT:g} % width of {tgt} on visible rows ({int(v.sum())} rows, {int(lost[v].sum())} lost); features from the held-out G pick; AUC [95 % CI over bursts]'
        )
        names = (
            'vanished now (coast flag)',
            'low group size (-log size)',
            'group spread',
            'disagreement with H3[L]',
            'coast steps so far',
        )
        sign = (1, -1, 1, 1, 1)
        for i, nmf in enumerate(names):
            x = np.where(np.isfinite(F[:, i]), F[:, i], np.nanmedian(F[v, i]))
            est, lo, hi = p2.boot_auc(sign[i] * x[v], lost[v], R.burst[v])
            L.append(f'  {nmf:30s} AUC {est:.3f} [{lo:.3f}, {hi:.3f}]')
        Fl = F[:, [0, 1, 2, 3]]
        p, thr, _ = p3.lost_lobo(Fl, lost, v, R.burst)
        est, lo, hi = p2.boot_auc(p[v], lost[v], R.burst[v])
        L.append(f'  logistic LOBO (flag, size, spread, disagreement) AUC {est:.3f} [{lo:.3f}, {hi:.3f}]')
    return L


def report(a):
    with open(os.path.join(a.root3, 'results3.pkl'), 'rb') as f:
        pass
    recs, names = load_all(a)
    ns = p3.burst_frames(a.root)
    tgs = p3.load_targets(a.labels, ns)
    diag = p3.box_diag(tgs)
    R = p3.Rows(recs, names, diag)
    labels, X, XI, picks = columns4(R)
    L = [
        'SPIKE 4 REPORT (grid motion segmentation). truth = user labels (src user + prop_ok), one click per target (the seed), long run forward, never reseeded; all labels are human labels.',
        '',
    ]
    L += p3.count_block(a, R, recs, tgs) + ['']
    L += seg_stats(a, ns) + ['']
    L += p3.table_block('LONG RUN, held-out picks [L], truth set', R, labels, X, R.vis, 'H3[L]') + ['']
    L += p3.table_block('LONG RUN, in-sample picks, truth set', R, labels, XI, R.vis, 'H3[L]') + ['']
    L += p3.table_block('LONG RUN, held-out picks, src=user only', R, labels, X, R.vis & (R.src == 'user'), 'H3[L]') + [
        ''
    ]
    L += burst_table(R, labels, X, ['H3[L]', 'M0a', 'G[L]', 'GH[L]']) + ['']
    L += p3.survival_block(R, labels, X) + ['']
    L += p3.recovery_block(R, labels, X) + ['']
    L += p3.box_block(R, labels, X) + ['']
    L += box_iou_block(recs, R, picks) + ['']
    L += seed_block(recs, picks) + ['']
    L += lost_g(recs, R, picks, X, labels) + ['']
    L += dim_table(R, 'G') + [''] + dim_table(R, 'GH') + ['']
    L.append('LOBO picks (held-out burst: config); in-sample pick last')
    for fam in ('G', 'GH'):
        lobo, ins = picks[fam]
        L.append(f'  {fam}: ' + ', '.join(f'{b.split("-")[0]}: {c}' for b, c in lobo.items()) + f' | in-sample {ins}')
    with open(os.path.join(a.out, 'report4.txt'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    print('\n'.join(L))


# ---- timing --------------------------------------------------------------------------------------------------


def timing_stage(a):
    """ms per frame of the dense KLT (library and perf_counter wall of the cache build, run alone here on one burst per
    density), ms per step of the segmentation (cache build, median over steps and bursts), points per step, and ms per
    step of the G and GH picks (perf_counter around step, first 20 steps of one run per burst) -> OUT/timing4.txt"""
    recs, names = load_all(a)
    R = p3.Rows(recs, names, p3.box_diag(p3.load_targets(a.labels, p3.burst_frames(a.root))))
    labels, X, XI, picks = columns4(R)
    L = ['TIMINGS (time.perf_counter; one process; this machine)', '']
    for dens in DENS:
        w, lib, npairs = [], [], []
        for b in sorted(p3.burst_frames(a.root)):
            z = np.load(os.path.join(a.out, 'cache4', b, f'dense_c{dens}.npz'))
            w.append(float(z['wall_ms']))
            lib.append(float(z['ms']))
            npairs.append(float(np.mean(z['npairs'])))
        sm = []
        for b in sorted(p3.burst_frames(a.root)):
            z = pickle.load(open(os.path.join(a.out, 'cache4', b, f'seg_c{dens}_k3.pkl'), 'rb'))
            sm += z['ms']
        L.append(
            f'grid cell {dens}: dense KLT {np.median(lib):.1f} ms/frame library, {np.median(w):.1f} ms/frame wall (cache build, 4 bursts in parallel);'
            f' points tracked in both frames of a step: median over bursts of the mean {np.median(npairs):.0f}; segmentation (background RANSAC + groups) {np.median(sm):.1f} ms/step (median), {np.mean(sm):.1f} mean'
        )
    ctxs, acc = {}, {}
    tg_ = p3.load_targets(a.labels, p3.burst_frames(a.root))
    for nm_ in (picks['G'][1], picks['GH'][1], H3_NAME):
        acc[nm_] = []
    for b in sorted(p3.burst_frames(a.root)):
        ctx = Ctx4(a.root, a.root3, a.out, b)
        tg = next(t for (bb, _), t in tg_.items() if bb == b)
        k0 = int(tg.f[tg.vis][0])
        p0 = tg.c[tg.at(k0)].copy()
        for nm_ in acc:
            tk = build4(nm_)
            st = tk.start(ctx, k0, p0)
            p = p0.copy()
            ts = []
            for k in range(k0, min(ctx.n - 1, k0 + 20)):
                t0 = time.perf_counter()
                p, _, _ = tk.step(ctx, st, k, p, 1)
                ts.append((time.perf_counter() - t0) * 1000)
            acc[nm_].append(float(np.median(ts)))
    for nm_, v in acc.items():
        L.append(
            f'step {nm_}: {np.median(v):.2f} ms (median over bursts of the median of 20 steps; segmentation not included)'
        )
    open(os.path.join(a.out, 'timing4.txt'), 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L))


# ---- images --------------------------------------------------------------------------------------------------

IMG_JOBS = (('tern-flight-0807', 2), ('wagtail-flight-0503', 2), ('soccer-0613', 2), ('reeds-two-birds-0705', 2))
GRP_COL = [
    (255, 60, 60),
    (255, 200, 0),
    (60, 220, 60),
    (0, 200, 255),
    (200, 80, 255),
    (255, 120, 200),
    (255, 140, 0),
    (140, 255, 200),
]


def images_stage(a):
    """OUT/images4/<burst>-t<target>-frames.png: the 1/4 grey of every STEP-th frame with all grid points of the G in-sample
    pick's segmentation (background grey, groups one colour each, the dot's group larger), the dots of G (red cross), G+H3
    (orange), H3 (blue), the user click (green ring); and <burst>-t<target>-mask.png: crops around the user's item over a
    run of frames with the group mask (member points, their bounding box)"""
    from PIL import Image, ImageDraw

    recs, names = load_all(a)
    R = p3.Rows(recs, names, p3.box_diag(p3.load_targets(a.labels, p3.burst_frames(a.root))))
    labels, X, XI, picks = columns4(R)
    gname, ghname = picks['G'][1], picks['GH'][1]
    _, dens, K, *_ = parse(gname)
    os.makedirs(os.path.join(a.out, 'images4'), exist_ok=True)
    print('G pick', gname, 'GH pick', ghname)
    for b, t in IMG_JOBS:
        cand = [r for r in recs if r['burst'] == b and r['target'] == t]
        if not cand:
            print('no run', b, t)
            continue
        r = cand[0]
        ctx = Ctx4(a.root, a.root3, a.out, b)
        segs, sp = ctx.seg(dens, K)
        g4 = np.load(os.path.join(a.root, 'cache', b, 'g4.npy'), mmap_mode='r')
        sc4 = ctx.w / g4.shape[2]
        n = len(r['frames'])
        picks_f = list(range(0, n - 1, max(1, (n - 1) // 8)))[:9]
        cell_w = 640
        scl = cell_w / g4.shape[2]
        cell_h = int(g4.shape[1] * scl)
        cells = []
        for j in picks_f:
            k = int(r['frames'][j])
            im = Image.fromarray(np.asarray(g4[k])).convert('RGB').resize((cell_w, cell_h))
            d = ImageDraw.Draw(im)
            sg = segs[k]
            gid = r['g'][gname]['gid'][j + 1] if j + 1 < n else -1
            for i in range(len(sg['ids'])):
                x, y = sg['P0'][i] / ctx.w * cell_w
                lb = int(sg['lab'][i])
                if lb == -1:
                    d.point((x, y), fill=(160, 160, 160))
                    d.ellipse([x - 1, y - 1, x + 1, y + 1], outline=(150, 150, 150))
                elif lb == -2:
                    d.ellipse([x - 2, y - 2, x + 2, y + 2], outline=(120, 120, 255))
                else:
                    col = GRP_COL[lb % len(GRP_COL)]
                    rr = 5 if lb == gid else 3
                    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col)

            def at(p):
                return p[0] / ctx.w * cell_w, p[1] / ctx.w * cell_w

            for nm, col in ((H3_NAME, (90, 120, 255)), (ghname, (255, 150, 0)), (gname, (255, 0, 0))):
                p = r['m'][nm][0][j]
                if np.isfinite(p[0]):
                    x, y = at(p)
                    d.line([(x - 9, y), (x + 9, y)], fill=col, width=2)
                    d.line([(x, y - 9), (x, y + 9)], fill=col, width=2)
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                x, y = at(tru)
                gc = (0, 255, 0) if r['src'][j] == 'user' else (0, 130, 0)
                d.ellipse([x - 12, y - 12, x + 12, y + 12], outline=gc, width=3)
            d.text(
                (4, 4),
                f'f{k} {"vis" if r["vis"][j] else ("occl" if r["lab"][j] else "-")} grp {gid} moving {(sg["lab"] != -1).mean() * 100:.0f}%',
                fill=(255, 255, 255),
            )
            cells.append(im)
        per_row = 3
        rows = [cells[i : i + per_row] for i in range(0, len(cells), per_row)]
        sheet = Image.new('RGB', (cell_w * per_row, cell_h * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for ci, im in enumerate(row):
                sheet.paste(im, (ci * cell_w, 18 + ri * cell_h))
        d = ImageDraw.Draw(sheet)
        d.text(
            (4, 3),
            f'{b} t{t}: grey = background points, colours = moving groups (dot group bigger), blue cross H3, orange G+H3, red G, green ring user',
            fill=(255, 255, 255),
        )
        out = os.path.join(a.out, 'images4', f'{b}-t{t}-frames.png')
        sheet.save(out)
        print(out)
        # mask strip: crops around the user item
        cells, last = [], None
        for j in range(0, n - 1, max(1, (n - 1) // 12)):
            k = int(r['frames'][j])
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                last = tru
            if last is None:
                continue
            half = 0.06 * ctx.w
            x0, y0 = last[0] - half, last[1] - half
            img = np.asarray(g4[k])
            c0, r0 = int(x0 / sc4), int(y0 / sc4)
            hw = int(2 * half / sc4)
            cp = pe._crop(img, c0, r0, hw, hw)
            im = Image.fromarray(np.clip(cp, 0, 255).astype(np.uint8)).convert('RGB').resize((260, 260))
            d = ImageDraw.Draw(im)
            f = 260 / (2 * half)
            sg = segs[k]
            gid = r['g'][gname]['gid'][j + 1] if j + 1 < n else -1
            for i in range(len(sg['ids'])):
                x, y = (sg['P0'][i][0] - x0) * f, (sg['P0'][i][1] - y0) * f
                if not (0 <= x < 260 and 0 <= y < 260):
                    continue
                lb = int(sg['lab'][i])
                col = (150, 150, 150) if lb == -1 else ((120, 120, 255) if lb == -2 else GRP_COL[lb % len(GRP_COL)])
                rr = 2 if lb < 0 else (5 if lb == gid else 3)
                d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=col)
            bb = r['g'][gname]['bbox'][j]
            if np.isfinite(bb[0]):
                d.rectangle(
                    [(bb[0] - x0) * f, (bb[1] - y0) * f, (bb[2] - x0) * f, (bb[3] - y0) * f],
                    outline=(255, 0, 0),
                    width=2,
                )
            if np.isfinite(tru[0]):
                x, y = (tru[0] - x0) * f, (tru[1] - y0) * f
                d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(0, 255, 0), width=2)
                if r['kind'] == 'box' and np.isfinite(r['truthbox'][j][0]):
                    tb = r['truthbox'][j]
                    d.rectangle(
                        [(tb[0] - x0) * f, (tb[1] - y0) * f, (tb[2] - x0) * f, (tb[3] - y0) * f],
                        outline=(0, 255, 0),
                        width=2,
                    )
            d.text((3, 3), f'f{k}', fill=(255, 255, 255))
            cells.append(im)
        per_row = 6
        rows = [cells[i : i + per_row] for i in range(0, len(cells), per_row)]
        sheet = Image.new('RGB', (260 * per_row, 260 * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for ci, im in enumerate(row):
                sheet.paste(im, (ci * 260, 18 + ri * 260))
        ImageDraw.Draw(sheet).text(
            (4, 3),
            f'{b} t{t} group mask strip around the user item (crop centred on the last user click): grey background, colours groups, red box = group bbox, green = user',
            fill=(255, 255, 255),
        )
        out = os.path.join(a.out, 'images4', f'{b}-t{t}-mask.png')
        sheet.save(out)
        print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=list(STAGES))
    ap.add_argument('--labels', required=True, help='scratch snapshot of points.csv')
    ap.add_argument('--root', required=True, help='round 1 / 2 scratch folder with cache/ (read only)')
    ap.add_argument('--root3', required=True, help='round 3 scratch folder: cache3, results3.pkl (read only)')
    ap.add_argument('--out', required=True, help='round 4 scratch folder')
    ap.add_argument('--only', help='comma list of bursts')
    ap.add_argument('--jobs', type=int, default=8, help='processes')
    ap.add_argument('--result', default='results4.pkl')
    a = ap.parse_args()
    STAGES[a.stage](a)


STAGES = {
    'dense': dense_stage,
    'seg': seg_stage,
    'run': run_stage,
    'report': report,
    'timing': timing_stage,
    'images': images_stage,
}

if __name__ == '__main__':
    main()
