# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push D: the most accurate one-click point tracker from fast parts only (RESEARCH, THROWAWAY; not
imported by the runtime; numpy only, runs in the repo venv or agent B's torch venv).

The user's decision: DINO is rejected (too slow); combine the techniques for the best accuracy, then measure the
speed and attack the biggest time sinks. Source: agent B's XFeat Sparse Seed Match (keypoints and descriptors cached
on the 1/4 grey), steered as agent C's Leapfrog Steering does, with H3 filling the frames without a confident match.

Families (every grid fixed in this file before any of its results was seen; counts in the note):

- XON "Online Steering": one pass, frame by frame, as a runtime would run. An H3 stepper carries the previous output
  point one frame (the gap fill and the prior). The XFeat matches of the frame (mutual nearest neighbours against the
  seed bank) propose the click by their offsets; the proposals are clustered greedily (radius CR % width, at least
  NMIN members, up to KC clusters), each cluster is a candidate with the score s = n / (n + SN). Steered score:
  s - lam * max(0, d / rho - 1) with d the distance to the prior (% width) and rho = RHO0 + RHO1 * (frames since the
  last accepted match); prior none (no steering), h3 (the H3 point) or ch3 (the H3 point clipped into the widened
  chain box on detection frames); cb: minus CB_LAM per % width outside the widened chain box. The best candidate is
  accepted when its score is at least ACC, else the frame takes the H3 point. trust: a raw top cluster with at least
  TRUST_N members and TRUST_X times the members of the next cluster is accepted whatever the steering says (the
  wagtail rule). est: the cluster point is the median of all its proposals (med) or of the NEAR proposals with the
  smallest offsets (near). The seed bank grows with the keypoints near an accepted point (cluster of at least 4).
- XLF "XFeat Leapfrog": agent C's run_lf (bt_c_eval.py, unchanged) with the candidates of the unsteered XON pass
  (prior none, cb 0, est med) in place of the DINO peaks; disagreeing frames take that pass's top candidate.
- FR "Fine Recentre": a post-process of any XON / XLF output: the seed patch (FR_P half px on the 1/2 grey) is searched
  by NCC within FR_RAD % width of each output point, and the point moves to the sub-pixel peak when the score is at
  least FR_TAU. Picked by a nested LOBO (base config first, then the FR config including off).

- XRO "ROI Keypoints" (added after the first results, pre-registered before its own run): XON with the keypoints of
  each frame taken from an XFeat run (ONNX, bt_d_pipe.XOnnx) on a crop around the H3 prediction (the click on the
  seed frame): half side ROI_H % width, on the 1/2 or the 1/4 grey, at most ROI_K keypoints, alone or together with
  the global 1/4 keypoints (union). Two base configs (the chain-free and the in-sample XON picks).

Chain-free subfamilies (XON-nc, XLF-nc: prior none / h3 and cb 0) answer the Detection Chain question, since the
viewer does not compute detections per frame (see the note).

Stages: run, report, strips. Usage: run.sh repo bt_d_eval.py <stage> [--jobs 4] [--kp tag]"""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev
import bt_c_eval as bc
import point_eval as pe
import point_eval3 as pe3

BDIR = os.environ.get('BT_BDIR', '')  # agent B's output folder (read only)
ADIR = os.path.join(os.path.dirname(BDIR.rstrip('/')), 'a') if BDIR else ''  # agent A's output folder (read only)
CDIR = os.path.join(os.path.dirname(BDIR.rstrip('/')), 'c') if BDIR else ''  # agent C's output folder (read only)
H3 = 'H3_r4_b4_n3_s32'
DH, CH = bc.DH, bc.CH  # agent A's pick and its chain
MIN_SIM = 0.82  # XFeat's default match threshold (as B)
RS = 1.5  # seed / bank radius % width (B's pick XF_r1.5_b1)
BANK_MAX = 400  # seed bank cap (as B)
NMIN = 2  # members a cluster needs (B's NMIN)
CR = 1.5  # cluster radius % width
KC = 4  # clusters kept per frame
SN = 8.0  # cluster score s = n / (n + SN)
ACC = 0.15  # a steered score at least this is accepted (n = 2 without penalty: 0.2)
RHO0, RHO1 = bc.RHO0, bc.RHO1  # C's radius: % width, plus % width per frame since the last accepted match
CB_LAM = 0.1  # cb: score penalty per % width outside the widened chain box
TRUST_N, TRUST_X = 16, 3.0  # trust: raw top cluster members, and times the next cluster
NEAR = 5  # est near: proposals with the smallest offsets
XLF_TAU = ACC  # XLF: bc.TAU_A replaced by this (the candidate score is n / (n + SN), not a DINO similarity)
SKIP = 1  # speed variant skip<k>: XFeat matching only on every k-th frame of the run, H3 carries the others
ROI_K = 1024  # XRO: keypoints of the crop
XRO_BASE = ('XON_none_cb0_t0_near', 'XON_ch3_l0.15_cb1_t1_med')  # XRO: the base configs (picks of the first run)
XLF_SRC = 'XON_none_cb0_t0_med'  # the XON pass whose candidates XLF steers


# ---- grids (declared before any result) ---------------------------------------------------------------------


def xon_grid():
    out = []
    for prior in ('none', 'h3', 'ch3'):
        for lam in (0.15, 0.5) if prior != 'none' else (0.0,):
            for cb in (0, 1):
                for trust in (0, 1) if prior != 'none' else (0,):
                    for est in ('med', 'near'):
                        out.append(dict(fam='XON', prior=prior, lam=lam, cb=cb, trust=trust, est=est))
    return out  # 4 + 32 = 36


def xlf_grid():
    out = []
    for prior in ('none', 'h3', 'ch3'):
        for G in (5, 10):
            for lam in (0.15, 0.5) if prior != 'none' else (0.0,):
                for A in (1.5, 3.0):
                    out.append(dict(fam='LF', prior=prior, G=G, lam=lam, A=A))
    return out  # 4 + 8 + 8 = 20


def xro_grid():
    out = []
    for base in XRO_BASE:
        for half in (5.0, 10.0):
            for sc in (2, 4):
                for un in (0, 1):
                    out.append(dict(base=base, half=half, sc=sc, un=un))
    return out  # 2 x 2 x 2 x 2 = 16


def xroname(c):
    return 'XRO_%s_h%g_s%d_u%d' % (c['base'][4:], c['half'], c['sc'], c['un'])


def fr_grid():
    return [dict(P=P, rad=rad, tau=tau) for P in (32, 48) for rad in (0.5, 1.0) for tau in (0.5, 0.7)]  # 8 (+ off)


def cname(c):
    if c['fam'] == 'XON':
        if c['prior'] == 'none':
            return 'XON_none_cb%d_t0_%s' % (c['cb'], c['est'])
        return 'XON_%s_l%g_cb%d_t%d_%s' % (c['prior'], c['lam'], c['cb'], c['trust'], c['est'])
    return 'X' + bc.cname(c)  # XLF_<prior>_G.._l.._A..


def frname(c):
    return 'FR_p%d_r%g_t%g' % (c['P'], c['rad'], c['tau'])


def chain_free(name):
    return '_ch3_' not in name and '_cb1' not in name


# ---- XFeat candidates ---------------------------------------------------------------------------------------


class Bank:
    """the seed bank: descriptors and offsets to the click of the keypoints near the click (and near accepted points)"""

    def __init__(self, Z, k0, p0, W):
        self.kp, self.ds, self.nk, self.W = Z['kp'], Z['ds'], Z['nk'], W
        self.d, self.o = self.near(k0, p0)

    def near(self, k, p):
        kp = self.kp[k, : self.nk[k]]
        m = np.hypot(kp[:, 0] - p[0], kp[:, 1] - p[1]) <= RS / 100 * self.W
        return np.asarray(self.ds[k, : self.nk[k]][m], np.float32), p - kp[m]

    def grow(self, k, p):
        d2, o2 = self.near(k, p)
        if len(d2):
            self.d = np.concatenate([self.d, d2])[-BANK_MAX:]
            self.o = np.concatenate([self.o, o2])[-BANK_MAX:]

    def candidates(self, k, est):
        """-> list of (point, members n, score s) sorted by n (largest first), at most KC"""
        if len(self.d) == 0 or self.nk[k] == 0:
            return []
        D = np.asarray(self.ds[k, : self.nk[k]], np.float32)
        S = self.d @ D.T
        j = S.argmax(1)
        ib = S.argmax(0)
        i = np.arange(len(self.d))
        ok = (ib[j] == i) & (S[i, j] >= MIN_SIM)
        if ok.sum() < NMIN:
            return []
        prop = self.kp[k, : self.nk[k]][j[ok]] + self.o[ok]
        offn = np.hypot(*self.o[ok].T)
        r = CR / 100 * self.W
        dd = np.hypot(prop[:, None, 0] - prop[None, :, 0], prop[:, None, 1] - prop[None, :, 1]) <= r
        left = np.ones(len(prop), bool)
        out = []
        while len(out) < KC and left.sum() >= NMIN:
            cnt = (dd & left[None, :]).sum(1) * left
            c = int(np.argmax(cnt))
            if cnt[c] < NMIN:
                break
            mem = dd[c] & left
            left &= ~mem
            P, on = prop[mem], offn[mem]
            if est == 'near' and len(P) > NEAR:
                P = P[np.argsort(on)[:NEAR]]
            n = int(mem.sum())
            out.append((np.median(P, 0), n, n / (n + SN)))
        return out


class ZRoi:
    """keypoints computed online on a crop around a given centre (frame by frame), in the arrays Bank reads; with un
    the global keypoints of the frame (Zg) are appended"""

    def __init__(self, ctx, g4, Zg, c, xo):
        self.ctx, self.Zg, self.c, self.xo = ctx, Zg, c, xo
        self.g = ctx.g2 if c['sc'] == 2 else g4
        self.s = ctx.w / self.g.shape[2]  # full px per crop px
        cap = ROI_K + (Zg['kp'].shape[1] if c['un'] else 0)
        n = ctx.n
        self.kp = np.zeros((n, cap, 2), np.float32)
        self.ds = np.zeros((n, cap, 64), np.float32)
        self.nk = np.zeros(n, np.int64)
        self.ms = []

    def __getitem__(self, key):  # Bank reads Z['kp'], Z['ds'], Z['nk']
        return getattr(self, key)

    def roi(self, k, ctr):
        gh, gw = self.g.shape[1:]
        side = max(64, int(round(2 * self.c['half'] / 100 * self.ctx.w / self.s / 32)) * 32)
        side_y, side_x = min(side, gh // 32 * 32), min(side, gw // 32 * 32)
        x0 = int(np.clip(round(ctr[0] / self.s - side_x / 2), 0, gw - side_x))
        y0 = int(np.clip(round(ctr[1] / self.s - side_y / 2), 0, gh - side_y))
        t0 = time.perf_counter()
        kp, ds = self.xo(np.asarray(self.g[k, y0 : y0 + side_y, x0 : x0 + side_x], np.float32))
        self.ms.append((time.perf_counter() - t0) * 1e3)
        m = len(kp)
        self.kp[k, :m] = (kp + [x0, y0]) * self.s
        self.ds[k, :m] = ds
        if self.c['un']:
            mg = int(self.Zg['nk'][k])
            self.kp[k, m : m + mg] = self.Zg['kp'][k, :mg]
            self.ds[k, m : m + mg] = self.Zg['ds'][k, :mg]
            m += mg
        self.nk[k] = m


class Chain:
    """agent A's Detection Chain of one target (box, link state per frame), with C's widened box helpers"""

    def __init__(self, ch, W):
        self.BOX, self.HOW, self.W = ch[CH][1], ch[CH][2], W

    det = bc.Tgt.det
    wbox = bc.Tgt.wbox
    dist_box = bc.Tgt.dist_box
    clip_box = bc.Tgt.clip_box


def run_xon(ctx, Z, r, chain, c, tk=None):
    """-> (P (m, 2) indexed from k0, aux dict: src per frame (0 accepted match, 1 trust, 2 H3), members, candidates)"""
    k0, m, W = r['k0'], len(r['frames']), r['w']
    p0 = np.array(r['truth'][0], float)
    roi = isinstance(Z, ZRoi)
    if roi:
        Z.roi(k0, p0)
    bank = Bank(Z, k0, p0, W)
    ch = Chain(chain, W)
    tk = tk or pe3.build3(H3)
    st = tk.start(ctx, k0, p0)
    P = np.full((m, 2), np.nan)
    P[0] = p0
    SRC = np.full(m, -1)
    NM = np.zeros(m, int)
    CANDS = [[] for _ in range(m)]
    last, since = p0.copy(), 0
    for j in range(1, m):
        k = k0 + j
        h, _, _ = tk.step(ctx, st, k - 1, last, 1)
        since += 1
        if roi and j % SKIP == 0:
            Z.roi(k, h)
        cands = bank.candidates(k, c['est']) if j % SKIP == 0 else []
        CANDS[j] = cands
        best, bsc = None, -np.inf
        if c['prior'] != 'none':
            q = ch.clip_box(j, h) if (c['prior'] == 'ch3' and ch.det(j)) else h
            rho = RHO0 + RHO1 * since
        for p, n, s in cands:
            sc = s
            if c['prior'] != 'none':
                d = float(np.hypot(*(p - q))) / W * 100
                sc -= c['lam'] * max(0.0, d / rho - 1.0)
            if c['cb']:
                sc -= CB_LAM * ch.dist_box(j, p)
            if sc > bsc:
                best, bsc = (p, n), sc
        src = 2
        if c.get('trust') and cands:
            n1 = cands[0][1]
            n2 = cands[1][1] if len(cands) > 1 else 0
            if n1 >= TRUST_N and n1 >= TRUST_X * n2:
                best, bsc, src = (cands[0][0], n1), np.inf, 1
        if best is not None and bsc >= ACC:
            out = np.array(best[0], float)
            src = 1 if src == 1 else 0
            since = 0
            if best[1] >= 4:
                bank.grow(k, out)
            # the H3 history takes the accepted step (residual to the pan, as H3x.step records it)
            st['hist'][-1] = (out - last) - (ctx.step_pt(k - 1, 1, last, False) - last)
        else:
            out, src = h, 2
        P[j], SRC[j], NM[j] = out, src, best[1] if best is not None else 0
        last = out
    return P, dict(src=SRC, nm=NM, cands=CANDS)


class XT(bc.Tgt):
    """a bc.Tgt fed with XFeat candidates (of the unsteered XON pass) instead of DINO peaks, for bc.run_lf"""

    def __init__(self, ctx, r, cands, Pxon, chain):
        self.ctx, self.r = ctx, r
        self.k0, self.m, self.W = r['k0'], len(r['frames']), r['w']
        self.p0 = np.array(r['truth'][0], float)
        self.BOX, self.HOW = chain[CH][1], chain[CH][2]
        self.cache, self.nfresh, self.tmpl = {}, 0, None
        self.cand = [[[np.array(p, float), s, True] for p, n, s in cs] for cs in cands]
        for cs in self.cand:
            cs.sort(key=lambda t: -t[1])
        self.SRC = np.array([0 if cs else 2 for cs in cands])
        self.P = np.array([cs[0][0] if cs else Pxon[j] for j, cs in enumerate(self.cand)], float)


def fine_recentre(ctx, r, P, c):
    """-> P with every point j >= 1 moved to the NCC peak of the seed patch within c['rad'] % width when the peak score
    is at least c['tau']"""
    s2, g2, k0 = ctx.s2, ctx.g2, r['k0']
    ps, o = c['P'], c['P'] // 2
    p0 = np.array(r['truth'][0], float) / s2
    cc = (int(round(p0[0])), int(round(p0[1])))
    T = pe._crop(g2[k0], cc[0] - o, cc[1] - o, ps, ps)
    frac = p0 - np.array(cc, float)
    R = max(2, int(round(c['rad'] / 100 * r['w'] / s2)))
    Q = P.copy()
    for j in range(1, len(P)):
        if not np.isfinite(P[j]).all():
            continue
        pc = P[j] / s2
        q = (int(round(pc[0])), int(round(pc[1])))
        reg = pe._crop(g2[k0 + j], q[0] - R - o, q[1] - R - o, ps + 2 * R, ps + 2 * R)
        ry, rx, sc = pe._peak(pe._maps(reg, [T], ps, R)[0])
        if sc >= c['tau']:
            Q[j] = (np.array([q[0] - R + rx, q[1] - R + ry]) + frac) * s2
    return Q


# ---- stages -----------------------------------------------------------------------------------------------------


def kp_cache(a, b):
    """-> the XFeat cache of burst b: agent B's (tag '') or a speed variant of this round (<out>/cache/<b>/xfeat_<tag>)"""
    p = (
        os.path.join(BDIR, 'cache', b, 'xfeat.npz')
        if not a.kp
        else os.path.join(a.out, 'cache', b, 'xfeat_%s.npz' % a.kp)
    )
    z = np.load(p)
    return dict(kp=z['kp'], ds=z['ds'], nk=z['nk'])


def run_burst(args):
    a, b, chain = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    ctx = pe3.Ctx3(a.root, a.root3, b)
    Z = kp_cache(a, b)
    res, tm = {}, {}
    bc.TAU_A = XLF_TAU
    global SKIP
    SKIP = a.skip
    fam = a.fam.split(',')
    for r in runs:
        key = (r['burst'], r['target'])
        res[key] = {}
        cands = Pxon = None
        for c in xon_grid():
            nm = cname(c)
            if 'XON' not in fam and nm != XLF_SRC:
                continue
            t0 = time.perf_counter()
            P, aux = run_xon(ctx, Z, r, chain[key], c)
            tm.setdefault(nm, []).append((time.perf_counter() - t0) / max(len(P) - 1, 1) * 1e3)
            res[key][nm] = P
            res[key][nm + '#src'] = aux['src']
            if nm == XLF_SRC:
                cands, Pxon = aux['cands'], P
        if 'XLF' in fam:
            t = XT(ctx, r, cands, Pxon, chain[key])
            for c in xlf_grid():
                t0 = time.perf_counter()
                P, an, agree = bc.run_lf(t, c)
                tm.setdefault(cname(c), []).append((time.perf_counter() - t0) / max(len(P) - 1, 1) * 1e3)
                res[key][cname(c)] = P
                res[key][cname(c) + '#an'] = an
        if 'XRO' in fam:
            from bt_d_pipe import XOnnx

            xo = XOnnx(os.path.join(a.out, 'onnx', 'xfeat.onnx'), 2, ROI_K)
            g4 = np.load(os.path.join(a.root, 'cache', b, 'g4.npy'), mmap_mode='r')
            base = {cname(c): c for c in xon_grid()}
            for c in xro_grid():
                zr = ZRoi(ctx, g4, Z, c, xo)
                t0 = time.perf_counter()
                P, aux = run_xon(ctx, zr, r, chain[key], base[c['base']])
                nm = xroname(c)
                tm.setdefault(nm, []).append((time.perf_counter() - t0) / max(len(P) - 1, 1) * 1e3)
                tm.setdefault(nm + ' xfeat', []).append(float(np.median(zr.ms)))
                res[key][nm] = P
                res[key][nm + '#src'] = aux['src']
        if 'FR' in fam:
            for nm in [n for n in list(res[key]) if '#' not in n]:
                for c in fr_grid():
                    t0 = time.perf_counter()
                    res[key][nm + '+' + frname(c)] = fine_recentre(ctx, r, res[key][nm], c)
                    tm.setdefault('FR', []).append((time.perf_counter() - t0) / max(len(r['frames']) - 1, 1) * 1e3)
        print(f'{key}: done', flush=True)
    return b, res, tm


def stage_run(a):
    with open(os.path.join(ADIR, 'res_chain.pkl'), 'rb') as f:
        ch = pickle.load(f)
    chain = {k: {CH: v[CH]} for k, v in ch.items()}
    runs = ev.load_runs(a.root3)
    bursts = sorted({r['burst'] for r in runs})
    if a.only:
        bursts = [b for b in bursts if b.startswith(a.only)]
    order = sorted(bursts, key=lambda b: -sum(len(r['frames']) for r in runs if r['burst'] == b))
    from multiprocessing import Pool

    res, tms = {}, {}
    t0 = time.perf_counter()
    with Pool(a.jobs) as pool:
        tasks = [(a, b, {k: v for k, v in chain.items() if k[0] == b}) for b in order]
        for b, rr, tm in pool.imap_unordered(run_burst, tasks):
            res.update(rr)
            for k, v in tm.items():
                tms.setdefault(k, []).extend(v)
            print(f'{b}: done ({time.perf_counter() - t0:.0f} s)', flush=True)
    sfx = (
        ('_' + a.kp if a.kp else '')
        + ('_skip%d' % a.skip if a.skip > 1 else '')
        + ('_' + a.only if a.only else '')
        + a.sfx
    )
    with open(os.path.join(a.out, 'res_d%s.pkl' % sfx), 'wb') as f:
        pickle.dump(res, f)
    with open(os.path.join(a.out, 'timing_d%s.txt' % sfx), 'w') as f:
        for k, v in tms.items():
            f.write(
                f'{k}: median {np.median(v):.2f} ms/frame over {len(v)} runs (perf_counter, inputs cached, {a.jobs} processes)\n'
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['run', 'report', 'strips', 'speed'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--fam', default='XON,XLF,FR')
    ap.add_argument('--kp', default='', help='XFeat cache variant tag (speed variants); empty: agent B cache')
    ap.add_argument('--only', default='', help='smoke test: bursts whose name starts with this')
    ap.add_argument('--sfx', default='')
    ap.add_argument('--skip', type=int, default=1, help='speed variant: XFeat matching on every k-th frame only')
    ap.add_argument('--best', default='')
    a = ap.parse_args()
    if a.stage == 'run':
        stage_run(a)
    else:
        import bt_d_report as rp

        {'report': rp.stage_report, 'strips': rp.stage_strips, 'speed': rp.stage_speed}[a.stage](a)


if __name__ == '__main__':
    main()
