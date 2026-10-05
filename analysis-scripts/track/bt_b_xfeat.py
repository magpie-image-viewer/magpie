# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent B, idea 3 "Sparse Seed Match" (RESEARCH, THROWAWAY; not imported by the runtime;
runs in a private venv with torch and XFeat (verlab/accelerated_features, Apache-2.0)).

XFeat keypoints and 64-d descriptors are cached per frame on the 1/4 grey (top 4096). The seed set is every keypoint
within RS % of the width of the click in the seed frame, with its offset to the click. Every later frame is matched
to the seed set directly (mutual nearest neighbours, cosine at least MIN_SIM); each match proposes the click position
by its offset (translation), or a similarity fit when enough matches agree; the proposal is the median. A frame with
fewer than NMIN matches coasts on the background affine. With bank=1 the keypoints near an accepted point join the
seed set (their offsets to the accepted point), so the set follows pose change. Optional NCC refinement as H3.
Stages: cache, run, report. Usage as bt_b_dino.py."""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_dino as bd
import bt_b_eval as ev
import point_eval3 as pe3

TOP_K = 4096
MIN_SIM = 0.82  # XFeat's default match threshold
NMIN = 2  # matches needed for a point
BANK_MAX = 400  # size cap of the seed set with bank=1
DEFAULT = dict(
    RS=2.0, bank=0, R=32, fit='t'
)  # seed radius % width, bank growth, NCC search (1/2 px), fit t (translation) or s (similarity)


def cname(c):
    return 'XF_r%g_b%d_R%d_%s' % (c['RS'], c['bank'], c['R'], c['fit']) + ('_g%g' % c['gate'] if c.get('gate') else '')


def grid():
    out = []
    for RS in (1.5, 3.0):
        for bank in (0, 1):
            for R in (0, 32):
                out.append(dict(DEFAULT, RS=RS, bank=bank, R=R))
    out.append(dict(DEFAULT, RS=3.0, fit='s'))
    out.append(dict(DEFAULT, RS=3.0, bank=1, fit='s'))
    # designed after the first results (post hoc): a motion gate, a proposal further than gate % of the width from
    # the pan-carried previous point is refused and the frame coasts (the bank does not grow on that frame)
    for g in (1.5, 3.0):
        out.append(dict(DEFAULT, RS=1.5, bank=1, R=0, gate=g))
    return out


_xf = None


def xfeat():
    global _xf
    if _xf is None:
        import torch

        torch.set_num_threads(int(os.environ.get('BT_THREADS', '3')))
        _xf = torch.hub.load(
            'verlab/accelerated_features', 'XFeat', pretrained=True, top_k=TOP_K, trust_repo=True, verbose=False
        )
    return _xf


def kp_path(out, b):
    return os.path.join(out, 'cache', b, 'xfeat.npz')


def cache_burst(args):
    a, b = args
    import torch

    if os.path.exists(kp_path(a.out, b)):
        return b, 0, 0.0
    g4 = np.load(os.path.join(a.root, 'cache', b, 'g4.npy'), mmap_mode='r')
    n = len(g4)
    w = 8192  # the width of the labels; the full px per 1/4 px is read from meta below
    import json

    with open(os.path.join(a.root, 'cache', b, 'meta.json')) as f:
        w = json.load(f)['w']
    s = w / g4.shape[2]
    KP = np.zeros((n, TOP_K, 2), np.float32)
    DS = np.zeros((n, TOP_K, 64), np.float16)
    NK = np.zeros(n, np.int32)
    t0 = time.perf_counter()
    for k in range(n):
        im = np.ascontiguousarray(g4[k])[..., None].repeat(3, 2)
        o = xfeat().detectAndCompute(torch.from_numpy(im).permute(2, 0, 1)[None].float(), top_k=TOP_K)[0]
        m = len(o['keypoints'])
        KP[k, :m] = o['keypoints'].numpy() * s
        DS[k, :m] = o['descriptors'].numpy()
        NK[k] = m
    os.makedirs(os.path.dirname(kp_path(a.out, b)), exist_ok=True)
    np.savez(kp_path(a.out, b), kp=KP, ds=DS, nk=NK)
    return b, n, (time.perf_counter() - t0) / n * 1e3


class SparseMatch:
    def __init__(self, ctx, Z, cfg, k0, p0):
        self.ctx, self.c = ctx, cfg
        self.kp, self.ds, self.nk = Z['kp'], Z['ds'], Z['nk']
        self.k0, self.p0 = k0, np.array(p0, float)
        self.bank_d, self.bank_o = self._near(k0, self.p0, cfg['RS'] / 100 * ctx.w)
        self.ncc = bd.ncc_template(ctx.g2[k0], ctx.s2, p0) if cfg['R'] else None

    def _near(self, k, p, rad):
        kp = self.kp[k, : self.nk[k]]
        d = np.hypot(kp[:, 0] - p[0], kp[:, 1] - p[1])
        m = d <= rad
        return np.asarray(self.ds[k, : self.nk[k]][m], np.float32), p - kp[m]  # descriptors, offsets kp -> click

    def match(self, k):
        """-> (frame keypoints matched (m, 2), their offsets to the click (m, 2), similarities)"""
        if len(self.bank_d) == 0 or self.nk[k] == 0:
            return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0)
        D = np.asarray(self.ds[k, : self.nk[k]], np.float32)
        S = self.bank_d @ D.T  # (bank, frame)
        j = S.argmax(1)
        i_back = S.argmax(0)
        i = np.arange(len(self.bank_d))
        ok = (i_back[j] == i) & (S[i, j] >= MIN_SIM)
        return self.kp[k, : self.nk[k]][j[ok]], self.bank_o[ok], S[i, j][ok]

    def propose(self, kp, off, k):
        if self.c['fit'] == 's' and len(kp) >= 4:
            # similarity fit of the matched keypoints: seed positions q = kp_seed = click - off, frame positions kp
            q = self.p0 - off  # positions in the seed frame
            qc, kc = q.mean(0), kp.mean(0)
            qz, kz = q - qc, kp - kc
            a = (qz[:, 0] * kz[:, 0] + qz[:, 1] * kz[:, 1]).sum()
            b = (qz[:, 0] * kz[:, 1] - qz[:, 1] * kz[:, 0]).sum()
            den = (qz * qz).sum()
            if den > 1e-6:
                s_cos, s_sin = a / den, b / den
                sc = np.hypot(s_cos, s_sin)
                if 0.5 < sc < 2.0:
                    d = self.p0 - qc
                    return kc + np.array([s_cos * d[0] - s_sin * d[1], s_sin * d[0] + s_cos * d[1]])
        return np.median(kp + off, axis=0)

    def run(self):
        ctx, n, k0 = self.ctx, self.ctx.n, self.k0
        P = np.full((n - k0, 2), np.nan)
        NM, SRC = (np.full(n - k0, np.nan) for _ in range(2))
        P[0] = self.p0
        last = self.p0.copy()
        for k in range(k0 + 1, n):
            centre = ctx.step_pt(k - 1, 1, last)
            kp, off, sim = self.match(k)
            if len(kp) >= NMIN and self.c.get('gate'):
                if np.hypot(*(self.propose(kp, off, k) - centre)) > self.c['gate'] / 100 * ctx.w:
                    kp = kp[:0]
            if len(kp) >= NMIN:
                p, src = self.propose(kp, off, k), 0
                if self.c['R'] and self.ncc is not None:
                    p, _ = bd.ncc_refine(ctx.g2[k], ctx.s2, self.ncc, p, self.c['R'])
                if self.c['bank'] and len(kp) >= 4:
                    d2, o2 = self._near(k, p, self.c['RS'] / 100 * ctx.w)
                    if len(d2):
                        self.bank_d = np.concatenate([self.bank_d, d2])[-BANK_MAX:]
                        self.bank_o = np.concatenate([self.bank_o, o2])[-BANK_MAX:]
            else:
                p, src = centre, 2
            P[k - k0], NM[k - k0], SRC[k - k0] = p, len(kp), src
            last = p
        return P, NM, SRC


def run_burst(args):
    a, b, cfgs = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    ctx = pe3.Ctx3(a.root, a.root3, b)
    Z = np.load(kp_path(a.out, b))
    Z = dict(kp=Z['kp'], ds=Z['ds'], nk=Z['nk'])
    out, tm = {}, {}
    for r in runs:
        key = (r['burst'], r['target'])
        out[key] = {}
        for cfg in cfgs:
            t0 = time.perf_counter()
            P, NM, SRC = SparseMatch(ctx, Z, cfg, r['k0'], r['truth'][0]).run()
            out[key][cname(cfg)] = P
            out[key][cname(cfg) + '#aux'] = (NM, SRC)
            tm.setdefault(cname(cfg), []).append((time.perf_counter() - t0) / max(len(P) - 1, 1) * 1e3)
    return b, out, tm


def stage_cache(a):
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    from multiprocessing import Pool

    with Pool(a.jobs) as pool:
        for b, n, ms in pool.imap_unordered(cache_burst, [(a, b) for b in bursts]):
            print(f'{b}: {n} frames, xfeat {ms:.0f} ms/frame', flush=True)


def stage_run(a):
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    g = grid()
    if a.cfg:
        want = set(a.cfg.split(','))
        g = [c for c in g if cname(c) in want]
    from multiprocessing import Pool

    res, tms = {}, {}
    path = os.path.join(a.out, 'res_xfeat.pkl')
    if os.path.exists(path):
        with open(path, 'rb') as f:
            res = pickle.load(f)
    with Pool(a.jobs) as pool:
        for b, out, tm in pool.imap_unordered(run_burst, [(a, b, g) for b in bursts]):
            for k, v in out.items():
                res.setdefault(k, {}).update(v)
            for k, v in tm.items():
                tms.setdefault(k, []).extend(v)
            print(f'{b}: done', flush=True)
    with open(path, 'wb') as f:
        pickle.dump(res, f)
    with open(os.path.join(a.out, 'timing_xfeat.txt'), 'a') as f:
        for k, v in tms.items():
            f.write(
                f'{k}: median {np.median(v):.2f} ms/frame over {len(v)} runs (perf_counter, keypoints cached, {a.jobs} processes)\n'
            )


def stage_report(a):
    runs = ev.load_runs(a.root3)
    with open(os.path.join(a.out, 'res_xfeat.pkl'), 'rb') as f:
        res = pickle.load(f)
    fam = {k: {c: P for c, P in v.items() if '#' not in c} for k, v in res.items()}
    with open(os.path.join(a.out, 'report_xfeat.txt'), 'w') as f:
        for out in (sys.stdout, f):
            ev.report(runs, {'XF': fam}, out=out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['cache', 'run', 'report'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--cfg', default='')
    a = ap.parse_args()
    {'cache': stage_cache, 'run': stage_run, 'report': stage_report}[a.stage](a)


if __name__ == '__main__':
    main()
