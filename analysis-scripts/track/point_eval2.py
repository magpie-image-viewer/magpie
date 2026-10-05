# SPDX-License-Identifier: GPL-3.0-or-later
"""Point and box carry spike, round 2 (research, throwaway; not imported by the runtime). See
notes/2026-10-05-point-track-spike2.md for the protocol and the numbers; round 1 is point_eval.py (this file reuses
its decode cache, Ctx, M0/M1/M2/M3 and statistics ideas) and notes/2026-10-05-point-track-spike.md.

Reference: the user's labels from the labelling tool of analysis-scripts/track/label_points.py (dots and boxes), HUMAN
ground truth where src is `user`. The CSV column src says where a row came from: user = placed or moved by the user
on that frame; prop_ok = a Pan Diff proposal on screen that the user confirmed (Enter / Next / Space), item = the
proposal; prop = a proposal on screen when the user moved on, never confirmed, item = the proposal. Every metric is
computed twice: (a) all rows, (b) src user rows only (headline: a Pan Diff proposal taken as truth favours Pan Diff).

Methods (all from the same seed on the same frames; positions in full px of the unrotated frame):
  M0, M1, M2_r<pct>, M3_p<P>_s<S>_<mode>   as in round 1
  H1_r<pct>_s<S>       hybrid: KLT local-vector prediction (radius pct % of width), then the M3 patch p128 (mode d)
                       searched in a window of radius S (1/2 px) centred on that prediction
  H2_r<pct>_<mode>_n<N>  pan-cancelled subject path: the point moves by the Pan Diff pan plus the subject's residual
                       motion (KLT local displacement minus the pan, or a constant-velocity prior = mean of the last N
                       residuals actually used); mode f: local residual when >= 3 tracks, else the prior; b<n0>: local
                       and prior blended with weight n / (n + n0) on the local one (n = tracks); g: the prior when
                       fewer than 6 tracks and the local one is more than GATE of the width off the prior
  H3_r<pct>_<mode>_n<N>_s<S>  H2 prediction, then the patch refinement as in H1
Box targets: the box centre is carried by the method (size fixed; also with a scale taken from the KLT spread of the
tracks inside the box); M1 carries the box with motion.anchor (one user anchor at the seed).

Stages (python analysis-scripts/track/point_eval2.py STAGE ...): run, report, timing, strips. The frame caches come
from `point_eval.py prep` and are found under --out/cache. Environment: MAGPIE_SHARPLIB. Raws and labels read only.
"""

import argparse
import csv
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import point_eval as pe  # noqa: E402

BOOT = 2000  # bootstrap resamples
SHORT = pe.SHORT  # short-horizon distances (frames)
GATE = 0.01  # H2 mode g: disagreement of local residual and prior (share of the width) that makes the prior win
GATE_N = 6  # ... only when fewer tracks than this
SCALE_MIN = 6  # box scale: tracks needed inside the box window
SCALE_CLIP = (0.9, 1.1)  # box scale: limits of the scale change per step
HIT_IOU = 0.5  # box hit: IoU at least this
HELD_NOTE = 'held-out = measured row not in points.final-oldtool.csv, or a box target (new since round 1)'

FAMILIES = {
    'M2': ['M2_r2', 'M2_r4', 'M2_r8'],
    'M3': ['M3_p128_s32_d', 'M3_p128_s64_d', 'M3_p128_s96_d', 'M3_p256_s64_d'],
    'H1': [f'H1_r{r}_s{s}' for r in (2, 4) for s in (32, 64)],
    'H2': [f'H2_r{r}_{m}_n3' for r in (2, 4) for m in ('f', 'b4', 'b12', 'g')] + ['H2_r2_b4_n2', 'H2_r4_b4_n2'],
    'H3': [f'H3_r{r}_b4_n3_s{s}' for r in (2, 4) for s in (32, 64)],
}
FIXED = ['M0', 'M1', 'M2_r2', 'M2_r4', 'M3_p128_s64_d']  # round 1 baselines (no choice)


def all_names():
    names = list(FIXED)
    for v in FAMILIES.values():
        for n in v:
            if n not in names:
                names.append(n)
    return names


# ---- the labels -----------------------------------------------------------------------------------------


def load_labels2(path):
    """-> {(burst, target): dict(kind 'dot'|'box', rows [dict(f, vis, src, c (2,), box (4,) or None)] sorted by frame)}"""
    out = {}
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            d = out.setdefault((r['burst'], int(r['target'])), dict(kind=r['kind'], rows=[]))
            vis = r['state'] == 'vis'
            box = None
            c = np.array([np.nan, np.nan])
            if vis and r['kind'] == 'box':
                box = np.array([float(r[k]) for k in ('x0', 'y0', 'x1', 'y1')])
                c = np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])
            elif vis:
                c = np.array([float(r['x']), float(r['y'])])
            d['rows'].append(dict(f=int(r['frame_idx']), vis=vis, src=r['src'], c=c, box=box))
    for d in out.values():
        d['rows'].sort(key=lambda x: x['f'])
    return out


def load_old_keys(path):
    """-> the set of (burst, target, frame) in the round 1 label file"""
    with open(path, newline='') as f:
        return {(r['burst'], int(r['target']), int(r['frame_idx'])) for r in csv.DictReader(f)}


# ---- the methods ------------------------------------------------------------------------------------------


class Pan:
    """M0: the Pan Diff pan"""

    def start(self, ctx, k0, p0):
        return {}

    def step(self, ctx, st, k, p, dirn):
        return pe.m0_step(ctx, k, p, dirn)

    def aux(self, st):
        return np.nan


class Klt:
    """M2: KLT local vectors, radius share rad of the width"""

    def __init__(self, rad):
        self.rad = rad

    def start(self, ctx, k0, p0):
        return {}

    def step(self, ctx, st, k, p, dirn):
        return pe.m2_step(ctx, k, p, dirn, self.rad * ctx.w)

    def aux(self, st):
        return np.nan


class Patch(pe.M3):
    """M3 with the peak ratio as aux"""

    def aux(self, st):
        return st.get('ratio', np.nan)


def h2_predict(ctx, st, k, p, dirn, rad, mode, N):
    """-> (predicted point full px, forward-backward error of the KLT step, tracks used) of the pan-cancelled subject
    path: p + pan + residual, the residual being the local KLT one (displacement minus pan), the constant-velocity
    prior (mean of the last N residuals used, none at the seed step) or a blend (see the module header)."""
    pan = ctx.pan_step(k, dirn)
    p1k, fb, n = pe.m2_step(ctx, k, p, dirn, rad * ctx.w)
    hist = st['hist']
    prior = np.mean(hist[-N:], 0) if hist else None
    if n >= pe.MIN_TRACKS:
        loc = (p1k - p) - pan
        if prior is None or mode == 'f':
            res = loc
        elif mode == 'g':
            res = prior if (n < GATE_N and float(np.hypot(*(loc - prior))) > GATE * ctx.w) else loc
        else:
            wl = n / (n + float(mode[1:]))
            res = wl * loc + (1.0 - wl) * prior
    else:
        res = prior if prior is not None else np.zeros(2)
    return p + pan + res, fb, n


class H2:
    """pan-cancelled subject path (no patch step)"""

    def __init__(self, rad, mode, N):
        self.rad, self.mode, self.N = rad, mode, N

    def start(self, ctx, k0, p0):
        return dict(hist=[])

    def step(self, ctx, st, k, p, dirn):
        p1, fb, n = h2_predict(ctx, st, k, p, dirn, self.rad, self.mode, self.N)
        st['hist'].append((p1 - p) - ctx.pan_step(k, dirn))
        return p1, fb, n

    def aux(self, st):
        return np.nan


class H13(pe.M3):
    """H1 / H3: the M3 patch (128, mode d) searched around the KLT (H1) or the H2 prediction"""

    def __init__(self, R, kind, rad, mode=None, N=None):
        super().__init__(128, R, 'd')
        self.kind, self.rad, self.hmode, self.N = kind, rad, mode, N

    def start(self, ctx, k0, p0):
        st = super().start(ctx, k0, p0)
        st['hist'] = []
        return st

    def predict(self, ctx, st, k, p, dirn):
        if self.kind == 'klt':
            return pe.m2_step(ctx, k, p, dirn, self.rad * ctx.w)[0] / ctx.s2
        return h2_predict(ctx, st, k, p, dirn, self.rad, self.hmode, self.N)[0] / ctx.s2

    def step(self, ctx, st, k, p, dirn):
        pn, fb, sc = super().step(ctx, st, k, p, dirn)
        st['hist'].append((pn - p) - ctx.pan_step(k, dirn))
        return pn, fb, sc

    def aux(self, st):
        return st.get('ratio', np.nan)


def build2(name):
    """-> the tracker object of a method name (M1 is not an object: see carry2)"""
    if name == 'M0':
        return Pan()
    if name.startswith('M2_r'):
        return Klt(int(name[4:]) / 100.0)
    if name.startswith('M3_'):
        p, s, d = name[4:].split('_')
        return Patch(int(p[1:]), int(s[1:]), d)
    f = name.split('_')
    if f[0] == 'H1':
        return H13(int(f[2][1:]), 'klt', int(f[1][1:]) / 100.0)
    if f[0] == 'H2':
        return H2(int(f[1][1:]) / 100.0, f[2], int(f[3][1:]))
    if f[0] == 'H3':
        return H13(int(f[4][1:]), 'h2', int(f[1][1:]) / 100.0, f[2], int(f[3][1:]))
    raise ValueError(name)


def m1_box_track(ctx, k0, box):
    """-> (n, 4) boxes of the Pan Diff carry of a user box (NaN where the track is lost)"""
    key = ('box', k0) + tuple(round(float(x), 1) for x in box)
    if key in ctx.anch:
        return ctx.anch[key]
    a = pe.motion.anchor(ctx.r, [], [(k0, [float(x) for x in box])])
    tg = a['targets'][0]
    b = np.array(tg['b'], float)
    b[[s == 'lost' for s in tg['st']]] = np.nan
    if tg['st'][k0] == 'lost':
        b[:] = np.nan
    ctx.anch[key] = b
    return b


def carry2(ctx, name, k0, p0, dirn, nsteps, box0=None):
    """-> (P (m, 2), FB (m,), SC (m,), AUX (m,)) of method `name` seeded at frame k0 with point p0 (full px; for a box
    target the box centre), m = nsteps + 1 frames inside the burst. SC: tracks used (K methods) or NCC score (patch
    methods); AUX: the peak ratio (patch methods). M1: the Pan Diff track (a 96 px box for a dot, the box itself for a
    box target; lost = NaN), FB, SC, AUX empty."""
    nsteps = min(nsteps, (ctx.n - 1 - k0) if dirn > 0 else k0)
    P = np.full((nsteps + 1, 2), np.nan)
    FB, SC, AUX = (np.full(nsteps + 1, np.nan) for _ in range(3))
    P[0] = p0
    if name == 'M1':
        if box0 is None:
            tr = pe.m1_track(ctx, k0, p0)
        else:
            b = m1_box_track(ctx, k0, box0)
            tr = np.stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2], 1)
        P[:] = tr[[k0 + dirn * j for j in range(nsteps + 1)]]
        return P, FB, SC, AUX
    tk = build2(name)
    st = tk.start(ctx, k0, p0)
    p = np.array(p0, float)
    for j in range(nsteps):
        k = k0 + dirn * j
        p, fb, sc = tk.step(ctx, st, k, p, dirn)
        P[j + 1], FB[j + 1], SC[j + 1], AUX[j + 1] = p, fb, sc, tk.aux(st)
    return P, FB, SC, AUX


def scale_series(ctx, P, k0, dirn, size0):
    """-> (m,) scale of the box size against the seed box along the carried centres P: per step the KLT tracks alive in
    both frames within 0.75 of the box's long side of the centre; the scale changes by the ratio of their mean distance
    to their centroid in the next frame over this frame (clipped), unchanged with fewer than SCALE_MIN tracks"""
    m = len(P)
    s = np.ones(m)
    for j in range(m - 1):
        s[j + 1] = s[j]
        if not np.isfinite(P[j, 0]):
            continue
        k = k0 + dirn * j
        k1 = k + dirn
        x0, y0, x1, y1 = ctx.kx[:, k], ctx.ky[:, k], ctx.kx[:, k1], ctx.ky[:, k1]
        rho = 0.75 * max(size0) * s[j]
        ok = np.isfinite(x0) & np.isfinite(x1) & ((x0 - P[j, 0]) ** 2 + (y0 - P[j, 1]) ** 2 <= rho * rho)
        if ok.sum() < SCALE_MIN:
            continue
        a = np.hypot(x0[ok] - x0[ok].mean(), y0[ok] - y0[ok].mean()).mean()
        b = np.hypot(x1[ok] - x1[ok].mean(), y1[ok] - y1[ok].mean()).mean()
        if a > 1.0:
            s[j + 1] = s[j] * float(np.clip(b / a, *SCALE_CLIP))
    return s


# ---- run ---------------------------------------------------------------------------------------------------


def tasks2(T):
    """-> the carry jobs of a target: short (every vis row as seed, both directions, SHORT[-1] steps) and long (the
    first vis row forward and the last backward to the burst's edge, from all vis rows ('all') and from the user's vis
    rows ('user'); one job flagged 'both' when they coincide)"""
    jobs = []
    vis = [r for r in T['rows'] if r['vis']]
    if not vis:
        return jobs
    for r in vis:
        for d in (1, -1):
            jobs.append(dict(jt='short', k0=r['f'], dirn=d, ns=SHORT[-1], sseed=r['src'], lseed='', r=r))
    usr = [r for r in vis if r['src'] == 'user']
    seeds = {}
    for lab, lst in (('all', vis), ('user', usr)):
        if lst:
            for d, r in ((1, lst[0]), (-1, lst[-1])):
                seeds.setdefault((d, r['f']), [r, set()])[1].add(lab)
    for (d, f), (r, labs) in seeds.items():
        ls = 'both' if len(labs) == 2 else next(iter(labs))
        jobs.append(dict(jt='long', k0=f, dirn=d, ns=10**6, sseed=r['src'], lseed=ls, r=r))
    return jobs


def run_burst2(args):
    """-> the result records of one burst: one per job with every method's carried points"""
    out, labels_path, burst, names = args
    T = load_labels2(labels_path)
    ctx = pe.Ctx(out, burst)
    recs = []
    for (b, t), tg in sorted(T.items()):
        if b != burst:
            continue
        byf = {r['f']: r for r in tg['rows']}
        for jb in tasks2(tg):
            r0 = jb['r']
            p0 = r0['c'].copy()
            box0 = r0['box']
            size0 = (box0[2] - box0[0], box0[3] - box0[1]) if box0 is not None else None
            rec = dict(burst=burst, target=t, tkind=tg['kind'], jt=jb['jt'], lseed=jb['lseed'], sseed=jb['sseed'],
                       k0=jb['k0'], dirn=jb['dirn'], size0=size0, m={}, scl={})  # fmt: skip
            for nm in names:
                rec['m'][nm] = carry2(ctx, nm, jb['k0'], p0, jb['dirn'], jb['ns'], box0)
                if box0 is not None:
                    rec['scl'][nm] = scale_series(ctx, rec['m'][nm][0], jb['k0'], jb['dirn'], size0)
            m = len(rec['m']['M0'][0])
            fr = [jb['k0'] + jb['dirn'] * j for j in range(m)]
            rec['frames'] = fr
            rows = [byf.get(f) for f in fr]
            rec['truth'] = np.array([r['c'] if r is not None else (np.nan, np.nan) for r in rows])
            rec['truthbox'] = np.array(
                [r['box'] if (r is not None and r['box'] is not None) else [np.nan] * 4 for r in rows]
            )
            rec['vis'] = np.array([bool(r is not None and r['vis']) for r in rows])
            rec['lab'] = np.array([r is not None for r in rows])  # a label row (vis or occl)
            rec['src'] = np.array([r['src'] if r is not None else '' for r in rows])
            if box0 is not None:
                bb = m1_box_track(ctx, jb['k0'], box0)
                rec['m1box'] = bb[fr]
            recs.append(rec)
    print(f'{burst}: {len(recs)} jobs', flush=True)
    return recs


def run(a):
    """run every method on every burst (one process per burst) -> OUT/results2.pkl"""
    from multiprocessing import Pool

    T = load_labels2(a.labels)
    bursts = sorted({b for b, _ in T})
    if a.only:
        bursts = [b for b in bursts if b in a.only.split(',')]
    names = all_names()
    t0 = time.perf_counter()
    with Pool(min(len(bursts), a.jobs)) as pool:
        res = pool.map(run_burst2, [(a.out, a.labels, b, names) for b in bursts], chunksize=1)
    recs = [r for rr in res for r in rr]
    with open(os.path.join(a.out, a.result), 'wb') as f:
        pickle.dump(recs, f)
    print(f'{len(recs)} records, {len(names)} methods, {time.perf_counter() - t0:.0f} s', flush=True)


# ---- the row tables ----------------------------------------------------------------------------------------


def iou_of(a, b):
    """-> IoU of boxes a, b (n, 4), NaN where either is NaN"""
    w = np.maximum(0.0, np.minimum(a[:, 2], b[:, 2]) - np.maximum(a[:, 0], b[:, 0]))
    h = np.maximum(0.0, np.minimum(a[:, 3], b[:, 3]) - np.maximum(a[:, 1], b[:, 1]))
    inter = w * h
    ua = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1]) + (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1]) - inter
    return inter / ua


def box_of(P, size, scl=None):
    s = 1.0 if scl is None else scl
    return np.stack(
        [P[:, 0] - size[0] * s / 2, P[:, 1] - size[1] * s / 2, P[:, 0] + size[0] * s / 2, P[:, 1] + size[1] * s / 2], 1
    )


def roll3(x):
    """-> running maximum over the last 3 entries (the current included)"""
    y = x.copy()
    y[1:] = np.maximum(y[1:], x[:-1])
    y[2:] = np.maximum(y[2:], x[:-2])
    return y


class Table:
    """rows of one kind of jobs (short or long) x methods: bursts, targets, kinds, seed and measured src, error in %
    width E, IoU (fixed size and scaled), flags"""

    pass


def make_tables(recs, W, old):
    """-> (short Table dict, long Table dict). Columns: burst, target, tkind, sseed, lseed, msrc, state, dirn, h (the
    horizon or step j), k0, new (held-out flag), run (long: the job id), runlen, E (rows x methods, error in % width of
    the centre; M1 lost -> M0), IOUF, IOUS (box rows, NaN else), and for long rows FBL, SCL, RTL (lostness) and their
    rolling versions"""
    names = list(recs[0]['m'])
    NM = len(names)
    cols = {
        k: []
        for k in (
            'burst',
            'target',
            'tkind',
            'sseed',
            'lseed',
            'msrc',
            'state',
            'dirn',
            'h',
            'k0',
            'new',
            'run',
            'runlen',
        )
    }
    mats = {k: [] for k in ('E', 'IOUF', 'IOUS', 'FBL', 'SCL', 'RTL', 'FBR', 'SCR', 'RTR')}
    out = {}
    for jt in ('short', 'long'):
        for k in cols:
            cols[k].clear()
        for k in mats:
            mats[k].clear()
        runid = 0
        for r in recs:
            if r['jt'] != jt:
                continue
            runid += 1
            w = W[r['burst']]
            m = len(r['frames'])
            M0 = r['m']['M0'][0]
            Pn, EP, IF, IS, FL, SL, RL = {}, {}, {}, {}, {}, {}, {}
            for nm in names:
                P = r['m'][nm][0].copy()
                miss = np.isnan(P[:, 0])
                P[miss] = M0[miss]
                Pn[nm] = P
                EP[nm] = np.hypot(*(P - r['truth']).T) / w * 100.0
                if r['size0'] is not None:
                    tb = r['truthbox']
                    if nm == 'M1':
                        bb = r['m1box'].copy()
                        bad = np.isnan(bb[:, 0])
                        bb[bad] = box_of(M0, r['size0'])[bad]
                        IF[nm] = IS[nm] = iou_of(bb, tb)
                    else:
                        IF[nm] = iou_of(box_of(P, r['size0']), tb)
                        IS[nm] = iou_of(box_of(P, r['size0'], r['scl'][nm]), tb)
                fb, sc, ax = r['m'][nm][1:]
                fl = np.where(np.isnan(fb), 1e9, fb / w * 100.0)
                FL[nm], SL[nm], RL[nm] = fl, -sc, -ax
            idx = range(1, m) if jt == 'long' else [h for h in SHORT if h < m]
            for j in idx:
                if not r['lab'][j]:
                    continue
                if jt == 'short' and not r['vis'][j]:
                    continue
                kf = r['frames'][j]
                cols['burst'].append(r['burst'])
                cols['target'].append(r['target'])
                cols['tkind'].append(r['tkind'])
                cols['sseed'].append(r['sseed'])
                cols['lseed'].append(r['lseed'])
                cols['msrc'].append(r['src'][j])
                cols['state'].append('vis' if r['vis'][j] else 'occl')
                cols['dirn'].append(r['dirn'])
                cols['h'].append(j)
                cols['k0'].append(r['k0'])
                cols['new'].append(r['tkind'] == 'box' or (r['burst'], r['target'], kf) not in old)
                cols['run'].append(runid)
                cols['runlen'].append(m - 1)
                mats['E'].append([EP[nm][j] for nm in names])
                nan = np.full(NM, np.nan)
                mats['IOUF'].append([IF[nm][j] for nm in names] if IF else nan)
                mats['IOUS'].append([IS[nm][j] for nm in names] if IS else nan)
                if jt == 'long':
                    for key, D in (('FBL', FL), ('SCL', SL), ('RTL', RL)):
                        mats[key].append([D[nm][j] for nm in names])
                    for key, D in (('FBR', FL), ('SCR', SL), ('RTR', RL)):
                        mats[key].append([roll3(np.nan_to_num(D[nm], nan=0.0))[j] for nm in names])
        t = Table()
        for k, v in cols.items():
            setattr(t, k, np.array(v))
        for k, v in mats.items():
            setattr(t, k, np.array(v, float) if v else np.zeros((0, NM)))
        t.names = names
        out[jt] = t
    return out['short'], out['long']


def set_mask(t, which, jt):
    """-> bool mask of the rows of set 'all' or 'user' (b): vis rows measured, seed row src user and measured src user"""
    if jt == 'short':
        base = t.state == 'vis'
        if which == 'all':
            return base
        return base & (t.sseed == 'user') & (t.msrc == 'user')
    base = t.state == 'vis'
    if which == 'all':
        return base & np.isin(t.lseed, ('all', 'both'))
    return base & np.isin(t.lseed, ('user', 'both')) & (t.msrc == 'user')


# ---- statistics --------------------------------------------------------------------------------------------


def boot(X, cl, stats, seed=1):
    """-> (est {name: (K,)}, bs {name: (BOOT, K)}) of stats {name: fn(X rows x K) -> (K,)} with the cluster bootstrap
    over cl (n,) ids: whole clusters are drawn with replacement"""
    ids, inv = np.unique(cl, return_inverse=True)
    parts = [X[inv == c] for c in range(len(ids))]
    est = {k: f(X) for k, f in stats.items()}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(ids), (BOOT, len(ids)))
    bs = {k: np.empty((BOOT, X.shape[1])) for k in stats}
    for i in range(BOOT):
        Xb = np.concatenate([parts[c] for c in idx[i]])
        for k, f in stats.items():
            bs[k][i] = f(Xb)
    return est, bs


def hit(t):
    return lambda X: (X < t).mean(0)


def med(X):
    return np.nanmedian(X, 0)


def f_ci(est, bs, j, f='{:.1f}', scale=1.0):
    lo, hi = np.nanpercentile(bs[:, j], [2.5, 97.5])
    return (f + ' [' + f + ', ' + f + ']').format(est[j] * scale, lo * scale, hi * scale)


def f_pair(est, bs, ja, jb, f='{:+.1f}', scale=1.0):
    d = bs[:, ja] - bs[:, jb]
    lo, hi = np.nanpercentile(d, [2.5, 97.5])
    return (f + ' [' + f + ', ' + f + ']').format((est[ja] - est[jb]) * scale, lo * scale, hi * scale)


def auc_of(pos, neg):
    """-> the probability that a positive scores above a negative (ties half)"""
    s = np.concatenate([pos, neg])
    u, inv, cnt = np.unique(s, return_inverse=True, return_counts=True)
    rk = (np.cumsum(cnt) - (cnt - 1) / 2.0)[inv]
    npos, nneg = len(pos), len(neg)
    return float((rk[:npos].sum() - npos * (npos + 1) / 2.0) / (npos * nneg))


def boot_auc(score, pos, cl, seed=1):
    """-> (AUC, lo, hi) of score separating pos rows from the others, bootstrap over the clusters cl"""
    est = auc_of(score[pos], score[~pos])
    ids, inv = np.unique(cl, return_inverse=True)
    parts = [(score[(inv == c) & pos], score[(inv == c) & ~pos]) for c in range(len(ids))]
    rng = np.random.default_rng(seed)
    v = []
    for _ in range(BOOT):
        ch = rng.integers(0, len(ids), len(ids))
        p = np.concatenate([parts[c][0] for c in ch])
        n = np.concatenate([parts[c][1] for c in ch])
        if len(p) and len(n):
            v.append(auc_of(p, n))
    lo, hi = np.percentile(v, [2.5, 97.5])
    return est, float(lo), float(hi)


# ---- the report --------------------------------------------------------------------------------------------


def choose(Ep, burst, mask, cands, train_extra=None):
    """-> {burst: column} (LOBO: train on the other bursts), and the in-sample column; Ep (rows x methods) error in %
    width. Criterion: hit@1 % pooled over the training rows (ties: lower median)"""

    def best(m):
        h = (Ep[m][:, cands] < 1.0).mean(0)
        md = np.median(Ep[m][:, cands], 0)
        order = np.lexsort((md, -h))
        return cands[order[0]]

    lobo = {b: best(mask & (burst != b)) for b in np.unique(burst)}
    return lobo, best(mask)


def report(a):
    """tables -> OUT/report2.txt"""
    with open(os.path.join(a.out, a.result), 'rb') as f:
        recs = pickle.load(f)
    T = load_labels2(a.labels)
    old = load_old_keys(a.old)
    W = {}
    for b in {r['burst'] for r in recs}:
        W[b] = pe.Ctx(a.out, b).w
    st, lt = make_tables(recs, W, old)
    names = st.names
    ix = {n: i for i, n in enumerate(names)}
    L = []

    def P(s=''):
        L.append(s)
        print(s, flush=True)

    # rows per src per burst
    P('## label rows per burst, target kind, src (state vis / occl)')
    cnt = {}
    for (b, t), tg in sorted(T.items()):
        for r in tg['rows']:
            k = (b, t, tg['kind'], r['src'], 'vis' if r['vis'] else 'occl')
            cnt[k] = cnt.get(k, 0) + 1
    bs_ = sorted({b for b, _ in T})
    for b in bs_:
        parts = []
        for (bb, t, kd, s, sv), n in sorted(cnt.items()):
            if bb == b:
                parts.append(f't{t} {kd} {s}/{sv} {n}')
        tot = {}
        for (bb, t, kd, s, sv), n in cnt.items():
            if bb == b:
                tot[s] = tot.get(s, 0) + n
        P(f'- {b}: ' + '; '.join(parts) + '  | total ' + ', '.join(f'{k} {v}' for k, v in sorted(tot.items())))
    tot = {}
    for (bb, t, kd, s, sv), n in cnt.items():
        tot[s] = tot.get(s, 0) + n
    P('- all bursts: ' + ', '.join(f'{k} {v}' for k, v in sorted(tot.items())) + f' (total {sum(tot.values())})')
    P()

    Es = st.E
    Ep_s = Es
    bu = st.burst
    cands_of = {k: [ix[n] for n in v] for k, v in FAMILIES.items()}
    cands_of['H'] = cands_of['H1'] + cands_of['H2'] + cands_of['H3']
    FAMK = ['M2', 'M3', 'H1', 'H2', 'H3', 'H']

    def pickcol(pm, burst_arr):
        if isinstance(pm, dict):
            return np.array([pm[b] for b in burst_arr])
        return np.full(len(burst_arr), pm)

    def colset(tab, jt, which, held=False):
        """-> dict name -> column (rows) incl. fixed baselines and the picks of each family: [L] LOBO, [I] in-sample, and
        for held=True [O] picked on the non-held-out rows. Picks are made on the short rows of the set and applied to
        the long rows too."""
        msk = set_mask(st, which, 'short')
        cols = {n: tab.E[:, ix[n]] for n in FIXED}
        info = {}
        for fk in FAMK:
            lobo, ins = choose(Ep_s, bu, msk, cands_of[fk])
            ho, _ = None, None
            trn = msk & ~st.new
            hsel = choose(Ep_s, bu, trn, cands_of[fk])[1]
            for tag, pm in (('L', lobo), ('I', ins), ('O', hsel)):
                cc = pickcol(pm, tab.burst)
                cols[f'{fk}[{tag}]'] = tab.E[np.arange(len(cc)), cc]
                info[(fk, tag)] = pm
        return cols, info

    infos = {}
    colsets = {}
    for which in ('user', 'all'):
        colsets[('short', which)], infos[which] = colset(st, 'short', which)
        # long: the picks of the short rows applied by burst
        msk = set_mask(st, which, 'short')
        cl_ = {n: lt.E[:, ix[n]] for n in FIXED}
        for fk in FAMK:
            for tag in 'LIO':
                pm = infos[which][(fk, tag)]
                cc = pickcol(pm, lt.burst)
                cl_[f'{fk}[{tag}]'] = lt.E[np.arange(len(cc)), cc]
        colsets[('long', which)] = cl_

    P('## LOBO picks (held-out burst: chosen config), criterion pooled short-horizon hit@1 % on the training rows')
    for which in ('user', 'all'):
        P(f'rows: {which}')
        for fk in FAMK:
            pm = infos[which][(fk, 'L')]
            P(
                f'- {fk}: '
                + '; '.join(f'{b.split("-")[0]}: {names[c]}' for b, c in sorted(pm.items()))
                + f'  | in-sample: {names[infos[which][(fk, "I")]]}; held-out pick: {names[infos[which][(fk, "O")]]}'
            )
    P()

    HEAD = ['M0', 'M1', 'M2_r2', 'M2_r4', 'M3_p128_s64_d']
    LOBO = [f'{k}[L]' for k in FAMK]
    INS = [f'{k}[I]' for k in FAMK]
    PAIRS_L = [
        ('M3[L]', 'M2[L]'),
        ('H[L]', 'M2[L]'),
        ('H1[L]', 'M2[L]'),
        ('H2[L]', 'M2[L]'),
        ('H3[L]', 'M2[L]'),
        ('H[L]', 'M3[L]'),
        ('M3_p128_s64_d', 'M2_r4'),
        ('M3_p128_s64_d', 'M2_r2'),
        ('M2[L]', 'M0'),
        ('M2[L]', 'M1'),
    ]
    PAIRS_I = [('M3[I]', 'M2[I]'), ('H[I]', 'M2[I]')]

    def block(title, tab, jt, which, mask, cols, colnames, pairs, clusters=('burst', 'target'), box_iou=False):
        n = int(mask.sum())
        P(f'### {title} (n={n} rows)')
        if n < 5:
            P('too few rows')
            P()
            return
        X = np.stack([cols[c][mask] for c in colnames], 1)
        cs = {
            'burst': tab.burst[mask],
            'target': np.array([f'{b}/{t}' for b, t in zip(tab.burst[mask], tab.target[mask])]),
        }
        res = {}
        for cname in clusters:
            if len(np.unique(cs[cname])) < 2:
                continue
            res[cname] = boot(X, cs[cname], dict(h1=hit(1.0), h3=hit(3.0), med=med))
        if 'burst' not in res and 'target' not in res:
            P('too few clusters')
            P()
            return
        main = 'burst' if 'burst' in res else 'target'
        est, bs = res[main]
        P(
            f'columns: hit@1 % [95 % CI over {main}s], hit@3 %, median centre error in % width (1 % = 82 px of the 8192 px width)'
        )
        for j, c in enumerate(colnames):
            P(
                f'- {c}: hit@1 {f_ci(est["h1"], bs["h1"], j, scale=100)}; hit@3 {f_ci(est["h3"], bs["h3"], j, scale=100)}; median {f_ci(est["med"], bs["med"], j, "{:.2f}")} %w'
            )
        if pairs:
            P(
                'paired differences A - B on the same rows: hit@1 pp, hit@3 pp, median % width (CI over bursts | over targets)'
            )
            for A, B in pairs:
                if A not in colnames or B not in colnames:
                    continue
                ja, jb = colnames.index(A), colnames.index(B)
                s = f'- {A} - {B}:'
                for key, f_, sc in (('h1', '{:+.1f}', 100), ('h3', '{:+.1f}', 100), ('med', '{:+.2f}', 1)):
                    parts = []
                    for cname in ('burst', 'target'):
                        if cname in res:
                            parts.append(f_pair(res[cname][0][key], res[cname][1][key], ja, jb, f_, sc))
                        else:
                            parts.append('n/a')
                    s += f' {key} {parts[0]} | {parts[1]};'
                P(s)
        P()

    def iou_block(title, tab, mask, which):
        """box rows: median centre error, IoU, hit IoU >= 0.5 for the headline columns, fixed and KLT-scaled size"""
        n = int(mask.sum())
        P(f'### {title} (n={n} rows, box targets)')
        if n < 5:
            P()
            return
        cs = tab.burst[mask]
        cols = HEAD + LOBO + INS
        cc = colsets[(('short' if tab is st else 'long'), which)]
        Xc = np.stack([cc[c][mask] for c in cols], 1)
        # IoU columns of the same picks: rebuild from IOUF / IOUS with the picks
        jt = 'short' if tab is st else 'long'

        def iou_cols(M):
            d = {n_: M[:, ix[n_]] for n_ in FIXED}
            for fk in FAMK:
                for tag in 'LIO':
                    pm = infos[which][(fk, tag)]
                    c_ = pickcol(pm, tab.burst)
                    d[f'{fk}[{tag}]'] = M[np.arange(len(c_)), c_]
            return d

        IF, IS = iou_cols(tab.IOUF), iou_cols(tab.IOUS)
        XF = np.stack([IF[c][mask] for c in cols], 1)
        XS = np.stack([IS[c][mask] for c in cols], 1)
        res = {}
        for cname, arr in (
            ('burst', cs),
            ('target', np.array([f'{b}/{t}' for b, t in zip(tab.burst[mask], tab.target[mask])])),
        ):
            if len(np.unique(arr)) < 2:
                continue
            ce = boot(Xc, arr, dict(h1=hit(1.0), med=med))
            ie = boot(XF, arr, dict(med=med, hit=lambda X: (X >= HIT_IOU).mean(0)))
            ise = boot(XS, arr, dict(med=med, hit=lambda X: (X >= HIT_IOU).mean(0)))
            res[cname] = (ce, ie, ise)
        if not res:
            P('too few clusters')
            P()
            return
        main = 'burst' if 'burst' in res else 'target'
        ce, ie, ise = res[main]
        P(
            f'median centre error % width; IoU median and share IoU >= {HIT_IOU} [95 % CI over {main}s]: fixed size | KLT-scaled size'
        )
        for j, c in enumerate(cols):
            P(
                f'- {c}: centre {f_ci(ce[0]["med"], ce[1]["med"], j, "{:.2f}")}; IoU fixed {f_ci(ie[0]["med"], ie[1]["med"], j, "{:.2f}")}, hit {f_ci(ie[0]["hit"], ie[1]["hit"], j, scale=100)}; scaled {f_ci(ise[0]["med"], ise[1]["med"], j, "{:.2f}")}, hit {f_ci(ise[0]["hit"], ise[1]["hit"], j, scale=100)}'
            )
        P('paired differences of share IoU >= 0.5 in pp, fixed size (CI over bursts | targets):')
        for A, B in (
            ('M3[L]', 'M2[L]'),
            ('H[L]', 'M2[L]'),
            ('H1[L]', 'M2[L]'),
            ('H2[L]', 'M2[L]'),
            ('M2[L]', 'M1'),
            ('M2[L]', 'M0'),
        ):
            ja, jb = cols.index(A), cols.index(B)
            P(
                f'- {A} - {B}: '
                + ' | '.join(
                    f_pair(
                        res[cn][1]['hit'][0] if False else res[cn][1][0]['hit'],
                        res[cn][1][1]['hit'],
                        ja,
                        jb,
                        '{:+.1f}',
                        100,
                    )
                    if cn in res
                    else 'n/a'
                    for cn in ('burst', 'target')
                )
            )
        P()

    HIT_IOU_ = HIT_IOU
    # ---- short horizon blocks
    for which in ('user', 'all'):
        cols = colsets[('short', which)]
        m_all = set_mask(st, which, 'short')
        tag = 'src=user rows (b, headline)' if which == 'user' else 'all rows (a)'
        colnames = HEAD + LOBO + INS
        P(f'## SHORT HORIZON h=1,3,5, {tag}')
        block(f'{tag}: pooled dots + boxes, h pooled', st, 'short', which, m_all, cols, colnames, PAIRS_L + PAIRS_I)
        block(f'{tag}: dot targets only', st, 'short', which, m_all & (st.tkind == 'dot'), cols, colnames, PAIRS_L)
        block(
            f'{tag}: box targets only (centre)',
            st,
            'short',
            which,
            m_all & (st.tkind == 'box'),
            cols,
            colnames,
            PAIRS_L,
        )
        iou_block(f'{tag}: box IoU', st, m_all & (st.tkind == 'box'), which)
        for h in SHORT:
            block(
                f'{tag}: h={h}',
                st,
                'short',
                which,
                m_all & (st.h == h),
                cols,
                HEAD + LOBO,
                [('M3[L]', 'M2[L]'), ('H[L]', 'M2[L]')],
            )
        P(f'## HELD-OUT {tag}: {HELD_NOTE}; picks [O] chosen on the other rows, fixed baselines as in round 1')
        block(
            f'{tag}: held-out rows, dots + boxes',
            st,
            'short',
            which,
            m_all & st.new,
            cols,
            HEAD + [f'{k}[O]' for k in FAMK] + LOBO,
            [('M3[O]', 'M2[O]'), ('H[O]', 'M2[O]'), ('H[L]', 'M2[L]'), ('M3_p128_s64_d', 'M2_r4')],
        )
        block(
            f'{tag}: held-out dot rows',
            st,
            'short',
            which,
            m_all & st.new & (st.tkind == 'dot'),
            cols,
            HEAD + [f'{k}[O]' for k in FAMK],
            [('M3[O]', 'M2[O]'), ('H[O]', 'M2[O]')],
        )
        iou_block(f'{tag}: held-out box IoU', st, m_all & st.new & (st.tkind == 'box'), which)
        # per burst
        P(f'### {tag}: per burst hit@1 % (n) for the headline columns')
        pc = ['M0', 'M1', 'M2[L]', 'M3[L]', 'H1[L]', 'H2[L]', 'H3[L]', 'H[L]']
        for b in bs_:
            mk = m_all & (st.burst == b)
            if mk.sum() == 0:
                continue
            P(f'- {b} (n={int(mk.sum())}): ' + ', '.join(f'{c} {100 * (cols[c][mk] < 1.0).mean():.0f}' for c in pc))
        P()

    # ---- all fixed configs, in sample, user rows
    P('## EVERY CONFIG, pooled short horizon, hit@1 % / hit@3 % / median % width (no CI), user rows | all rows')
    for nm in names:
        s = f'- {nm}:'
        for which in ('user', 'all'):
            mk = set_mask(st, which, 'short')
            e = Es[mk][:, ix[nm]]
            s += f' {which}: {100 * (e < 1).mean():.1f} / {100 * (e < 3).mean():.1f} / {np.median(e):.2f};'
        P(s)
    P()

    # ---- long run
    for which in ('user', 'all'):
        cols = colsets[('long', which)]
        mk = set_mask(lt, which, 'long')
        tag = 'src=user rows (b, headline)' if which == 'user' else 'all rows (a)'
        P(f'## LONG RUN, {tag}')
        block(
            f'{tag}: long run vis frames after the seed, both directions',
            lt,
            'long',
            which,
            mk,
            cols,
            HEAD + LOBO + INS,
            PAIRS_L,
        )
        # survival: per run, frames before the first measured frame with error > 3 % width
        rid = lt.run
        runs = np.unique(rid[mk])
        sv = np.zeros((len(runs), len(HEAD + LOBO)))
        full = np.zeros_like(sv, bool)
        rb = []
        rt = []
        for i, ru in enumerate(runs):
            rm = mk & (rid == ru)
            hs = lt.h[rm]
            rb.append(lt.burst[rm][0])
            rt.append(f'{lt.burst[rm][0]}/{lt.target[rm][0]}')
            for j, c in enumerate(HEAD + LOBO):
                e = cols[c][rm]
                bad = np.where(e > 3.0)[0]
                sv[i, j] = (hs[bad[0]] - 1) if len(bad) else lt.runlen[rm][0]
                full[i, j] = len(bad) == 0
        if len(runs) > 3:
            e_, b_ = boot(sv, np.array(rb), dict(med=med, full=lambda X: np.zeros(X.shape[1])))
            P(
                f'survival (frames before the first measured frame above 3 % of the width; {len(runs)} runs; median [CI over bursts]) and the share of runs that reach their last measured frame:'
            )
            shr = full.mean(0)
            for j, c in enumerate(HEAD + LOBO):
                P(f'- {c}: {f_ci(e_["med"], b_["med"], j, "{:.1f}")}; share to the end {100 * shr[j]:.0f} %')
        P()

    # ---- lost flag AUC
    P('## LOST FLAG AUC: occl vs vis user rows of the long runs (higher = lost); CI over bursts')
    sel = (lt.msrc == 'user') & np.isin(lt.lseed, ('user', 'both'))
    pos = (lt.state == 'occl')[sel]
    P(
        f'rows: {int(pos.sum())} occl, {int((~pos).sum())} vis (user rows of the user-seeded long runs; labelled frames only); bursts with occl: {sorted(set(lt.burst[sel][pos]))}'
    )
    ci_ = lt.burst[sel]
    flag_methods = ['M2_r4', 'M3_p128_s64_d'] + [names[infos['user'][(fk, 'I')]] for fk in ('H1', 'H2', 'H3')]
    seen = []
    for nm in flag_methods:
        if nm in seen:
            continue
        seen.append(nm)
        j = ix[nm]
        fl = [
            ('fb error (NaN = lost)', lt.FBL),
            ('fb error, worst of last 3', lt.FBR),
            ('-tracks/-NCC score', lt.SCL),
            ('-tracks/-NCC score, worst of last 3', lt.SCR),
        ]
        if nm.startswith(('M3', 'H1', 'H3')):
            fl += [('-peak ratio', lt.RTL), ('-peak ratio, worst of last 3', lt.RTR)]
        for lab, M in fl:
            s = M[sel][:, j]
            try:
                e_, lo, hi = boot_auc(s, pos, ci_)
                P(f'- {nm} {lab}: AUC {e_:.3f} [{lo:.3f}, {hi:.3f}]')
            except Exception as ex:  # noqa: BLE001
                P(f'- {nm} {lab}: failed {ex}')
    P()
    txt = '\n'.join(L)
    with open(os.path.join(a.out, 'report2.txt'), 'w') as f:
        f.write(txt + '\n')


# ---- timing and strips ---------------------------------------------------------------------------------------

TIME_METHODS = [
    'M0',
    'M2_r2',
    'M2_r4',
    'M3_p128_s64_d',
    'M3_p128_s32_d',
    'H1_r2_s32',
    'H1_r4_s64',
    'H2_r2_b4_n3',
    'H2_r4_g_n3',
    'H3_r2_b4_n3_s32',
    'H3_r4_b4_n3_s64',
]


def timing(a):
    """ms per frame step of the new methods (one process, warm cache, first forward long run of every dot target,
    at most 40 steps, time.perf_counter)"""
    T = load_labels2(a.labels)
    tot = {nm: [0.0, 0] for nm in TIME_METHODS}
    for b in sorted({b for b, _ in T}):
        ctx = pe.Ctx(a.out, b)
        for (bb, t), tg in sorted(T.items()):
            if bb != b or tg['kind'] != 'dot':
                continue
            vis = [r for r in tg['rows'] if r['vis'] and r['src'] == 'user']
            if not vis:
                continue
            k0, p0 = vis[0]['f'], vis[0]['c']
            for nm in TIME_METHODS:
                carry2(ctx, nm, k0, p0, 1, 40)
                t0 = time.perf_counter()
                carry2(ctx, nm, k0, p0, 1, 40)
                tot[nm][0] += time.perf_counter() - t0
                tot[nm][1] += min(40, ctx.n - 1 - k0)
    L = [
        '## timing, ms per frame step (warm cache, single process, first forward run of every dot target, <= 40 steps, time.perf_counter)'
    ]
    for nm in TIME_METHODS:
        L.append(f'{nm}: {tot[nm][0] / max(tot[nm][1], 1) * 1000:.2f}')
    txt = '\n'.join(L)
    print(txt)
    with open(os.path.join(a.out, 'timing2.txt'), 'w') as f:
        f.write(txt + '\n')


STRIP_JOBS = (('wagtail-flight-0503', 3), ('wagtail-flight-0503', 2), ('soccer-0613', 2), ('tern-flight-0807', 2))
STRIP_STEP = 3  # every 3rd frame of the long run
STRIP_PX = 280  # cell side in px


def strips(a):
    """one PNG per STRIP_JOBS entry in OUT/strips2: the user-seeded forward long run, every STRIP_STEP-th frame, a crop
    around the user's item (green = user dot or box; src not user: dark green); methods coloured: M0 white, M1 yellow,
    M2_r4 cyan, M3_p128_s64_d magenta, best H1 / H2 / H3 (in-sample pick of the user rows, read from OUT/picks.json
    when it exists, else the defaults) orange / red / blue; box targets draw each method's box"""
    from PIL import Image, ImageDraw

    os.makedirs(os.path.join(a.out, 'strips2'), exist_ok=True)
    with open(os.path.join(a.out, a.result), 'rb') as f:
        recs = pickle.load(f)
    picks = dict(H1='H1_r2_s32', H2='H2_r4_b4_n3', H3='H3_r4_b4_n3_s32')
    pj = os.path.join(a.out, 'picks.json')
    if os.path.exists(pj):
        import json

        picks.update(json.load(open(pj)))
    meth = [('M0', (255, 255, 255)), ('M1', (255, 220, 0)), ('M2_r4', (0, 220, 255)), ('M3_p128_s64_d', (255, 0, 255)),
            (picks['H1'], (255, 150, 0)), (picks['H2'], (255, 60, 60)), (picks['H3'], (90, 120, 255))]  # fmt: skip
    for b, t in STRIP_JOBS:
        cand = [
            r
            for r in recs
            if r['burst'] == b
            and r['target'] == t
            and r['jt'] == 'long'
            and r['dirn'] == 1
            and r['lseed'] in ('user', 'both')
        ]
        if not cand:
            print('no run', b, t)
            continue
        r = max(cand, key=lambda r: int(r['vis'].sum()))
        ctx = pe.Ctx(a.out, b)
        box = r['size0'] is not None
        cells = []
        last = np.array([np.nan, np.nan])
        lastb = None
        for j in range(0, len(r['frames']), STRIP_STEP):
            k = r['frames'][j]
            tru = r['truth'][j]
            if np.isfinite(tru[0]):
                last = tru
                lastb = r['truthbox'][j] if box else None
            if not np.isfinite(last[0]):
                continue
            half = (0.85 * max(r['size0']) if box else 0.02 * ctx.w * 2.2) / ctx.s2  # 1/2 px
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

            for nm, col in meth:
                p = r['m'][nm][0][j]
                if nm == 'M1' and box:
                    bb = r['m1box'][j]
                    if np.isfinite(bb[0]):
                        x0, y0 = xy(bb[:2])
                        x1, y1 = xy(bb[2:])
                        d.rectangle([x0, y0, x1, y1], outline=col, width=2)
                    continue
                if np.isfinite(p[0]):
                    x, y = xy(p)
                    if box:
                        s_ = r['size0']
                        d.rectangle(
                            [*xy((p[0] - s_[0] / 2, p[1] - s_[1] / 2)), *xy((p[0] + s_[0] / 2, p[1] + s_[1] / 2))],
                            outline=col,
                            width=2,
                        )
                    else:
                        d.line([(x - 7, y), (x + 7, y)], fill=col, width=2)
                        d.line([(x, y - 7), (x, y + 7)], fill=col, width=2)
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
        d.text((4, 3), f'{b} t{t} ({"box" if box else "dot"}) green = user item, ', fill=(0, 255, 0))
        x = 330
        for nm, col in meth:
            d.text((x, 3), nm, fill=col)
            x += 7 * len(nm) + 12
        out = os.path.join(a.out, 'strips2', f'{b}-t{t}.png')
        sheet.save(out)
        print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('stage', choices=['run', 'report', 'timing', 'strips'])
    ap.add_argument('--labels', required=True, help='scratch snapshot of points.csv')
    ap.add_argument('--old', help='points.final-oldtool.csv (round 1 rows; report)')
    ap.add_argument('--out', required=True, help='scratch folder with cache/ (from point_eval.py prep)')
    ap.add_argument('--only', help='comma list of bursts (run)')
    ap.add_argument('--jobs', type=int, default=8, help='processes (run)')
    ap.add_argument('--result', default='results2.pkl')
    a = ap.parse_args()
    {'run': run, 'report': report, 'timing': timing, 'strips': strips}[a.stage](a)


if __name__ == '__main__':
    main()
