# SPDX-License-Identifier: GPL-3.0-or-later
"""Point and box carry spike, round 3 (RESEARCH, THROWAWAY; not imported by the runtime). Protocol, tables and caveats:
notes/2026-10-05-point-track-spike3.md. Rounds 1 and 2: point_eval.py (decode cache, Ctx, M0..M3) and point_eval2.py
(H1..H3, label loader); this file reuses both and changes no default of them.

The user's goal: "cancel out the pan as much as we can and track the subject's path". Round 3 fixes the evaluation
(Part A: long run is the headline, recovery metrics, baselines, a lost score that predicts error) and tries the top ideas
of notes/2026-10-05-tracker-ideas-jay.md (Part B: B1 bidirectional anchors, B2 offline trajectory solver, B3
re-acquisition, B4 affine pan, B5 template update policy).

Truth: the user's labels (labelling tool of label_points.py), column src: user = placed by the user; prop_ok = a Pan Diff
proposal the user confirmed; prop = a proposal the user moved on from without confirming (NOT truth, dropped). Headline
truth set src in {user, prop_ok} ("truth"); src = user alone beside it. All labels are human labels; nothing here is an
agent rating.

Stages (python analysis-scripts/track/point_eval3.py STAGE --labels CSV --out SCRATCH): affine (KLT RANSAC affine per
step), run (long runs, config grid), anchors (B1), dp (B2), reacq (B3), report (all tables), timing, strips.
Frame caches (g2, g4, klt, pdiff) are read from <--root>/cache (the round 1 / 2 prep folder); new data go to --out.
Environment: MAGPIE_SHARPLIB. Raws and labels are read only.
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

BOOT = 2000  # bootstrap resamples (clusters = bursts)
TRUTH_SRC = ('user', 'prop_ok')  # label sources taken as truth (prop rows are Pan Diff proposals never confirmed)
HITS = (1.0, 3.0)  # hit limits, % of the image width
LOST_AT = 3.0  # error above this (% width) is "lost" (survival, recovery, lost score target)
BOX_TOL = 0.25  # tolerance relative to the subject: this share of the box diagonal
REC_WITHIN = 5  # recovery: frames after the target is visible again
MIN_INL = 10  # affine pan: background inliers needed, else the Pan Diff translation
AFF_V = 1  # affine cache version

# ---- the labels ----------------------------------------------------------------------------------------------


class Tgt:
    """one labelled target: kind, truth rows (frame order): f, vis, src, c (m, 2) centres (box centre for a box), box
    (m, 4) or NaN, plus counts of the rows dropped as prop"""

    def __init__(self, burst, t, d, n):
        self.burst, self.t, self.kind = burst, t, d['kind']
        rows = [r for r in d['rows'] if r['src'] in TRUTH_SRC]
        self.n_prop = sum(1 for r in d['rows'] if r['src'] not in TRUTH_SRC)
        self.f = np.array([r['f'] for r in rows], int)
        self.vis = np.array([r['vis'] for r in rows], bool)
        self.src = np.array([r['src'] for r in rows])
        self.c = np.array([r['c'] for r in rows], float).reshape(-1, 2)
        self.box = np.array([r['box'] if r['box'] is not None else [np.nan] * 4 for r in rows], float).reshape(-1, 4)
        self.n = n

    def at(self, f):
        """-> index of the truth row at frame f or -1"""
        i = np.searchsorted(self.f, f)
        return int(i) if i < len(self.f) and self.f[i] == f else -1


def load_targets(path, ns):
    """-> {(burst, target): Tgt} from the snapshot; ns {burst: frames}"""
    T = p2.load_labels2(path)
    out = {}
    for (b, t), d in sorted(T.items()):
        tg = Tgt(b, t, d, ns.get(b, 0))
        if tg.vis.any():
            out[(b, t)] = tg
    return out


def burst_frames(root):
    """-> {burst: frame count} of the cached bursts"""
    cache = os.path.join(root, 'cache')
    return {
        b: json.load(open(os.path.join(cache, b, 'meta.json')))['n']
        for b in sorted(os.listdir(cache))
        if os.path.exists(os.path.join(cache, b, 'meta.json'))
    }


def box_diag(targets):
    """-> {burst: median diagonal (full px) of the box targets' truth boxes in the burst} for bursts that have a box"""
    out = {}
    for (b, _), tg in targets.items():
        if tg.kind == 'box':
            bx = tg.box[tg.vis]
            out.setdefault(b, []).extend(np.hypot(bx[:, 2] - bx[:, 0], bx[:, 3] - bx[:, 1]).tolist())
    return {b: float(np.median(v)) for b, v in out.items()}


# ---- the affine cache and the context -----------------------------------------------------------------------


def affine_stage(a):
    """KLT with the RANSAC background affine kept (the hook of point_eval.klt_run) on the cached 1/4 greys ->
    OUT/cache3/<burst>/klt_aff.npz (a (n-1, 6) 1/4 px, ok, ninl, npts, bg, ms per frame measured by perf_counter)"""
    cache = os.path.join(a.root, 'cache')
    for b in sorted(os.listdir(cache)):
        d = os.path.join(cache, b)
        if not os.path.exists(os.path.join(d, 'meta.json')):
            continue
        o = os.path.join(a.out, 'cache3', b)
        if os.path.exists(os.path.join(o, 'klt_aff.npz')) and not a.force:
            print(b, 'cached', flush=True)
            continue
        os.makedirs(o, exist_ok=True)
        g4 = np.load(os.path.join(d, 'g4.npy'), mmap_mode='r')
        g4 = np.ascontiguousarray(g4)
        ex = {}
        t0 = time.perf_counter()
        x, y, bg, ms = pe.klt_run(g4, ex)
        wall = (time.perf_counter() - t0) * 1000 / len(g4)
        old = np.load(os.path.join(d, 'klt.npz'))
        same = bool(np.allclose(old['bg'], bg, atol=1e-3))
        np.savez(os.path.join(o, 'klt_aff.npz'), bg=bg, ms=ms, wall_ms=wall, v=AFF_V, **ex)
        print(
            f'{b}: {len(g4)} frames, ok {int(ex["ok"].sum())}/{len(ex["ok"])}, inliers median {int(np.median(ex["ninl"]))},'
            f' bg equals round 2: {same}, klt {ms:.1f} ms/frame (library), {wall:.1f} ms/frame (perf_counter)',
            flush=True,
        )


class Ctx3(pe.Ctx):
    """pe.Ctx plus the KLT background affine: full-px 2 x 3 matrices of the step k -> k + 1 (translation fallback where
    the fit is missing or has fewer than MIN_INL inliers), and the point maps of both pans"""

    def __init__(self, root, out, burst):
        super().__init__(root, burst)  # root/cache/<burst>: the round 1 / 2 frame cache
        z = np.load(os.path.join(out, 'cache3', burst, 'klt_aff.npz'))
        sc = self.w / np.load(os.path.join(root, 'cache', burst, 'g4.npy'), mmap_mode='r').shape[2]  # full per 1/4 px
        a = z['a']
        n1 = len(a)
        self.A = np.zeros((self.n, 2, 3))  # A[k]: step k -> k + 1 (last row unused)
        self.A[:, 0, 0] = self.A[:, 1, 1] = 1.0
        self.aff_ok = np.zeros(self.n, bool)
        for k in range(n1):
            ok = z['ok'][k] and z['ninl'][k] >= MIN_INL
            self.aff_ok[k] = bool(ok)
            if ok:
                self.A[k] = [[a[k, 0], a[k, 1], a[k, 2] * sc], [a[k, 3], a[k, 4], a[k, 5] * sc]]
            else:  # translation fallback: the Pan Diff step k -> k + 1
                self.A[k, :, 2] = self.pan[k + 1]
        Ar = np.zeros((self.n, 3, 3))
        for k in range(self.n):
            Ar[k] = np.vstack([self.A[k], [0, 0, 1]])
        self.Ainv = np.linalg.inv(Ar)[:, :2, :]

    def step_pt(self, k, dirn, p, aff=True):
        """-> the point p of frame k carried to frame k + dirn by the background: the KLT affine (aff) or the Pan Diff
        translation"""
        if not aff:
            return p + self.pan_step(k, dirn)
        M = self.A[k] if dirn > 0 else self.Ainv[k - 1]
        return M[:, :2] @ p + M[:, 2]

    def world(self, k0, k1, p, aff=True):
        """-> the point p of frame k0 carried to frame k1 (any order) through every step between them"""
        d = 1 if k1 > k0 else -1
        q = np.asarray(p, float)
        for k in range(k0, k1, d):
            q = self.step_pt(k, d, q, aff)
        return q


# ---- the methods --------------------------------------------------------------------------------------------

H2_R, H2_MODE, H2_N = 4, 'b4', 3  # the H2 prediction B5 (h2 kind) uses: radius percent, mode, history


class Still:
    """S0 baseline: the dot stays at the same image pixel (the photographer follows the subject)"""

    def start(self, ctx, k0, p0):
        return {}

    def step(self, ctx, st, k, p, dirn):
        return p.copy(), np.nan, np.nan

    def aux(self, st):
        return np.nan


class PanA:
    """M0a (B4): the point moves by the KLT RANSAC background affine of the step (Pan Diff translation where the fit
    is missing or under MIN_INL inliers)"""

    def start(self, ctx, k0, p0):
        return {}

    def step(self, ctx, st, k, p, dirn):
        return ctx.step_pt(k, dirn, p, True), np.nan, np.nan

    def aux(self, st):
        return np.nan


def h2_predict3(ctx, st, k, p, dirn, rad, mode, N, aff):
    """-> (predicted point, fb, tracks) as p2.h2_predict with the pan evaluated at the point: the KLT affine (aff) or
    the Pan Diff translation"""
    pan = ctx.step_pt(k, dirn, p, aff) - p
    p1k, fb, n = pe.m2_step(ctx, k, p, dirn, rad * ctx.w)
    hist = st['hist']
    prior = np.mean(hist[-N:], 0) if hist else None
    if n >= pe.MIN_TRACKS:
        loc = (p1k - p) - pan
        if prior is None or mode == 'f':
            res = loc
        else:
            wl = n / (n + float(mode[1:]))
            res = wl * loc + (1.0 - wl) * prior
    else:
        res = prior if prior is not None else np.zeros(2)
    return p + pan + res, fb, n


class M3a(pe.M3):
    """M3 (replace every frame, seed drift correction) with the search window centred on the affine-carried point"""

    def aux(self, st):
        return st.get('ratio', np.nan)

    def predict(self, ctx, st, k, p, dirn):
        return ctx.step_pt(k, dirn, p, True) / ctx.s2


class H3x(p2.H13):
    """H3 with the pan of the H2 prediction taken from the KLT affine (aff) or the translation (the round 2 H3)"""

    def __init__(self, R, rad, mode, N, aff):
        super().__init__(R, 'h2', rad, mode, N)
        self.aff = aff

    def predict(self, ctx, st, k, p, dirn):
        return h2_predict3(ctx, st, k, p, dirn, self.rad, self.hmode, self.N, self.aff)[0] / ctx.s2

    def step(self, ctx, st, k, p, dirn):
        pn, fb, sc = pe.M3.step(self, ctx, st, k, p, dirn)
        st['hist'].append((pn - p) - (ctx.step_pt(k, dirn, p, self.aff) - p))
        return pn, fb, sc


class M3b:
    """B5 template update policy. The point is carried by an NCC patch (s x s on the 1/2 grey, search radius R around the
    prediction) against a bank of two templates: the fixed seed template and a working template. The working template is
    updated only on a confident frame (NCC score >= tau) and then blended: W = (1 - alpha) W +
    alpha crop at the new point (alpha 1 = replace, as round 2's M3 does on every frame). The template with the higher
    score wins the frame. pred: 'pan' (search centred on the pan-predicted point) or 'h2' (the H2 prediction of round 2);
    aff: pan from the KLT affine."""

    def __init__(self, s, R, pred, alpha, tau, aff=False):
        self.s, self.R, self.pred, self.alpha, self.tau, self.aff = s, R, pred, alpha, tau, aff

    def start(self, ctx, k0, p0):
        pc = p0 / ctx.s2
        c = (int(round(pc[0])), int(round(pc[1])))
        o = self.s // 2
        T = pe._crop(ctx.g2[k0], c[0] - o, c[1] - o, self.s, self.s)
        fr = pc - np.array(c)
        return dict(seed=T, sfrac=fr, W=T.copy(), wfrac=fr.copy(), hist=[], ratio=np.nan, nup=0, nstep=0)

    def aux(self, st):
        return st.get('ratio', np.nan)

    def step(self, ctx, st, k, p, dirn):
        s, R, o = self.s, self.R, self.s // 2
        k1 = k + dirn
        pc = p / ctx.s2
        if self.pred == 'pan':
            pred = ctx.step_pt(k, dirn, p, self.aff) / ctx.s2
        else:
            pred = h2_predict3(ctx, st, k, p, dirn, H2_R / 100.0, H2_MODE, H2_N, self.aff)[0] / ctx.s2
        q = (int(round(pred[0])), int(round(pred[1])))
        region = pe._crop(ctx.g2[k1], q[0] - R - o, q[1] - R - o, s + 2 * R, s + 2 * R)
        maps = pe._maps(region, [st['W'], st['seed']], s, R)
        pk = [pe._peak(m) for m in maps]
        j = 1 if pk[1][2] > pk[0][2] else 0
        ry, rx, sc = pk[j]
        m_ = maps[j].copy()
        iy, ix = int(round(ry)), int(round(rx))
        m_[max(0, iy - 4) : iy + 5, max(0, ix - 4) : ix + 5] = -1.0
        ratio = sc / max(float(m_.max()), 0.01)
        st['ratio'] = ratio
        frac = st['wfrac'] if j == 0 else st['sfrac']
        pn = np.array([q[0] - R + rx, q[1] - R + ry], float) + frac
        cn = (int(round(pn[0])), int(round(pn[1])))
        # forward-backward check with the template cut at the new point
        Tb = pe._crop(ctx.g2[k1], cn[0] - o, cn[1] - o, s, s)
        predb = pn - (pred - pc)
        qb = (int(round(predb[0])), int(round(predb[1])))
        Rb = pe.BACK_R
        regb = pe._crop(ctx.g2[k], qb[0] - Rb - o, qb[1] - Rb - o, s + 2 * Rb, s + 2 * Rb)
        rr, cc, _ = pe._peak(pe._maps(regb, [Tb], s, Rb)[0])
        pb = np.array([qb[0] - Rb + cc, qb[1] - Rb + rr], float) + (pn - np.array(cn, float))
        fb = float(np.hypot(*(pb - pc))) * ctx.s2
        if sc >= self.tau:
            st['W'] = (1.0 - self.alpha) * st['W'] + self.alpha * Tb
            st['wfrac'] = (1.0 - self.alpha) * st['wfrac'] + self.alpha * (pn - np.array(cn, float))
            st['nup'] += 1
        st['nstep'] += 1
        st['hist'].append((pn * ctx.s2 - p) - (ctx.step_pt(k, dirn, p, self.aff) - p))  # residual to the pan, full px
        return pn * ctx.s2, fb, sc


def build3(name):
    """-> the tracker object of a method name. Round 3 names: S0, M0a, M3a_p128_s<S>_d, H3a_r<pct>_<mode>_n<N>_s<S>
    (affine pan), T3_<pan|h2>_s<S>_a<alpha pct>_t<tau pct> (B5, the M3b class; suffix _A: affine pan), else a round 2 name"""
    if name == 'S0':
        return Still()
    if name == 'M0a':
        return PanA()
    if name.startswith('M3a_'):
        p, s, d = name[4:].split('_')
        return M3a(int(p[1:]), int(s[1:]), d)
    if name.startswith('H3a_'):
        f = name.split('_')
        return H3x(int(f[4][1:]), int(f[1][1:]) / 100.0, f[2], int(f[3][1:]), True)
    if name.startswith('H3_'):  # round 2 H3 with the translation pan, through H3x for one code path
        f = name.split('_')
        return H3x(int(f[4][1:]), int(f[1][1:]) / 100.0, f[2], int(f[3][1:]), False)
    if name.startswith('T3_'):
        f = name.split('_')
        return M3b(128, int(f[2][1:]), f[1], int(f[3][1:]) / 100.0, int(f[4][1:]) / 100.0, name.endswith('_A'))
    return p2.build2(name)


def carry3(ctx, name, k0, p0, dirn, nsteps=10**6, tk=None):
    """-> (P (m, 2), FB (m,), SC (m,), AUX (m,)) of a method seeded at frame k0 with the point p0 (full px), for the
    m = nsteps + 1 frames k0, k0 + dirn, ... inside the burst (as point_eval2.carry2; no M1)"""
    nsteps = min(nsteps, (ctx.n - 1 - k0) if dirn > 0 else k0)
    P = np.full((nsteps + 1, 2), np.nan)
    FB, SC, AUX = (np.full(nsteps + 1, np.nan) for _ in range(3))
    P[0] = p0
    tk = tk or build3(name)
    st = tk.start(ctx, k0, p0)
    p = np.array(p0, float)
    for j in range(nsteps):
        p, fb, sc = tk.step(ctx, st, k0 + dirn * j, p, dirn)
        P[j + 1], FB[j + 1], SC[j + 1], AUX[j + 1] = p, fb, sc, tk.aux(st)
    return P, FB, SC, AUX


FAMILIES3 = {
    'M2': ['M2_r2', 'M2_r4', 'M2_r8'],
    'M3': [f'M3_p128_s{s}_d' for s in (32, 64, 96)],
    'H1': [f'H1_r{r}_s{s}' for r in (2, 4) for s in (32, 64)],
    'H3': [f'H3_r{r}_{m}_n3_s{s}' for r in (2, 4) for m in ('b4', 'f') for s in (32, 64)],
    'M3a': [f'M3a_p128_s{s}_d' for s in (64, 96)],
    'H3a': [f'H3a_r4_{m}_n3_s{s}' for m in ('b4', 'f') for s in (32, 64)],
    'T3pan': [f'T3_pan_s96_a{al}_t{ta}' for al in (30, 100) for ta in (50, 70, 85)],
    'T3h2': [f'T3_h2_s32_a{al}_t{ta}' for al in (30, 100) for ta in (50, 70, 85)],
}
BASE = ['S0', 'M0', 'M0a', 'H2_r4_f_n3']  # baselines and the round 2 H2 path (no patch)


def all_names3():
    names = list(BASE)
    for v in FAMILIES3.values():
        names += v
    return names


# ---- the long runs ------------------------------------------------------------------------------------------


def make_rec(ctx, tg, k0):
    """-> a record skeleton of the long run of target tg seeded at frame k0: the frames k0 .. n - 1 with the truth rows
    aligned (truth centre, box, vis flag, label flag, src)"""
    fr = np.arange(k0, ctx.n)
    idx = [tg.at(int(f)) for f in fr]
    lab = np.array([i >= 0 for i in idx])
    rec = dict(burst=tg.burst, target=tg.t, kind=tg.kind, k0=k0, frames=fr, lab=lab, w=ctx.w)
    rec['truth'] = np.array([tg.c[i] if i >= 0 else (np.nan, np.nan) for i in idx])
    rec['truthbox'] = np.array([tg.box[i] if i >= 0 else [np.nan] * 4 for i in idx])
    rec['vis'] = np.array([i >= 0 and bool(tg.vis[i]) for i in idx])
    rec['src'] = np.array([str(tg.src[i]) if i >= 0 else '' for i in idx])
    return rec


def run_burst3(args):
    """-> the long-run records of one burst: every target seeded at its first visible truth row, forward, never reseeded,
    every method of names carried to the end of the burst"""
    root, out, labels, burst, names = args
    ctx = Ctx3(root, out, burst)
    tgs = load_targets(labels, {burst: ctx.n})
    recs = []
    for (b, t), tg in tgs.items():
        if b != burst:
            continue
        k0 = int(tg.f[tg.vis][0])
        rec = make_rec(ctx, tg, k0)
        p0 = tg.c[tg.at(k0)].copy()
        rec['m'] = {nm: carry3(ctx, nm, k0, p0, 1) for nm in names}
        recs.append(rec)
    print(f'{burst}: {len(recs)} runs', flush=True)
    return recs


def run_stage(a):
    """long runs of every method on every burst (one process per burst) -> OUT/results3.pkl"""
    from multiprocessing import Pool

    ns = burst_frames(a.root)
    bursts = sorted(ns)
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    names = all_names3()
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        res = pool.map(run_burst3, [(a.root, a.out, a.labels, b, names) for b in bursts], chunksize=1)
    recs = [r for rr in res for r in rr]
    with open(os.path.join(a.out, a.result), 'wb') as f:
        pickle.dump(recs, f)
    print(f'{len(recs)} runs, {len(names)} methods, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the row tables and the statistics ---------------------------------------------------------------------


def err_of(rec, P):
    """-> (m,) error of the carried points P against the truth centre, % of the image width (NaN without truth, inf where
    the point is NaN)"""
    d = np.hypot(*(P - rec['truth']).T) * 100.0 / rec['w']
    has = np.isfinite(rec['truth'][:, 0])
    return np.where(np.isfinite(P[:, 0]), np.where(has, d, np.nan), np.where(has, np.inf, np.nan))


class Rows:
    """every truth row after the seed of every long run: burst, target, frame, vis flag, src, error % width per method
    E (rows, methods), the box-diagonal tolerance (% width, NaN without a box in the burst)"""

    def __init__(self, recs, names, diag):
        self.names = list(names)
        self.ix = {n: i for i, n in enumerate(self.names)}
        B, T, F, V, S, TOL, E, J, R = ([] for _ in range(9))
        for ri, rec in enumerate(recs):
            sel = np.where(rec['lab'])[0]
            sel = sel[sel >= 1]  # the seed row itself is not scored
            B += [rec['burst']] * len(sel)
            T += [f'{rec["burst"]}/{rec["target"]}'] * len(sel)
            F += list(rec['frames'][sel])
            V += list(rec['vis'][sel])
            S += list(rec['src'][sel])
            J += list(sel)
            R += [ri] * len(sel)
            TOL += [100.0 * BOX_TOL * diag[rec['burst']] / rec['w'] if rec['burst'] in diag else np.nan] * len(sel)
            E.append(np.stack([err_of(rec, rec['m'][n][0])[sel] for n in self.names], 1))
        self.burst, self.tgt, self.f = np.array(B), np.array(T), np.array(F)
        self.vis, self.src, self.j, self.run = np.array(V, bool), np.array(S), np.array(J), np.array(R)
        self.tol = np.array(TOL)
        self.E = np.concatenate(E) if E else np.zeros((0, len(self.names)))
        self.bursts = sorted(set(B))

    def col(self, n):
        return self.E[:, self.ix[n]]


def choose3(R, fam, mask):
    """-> ({burst: config}, in-sample config) over the config names fam: leave-one-burst-out on the long-run vis rows,
    pooled hit@3, ties hit@1, then median error"""
    cols = [R.ix[n] for n in fam]

    def best(m):
        X = R.E[m][:, cols]
        h3, h1, md = (X < 3.0).mean(0), (X < 1.0).mean(0), np.median(X, 0)
        return fam[int(np.lexsort((md, -h1, -h3))[0])]

    lobo = {b: best(mask & (R.burst != b)) for b in R.bursts}
    return lobo, best(mask)


def lobo_col(R, lobo):
    """-> (rows,) error of each row's held-out pick"""
    out = np.empty(len(R.burst))
    for b, n in lobo.items():
        m = R.burst == b
        out[m] = R.col(n)[m]
    return out


def signs(X, burst, ja, jb, t):
    """-> 'n+/n-/n0' over the bursts: the sign of the hit-rate difference (column ja minus jb, limit t) per burst"""
    d = []
    for b in np.unique(burst):
        m = burst == b
        d.append(float((X[m, ja] < t).mean() - (X[m, jb] < t).mean()))
    d = np.array(d)
    return f'{int((d > 1e-9).sum())}+/{int((d < -1e-9).sum())}-/{int((np.abs(d) <= 1e-9).sum())}0'


def episodes(R, X):
    """-> (burst (n,), delay (n, methods)) per occlusion episode (consecutive occl truth rows of a run followed by a
    visible one): frames from the first visible row after the episode to the first visible row within LOST_AT % width
    (inf: never before the run ends). X (rows, methods): errors of the methods."""
    bs, dl = [], []
    for ri in np.unique(R.run):
        m = np.where(R.run == ri)[0]
        vis, f = R.vis[m], R.f[m]
        i = 0
        while i < len(m):
            if vis[i]:
                i += 1
                continue
            k = i
            while k < len(m) and not vis[k]:
                k += 1
            if k < len(m):
                row = np.full(X.shape[1], np.inf)
                for q in range(k, len(m)):
                    if vis[q]:
                        upd = (X[m[q]] < LOST_AT) & ~np.isfinite(row)
                        row[upd] = f[q] - f[k]
                        if np.isfinite(row).all():
                            break
                bs.append(R.burst[m[0]])
                dl.append(row)
            i = k
    return np.array(bs), (np.array(dl) if dl else np.zeros((0, X.shape[1])))


# ---- the lost score ------------------------------------------------------------------------------------------

FEATS = (
    'fb',
    'score',
    'logratio',
    'dis',
)  # log fb error, NCC score, log peak ratio, log tracker disagreement (% width)
RIDGE = 1.0  # L2 weight of the logistic fit on standardised features
FLAG_RECALL = 0.8  # the lost flag threshold catches this share of the lost visible training rows


def features(recs, R, base_of, other_of):
    """-> (rows, len(FEATS)) lost-score inputs of every row of R from the held-out base pick of its burst (base_of[burst]
    config, e.g. H3) and a second tracker (other_of[burst], e.g. M2): the base's forward-backward error and NCC score and
    peak ratio at the row's frame, and the distance of the two trackers' points; NaN where missing"""
    F = np.full((len(R.burst), len(FEATS)), np.nan)
    for i in range(len(R.burst)):
        rec = recs[R.run[i]]
        j = R.j[i]
        P, FB, SC, AUX = rec['m'][base_of[R.burst[i]]]
        w = rec['w']
        F[i, 0] = np.log(0.01 + FB[j] * 100.0 / w)
        F[i, 1] = SC[j]
        F[i, 2] = np.log(max(AUX[j], 1e-3)) if np.isfinite(AUX[j]) else np.nan
        F[i, 3] = np.log(0.01 + np.hypot(*(P[j] - rec['m'][other_of[R.burst[i]]][0][j])) * 100.0 / w)
    return F


def logit_fit(X, y):
    """-> (mu, sd, weights incl. bias) of an L2-regularised numpy logistic regression (Newton) on standardised X"""
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    w = np.zeros(Z.shape[1])
    reg = np.eye(Z.shape[1]) * RIDGE
    reg[-1, -1] = 0.0
    for _ in range(30):
        p = 1.0 / (1.0 + np.exp(-np.clip(Z @ w, -30, 30)))
        g = Z.T @ (p - y) + reg @ w
        H = (Z * (p * (1 - p))[:, None]).T @ Z + reg + 1e-9 * np.eye(Z.shape[1])
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-7:
            break
    return mu, sd, w


def logit_apply(model, X):
    mu, sd, w = model
    Z = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    return 1.0 / (1.0 + np.exp(-np.clip(Z @ w, -30, 30)))


def lost_lobo(F, lost, vis, burst):
    """-> (p (rows,), thr {burst: p below it = claims visible}, models {burst: model}) leave-one-burst-out. NaN features
    are replaced by the training median. The model is fitted on the visible rows (lost = error above LOST_AT); p is
    given for every row of the held-out burst (visible or occluded); thr catches FLAG_RECALL of the lost training rows."""
    p = np.full(len(F), np.nan)
    thr, models = {}, {}
    for b in np.unique(burst):
        tr = (burst != b) & vis
        med = np.nanmedian(F[tr], 0)
        Ft = np.where(np.isfinite(F), F, med)
        mod = logit_fit(Ft[tr], lost[tr].astype(float))
        models[b] = (mod, med)
        te = burst == b
        p[te] = logit_apply(mod, Ft[te])
        ptr = logit_apply(mod, Ft[tr])
        thr[b] = float(np.quantile(ptr[lost[tr]], 1.0 - FLAG_RECALL)) if lost[tr].any() else 0.5
    return p, thr, models


# ---- the report -----------------------------------------------------------------------------------------------

PICK_FAMS = [
    'M2',
    'M3',
    'H1',
    'H3',
    'M3a',
    'H3a',
    'T3pan',
    'T3h2',
]  # families whose config is picked leave-one-burst-out
FIXED_COLS = [('S0', 'S0'), ('M0', 'M0'), ('M0a', 'M0a'), ('H2', 'H2_r4_f_n3')]  # label, config


def columns(R):
    """-> (labels, X (rows, K) held-out errors, XI in-sample errors, picks {family: (lobo, in-sample)}): the baselines,
    the LOBO pick of every family in PICK_FAMS (labelled FAMILY[L]) and the per-row oracle (best of every column)"""
    labels, X, XI, picks = [], [], [], {}
    for lab, cfg in FIXED_COLS:
        labels.append(lab)
        X.append(R.col(cfg))
        XI.append(R.col(cfg))
    for fam in PICK_FAMS:
        lobo, ins = choose3(R, FAMILIES3[fam], R.vis)
        picks[fam] = (lobo, ins)
        labels.append(fam + '[L]')
        X.append(lobo_col(R, lobo))
        XI.append(R.col(ins))
    X, XI = np.stack(X, 1), np.stack(XI, 1)
    labels.append('oracle')
    X = np.hstack([X, X.min(1, keepdims=True)])
    XI = np.hstack([XI, XI.min(1, keepdims=True)])
    return labels, X, XI, picks


def count_block(a, R, recs, tgs):
    """-> report lines: the label rows used versus round 2's 982"""
    raw = p2.load_labels2(a.labels)
    cnt = {}
    for (b, t), d in raw.items():
        for r in d['rows']:
            k = (r['src'], 'vis' if r['vis'] else 'occl')
            cnt[k] = cnt.get(k, 0) + 1
    L = [f'label rows in the snapshot: {sum(cnt.values())} (round 2: 982), {len(raw)} targets']
    for k in sorted(cnt):
        L.append(f'  src={k[0]:8s} {k[1]:5s} {cnt[k]}')
    nt = sum(len(tg.f) for tg in tgs.values())
    L.append(
        f'truth rows (src user + prop_ok): {nt}; dropped prop rows (unconfirmed Pan Diff proposals): '
        f'{sum(tg.n_prop for tg in tgs.values())}; targets with a visible row: {len(tgs)}'
    )
    L.append(
        f'scored rows after each run seed (seed row not scored): vis {int(R.vis.sum())} '
        f'(src=user {int((R.vis & (R.src == "user")).sum())}), occl {int((~R.vis).sum())}; runs {len(recs)}'
    )
    L.append('per burst: truth rows (user / prop_ok), scored vis rows, runs')
    for b in R.bursts:
        m = R.burst == b
        L.append(
            f'  {b:22s} vis {int((m & R.vis).sum()):4d} (user {int((m & R.vis & (R.src == "user")).sum()):4d})'
            f' occl {int((m & ~R.vis).sum()):3d} runs {len({r["target"] for r in recs if r["burst"] == b})}'
        )
    return L


def table_block(title, R, labels, X, mask, base, extra=''):
    """-> report lines: per column the hit@1, hit@3, median error (burst-cluster bootstrap CIs) over the rows in mask, and
    the paired difference to column `base` with per-burst sign counts"""
    Xm, cl = X[mask], R.burst[mask]
    est, bs = p2.boot(Xm, cl, dict(h1=p2.hit(1.0), h3=p2.hit(3.0), md=p2.med))
    jb = labels.index(base)
    L = [f'{title} (rows {int(mask.sum())}, bursts {len(np.unique(cl))}){extra}', f'  paired = column minus {base}']
    for j, nm in enumerate(labels):
        row = (
            f'  {nm:9s} hit@1 {p2.f_ci(est["h1"], bs["h1"], j, scale=100)} hit@3 {p2.f_ci(est["h3"], bs["h3"], j, scale=100)}'
            f' med {np.nanmedian(Xm[:, j]):.2f}'
        )
        if j != jb:
            row += (
                f' | d hit@3 {p2.f_pair(est["h3"], bs["h3"], j, jb, scale=100)} {signs(Xm, cl, j, jb, 3.0)}'
                f' | d hit@1 {p2.f_pair(est["h1"], bs["h1"], j, jb, scale=100)} {signs(Xm, cl, j, jb, 1.0)}'
            )
        L.append(row)
    return L


def survival_block(R, labels, X):
    """-> report lines: vis frames before the first error above LOST_AT per run (first-loss survival of round 2) and the
    share of runs that stay within LOST_AT on every visible row (median and share of runs, CI over bursts for the share)"""
    runs = np.unique(R.run)
    first = np.full((len(runs), X.shape[1]), np.nan)
    allok = np.zeros((len(runs), X.shape[1]))
    bs = []
    for i, ri in enumerate(runs):
        m = R.run == ri
        Xr = X[m & R.vis]
        bs.append(R.burst[m][0])
        bad = Xr >= LOST_AT
        first[i] = np.where(bad.any(0), bad.argmax(0), len(Xr))
        allok[i] = ~bad.any(0)
    est, bb = p2.boot(allok, np.array(bs), dict(m=lambda X: X.mean(0)))
    L = [
        f'first-loss survival: vis frames before the first error >= {LOST_AT:g} % (median over {len(runs)} runs), share of runs never lost'
    ]
    for j, nm in enumerate(labels):
        L.append(
            f'  {nm:9s} median {np.median(first[:, j]):.1f}  never lost {p2.f_ci(est["m"], bb["m"], j, scale=100)} %'
        )
    return L


def recovery_block(R, labels, X):
    """-> report lines: occlusion episodes: share recovered within REC_WITHIN frames of the target being visible again,
    median delay (inf: never), share never recovered; paired against H3[L]"""
    bs, dl = episodes(R, X)
    if len(dl) == 0:
        return ['recovery: no episodes']
    rec = (dl <= REC_WITHIN).astype(float)
    nev = (~np.isfinite(dl)).astype(float)
    est, bb = p2.boot(rec, bs, dict(r=lambda X: X.mean(0)))
    est2, bb2 = p2.boot(nev, bs, dict(r=lambda X: X.mean(0)))
    jb = labels.index('H3[L]')
    L = [
        f'recovery after occlusion: {len(dl)} episodes in {len(np.unique(bs))} bursts; recovered = back within {LOST_AT:g} % '
        f'of the width on a visible row at most {REC_WITHIN} frames after the first visible row (a method that never left the '
        'target counts as delay 0)'
    ]
    for j, nm in enumerate(labels):
        row = (
            f'  {nm:9s} recovered<={REC_WITHIN} {p2.f_ci(est["r"], bb["r"], j, scale=100)} % median delay {np.median(dl[:, j]):.1f}'
            f' never {p2.f_ci(est2["r"], bb2["r"], j, scale=100)} %'
        )
        if j != jb:
            row += f' | d vs H3[L] {p2.f_pair(est["r"], bb["r"], j, jb, scale=100)} {signs(-dl, bs, j, jb, -REC_WITHIN - 0.5)}'
        L.append(row)
    return L


def box_block(R, labels, X):
    """-> report lines: hit within BOX_TOL of the box diagonal (rows of bursts that have a box target)"""
    m = R.vis & np.isfinite(R.tol)
    if not m.any():
        return []
    # error (% width) over the tolerance (% width): below 1 = hit
    Z = X[m] / R.tol[m][:, None]
    est, bs = p2.boot(Z, R.burst[m], dict(h=p2.hit(1.0)))
    jb = labels.index('H3[L]')
    L = [
        f'hit within {BOX_TOL:g} x box diagonal (rows {int(m.sum())}; bursts that have a box target: {sorted(set(R.burst[m]))})'
    ]
    for j, nm in enumerate(labels):
        row = f'  {nm:9s} {p2.f_ci(est["h"], bs["h"], j, scale=100)} %'
        if j != jb:
            row += f' | d vs H3[L] {p2.f_pair(est["h"], bs["h"], j, jb, scale=100)} {signs(Z, R.burst[m], j, jb, 1.0)}'
        L.append(row)
    return L


def config_block(R, picks):
    """-> report lines: every config's long-run pooled hit@1, hit@3, median error (in-sample, headline rows) and the LOBO
    pick of every family"""
    L = ['EVERY CONFIG (headline rows, in-sample): hit@1 % / hit@3 % / median % width']
    for nm in R.names:
        e = R.col(nm)[R.vis]
        L.append(f'  {nm:28s} {100 * (e < 1).mean():5.1f} {100 * (e < 3).mean():5.1f} {np.median(e):6.2f}')
    L.append('LOBO picks (held-out burst: config); in-sample pick last')
    for fam, (lobo, ins) in picks.items():
        L.append(f'  {fam}: ' + ', '.join(f'{b.split("-")[0]}: {c}' for b, c in lobo.items()) + f' | in-sample {ins}')
    return L


def lost_block(recs, R, picks, X, labels):
    """-> (lines, p, flag) the lost score study: AUC with burst CI of each feature and of the LOBO logistic on the
    visible rows (target: error above LOST_AT of the H3 pick); the claims-visible flag at FLAG_RECALL; false
    recovery (occlusion rows the flag calls visible)"""
    lobo_h3, lobo_m2 = picks['H3'][0], picks['M2'][0]
    F = features(recs, R, lobo_h3, lobo_m2)
    e3 = X[:, labels.index('H3[L]')]
    lost = e3 >= LOST_AT
    v = R.vis
    p, thr, _ = lost_lobo(F, lost, v, R.burst)
    L = [
        f'LOST SCORE: target = error >= {LOST_AT:g} % width of H3[L] on visible rows ({int(v.sum())} rows, {int(lost[v].sum())} lost, '
        f'{len(np.unique(R.burst[v]))} bursts); features from the H3[L] pick (fb, NCC score, peak ratio) and its '
        'disagreement with the M2[L] pick; AUC with burst bootstrap CI'
    ]
    sign = dict(fb=1, score=-1, logratio=-1, dis=1)
    for i, f in enumerate(FEATS):
        x = np.where(np.isfinite(F[:, i]), F[:, i], np.nanmedian(F[v, i]))
        est, lo, hi = p2.boot_auc(sign[f] * x[v], lost[v], R.burst[v])
        L.append(f'  {f:9s} AUC {est:.3f} [{lo:.3f}, {hi:.3f}]')
    est, lo, hi = p2.boot_auc(p[v], lost[v], R.burst[v])
    L.append(f'  logistic LOBO (all four) AUC {est:.3f} [{lo:.3f}, {hi:.3f}]')
    nf = ~np.isfinite(F).all(1)
    L.append(f'  rows with a missing feature: {int(nf[v].sum())} (replaced by the training median)')
    flag = np.array([p[i] >= thr[R.burst[i]] for i in range(len(p))])  # flag: "lost"
    ok = ~flag
    # recall of lost rows, false alarm on good rows, false recovery on occluded rows
    Y = np.stack([flag, flag, ~flag], 1).astype(float)
    for nm, sel, k in (('lost rows flagged lost (recall)', v & lost, 0), ('good rows flagged lost (false alarm)', v & ~lost, 1),
                       ('occluded rows called visible (false recovery)', ~v, 2)):  # fmt: skip
        est, bb = p2.boot(Y[sel][:, [k]], R.burst[sel], dict(m=lambda X: X.mean(0)))
        L.append(
            f'  flag at recall {FLAG_RECALL:g} on training: {nm} {p2.f_ci(est["m"], bb["m"], 0, scale=100)} % ({int(sel.sum())} rows)'
        )
    return L, p, flag


def prepare(a):
    """-> dict of the long-run results and the leave-one-burst-out lost model of every burst (shared by the B stages):
    recs, R, labels, X, picks, base (the in-sample H3 config the B stages carry), sec (the second tracker M2_r4), models
    {burst: ((mu, sd, w), median feature)}, thr {burst: flag threshold}"""
    with open(os.path.join(a.out, a.result), 'rb') as f:
        recs = pickle.load(f)
    tgs = load_targets(a.labels, burst_frames(a.root))
    R = Rows(recs, all_names3(), box_diag(tgs))
    labels, X, XI, picks = columns(R)
    F = features(recs, R, picks['H3'][0], picks['M2'][0])
    lost = X[:, labels.index('H3[L]')] >= LOST_AT
    p, thr, models = lost_lobo(F, lost, R.vis, R.burst)
    return dict(
        recs=recs,
        R=R,
        labels=labels,
        X=X,
        picks=picks,
        base=picks['H3'][1],
        sec=picks['M2'][1],
        models=models,
        thr=thr,
        tgs=tgs,
    )


def link_feats(P, FB, SC, AUX, P2, w):
    """-> (m, len(FEATS)) lost-score inputs of the frames of one carried link (base positions P and its FB, SC, AUX, the
    second tracker's positions P2 over the same frames; w the image width), as features()"""
    F = np.full((len(P), len(FEATS)), np.nan)
    F[:, 0] = np.log(0.01 + FB * 100.0 / w)
    F[:, 1] = SC
    F[:, 2] = np.where(np.isfinite(AUX), np.log(np.maximum(AUX, 1e-3)), np.nan)
    F[:, 3] = np.log(0.01 + np.hypot(*(P - P2).T) * 100.0 / w)
    return F


def link_prob(model, F):
    """-> lost probability of link frames; model = ((mu, sd, w), median feature) of lost_lobo"""
    mod, med = model
    return logit_apply(mod, np.where(np.isfinite(F), F, med))


def perr(p, c, w):
    """-> error % width of the point p against the truth centre c (inf for a NaN point)"""
    e = np.hypot(*(np.asarray(p, float) - np.asarray(c, float))) * 100.0 / w
    return float(e) if np.isfinite(e) else np.inf


# ---- B1: anchors every N frames, bidirectional carry ---------------------------------------------------------

ANCHOR_N = (40, 20, 10, 5)  # simulated anchor spacings (frames); None = the seed only
B1_BASE_ALT = 'M3_p128_s96_d'  # second base carry (rule near only)


def anchor_set(rec, N):
    """-> indices (into rec['frames']) of the simulated anchors: the first visible truth row, then the next visible row at
    least N frames after the previous anchor (N None: the seed only)"""
    vis = np.where(rec['vis'])[0]
    anc = [int(vis[0])]
    if N:
        for j in vis[1:]:
            if rec['frames'][j] - rec['frames'][anc[-1]] >= N:
                anc.append(int(j))
    return anc


def anchor_links(ctx, rec, anc, base, sec, model):
    """-> (af, ap, L): anchor frames, anchor truth points and the links L[(i, dirn)] of every anchor i carried forward to
    the next anchor (or the burst end) and backward to the previous one: P (base carry), P2 (second tracker), Pm (M3
    alt), Pa (M0a pan carry), p (lost probability of the base frames of the link)"""
    fr, w = rec['frames'], rec['w']
    af = [int(fr[j]) for j in anc]
    ap = [rec['truth'][j].copy() for j in anc]
    L = {}  # (i, dirn) -> link dict
    for i in range(len(af)):
        for d in (1, -1):
            if d == 1:
                ns = (af[i + 1] if i + 1 < len(af) else ctx.n - 1) - af[i]
            else:
                if i == 0:
                    continue
                ns = af[i] - af[i - 1]
            P, FB, SC, AUX = carry3(ctx, base, af[i], ap[i], d, ns)
            P2 = carry3(ctx, sec, af[i], ap[i], d, ns)[0]
            Pm = carry3(ctx, B1_BASE_ALT, af[i], ap[i], d, ns)[0]
            Pa = carry3(ctx, 'M0a', af[i], ap[i], d, ns)[0]
            L[(i, d)] = dict(P=P, P2=P2, Pm=Pm, Pa=Pa, p=link_prob(model, link_feats(P, FB, SC, AUX, P2, w)))
    return af, ap, L


def b1_run(ctx, rec, N, base, sec, model):
    """-> list of row dicts (frame, src, errors % width per variant) of the visible non-anchor truth rows of one run with
    anchors every N frames. Variants: fwd (carry from the previous anchor only), near (nearer anchor's link, as
    motion.anchor / _merge_ends), conf (the link with the lower lost probability), link_oracle (best of the two links per
    frame), interp (linear between anchors in the image, static after the last), winterp (linear in the pan-cancelled
    world through the KLT affine), near_m3 (near with the M3 base carry instead of H3)"""
    fr, w = rec['frames'], rec['w']
    anc = anchor_set(rec, N)
    af, ap, L = anchor_links(ctx, rec, anc, base, sec, model)
    rows = []
    aset = set(anc)
    for j in np.where(rec['vis'])[0]:
        if j in aset or j == 0:
            continue
        k = int(fr[j])
        i = max(x for x in range(len(af)) if af[x] <= k)
        c = rec['truth'][j]
        f = L[(i, 1)]
        a_ = k - af[i]
        pf, pmf, prf = f['P'][a_], f['Pm'][a_], f['p'][a_]
        e = dict(fwd=perr(pf, c, w))
        if i + 1 < len(af):
            b_ = af[i + 1] - k
            bk = L[(i + 1, -1)]
            pb, pmb, prb = bk['P'][b_], bk['Pm'][b_], bk['p'][b_]
            nearb = b_ < a_
            e['near'] = perr(pb if nearb else pf, c, w)
            e['near_m3'] = perr(pmb if nearb else pmf, c, w)
            e['conf'] = perr(pb if prb < prf else pf, c, w)
            e['link_oracle'] = min(perr(pf, c, w), perr(pb, c, w))
            t = (k - af[i]) / float(af[i + 1] - af[i])
            e['interp'] = perr((1 - t) * ap[i] + t * ap[i + 1], c, w)
            wa = (1 - t) * ctx.world(af[i], k, ap[i]) + t * ctx.world(af[i + 1], k, ap[i + 1])
            e['winterp'] = perr(wa, c, w)
        else:
            e['near'] = e['conf'] = e['link_oracle'] = e['fwd']
            e['near_m3'] = perr(pmf, c, w)
            e['interp'] = perr(ap[i], c, w)
            e['winterp'] = perr(ctx.world(af[i], k, ap[i]), c, w)
        rows.append(dict(burst=rec['burst'], tgt=f'{rec["burst"]}/{rec["target"]}', N=N, f=k, src=str(rec['src'][j]),
                         e=e, n_anchor=len(anc), tolpx=None))  # fmt: skip
    return rows


def anchors_burst(args):
    root, out, burst, recs, base, sec, model = args
    ctx = Ctx3(root, out, burst)
    rows = []
    for rec in recs:
        for N in (None,) + ANCHOR_N:
            rows += b1_run(ctx, rec, N, base, sec, model)
    print(f'{burst}: {len(rows)} rows', flush=True)
    return rows


def anchors_stage(a):
    """B1 -> OUT/anchors3.pkl"""
    from multiprocessing import Pool

    P_ = prepare(a)
    bursts = P_['R'].bursts
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    jobs = [
        (a.root, a.out, b, [r for r in P_['recs'] if r['burst'] == b], P_['base'], P_['sec'], P_['models'][b])
        for b in bursts
    ]
    t0 = time.perf_counter()
    with Pool(min(len(jobs), a.jobs)) as pool:
        res = pool.map(anchors_burst, jobs, chunksize=1)
    rows = [r for rr in res for r in rr]
    with open(os.path.join(a.out, 'anchors3.pkl'), 'wb') as f:
        pickle.dump(dict(rows=rows, base=P_['base'], sec=P_['sec']), f)
    print(f'{len(rows)} rows, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- B2: offline trajectory solver (dynamic programming over per-frame candidates) --------------------------

DP_LAM = (0.0, 0.2, 0.5, 1.0, 2.0)  # weight of the world-path acceleration cost per % of the width (0: unary only)
DP_COCC = (0.5, 0.8, 1.0)  # unary cost of the occluded state (1.0: as dear as a candidate with no match at all)
DP_CAP = 3.0  # acceleration cost saturates at this many % of the width
DP_K = 4  # NCC peaks per frame (against the template bank)
DP_WIN = 0.10  # NCC search half-window around the pan-predicted point, share of the width
DP_SEP = 8  # peak suppression radius (1/2 px)
DP_MINSC = 0.3  # NCC peaks below this score are not candidates
DP_DEDUP = 0.002  # candidates closer than this share of the width are merged (the lower unary stays)
DP_S = 16  # states per frame (occluded state included)
DP_CFGS = [(lam, cocc, aff) for lam in DP_LAM for cocc in DP_COCC for aff in (True, False) if lam > 0 or aff]


def cum_maps(ctx, aff):
    """-> (n, 2, 3) maps of frame k coordinates into frame 0 coordinates through the backgrounds: the KLT affine (aff) or
    the Pan Diff translation. This is the pan-cancelled world of the burst."""
    M = np.zeros((ctx.n, 2, 3))
    M[0] = [[1, 0, 0], [0, 1, 0]]
    for k in range(ctx.n - 1):
        B = ctx.Ainv[k] if aff else np.array([[1, 0, -ctx.pan[k + 1, 0]], [0, 1, -ctx.pan[k + 1, 1]]], float)
        M[k + 1, :, :2] = M[k, :, :2] @ B[:, :2]
        M[k + 1, :, 2] = M[k, :, :2] @ B[:, 2] + M[k, :, 2]
    return M


def peaks(m, K, sep, minsc):
    """-> up to K (row, col, score) local maxima of the map m, each at least sep cells from the earlier ones"""
    m = m.copy()
    out = []
    for _ in range(K):
        i = int(np.argmax(m))
        u, v = divmod(i, m.shape[1])
        sc = float(m[u, v])
        if sc < minsc:
            break
        r, c, sc = pe._peak(m, (max(0, u - 1), min(m.shape[0], u + 2), max(0, v - 1), min(m.shape[1], v + 2)))
        out.append((r, c, sc))
        m[max(0, u - sep) : u + sep + 1, max(0, v - sep) : v + sep + 1] = -1.0
    return out


def b2_frames(ctx, rec, anc, af, ap, L):
    """-> {frame k: (pos (S, 2) full px, unary (S,), occl (S,) bool, hard bool)} the candidate states of every frame of the
    run from the first anchor to the burst end. State 0 is the occluded state (position = the nearer link's base
    position, the unary is filled in at solve time). Others: the links' base / M2 / pan points, the static point, the
    pan-cancelled interpolation (with a next anchor), and the top DP_K NCC peaks against the template bank (the anchors'
    templates) in a window of DP_WIN around the pan-predicted point; unary = 1 - best NCC score at the point."""
    w, s, o = ctx.w, 128, 64
    R = int(DP_WIN * w / ctx.s2)
    bank = []
    for i in range(len(af)):
        pc = ap[i] / ctx.s2
        c = (int(round(pc[0])), int(round(pc[1])))
        bank.append((pe._crop(ctx.g2[af[i]], c[0] - o, c[1] - o, s, s), pc - np.array(c)))
    out = {}
    for k in range(af[0], ctx.n):
        i = max(x for x in range(len(af)) if af[x] <= k)
        if af[i] == k:
            out[k] = (np.array([ap[i], ap[i]]), np.zeros(2), np.array([False, False]), True)
            continue
        a_ = k - af[i]
        lf = L[(i, 1)]
        src = [lf['P'][a_], lf['P2'][a_], lf['Pa'][a_], ap[i]]
        near = lf['P'][a_]
        use = [i]
        if i + 1 < len(af):
            lb = L[(i + 1, -1)]
            b_ = af[i + 1] - k
            src += [lb['P'][b_], lb['P2'][b_], lb['Pa'][b_]]
            t = (k - af[i]) / float(af[i + 1] - af[i])
            src.append((1 - t) * ctx.world(af[i], k, ap[i]) + t * ctx.world(af[i + 1], k, ap[i + 1]))
            if b_ < a_:
                near = lb['P'][b_]
            use.append(i + 1)
        if 0 not in use:
            use.append(0)
        ctr = lf['Pa'][a_] / ctx.s2
        q = (int(round(ctr[0])), int(round(ctr[1])))
        region = pe._crop(ctx.g2[k], q[0] - R - o, q[1] - R - o, s + 2 * R, s + 2 * R)
        maps = pe._maps(region, [bank[x][0] for x in use], s, R)
        cand = [np.asarray(x, float) for x in src]
        for mp, x in zip(maps, use):
            for r, c, sc in peaks(mp, DP_K, DP_SEP, DP_MINSC):
                cand.append((np.array([q[0] - R + c, q[1] - R + r]) + bank[x][1]) * ctx.s2)
        pos = np.array([c for c in cand if np.isfinite(c).all()])
        # unary: 1 - the best NCC score of the bank in the 5 x 5 cells around the point
        sc = np.zeros(len(pos))
        for mp, x in zip(maps, use):
            cc = pos / ctx.s2 - bank[x][1] - np.array([q[0] - R, q[1] - R])
            ci, ri = np.round(cc[:, 0]).astype(int), np.round(cc[:, 1]).astype(int)
            for n_ in range(len(pos)):
                if 2 <= ci[n_] < 2 * R - 1 and 2 <= ri[n_] < 2 * R - 1:
                    sc[n_] = max(sc[n_], float(mp[ri[n_] - 2 : ri[n_] + 3, ci[n_] - 2 : ci[n_] + 3].max()))
        u = 1.0 - np.clip(sc, 0.0, 1.0)
        keep = []
        for n_ in np.argsort(u, kind='stable'):
            if all(np.hypot(*(pos[n_] - pos[m_])) > DP_DEDUP * w for m_ in keep):
                keep.append(n_)
        keep = keep[: DP_S - 1]
        pos = np.vstack([near[None], pos[keep]])
        u = np.concatenate([[1.0], u[keep]])
        occ = np.zeros(len(pos), bool)
        occ[0] = True
        out[k] = (pos, u, occ, False)
    return out


def dp_solve(frames, Mw, lam, cocc, w, ks):
    """-> {frame k: (state index, position (2,), occluded bool)} the minimum-cost path through the candidate states ks
    (consecutive frames) with the unary costs (occluded state: cocc) and the second-order world-path cost
    lam * min(|W_{t+1} - 2 W_t + W_{t-1}| in % width, DP_CAP) of every state triple none of which is occluded (Mw: frame
    -> frame 0 maps). Dynamic programming over (previous, current) state pairs; numpy only."""
    m = len(ks)
    S = DP_S
    pos = np.zeros((m, S, 2))
    wd = np.zeros((m, S, 2))
    un = np.full((m, S), np.inf)
    oc = np.zeros((m, S), bool)
    for t, k in enumerate(ks):
        p_, u_, o_, _ = frames[k]
        n = len(p_)
        pos[t, :n] = p_
        wd[t, :n] = p_ @ Mw[k][:, :2].T + Mw[k][:, 2]
        un[t, :n] = np.where(o_, cocc, u_)
        oc[t, :n] = o_
    back = np.zeros((m, S, S), int)
    V = np.full((S, S), np.inf)
    V[0] = un[0]  # first frame: V[0, j] with a dummy previous state 0 (the first frame has one real state)
    first = un[0].copy()
    if m == 1:
        j = int(np.argmin(first))
        return {ks[0]: (j, pos[0, j], bool(oc[0, j]))}
    V = first[:, None] + un[1][None, :]  # (i at t=0, j at t=1)
    for t in range(2, m):
        # tri[h, i, j]
        d = wd[t - 2][:, None, None, :] - 2 * wd[t - 1][None, :, None, :] + wd[t][None, None, :, :]
        c = lam * np.minimum(np.hypot(d[..., 0], d[..., 1]) * 100.0 / w, DP_CAP)
        free = oc[t - 2][:, None, None] | oc[t - 1][None, :, None] | oc[t][None, None, :]
        c = np.where(free, 0.0, c)
        tot = V[:, :, None] + c  # (h, i, j)
        back[t] = np.argmin(tot, 0)  # best h for (i, j)
        V = np.min(tot, 0) + un[t][None, :]
    i, j = np.unravel_index(int(np.argmin(V)), V.shape)
    path = [0] * m
    path[m - 1], path[m - 2] = int(j), int(i)
    for t in range(m - 1, 1, -1):
        path[t - 2] = int(back[t, path[t - 1], path[t]])
    return {ks[t]: (path[t], pos[t, path[t]], bool(oc[t, path[t]])) for t in range(m)}


def b2_rows(ctx, rec, N, base, sec, model, Mw):
    """-> row dicts of every labelled non-anchor truth row of one run with the DP errors of every DP_CFGS entry (e: {cfg:
    error % width}, occl: {cfg: claims occluded}), anchors as hard constraints (the seed only for N None)"""
    w = rec['w']
    anc = anchor_set(rec, N)
    af, ap, L = anchor_links(ctx, rec, anc, base, sec, model)
    fr = fr_ = rec['frames']
    frames = b2_frames(ctx, rec, anc, af, ap, L)
    ks = list(range(af[0], ctx.n))
    sols = {cfg: dp_solve(frames, Mw[cfg[2]], cfg[0], cfg[1], w, ks) for cfg in DP_CFGS}
    aset = set(anc)
    rows = []
    for j in range(1, len(fr_)):
        if not rec['lab'][j] or j in aset:
            continue
        k = int(fr_[j])
        e, oc = {}, {}
        for cfg, sol in sols.items():
            st, p, o = sol[k]
            e[cfg] = perr(p, rec['truth'][j], w) if rec['vis'][j] else np.nan
            oc[cfg] = o
        rows.append(dict(burst=rec['burst'], tgt=f'{rec["burst"]}/{rec["target"]}', N=N, f=k, src=str(rec['src'][j]),
                         vis=bool(rec['vis'][j]), e=e, occl=oc, n_anchor=len(anc)))  # fmt: skip
    return rows


def dp_burst(args):
    root, out, burst, recs, base, sec, model = args
    ctx = Ctx3(root, out, burst)
    Mw = {True: cum_maps(ctx, True), False: cum_maps(ctx, False)}
    rows = []
    t0 = time.perf_counter()
    for rec in recs:
        for N in (None,) + ANCHOR_N:
            rows += b2_rows(ctx, rec, N, base, sec, model, Mw)
    print(f'{burst}: {len(rows)} rows, {time.perf_counter() - t0:.0f} s', flush=True)
    return rows


def dp_stage(a):
    """B2 -> OUT/dp3.pkl"""
    from multiprocessing import Pool

    P_ = prepare(a)
    bursts = P_['R'].bursts
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    jobs = [
        (a.root, a.out, b, [r for r in P_['recs'] if r['burst'] == b], P_['base'], P_['sec'], P_['models'][b])
        for b in bursts
    ]
    t0 = time.perf_counter()
    with Pool(min(len(jobs), a.jobs)) as pool:
        res = pool.map(dp_burst, jobs, chunksize=1)
    rows = [r for rr in res for r in rr]
    with open(os.path.join(a.out, 'dp3.pkl'), 'wb') as f:
        pickle.dump(dict(rows=rows, base=P_['base'], sec=P_['sec']), f)
    print(f'{len(rows)} rows, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- B3: online re-acquisition ------------------------------------------------------------------------------

RQ_WIN = 0.15  # search half-window around the pan-carried last confident point, share of the width
RQ_TAU = (0.5, 0.65, 0.8)  # NCC acceptance scores
RQ_THR = ('flag', 'half')  # lost-probability trigger: the burst's flag threshold (80 % recall) or 0.5
RQ_CFGS = [(t, h) for t in RQ_TAU for h in RQ_THR]
RQ_V0, RQ_V1 = (
    2.0,
    1.5,
)  # accepted jump from the pan-carried last confident point: at most max(RQ_V0, RQ_V1 * frames) % width


def reacq_run(ctx, rec, base, sec, model, thr, cfg):
    """-> (P (m, 2), n_accepts, accepts [(frame index, new point)]) of the base tracker carried forward from the seed with
    online re-acquisition. A frame is flagged when its lost probability (LOBO model of the burst, features of the base and
    second tracker) exceeds the trigger. Then the template bank (seed template and the template of the last confident
    frame) is searched in a window of RQ_WIN around the last confident point carried through the affine background; the
    best NCC peak is accepted when its score is at least tau and it lies within max(RQ_V0, RQ_V1 * frames since) % width of
    that carried point (world-path plausibility). Both trackers restart at an accepted point. cfg = (tau, trigger)."""
    tau, trig = cfg
    tv = thr if trig == 'flag' else 0.5
    w, s, o = ctx.w, 128, 64
    R = int(RQ_WIN * w / ctx.s2)
    fr = rec['frames']
    k0 = int(fr[0])
    p0 = rec['truth'][0].copy()
    t1, t2 = build3(base), build3(sec)
    s1, s2_ = t1.start(ctx, k0, p0), t2.start(ctx, k0, p0)

    def cut(k, p):
        pc = p / ctx.s2
        c = (int(round(pc[0])), int(round(pc[1])))
        return pe._crop(ctx.g2[k], c[0] - o, c[1] - o, s, s), pc - np.array(c)

    seed = cut(k0, p0)
    conf = seed
    qw, kc = p0.copy(), k0
    p, p2_ = p0.copy(), p0.copy()
    P = np.full((len(fr), 2), np.nan)
    P[0] = p0
    acc = []
    for j in range(1, len(fr)):
        k = int(fr[j])
        p, fb, sc = t1.step(ctx, s1, k - 1, p, 1)
        aux = t1.aux(s1)
        p2_ = t2.step(ctx, s2_, k - 1, p2_, 1)[0]
        qw = ctx.step_pt(k - 1, 1, qw, True)
        pl = float(
            link_prob(model, link_feats(p[None], np.array([fb]), np.array([sc]), np.array([aux]), p2_[None], w))[0]
        )
        if pl <= tv:
            qw, kc = p.copy(), k
            conf = cut(k, p)
        elif np.isfinite(qw).all():
            q = (int(round(qw[0] / ctx.s2)), int(round(qw[1] / ctx.s2)))
            region = pe._crop(ctx.g2[k], q[0] - R - o, q[1] - R - o, s + 2 * R, s + 2 * R)
            maps = pe._maps(region, [seed[0], conf[0]], s, R)
            best = None
            for mp, tpl in zip(maps, (seed, conf)):
                r, c, scr = pe._peak(mp)
                if best is None or scr > best[0]:
                    best = (scr, (np.array([q[0] - R + c, q[1] - R + r]) + tpl[1]) * ctx.s2)
            scr, pf = best
            if scr >= tau and np.hypot(*(pf - qw)) * 100.0 / w <= max(RQ_V0, RQ_V1 * (k - kc)):
                p, p2_ = pf.copy(), pf.copy()
                s1, s2_ = t1.start(ctx, k, p), t2.start(ctx, k, p2_)
                qw, kc = p.copy(), k
                conf = cut(k, p)
                acc.append((j, pf.copy()))
        P[j] = p
    return P, len(acc), acc


def reacq_burst(args):
    root, out, burst, recs, base, sec, model, thr = args
    ctx = Ctx3(root, out, burst)
    rows, ev = [], []
    t0 = time.perf_counter()
    for rec in recs:
        w = rec['w']
        tgt = f'{rec["burst"]}/{rec["target"]}'
        runs = {None: rec['m'][base][0]}
        for cfg in RQ_CFGS:
            P, n_acc, acc = reacq_run(ctx, rec, base, sec, model, thr, cfg)
            runs[cfg] = P
            ev.append(dict(tgt=tgt, burst=burst, cfg=cfg, n=n_acc, good=sum(1 for j, pf in acc if perr(pf, rec['truth'][j], w) < LOST_AT if rec['vis'][j]), vis=sum(1 for j, pf in acc if rec['vis'][j]), base_good=sum(1 for j, pf in acc if rec['vis'][j] and perr(rec['m'][base][0][j], rec['truth'][j], w) < LOST_AT)))  # fmt: skip
        for j in range(1, len(rec['frames'])):
            if not rec['lab'][j]:
                continue
            rows.append(dict(burst=burst, tgt=tgt, f=int(rec['frames'][j]), src=rec['src'][j], vis=bool(rec['vis'][j]),
                             e={c: (perr(P[j], rec['truth'][j], w) if rec['vis'][j] else np.nan) for c, P in runs.items()}))  # fmt: skip
    print(f'{burst}: {len(rows)} rows, {time.perf_counter() - t0:.0f} s', flush=True)
    return rows, ev


def reacq_stage(a):
    """B3 -> OUT/reacq3.pkl"""
    from multiprocessing import Pool

    P_ = prepare(a)
    bursts = P_['R'].bursts
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    jobs = [
        (
            a.root,
            a.out,
            b,
            [r for r in P_['recs'] if r['burst'] == b],
            P_['base'],
            P_['sec'],
            P_['models'][b],
            P_['thr'][b],
        )
        for b in bursts
    ]
    t0 = time.perf_counter()
    with Pool(min(len(jobs), a.jobs)) as pool:
        res = pool.map(reacq_burst, jobs, chunksize=1)
    rows = [r for rr in res for r in rr[0]]
    ev = [e for rr in res for e in rr[1]]
    with open(os.path.join(a.out, 'reacq3.pkl'), 'wb') as f:
        pickle.dump(dict(rows=rows, ev=ev, base=P_['base'], sec=P_['sec']), f)
    print(f'{len(rows)} rows, {time.perf_counter() - t0:.0f} s', flush=True)


def b3_block(a):
    """-> report lines of the B3 re-acquisition study from OUT/reacq3.pkl (empty when missing)"""
    pth = os.path.join(a.out, 'reacq3.pkl')
    if not os.path.exists(pth):
        return []
    d = pickle.load(open(pth, 'rb'))
    rows = [r for r in d['rows'] if r['vis']]
    cl = np.array([r['burst'] for r in rows])
    cfgs = RQ_CFGS
    E = np.array([[r['e'][c] for c in cfgs] for r in rows])
    E0 = np.array([r['e'][None] for r in rows])
    bursts = list(dict.fromkeys(cl))

    def pick(m):
        return int(np.lexsort((-(E[m] < 1).mean(0), -(E[m] < 3).mean(0)))[0])

    lo, ch = np.empty(len(rows)), {}
    for b in bursts:
        j = pick(cl != b)
        ch[b] = cfgs[j]
        lo[cl == b] = E[cl == b, j]
    js = pick(np.ones(len(rows), bool))
    X = np.column_stack([E0, lo, E[:, js]])
    est, bs = p2.boot(X, cl, dict(h1=p2.hit(1.0), h3=p2.hit(3.0)))
    L = [
        f'B3 RE-ACQUISITION (online): base {d["base"]} with second tracker {d["sec"]}; trigger = LOBO lost probability above the '
        f'burst flag threshold or 0.5; wide search of the bank (seed + last confident template) within {RQ_WIN * 100:.0f} % width '
        f'of the pan-carried last confident point; accepted at NCC >= tau and within max({RQ_V0:g}, {RQ_V1:g} x frames) % width '
        f'of it; long run, seed only; rows {len(rows)}; cfg = (tau, trigger); picks LOBO on pooled hit@3 (ties hit@1)',
        f'  in-sample cfg {cfgs[js]}; held-out cfgs {sorted({str(v) for v in ch.values()})}',
    ]
    for j, nm in enumerate(['base without re-acquisition', 're-acq held-out pick', 're-acq in-sample pick']):
        row = f'    {nm:30s} hit@1 {p2.f_ci(est["h1"], bs["h1"], j, scale=100)} hit@3 {p2.f_ci(est["h3"], bs["h3"], j, scale=100)}'
        if j:
            row += f' | minus base hit@3 {p2.f_pair(est["h3"], bs["h3"], j, 0, scale=100)} {signs(X, cl, j, 0, 3.0)}'
        L.append(row)
    L.append('  all configs in sample, hit@3 % and paired gain over the base (hit@3 pp [CI]):')
    for i, c in enumerate(cfgs):
        Xc = np.column_stack([E0, E[:, i]])
        e2, b2 = p2.boot(Xc, cl, dict(h3=p2.hit(3.0)))
        L.append(
            f'    {str(c):18s} hit@3 {100 * (E[:, i] < 3).mean():.1f}, gain {p2.f_pair(e2["h3"], b2["h3"], 1, 0, scale=100)} {signs(Xc, cl, 1, 0, 3.0)}'
        )
    ev = [e for e in d['ev'] if e['cfg'] == cfgs[js]]
    L.append(
        f'  accepts of the in-sample cfg: {sum(e["n"] for e in ev)} over {len(ev)} runs; of those on visible truth rows '
        f'{sum(e["vis"] for e in ev)}, of which within 3 % after re-acquisition {sum(e["good"] for e in ev)} and within 3 % already '
        f'with the base alone {sum(e["base_good"] for e in ev)} (harm = base good, re-acquired point bad is in the gain above)'
    )
    return L


# ---- strips ---------------------------------------------------------------------------------------------------

STRIP_JOBS = (('tern-flight-0807', 2), ('wagtail-flight-0503', 2), ('wagtail-flight-0503', 3), ('soccer-0613', 2))
STRIP_STEP = 3  # every 3rd frame of the long run
STRIP_PX = 280  # cell side in px


def strips_stage(a):
    """one PNG per STRIP_JOBS entry in OUT/strips3: the seed-only long run of the target (the first visible label is the
    seed), every STRIP_STEP-th frame, a crop around the user's item (green = user dot or box; src prop_ok: dark green).
    Methods: M0 white, M0a grey, M2_r4 cyan, M3[L] magenta, H3[L] blue, H3a[L] red, T3pan[L] orange (held-out is not
    available per row here, so the in-sample picks of the families), the B2 solver (seed-only in-sample config) yellow
    with a filled square where it claims the occluded state; box targets draw each method's box at the seed size"""
    from PIL import Image, ImageDraw

    P_ = prepare(a)
    dp = pickle.load(open(os.path.join(a.out, 'dp3.pkl'), 'rb'))['rows']
    rr = [r for r in dp if r['N'] is None and r['vis']]
    cfgs = DP_CFGS
    E = np.array([[r['e'][c] for c in cfgs] for r in rr])
    cfg = cfgs[int(np.lexsort((-(E < 1).mean(0), -(E < 3).mean(0)))[0])]
    os.makedirs(os.path.join(a.out, 'strips3'), exist_ok=True)
    pk = {f: P_['picks'][f][1] for f in P_['picks']}
    meth = [('M0', (255, 255, 255)), ('M0a', (160, 160, 160)), ('M2_r4', (0, 220, 255)), (pk['M3'], (255, 0, 255)),
            (P_['base'], (90, 120, 255)), (pk['H3a'], (255, 60, 60)), (pk['T3pan'], (255, 150, 0))]  # fmt: skip
    print('B2 config', cfg, 'methods', [m for m, _ in meth])
    for b, t in STRIP_JOBS:
        cand = [r for r in P_['recs'] if r['burst'] == b and r['target'] == t]
        if not cand:
            print('no run', b, t)
            continue
        r = cand[0]
        ctx = Ctx3(a.root, a.out, b)
        box = r['kind'] == 'box'
        tb0 = r['truthbox'][0]
        size0 = (tb0[2] - tb0[0], tb0[3] - tb0[1]) if box and np.isfinite(tb0[0]) else None
        box = size0 is not None
        anc = anchor_set(r, None)
        af, ap, L_ = anchor_links(ctx, r, anc, P_['base'], P_['sec'], P_['models'][b])
        sol = dp_solve(
            b2_frames(ctx, r, anc, af, ap, L_), cum_maps(ctx, cfg[2]), cfg[0], cfg[1], r['w'], list(range(af[0], ctx.n))
        )
        cells = []
        last = np.array([np.nan, np.nan])
        for j in range(0, len(r['frames']), STRIP_STEP):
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
            sc = STRIP_PX / (2 * hh)
            im = (
                Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
                .convert('RGB')
                .resize((STRIP_PX, STRIP_PX), Image.BILINEAR)
            )
            d = ImageDraw.Draw(im)

            def xy(p):
                return ((p[0] / ctx.s2 - (ci - hh)) * sc, (p[1] / ctx.s2 - (cj - hh)) * sc)

            def mark(p, col, filled=False):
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
                if filled:
                    d.rectangle([x - 5, y - 5, x + 5, y + 5], fill=col)

            for nm, col in meth:
                p = r['m'][nm][0][j]
                if np.isfinite(p[0]):
                    mark(p, col)
            if k in sol:
                _, pd_, oc = sol[k]
                mark(pd_, (255, 255, 0), oc)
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
        sheet = Image.new('RGB', (STRIP_PX * per_row, STRIP_PX * len(rows) + 18), (0, 0, 0))
        for ri, row in enumerate(rows):
            for cj_, im in enumerate(row):
                sheet.paste(im, (cj_ * STRIP_PX, 18 + ri * STRIP_PX))
        d = ImageDraw.Draw(sheet)
        d.text((4, 3), f'{b} t{t} ({"box" if box else "dot"}) green = user item;', fill=(0, 255, 0))
        x = 330
        for nm, col in meth + [('B2 DP (filled = occluded)', (255, 255, 0))]:
            d.text((x, 3), nm, fill=col)
            x += 7 * len(nm) + 12
        out = os.path.join(a.out, 'strips3', f'{b}-t{t}.png')
        sheet.save(out)
        print(out)


# ---- timings --------------------------------------------------------------------------------------------------


def timing_stage(a):
    """ms per frame of the pan estimators (round 2 cache meta: Pan Diff, KLT library; round 3: KLT with the affine, library
    and wall) and ms per step of every carried method (time.perf_counter around tracker.step, one process, one run per
    burst: the first target of each burst in --only, default all), plus one re-acquisition search and one DP solve ->
    OUT/timing3.txt"""
    import json

    bursts = [b for b in sorted(burst_frames(a.root)) if not a.only or b in a.only.split(',')]
    methods = [
        'M0',
        'M0a',
        'M2_r4',
        'M3_p128_s96_d',
        'M3a_p128_s96_d',
        'H1_r4_s64',
        'H3_r4_b4_n3_s32',
        'H3a_r4_b4_n3_s32',
        'T3_pan_s96_a30_t70',
        'T3_h2_s32_a30_t70',
    ]
    L = ['TIMINGS (time.perf_counter, one process, this machine, numpy FFT/cumsum; sharplib KLT via ctypes)', '']
    acc = {m: [] for m in methods}
    pdiff, klt2, klt3, wall3 = [], [], [], []
    tg_ = load_targets(a.labels, burst_frames(a.root))
    for b in bursts:
        meta = json.load(open(os.path.join(a.root, 'cache', b, 'meta.json')))
        pdiff.append(meta['ms_pdiff'])
        klt2.append(meta['ms_klt'])
        z = np.load(os.path.join(a.out, 'cache3', b, 'klt_aff.npz'))
        klt3.append(float(z['ms']))
        wall3.append(float(z['wall_ms']))
        ctx = Ctx3(a.root, a.out, b)
        tg = next(t for (bb, _), t in tg_.items() if bb == b)
        k0 = int(tg.f[tg.vis][0])
        p0 = tg.c[tg.at(k0)].copy()
        for m in methods:
            if m == 'M0':
                continue
            tk = build3(m)
            st = tk.start(ctx, k0, p0)
            p = p0.copy()
            ts = []
            for k in range(k0, min(ctx.n - 1, k0 + 20)):
                t0 = time.perf_counter()
                p, _, _ = tk.step(ctx, st, k, p, 1)
                ts.append((time.perf_counter() - t0) * 1000)
            acc[m].append(float(np.median(ts)))
    L.append(
        f'per frame, median over {len(bursts)} bursts: Pan Diff {np.median(pdiff):.1f} ms (round 2 meta), KLT library {np.median(klt2):.1f} ms (round 2 meta), KLT + RANSAC affine library {np.median(klt3):.1f} ms and wall {np.median(wall3):.1f} ms (this round, perf_counter around klt_run / frames)'
    )
    L.append(
        'per step (ms, median of the first 20 steps of one run per burst, median over bursts; step cost only, the frame cache is read from memory):'
    )
    for m in methods:
        if acc[m]:
            L.append(f'  {m:22s} {np.median(acc[m]):8.2f}')
    with open(os.path.join(a.out, 'timing3.txt'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    print('\n'.join(L))


B1_VARIANTS = ['fwd', 'near', 'conf', 'link_oracle', 'near_m3', 'interp', 'winterp']


def b1_block(a):
    """-> report lines of the B1 anchors study from OUT/anchors3.pkl (empty when missing)"""
    pth = os.path.join(a.out, 'anchors3.pkl')
    if not os.path.exists(pth):
        return []
    d = pickle.load(open(pth, 'rb'))
    rows = d['rows']
    L = [
        f'B1 ANCHORS: simulated anchors (truth rows) every N frames plus the seed; bidirectional H3 carry ({d["base"]}), second '
        f'tracker {d["sec"]} for the confidence rule; only non-anchor visible truth rows are scored (they differ between N); '
        'clicks = anchors per target incl. the seed; hit % of rows, CI over bursts',
        '  variants: fwd = previous anchor only; near = nearer anchor link; conf = lower LOBO lost probability; link_oracle = best '
        'of the two links; near_m3 = near with the M3 carry; interp = linear in the image; winterp = linear in the pan-cancelled '
        'world',
    ]
    for N in (None,) + ANCHOR_N:
        rr = [r for r in rows if r['N'] == N]
        if not rr:
            continue
        X = np.array([[r['e'][v] for v in B1_VARIANTS] for r in rr])
        cl = np.array([r['burst'] for r in rr])
        ntg = len({r['tgt'] for r in rr})
        clicks = np.mean([r['n_anchor'] for r in {(r['tgt'], r['n_anchor']): r for r in rr}.values()])
        est, bs = p2.boot(X, cl, dict(h1=p2.hit(1.0), h3=p2.hit(3.0)))
        L.append(f'  N = {N if N else "seed only"}: rows {len(rr)}, targets {ntg}, clicks per target {clicks:.1f}')
        jc, jw, ji = B1_VARIANTS.index('conf'), B1_VARIANTS.index('winterp'), B1_VARIANTS.index('interp')
        for j, v in enumerate(B1_VARIANTS):
            row = f'    {v:12s} hit@1 {p2.f_ci(est["h1"], bs["h1"], j, scale=100)} hit@3 {p2.f_ci(est["h3"], bs["h3"], j, scale=100)}'
            if v == 'conf' and N:
                row += (
                    f' | conf - winterp hit@1 {p2.f_pair(est["h1"], bs["h1"], jc, jw, scale=100)} {signs(X, cl, jc, jw, 1.0)}'
                    f' | conf - interp hit@1 {p2.f_pair(est["h1"], bs["h1"], jc, ji, scale=100)} {signs(X, cl, jc, ji, 1.0)}'
                )
            L.append(row)
    L.append('  anchor curve (hit@1 %, conf vs winterp vs interp, against clicks per target): see the N blocks above')
    return L


def b2_block(a):
    """-> report lines of the B2 trajectory solver from OUT/dp3.pkl joined with OUT/anchors3.pkl (empty when missing)"""
    pd_, pa_ = os.path.join(a.out, 'dp3.pkl'), os.path.join(a.out, 'anchors3.pkl')
    if not (os.path.exists(pd_) and os.path.exists(pa_)):
        return []
    dp = pickle.load(open(pd_, 'rb'))['rows']
    b1 = {(r['tgt'], r['N'], r['f']): r for r in pickle.load(open(pa_, 'rb'))['rows']}
    cfgs = DP_CFGS
    L = [
        'B2 TRAJECTORY SOLVER: per-frame candidates (links of the neighbouring anchors, pan-cancelled interpolation, top '
        f'{DP_K} NCC peaks of the anchor template bank within {DP_WIN * 100:.0f} % width of the pan-predicted point, the occluded '
        'state), second-order world-path cost lam * min(|acceleration| % width, 3), anchors hard; cfg = (lam, c_occ, affine '
        'world); picks per N by leave-one-burst-out on pooled hit@3 (ties hit@1); same visible non-anchor truth rows as B1; hit % of '
        'rows, CI over bursts',
    ]
    for N in (None,) + ANCHOR_N:
        rr = [r for r in dp if r['N'] == N and r['vis'] and (r['tgt'], N, r['f']) in b1]
        if not rr:
            continue
        cl = np.array([r['burst'] for r in rr])
        E = np.array([[r['e'][c] for c in cfgs] for r in rr])
        bursts = list(dict.fromkeys(cl))

        def pick(m):
            h3 = (E[m] < 3.0).mean(0)
            h1 = (E[m] < 1.0).mean(0)
            return int(np.lexsort((-h1, -h3))[0])

        lo = np.empty(len(rr))
        picks_ = {}
        for b in bursts:
            j = pick(cl != b)
            picks_[b] = cfgs[j]
            lo[cl == b] = E[cl == b, j]
        js = pick(np.ones(len(rr), bool))
        cols = [lo, E[:, js]] + [
            np.array([b1[(r['tgt'], N, r['f'])]['e'][v] for r in rr]) for v in ('near', 'conf', 'winterp', 'interp')
        ]
        X = np.column_stack(cols)
        names = ['DP held-out pick', 'DP in-sample pick', 'near', 'conf', 'winterp', 'interp']
        est, bs = p2.boot(X, cl, dict(h1=p2.hit(1.0), h3=p2.hit(3.0)))
        L.append(
            f'  N = {N if N else "seed only"}: rows {len(rr)}, in-sample cfg {cfgs[js]}, held-out cfgs {sorted({str(v) for v in picks_.values()})}'
        )
        for j, v in enumerate(names):
            row = f'    {v:18s} hit@1 {p2.f_ci(est["h1"], bs["h1"], j, scale=100)} hit@3 {p2.f_ci(est["h3"], bs["h3"], j, scale=100)}'
            if j == 0:
                for k, nm in ((3, 'conf'), (4, 'winterp')):
                    row += f' | DP - {nm} hit@3 {p2.f_pair(est["h3"], bs["h3"], 0, k, scale=100)} {signs(X, cl, 0, k, 3.0)}'
            L.append(row)
        # the occluded state: share of visible rows and of occluded truth rows the in-sample pick claims occluded
        ov = np.mean([r['occl'][cfgs[js]] for r in rr])
        oo = [r['occl'][cfgs[js]] for r in dp if r['N'] == N and not r['vis'] and r['src'] != 'prop']
        L.append(
            f'    occluded state, in-sample pick: claimed on {100 * ov:.1f} % of visible rows, {100 * np.mean(oo) if oo else float("nan"):.1f} % of {len(oo)} occluded truth rows'
        )
    rr = [r for r in dp if r['N'] is None and r['vis'] and (r['tgt'], None, r['f']) in b1]
    E = np.array([[r['e'][c] for c in cfgs] for r in rr])
    L.append(
        '  seed only, all configs in sample (cfg: hit@1 / hit@3 %): '
        + '; '.join(
            f'{c}: {100 * (E[:, i] < 1).mean():.1f}/{100 * (E[:, i] < 3).mean():.1f}' for i, c in enumerate(cfgs)
        )
    )
    return L


def report(a):
    """Part A tables -> OUT/report3.txt (and the B sections when their pickles exist)"""
    with open(os.path.join(a.out, a.result), 'rb') as f:
        recs = pickle.load(f)
    ns = burst_frames(a.root)
    tgs = load_targets(a.labels, ns)
    diag = box_diag(tgs)
    R = Rows(recs, all_names3(), diag)
    labels, X, XI, picks = columns(R)
    L = [
        'SPIKE 3 REPORT. truth = user labels (src user + prop_ok); long run seeded at the first visible label, never reseeded.',
        '',
    ]
    L += count_block(a, R, recs, tgs) + ['']
    L += config_block(R, picks) + ['']
    allm = R.vis
    usr = R.vis & (R.src == 'user')
    L += table_block('LONG RUN, held-out picks [L], truth set', R, labels, X, allm, 'H3[L]') + ['']
    L += table_block('LONG RUN, in-sample picks, truth set', R, labels, XI, allm, 'H3[L]') + ['']
    L += table_block('LONG RUN, held-out picks, src=user only', R, labels, X, usr, 'H3[L]') + ['']
    L += survival_block(R, labels, X) + ['']
    L += recovery_block(R, labels, X) + ['']
    L += box_block(R, labels, X) + ['']
    lost_lines, p, flag = lost_block(recs, R, picks, X, labels)
    L += lost_lines + ['']
    L += b1_block(a) + ['']
    L += b2_block(a) + ['']
    L += b3_block(a)
    with open(os.path.join(a.out, 'report3.txt'), 'w') as f:
        f.write('\n'.join(L) + '\n')
    print('\n'.join(L))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=['affine', 'run', 'anchors', 'dp', 'reacq', 'report', 'timing', 'strips'])
    ap.add_argument('--labels', required=True, help='scratch snapshot of points.csv')
    ap.add_argument('--root', required=True, help='round 1 / 2 scratch folder with cache/ (read only)')
    ap.add_argument('--out', required=True, help='round 3 scratch folder')
    ap.add_argument('--only', help='comma list of bursts')
    ap.add_argument('--jobs', type=int, default=8, help='processes')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--result', default='results3.pkl')
    a = ap.parse_args()
    STAGES[a.stage](a)


STAGES = {
    'affine': affine_stage,
    'run': run_stage,
    'report': report,
    'anchors': anchors_stage,
    'dp': dp_stage,
    'reacq': reacq_stage,
    'timing': timing_stage,
    'strips': strips_stage,
}

if __name__ == '__main__':
    main()
