# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent C: read-ahead anchoring, agreement bridging and steering (RESEARCH, THROWAWAY; not
imported by the runtime; runs in the repo venv, numpy only).

The user's ideas: (1) "run the initial seed check on all the frames ahead, see which one matches the best - anchor
to that + the second frame, see if they agree in the middle ... bridge gaps ... find the motion between the anchors,
bridge and average it"; (2) "can H3 be used to build rough subject movement tracks so we can steer the finding of
the next anchor?". All inputs are cached by agents A and B and read only: B's Semantic Seed Match run
SM_S2048_T3_R32_g1 (point, similarity, source and the local similarity peaks of every frame), B's XFeat run, A's
Detection Chain (box and link state per frame) and its DH point. The H3 carries run on the round 2 / 3 KLT caches.

Families (every grid fixed in this file before any of its results was seen; counts in the note):

- RA "Read-ahead Anchors": frames ranked by similarity + margin over the best far peak; anchors added greedily into
  the longest gap until every gap is at most G frames; optional chain filter (a candidate must lie in the widened
  chain box where the chain has a detection); between two anchors H3 runs forward from the left and backward from the
  right, blended by distance; if the two carries disagree in the middle third by more than A % of the width, the
  less supported anchor of the pair is dropped and the gap is filled again; frames where the carries still disagree
  take the plain SM point. fill c = the carry blend, ci = the blend averaged with the pan-cancelled interpolation of
  the two anchors.
- LF "Leapfrog Steering": from the last anchor, the next anchor is the best steered candidate (SM peaks of the next G
  frames): similarity minus lam x the distance beyond a radius around a prior path; the radius grows with the frames
  since the anchor and with the H3 / M2 disagreement. Priors: none, h3 (H3 carried from the anchor), ch3 (the H3
  prior clipped into the widened chain box where the chain has a detection). The agreement check picks among the
  top TRIES frames; bridging as RA.
- CB "Chain Box" combinations: CBs (SM peaks re-scored by the distance outside the chain box), CBx (XFeat point
  replaced by the DH point outside the chain box), CBd (SM point outside the box replaced by the best peak inside,
  else the DH point).
- AA_SM: agent B's pre-registered Auto Anchors grid with the DINO source (bt_b_anchor.py, never run by B).
- ORA: the RA / LF anchors at the same frames with the truth point (oracle, diagnostic only).

Stages: run, report, strips, timing. Usage: run.sh repo bt_c_eval.py <stage> [--jobs 2]"""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_anchor as ba
import bt_b_dino as bd
import bt_b_eval as ev
import point_eval3 as pe3

BDIR = os.environ.get('BT_BDIR', '')  # agent B's output folder (read only)
ADIR = os.path.join(os.path.dirname(BDIR.rstrip('/')), 'a') if BDIR else ''  # agent A's output folder (read only)
H3 = 'H3_r4_b4_n3_s32'
M2 = 'M2_r4'  # second tracker for the H3 uncertainty (round 3 lost score pair)
SM = 'SM_S2048_T3_R32_g1'  # the Semantic Seed Match source
XF = 'XF_r1.5_b1_R0_t'  # B's XFeat pick
DH = 'DH_DC_s8_p1_dax_R16_c0'  # A's pick
CH = 'DC_s8_p1_dax'  # the chain behind DH (box, link state)
MDIST = 1.5  # margin: the second peak must be at least this far from the best (% width)
CH_TOL = 0.25  # chain box widened by this share of its longer side on every side
TAU_A = 0.5  # anchor candidates need at least this similarity (B's fine acceptance TAU_F)
MAXDROP = 10  # RA: at most this many anchors dropped per target
RHO0, RHO1 = 1.0, 0.25  # LF radius: % width at the anchor, plus % width per frame since the anchor
TRIES = 3  # LF: frames tried by the agreement check before the best is taken anyway
NCC_R = 32  # NCC refine of a non-top SM peak (as B's R32)


# ---- grids (declared before any result) ---------------------------------------------------------------------


def ra_grid():
    return [
        dict(fam='RA', G=G, A=A, cf=cf, fill=fill)
        for G in (5, 10, 20)
        for A in (1.5, 3.0)
        for cf in (0, 1)
        for fill in ('c', 'ci')
    ]


def lf_grid():
    out = []
    for prior in ('none', 'h3', 'ch3'):
        for G in (5, 10):
            for lam in (0.05, 0.15) if prior != 'none' else (0.0,):
                for A in (1.5, 3.0):
                    out.append(dict(fam='LF', prior=prior, G=G, lam=lam, A=A))
    return out


def cb_grid():
    return (
        [dict(fam='CBs', lam=lam) for lam in (0.02, 0.1)]
        + [dict(fam='CBx', tol=tol) for tol in (0.0, 0.25)]
        + [dict(fam='CBd')]
    )


def aa_grid_all():
    """B's 12 never-run Auto Anchors configs with a DINO source (S1024 and S2048 x tau x nmin)"""
    return [c for c in ba.grid() if c['src'].startswith('SM')]


def cname(c):
    f = c['fam']
    if f == 'RA':
        return 'RA_G%d_A%g_cf%d_%s' % (c['G'], c['A'], c['cf'], c['fill'])
    if f == 'LF':
        return 'LF_%s_G%d_l%g_A%g' % (c['prior'], c['G'], c['lam'], c['A'])
    if f == 'CBs':
        return 'CBs_l%g' % c['lam']
    if f == 'CBx':
        return 'CBx_t%g' % c['tol']
    if f == 'CBd':
        return 'CBd'
    raise ValueError(f)


# ---- one target -------------------------------------------------------------------------------------------------


class Tgt:
    """one long run (target) with every cached input, indexed by j = frame - k0"""

    def __init__(self, ctx, r, dino, xf, chain):
        self.ctx, self.r = ctx, r
        self.k0, self.m, self.W = r['k0'], len(r['frames']), r['w']
        self.p0 = np.array(r['truth'][0], float)
        self.P = dino[SM]
        self.SC, _, self.SRC = dino[SM + '#aux']
        self.C = dino[SM + '#cand']
        self.XF = xf[XF]
        self.DH = chain[DH][0]
        self.BOX, self.HOW = chain[CH][1], chain[CH][2]
        self.cache = {}
        self.nfresh = 0
        self.tmpl = bd.ncc_template(ctx.g2[self.k0], ctx.s2, self.p0)
        self._cands()

    def _cands(self):
        """per frame: list of (point, similarity) of the SM peaks, the top one replaced by the SM point (NCC refined);
        margin = best similarity minus the best peak farther than MDIST; quality q = similarity + margin"""
        m = self.m
        self.cand = [[] for _ in range(m)]
        self.q = np.full(m, -np.inf)
        self.margin = np.full(m, np.nan)
        for j in range(1, m):
            cs = self.C[j]
            if not cs:
                continue
            top = int(np.argmax([c[2] for c in cs]))
            ref = np.array(cs[top][:2])
            far = [c[2] for c in cs if np.hypot(c[0] - ref[0], c[1] - ref[1]) / self.W * 100 > MDIST]
            second = max(far) if far else min(c[2] for c in cs)
            seen = set()
            for i, c in enumerate(cs):
                key = (round(c[0]), round(c[1]))
                if key in seen:
                    continue
                seen.add(key)
                p = self.P[j].copy() if i == top else np.array(c[:2], float)
                self.cand[j].append([p, float(c[2]), i == top])
            self.cand[j].sort(key=lambda t: -t[1])
            if self.SRC[j] in (0, 1) and np.isfinite(self.SC[j]):
                self.margin[j] = self.SC[j] - second
                if self.SC[j] >= TAU_A:
                    self.q[j] = self.SC[j] + self.margin[j]

    def refined(self, j, c):
        """-> the point of candidate c, NCC refined (R32 on the 1/2 grey) unless it is the SM point itself"""
        p, s, top = c[:3]
        if top or self.tmpl is None:
            return p
        if len(c) > 3:
            return c[3]
        q, _ = bd.ncc_refine(self.ctx.g2[self.k0 + j], self.ctx.s2, self.tmpl, p, NCC_R)
        c.append(q)
        return q

    # chain box
    def det(self, j):
        return self.HOW[j] == 'det'

    def wbox(self, j):
        b = self.BOX[j]
        t = CH_TOL * max(b[2] - b[0], b[3] - b[1])
        return (b[0] - t, b[1] - t, b[2] + t, b[3] + t)

    def dist_box(self, j, p, tol=None):
        """-> % width of p outside the widened chain box at frame j (0 inside, 0 without a detection)"""
        if not self.det(j):
            return 0.0
        if tol is None:
            b = self.wbox(j)
        else:
            bb = self.BOX[j]
            t = tol * max(bb[2] - bb[0], bb[3] - bb[1])
            b = (bb[0] - t, bb[1] - t, bb[2] + t, bb[3] + t)
        dx = max(b[0] - p[0], 0.0, p[0] - b[2])
        dy = max(b[1] - p[1], 0.0, p[1] - b[3])
        return float(np.hypot(dx, dy)) / self.W * 100

    def clip_box(self, j, p):
        b = self.wbox(j)
        return np.array([min(max(p[0], b[0]), b[2]), min(max(p[1], b[1]), b[3])])

    # carries
    def carry(self, name, j, p, dirn):
        """-> P of the method carried from frame j (index) with point p: forward to the end, or backward to j = 0;
        P[s] is frame j + dirn * s. Cached per (name, j, p, dirn)."""
        key = (name, j, round(float(p[0]), 2), round(float(p[1]), 2), dirn)
        if key not in self.cache:
            ns = (self.m - 1 - j) if dirn > 0 else j
            self.cache[key] = pe3.carry3(self.ctx, name, self.k0 + j, np.array(p, float), dirn, nsteps=ns)[0]
            self.nfresh += 1
        return self.cache[key]

    def interp(self, a, pa, b, pb, j):
        """pan-cancelled linear interpolation between the anchors (a, pa) and (b, pb) at frame j"""
        c = self.ctx
        wb = c.world(self.k0 + b, self.k0 + a, pb)
        w = pa + (j - a) / (b - a) * (wb - pa)
        return c.world(self.k0 + a, self.k0 + j, w)

    def seg_d(self, a, pa, b, pb):
        """-> per interior frame j (a < j < b): (forward carry, backward carry, distance % width)"""
        F = self.carry(H3, a, pa, 1)
        Bk = self.carry(H3, b, pb, -1)
        out = []
        for j in range(a + 1, b):
            f, g = F[j - a], Bk[b - j]
            out.append((f, g, float(np.hypot(*(f - g))) / self.W * 100))
        return out

    def disagree(self, a, pa, b, pb, A):
        """the user's middle check: the median carry distance over the middle third of the gap is above A % width"""
        if b - a < 2:
            return False
        sd = self.seg_d(a, pa, b, pb)
        lo, hi = a + (b - a) // 3, b - (b - a) // 3
        d = [t[2] for j, t in zip(range(a + 1, b), sd) if lo <= j <= hi] or [sd[len(sd) // 2][2]]
        return float(np.median(d)) > A

    def bridge(self, anchors, A, fill):
        """anchors: sorted list of (j, point). -> (P (m, 2), agree (m,) bool: the carries agree within A at the frame)"""
        m = self.m
        P = np.full((m, 2), np.nan)
        agree = np.ones(m, bool)
        for i, (a, pa) in enumerate(anchors):
            P[a] = pa
            if i + 1 < len(anchors):
                b, pb = anchors[i + 1]
                for j, (f, g, d) in zip(range(a + 1, b), self.seg_d(a, pa, b, pb)):
                    w = (b - j) / (b - a)
                    bl = w * f + (1 - w) * g
                    if fill == 'ci':
                        bl = 0.5 * (bl + self.interp(a, pa, b, pb, j))
                    if d > A:
                        agree[j] = False
                        P[j] = self.P[j] if self.SRC[j] != 2 else bl
                    else:
                        P[j] = bl
            else:
                F = self.carry(H3, a, pa, 1)
                P[a + 1 :] = F[1 : m - a]
        return P, agree


# ---- the methods --------------------------------------------------------------------------------------------------


def run_ra(t, c):
    """Read-ahead Anchors -> (P, anchors, agree)"""
    m, G, A = t.m, c['G'], c['A']
    anchors = {0: t.p0}
    dropped, closed, checked = set(), set(), {}
    ndrop = 0

    def ok_frame(j):
        if not np.isfinite(t.q[j]) or j in dropped or j in anchors:
            return False
        return not c['cf'] or t.dist_box(j, t.P[j]) == 0.0

    while True:
        ks = sorted(anchors)
        # agreement first: the first disagreeing pair loses its less supported anchor
        bad = None
        for a, b in zip(ks[:-1], ks[1:]):
            key = (a, b)
            if key not in checked:
                checked[key] = t.disagree(a, anchors[a], b, anchors[b], A)
            if checked[key]:
                bad = (a, b)
                break
        if bad is not None and ndrop < MAXDROP:
            a, b = bad
            i = ks.index(a)

            def support(x, other):
                nb = [
                    y
                    for y in (
                        ks[ks.index(x) - 1] if ks.index(x) > 0 else None,
                        ks[ks.index(x) + 1] if ks.index(x) + 1 < len(ks) else None,
                    )
                    if y is not None and y != other
                ]
                s = 0
                for y in nb:
                    kk = (min(x, y), max(x, y))
                    if kk not in checked:
                        checked[kk] = t.disagree(kk[0], anchors[kk[0]], kk[1], anchors[kk[1]], A)
                    s += 0 if checked[kk] else 1
                return s

            if a == 0:
                drop = b
            else:
                sa, sb = (support(a, b), t.q[a]), (support(b, a), t.q[b])
                drop = a if sa < sb else b
            del anchors[drop]
            dropped.add(drop)
            ndrop += 1
            closed = {g for g in closed if drop not in g}
            continue
        # gaps: split the longest open gap at its best-ranked frame
        segs = list(zip(ks[:-1], ks[1:])) + [(ks[-1], m)]
        gaps = [(b - a, a, b) for a, b in segs if (b - a) > G and (a, b) not in closed]
        if not gaps:
            break
        _, a, b = max(gaps)
        js = [j for j in range(a + 1, min(b, m)) if ok_frame(j)]
        if not js:
            closed.add((a, b))
            continue
        j = max(js, key=lambda x: t.q[x])
        anchors[j] = t.P[j].copy()
    an = sorted(anchors.items())
    P, agree = t.bridge(an, A, c['fill'])
    return P, an, agree


def run_lf(t, c):
    """Leapfrog Steering -> (P, anchors, agree)"""
    m, G, A, lam, prior = t.m, c['G'], c['A'], c['lam'], c['prior']
    an = [(0, t.p0)]
    a, pa = 0, t.p0
    while a < m - 1:
        end = min(a + G, m - 1)
        Q = t.carry(H3, a, pa, 1)
        Q2 = t.carry(M2, a, pa, 1) if prior != 'none' else None
        best = {}  # frame -> (score, cand)
        for j in range(a + 1, end + 1):
            for cd in t.cand[j]:
                if cd[1] < TAU_A or t.SRC[j] == 2:
                    continue
                if prior == 'none':
                    sc = cd[1]
                else:
                    qj = Q[j - a]
                    if prior == 'ch3' and t.det(j):
                        qj = t.clip_box(j, qj)
                    p = t.refined(j, cd) if not cd[2] else cd[0]
                    d = float(np.hypot(*(p - qj))) / t.W * 100
                    rho = RHO0 + RHO1 * (j - a) + float(np.hypot(*(Q[j - a] - Q2[j - a]))) / t.W * 100
                    sc = cd[1] - lam * max(0.0, d / rho - 1.0)
                if j not in best or sc > best[j][0]:
                    best[j] = (sc, cd)
        if not best:  # nothing to anchor on: H3 carries on to the window end (a soft anchor)
            an.append((end, Q[end - a].copy()))
            a, pa = end, Q[end - a].copy()
            continue
        order = sorted(best, key=lambda j: -best[j][0])
        pick = None
        for j in order[:TRIES]:
            p = t.refined(j, best[j][1])
            if not t.disagree(a, pa, j, p, A):
                pick = (j, p)
                break
        if pick is None:
            j = order[0]
            pick = (j, t.refined(j, best[j][1]))
        an.append((pick[0], np.array(pick[1], float)))
        a, pa = pick[0], np.array(pick[1], float)
    P, agree = t.bridge(an, A, 'c')
    return P, an, agree


def run_cb(t, c):
    m = t.m
    P = t.P.copy()
    if c['fam'] == 'CBx':
        P = t.XF.copy()
        for j in range(1, m):
            if np.isfinite(P[j]).all() and t.dist_box(j, P[j], tol=c['tol']) > 0:
                P[j] = t.DH[j]
        return P
    for j in range(1, m):
        if t.SRC[j] == 2 or not t.cand[j]:
            continue
        if c['fam'] == 'CBs':
            best = max(t.cand[j], key=lambda cd: cd[1] - c['lam'] * t.dist_box(j, t.refined(j, cd)))
            P[j] = t.refined(j, best)
        else:  # CBd
            if t.dist_box(j, P[j]) == 0:
                continue
            ins = [cd for cd in t.cand[j] if cd[1] >= TAU_A and t.dist_box(j, t.refined(j, cd)) == 0]
            P[j] = t.refined(j, ins[0]) if ins else t.DH[j]
    return P


def oracle(t, an, A, fill):
    """the same anchor frames with the truth point where the frame has a visible truth label"""
    r = t.r
    an2 = []
    for j, p in an:
        if j > 0 and r['lab'][j] and r['vis'][j]:
            p = np.array(r['truth'][j], float)
        an2.append((j, p))
    return t.bridge(an2, A, fill)[0]


# ---- stages -----------------------------------------------------------------------------------------------------


def load_inputs():
    with open(os.path.join(BDIR, 'res_dino.pkl'), 'rb') as f:
        dino = pickle.load(f)
    with open(os.path.join(BDIR, 'res_xfeat.pkl'), 'rb') as f:
        xf = pickle.load(f)
    with open(os.path.join(ADIR, 'res_chain.pkl'), 'rb') as f:
        ch = pickle.load(f)
    chain = {k: {DH: v[DH], CH: v[CH]} for k, v in ch.items()}
    return dino, xf, chain


def run_burst(args):
    a, b, dino, xf, chain = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    ctx = pe3.Ctx3(a.root, a.root3, b)
    res, aux, tm = {}, {}, {}
    for r in runs:
        key = (r['burst'], r['target'])
        t = Tgt(ctx, r, dino[key], xf[key], chain[key])
        res[key], aux[key] = {}, {}
        for c in ra_grid() + lf_grid() + cb_grid():
            t0 = time.perf_counter()
            n0 = t.nfresh
            nm = cname(c)
            if c['fam'] in ('RA', 'LF'):
                P, an, agree = (run_ra if c['fam'] == 'RA' else run_lf)(t, c)
                res[key][nm] = P
                res[key]['ORA_' + nm] = oracle(t, an, c['A'], c.get('fill', 'c'))
                aux[key][nm] = dict(anchors=an, agree=agree)
            else:
                res[key][nm] = run_cb(t, c)
            tm.setdefault(nm, []).append(((time.perf_counter() - t0) / max(t.m - 1, 1) * 1e3, t.nfresh - n0))
        # B's Auto Anchors with the DINO sources (B's code, B's grid)
        for c in aa_grid_all():
            t0 = time.perf_counter()
            P0 = dino[key][c['src']]
            SC, SRCc = ba.score_of(dino[key][c['src'] + '#aux'], c['src'])
            an = ba.anchors_of(P0, SC, SRCc, r['k0'], c['tau'], c['nmin'])
            res[key][ba.cname(c)] = ba.carry_anchors(ctx, an, r['k0'], c.get('mode', 'near'))
            aux[key][ba.cname(c)] = dict(anchors=[(k - r['k0'], p) for k, p in an])
            tm.setdefault(ba.cname(c), []).append(((time.perf_counter() - t0) / max(t.m - 1, 1) * 1e3, -1))
        print(f'{key}: done, {t.nfresh} carries', flush=True)
    return b, res, aux, tm


def stage_run(a):
    dino, xf, chain = load_inputs()
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    if a.only:
        bursts = [b for b in bursts if b.startswith(a.only)]
    order = sorted(bursts, key=lambda b: -sum(len(r['frames']) for r in ev.load_runs(a.root3) if r['burst'] == b))
    from multiprocessing import Pool

    res, aux, tms = {}, {}, {}
    t0 = time.perf_counter()
    with Pool(a.jobs) as pool:
        tasks = [
            (
                a,
                b,
                {k: v for k, v in dino.items() if k[0] == b},
                {k: v for k, v in xf.items() if k[0] == b},
                {k: v for k, v in chain.items() if k[0] == b},
            )
            for b in order
        ]
        for b, rr, ax, tm in pool.imap_unordered(run_burst, tasks):
            res.update(rr)
            aux.update(ax)
            for k, v in tm.items():
                tms.setdefault(k, []).extend(v)
            print(f'{b}: done ({time.perf_counter() - t0:.0f} s)', flush=True)
    sfx = '_' + a.only if a.only else ''
    with open(os.path.join(a.out, 'res_c%s.pkl' % sfx), 'wb') as f:
        pickle.dump(res, f)
    with open(os.path.join(a.out, 'aux_c%s.pkl' % sfx), 'wb') as f:
        pickle.dump(aux, f)
    with open(os.path.join(a.out, 'timing_c%s.pkl' % sfx), 'wb') as f:
        pickle.dump(tms, f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['run', 'report', 'strips', 'timing'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--best', default='')
    ap.add_argument('--only', default='', help='smoke test: bursts whose name starts with this')
    a = ap.parse_args()
    if a.stage == 'run':
        stage_run(a)
    else:
        import bt_c_report as rp

        {'report': rp.stage_report, 'strips': rp.stage_strips, 'timing': rp.stage_timing}[a.stage](a)


if __name__ == '__main__':
    main()
