# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent B, idea 2 "Auto Anchors" (RESEARCH, THROWAWAY; not imported by the runtime).

Round 3 showed that user anchors every 20 frames lift the one-click hit@1 from 40 to 67 %. Here the extra anchors
come from a seed matcher instead of the user: the frames where the Semantic Seed Match (bt_b_dino.py, res_dino.pkl)
or the Sparse Seed Match (bt_b_xfeat.py, res_xfeat.pkl, score = matches) matched the seed with a high score become pseudo-anchors (greedy by score,
at least NMIN frames apart), and the round 3 H3 carry runs forward from every anchor and backward from the next one;
each frame takes the link of the nearer anchor (the round 3 'near' rule). After the last anchor H3 runs forward only.
Stages: run, report. Usage as bt_b_dino.py; runs in the repo venv (no torch)."""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev
import point_eval3 as pe3

H3 = 'H3_r4_b4_n3_s32'


def cname(c):
    return 'AA_%s_t%g_n%d' % (c['src'], c['tau'], c['nmin']) + ('_fwd' if c.get('mode') == 'fwd' else '')


def grid():
    out = []
    for src in ('SM_S1024_T3_R32_g1', 'SM_S2048_T3_R32_g1'):
        for tau in (0.55, 0.65, 0.75):
            for nmin in (5, 10):
                out.append(dict(src=src, tau=tau, nmin=nmin))
    for src in ('XF_r1.5_b1_R0_t', 'XF_r3_b1_R0_t'):  # score = number of seed matches
        for tau in (4, 8, 16):
            for nmin in (5, 10):
                out.append(dict(src=src, tau=tau, nmin=nmin))
    # designed after the first XFeat and Auto Anchors results (post hoc): every matched frame is an anchor and the
    # H3 chain only fills the coasting frames forward from the last match ("XFeat first, H3 fill")
    for tau in (2, 4):
        out.append(dict(src='XF_r1.5_b1_R0_t', tau=tau, nmin=1, mode='fwd'))
    return out


def pickle_of(src):
    return 'res_xfeat.pkl' if src.startswith('XF') else 'res_dino.pkl'


def score_of(aux, src):
    """-> (score per frame, source code per frame) of a seed matcher: DINO (SC, NC, SRC) or XFeat (NM, SRC)"""
    return (aux[0], aux[2]) if src.startswith('SM') else (aux[0], aux[1])


def anchors_of(P, SC, SRC, k0, tau, nmin):
    """-> sorted list of (frame, point) pseudo-anchors: the seed, then frames with a fine score of at least tau from a
    real match (src 0 or 1), greedy by score, at least nmin frames apart"""
    out = [(k0, P[0])]
    taken = {k0}
    order = np.argsort(-np.nan_to_num(SC, nan=-1))
    for j in order:
        if not (SC[j] >= tau and SRC[j] in (0, 1) and np.isfinite(P[j]).all()):
            continue
        k = k0 + j
        if all(abs(k - t) >= nmin for t in taken):
            out.append((k, P[j]))
            taken.add(k)
    return sorted(out, key=lambda t: t[0])


def carry_anchors(ctx, anchors, k0, mode='near'):
    """-> P (n - k0, 2) of the H3 carry between the anchors with the nearer-anchor link rule (mode near) or forward
    only from the last anchor (mode fwd)"""
    n = ctx.n
    P = np.full((n - k0, 2), np.nan)
    for i, (ka, pa) in enumerate(anchors):
        kb = anchors[i + 1][0] if i + 1 < len(anchors) else n - 1
        if kb == ka:
            P[ka - k0] = pa
            continue
        fw = pe3.carry3(ctx, H3, ka, pa, 1, nsteps=kb - ka)[0]
        if i + 1 < len(anchors) and mode == 'near':
            pb = anchors[i + 1][1]
            bw = pe3.carry3(ctx, H3, kb, pb, -1, nsteps=kb - ka)[0]  # bw[j] is frame kb - j
            for k in range(ka, kb + 1):
                P[k - k0] = fw[k - ka] if (k - ka) <= (kb - k) else bw[kb - k]
        else:
            for k in range(ka, kb + 1):
                P[k - k0] = fw[k - ka]
    return P


def run_burst(args):
    a, b, cfgs, res = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    ctx = pe3.Ctx3(a.root, a.root3, b)
    out, tm, na = {}, {}, {}
    for r in runs:
        key = (r['burst'], r['target'])
        out[key] = {}
        for cfg in cfgs:
            if cfg['src'] not in res.get(key, {}):
                continue
            P0 = res[key][cfg['src']]
            SC, SRC = score_of(res[key][cfg['src'] + '#aux'], cfg['src'])
            t0 = time.perf_counter()
            an = anchors_of(P0, SC, SRC, r['k0'], cfg['tau'], cfg['nmin'])
            out[key][cname(cfg)] = carry_anchors(ctx, an, r['k0'], cfg.get('mode', 'near'))
            tm.setdefault(cname(cfg), []).append((time.perf_counter() - t0) / max(len(P0) - 1, 1) * 1e3)
            na.setdefault(cname(cfg), []).append(len(an) - 1)
    return b, out, tm, na


def stage_run(a):
    cfgs = grid()
    if a.cfg:
        want = set(a.cfg.split(','))
        cfgs = [c for c in cfgs if cname(c) in want]
    res = {}
    for pk in sorted({pickle_of(c['src']) for c in cfgs}):
        with open(os.path.join(a.out, pk), 'rb') as f:
            for k, v in pickle.load(f).items():
                res.setdefault(k, {}).update(v)
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    from multiprocessing import Pool

    out, tms, nas = {}, {}, {}
    with Pool(a.jobs) as pool:
        for b, o, tm, na in pool.imap_unordered(run_burst, [(a, b, cfgs, res) for b in bursts]):
            out.update(o)
            for k, v in tm.items():
                tms.setdefault(k, []).extend(v)
            for k, v in na.items():
                nas.setdefault(k, []).extend(v)
            print(f'{b}: done', flush=True)
    path = os.path.join(a.out, 'res_anchor.pkl')
    old = {}
    if os.path.exists(path):
        with open(path, 'rb') as f:
            old = pickle.load(f)
    for k, v in out.items():
        old.setdefault(k, {}).update(v)
    with open(path, 'wb') as f:
        pickle.dump(old, f)
    with open(os.path.join(a.out, 'timing_anchor.txt'), 'a') as f:
        for k, v in tms.items():
            f.write(
                f'{k}: median {np.median(v):.2f} ms/frame (H3 carry only, KLT cached), pseudo-anchors per run median {np.median(nas[k]):.0f} (min {min(nas[k])}, max {max(nas[k])})\n'
            )
    print(open(os.path.join(a.out, 'timing_anchor.txt')).read())


def stage_report(a):
    runs = ev.load_runs(a.root3)
    with open(os.path.join(a.out, 'res_anchor.pkl'), 'rb') as f:
        res = pickle.load(f)
    with open(os.path.join(a.out, 'report_anchor.txt'), 'w') as f:
        for out in (sys.stdout, f):
            ev.report(runs, {'AA': res}, out=out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['run', 'report'])
    ap.add_argument('--root', required=True)
    ap.add_argument('--root3', required=True)
    ap.add_argument('--labels', required=True)
    ap.add_argument('--bursts', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--cfg', default='')
    a = ap.parse_args()
    {'run': stage_run, 'report': stage_report}[a.stage](a)


if __name__ == '__main__':
    main()
