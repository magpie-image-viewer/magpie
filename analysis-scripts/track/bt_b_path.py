# SPDX-License-Identifier: GPL-3.0-or-later
"""Breakthrough push, idea agent B, idea 4 "Candidate Path" (RESEARCH, THROWAWAY; not imported by the runtime).

Offline shortest path (Viterbi) over the per-frame candidates that the Semantic Seed Match stored (res_dino.pkl,
'#cand': up to CAND_K local similarity peaks per frame, plus the peaks of the global crop when one was tried). Unary
cost: (1 - seed similarity) x WU. Pairwise cost: the pan-cancelled jump between consecutive candidates in % of the
width, capped at CAP (a robust cost, so one far jump costs at most CAP and the path may follow a re-found seed match).
No occluded state: every frame takes one candidate. Configs: WU and CAP. Runs in the repo venv (numpy only).
Stages: run, report. Usage as bt_b_anchor.py."""

import argparse
import os
import pickle
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt_b_eval as ev
import point_eval3 as pe3

SRC = 'SM_S1024_T3_R32_g1'  # the candidate source (DEFAULT config of bt_b_dino.py)


def cname(c):
    return 'CP_wu%g_cap%g' % (c['WU'], c['CAP'])


def grid():
    return [dict(WU=wu, CAP=cap) for wu in (5.0, 20.0, 50.0) for cap in (1.0, 3.0)]


def viterbi(ctx, CAND, k0, cfg):
    """-> P (len(CAND), 2) of the minimum cost path through the candidate lists"""
    n = len(CAND)
    w = ctx.w
    cost = [np.array([(1 - c[2]) * cfg['WU'] for c in CAND[0]])]
    back = [None]
    for j in range(1, n):
        prev = np.array([[c[0], c[1]] for c in CAND[j - 1]], float)
        cur = np.array([[c[0], c[1]] for c in CAND[j]], float)
        k = k0 + j - 1
        pw = np.array([ctx.step_pt(k, 1, p) for p in prev])  # previous candidates carried to this frame
        d = np.hypot(cur[None, :, 0] - pw[:, None, 0], cur[None, :, 1] - pw[:, None, 1]) / w * 100
        pair = np.minimum(d, cfg['CAP'])
        tot = cost[-1][:, None] + pair
        b = tot.argmin(0)
        u = np.array([(1 - c[2]) * cfg['WU'] for c in CAND[j]])
        cost.append(tot[b, np.arange(len(cur))] + u)
        back.append(b)
    P = np.full((n, 2), np.nan)
    i = int(cost[-1].argmin())
    for j in range(n - 1, -1, -1):
        P[j] = CAND[j][i][:2]
        if j:
            i = int(back[j][i])
    return P


def run_burst(args):
    a, b, cfgs, res = args
    runs = [r for r in ev.load_runs(a.root3) if r['burst'] == b]
    ctx = pe3.Ctx3(a.root, a.root3, b)
    out, tm = {}, {}
    for r in runs:
        key = (r['burst'], r['target'])
        out[key] = {}
        CAND = res.get(key, {}).get(SRC + '#cand')
        if CAND is None:
            continue
        for cfg in cfgs:
            t0 = time.perf_counter()
            out[key][cname(cfg)] = viterbi(ctx, CAND, r['k0'], cfg)
            tm.setdefault(cname(cfg), []).append((time.perf_counter() - t0) / max(len(CAND) - 1, 1) * 1e3)
    return b, out, tm


def stage_run(a):
    with open(os.path.join(a.out, 'res_dino.pkl'), 'rb') as f:
        res = pickle.load(f)
    bursts = sorted({r['burst'] for r in ev.load_runs(a.root3)})
    from multiprocessing import Pool

    out, tms = {}, {}
    with Pool(a.jobs) as pool:
        for b, o, tm in pool.imap_unordered(run_burst, [(a, b, grid(), res) for b in bursts]):
            out.update(o)
            for k, v in tm.items():
                tms.setdefault(k, []).extend(v)
            print(f'{b}: done', flush=True)
    with open(os.path.join(a.out, 'res_path.pkl'), 'wb') as f:
        pickle.dump(out, f)
    with open(os.path.join(a.out, 'timing_path.txt'), 'w') as f:
        for k, v in tms.items():
            f.write(
                f'{k}: median {np.median(v):.3f} ms/frame (Viterbi only, on top of the Semantic Seed Match candidates)\n'
            )
    print(open(os.path.join(a.out, 'timing_path.txt')).read())


def stage_report(a):
    runs = ev.load_runs(a.root3)
    with open(os.path.join(a.out, 'res_path.pkl'), 'rb') as f:
        res = pickle.load(f)
    with open(os.path.join(a.out, 'report_path.txt'), 'w') as f:
        for out in (sys.stdout, f):
            ev.report(runs, {'CP': res}, out=out)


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
