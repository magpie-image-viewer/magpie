# THROWAWAY analysis code (nn run_pairs evaluation, 2026-10-15). Not runtime. numpy only (pandas csv read, onnxruntime).
"""Extras for the run_pairs evaluation: (a) G AUC and N within-burst accuracy of the net against merged11 (eval.py protocol, burst
bootstrap), (b) leave-one-series-out logistic combination of [bl_rel, gd_z, net] against bl_rel alone on the high-ISO picks,
(c) onnxruntime CPU timing per 480 px crop on 1 and 8 threads.
Usage: python runpairs_extra.py --onnx <model.onnx> --export <nn-train-export> --feat <features.csv> ... --frame-scores <csv> [--skip-g]
Needs MAGPIE_DATA and MAGPIE_RAWS (see agent-env.sh) for part (a).
"""

import argparse
import os
import sys
import time
import types

import numpy as np
import onnxruntime as ort
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..'))
import runpairs_eval as R  # noqa: E402

VAL = R.VAL


def part_g(onnx):
    import eval as E  # noqa: E402

    data = os.environ['MAGPIE_DATA']
    N = data + '/_scratch/nn-design'
    A = types.SimpleNamespace(
        onnx=onnx,
        raws=os.environ['MAGPIE_RAWS'],
        jobs=8,
        limit=0,
        pair_set=data + '/pair-sets/rate-2026-10.json',
        frames_u=data + '/_scratch/r1-weights/frames_u.csv',
        picks=data + '/_scratch/pair-check/picks-4.csv',
    )
    for name in ('G', 'N'):
        r1, q1 = E.read_table(A, N + f'/tables/{name}.csv')
        a = np.array([-q.get('mean', np.nan) for q in q1])
        p = np.array([E.num(r.get('p')) for r in r1])
        y = np.array([1 if r['grade'] == 'sharp' else 0 for r in r1])
        ids = {}
        bu = np.array([ids.setdefault(r['burst'], len(ids)) for r in r1])
        io = np.array([q.get('iso', np.nan) for q in q1])
        if name == 'G':
            for nm, lo, hi in (('pooled', 0, 1e9),) + tuple(E.BANDS):
                m = (io >= lo) & (io < hi) & np.isfinite(a) & np.isfinite(p)
                if m.sum() < 10:
                    continue
                fn = lambda ix, lab, m=m: E.auc(a[ix[m[ix]]], y[ix[m[ix]]]) - E.auc(p[ix[m[ix]]], y[ix[m[ix]]])
                c = E.ci(E.boot(fn, bu, 2000))
                d = E.auc(a[m], y[m]) - E.auc(p[m], y[m])
                print(
                    f'G AUC net {E.auc(a[m], y[m]):.3f} merged11 {E.auc(p[m], y[m]):.3f} {nm:13s} n {m.sum()} bursts {len(np.unique(bu[m]))} diff {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}]'
                )
        else:

            def pn(s, ix, lab):
                c = n = 0.0
                for g in np.unique(lab):
                    jj = ix[lab == g]
                    for i in range(len(jj)):
                        for j in range(i + 1, len(jj)):
                            if y[jj[i]] == y[jj[j]] or not (np.isfinite(s[jj[i]]) and np.isfinite(s[jj[j]])):
                                continue
                            n += 1
                            x = (s[jj[i]] - s[jj[j]]) * (y[jj[i]] - y[jj[j]])
                            c += 1.0 if x > 0 else 0.5 if x == 0 else 0.0
                return c / n if n else np.nan

            ix = np.arange(len(r1))
            ok = np.isfinite(a) & np.isfinite(p)
            a2, p2 = np.where(ok, a, np.nan), np.where(ok, p, np.nan)
            d = pn(a2, ix, bu) - pn(p2, ix, bu)
            c = E.ci(E.boot(lambda ix, lab: pn(a2, ix, lab) - pn(p2, ix, lab), bu, 2000))
            print(
                f'N pair acc net {pn(a2, ix, bu):.3f} merged11 {pn(p2, ix, bu):.3f} diff {d:+.3f} [{c[0]:+.3f}, {c[1]:+.3f}] frames {int(ok.sum())} bursts {len(np.unique(bu))}'
            )


def fit_logit(X, lam=1.0, iters=50):
    """ridge logistic on pair difference rows X (winner minus loser), label 1, no intercept; mirrored rows make it symmetric"""
    n = len(X)
    X = np.vstack([X, -X])
    y = np.r_[np.ones(n), np.zeros(n)]
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        q = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (q - y) + lam * w
        H = (X * (q * (1 - q))[:, None]).T @ X + lam * np.eye(len(w))
        st = np.linalg.solve(H, g)
        w -= st
        if np.abs(st).max() < 1e-9:
            break
    return w


def part_combo(a):
    fs = pd.read_csv(a.frame_scores).set_index(['series', 'k'])
    F = pd.concat([pd.read_csv(p) for p in a.feat]).set_index(['series', 'k'])
    P = pd.read_csv(os.path.join(a.export, 'pairs.csv'))
    P = P[(P.a < 30) & (P.b < 30) & (P.label != 0.5) & (P.series <= 11)]
    cols = {}  # (series, k) -> z-scored features over usable frames (within-series, label-free)
    for s in range(12):
        ks = [k for k in range(30) if (s, k) in fs.index and (s, k) in F.index and np.isfinite(F.loc[(s, k), 'bl_rel'])]
        M = np.array([[F.loc[(s, k), 'bl_rel'], F.loc[(s, k), 'gd_z'], fs.loc[(s, k), 'run_pairs']] for k in ks], float)
        Z = (M - M.mean(0)) / (M.std(0) + 1e-9)
        for k, z in zip(ks, Z):
            cols[(s, k)] = z
    rows = []
    for r in P.itertuples():
        w, l = (r.a, r.b) if r.label == 1.0 else (r.b, r.a)
        if (r.series, w) in cols and (r.series, l) in cols:
            rows.append((r.series, bool(r.top), cols[(r.series, w)] - cols[(r.series, l)]))
    S = np.array([x[0] for x in rows])
    T = np.array([x[1] for x in rows])
    X = np.array([x[2] for x in rows])
    sets = {
        'A bl_rel only (no fit)': [0],
        'B bl_rel + gd_z': [0, 1],
        'C bl_rel + net': [0, 2],
        'D bl_rel + gd_z + net': [0, 1, 2],
        'E net only (no fit)': [2],
    }
    for title, held in (
        (
            'LOSO over val series 8-11, each fit on the other 3 val series (net has no training leak there; tiny fit set)',
            VAL,
        ),
        (
            'LOSO over series 0-11 (net saw series 0-7 in training: optimistic for every row with the net)',
            tuple(range(12)),
        ),
    ):
        print(f'\n== {title}; pairs {int(np.isin(S, held).sum())}, ridge 1.0, features z-scored per series')
        cr = {}
        for name, ix in sets.items():
            c = np.zeros(len(S))
            for h in held:
                tr = np.isin(S, [s for s in held if s != h])
                te = S == h
                w = np.array([1.0]) if len(ix) == 1 else fit_logit(X[tr][:, ix])
                d = X[te][:, ix] @ w
                c[te] = np.where(d > 0, 1.0, np.where(d == 0, 0.5, 0.0))
            cr[name] = c
        for name in sets:
            by = {s: (cr[name][S == s].sum(), (S == s).sum()) for s in held}
            byt = {s: (cr[name][(S == s) & T].sum(), ((S == s) & T).sum()) for s in held}
            print(f'  {name:26s} all {R.fmt(R.boot(by))} | top {R.fmt(R.boot(byt))}')
        base = cr['A bl_rel only (no fit)']
        for name in list(sets)[1:]:
            by = {s: ((cr[name] - base)[S == s].sum(), (S == s).sum()) for s in held}
            v = R.boot(by)
            print(
                f'  diff {name} minus A: {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}] (series bootstrap over {len(held)} series)'
            )


def part_time(onnx):
    for thr in (1, 8):
        so = ort.SessionOptions()
        so.intra_op_num_threads = thr
        so.inter_op_num_threads = 1
        s = ort.InferenceSession(onnx, so, providers=['CPUExecutionProvider'])
        p = (480 + 64) // 2
        x = np.random.default_rng(0).standard_normal((1, 2, p, p)).astype(np.float32)
        for _ in range(5):
            s.run(None, {'x': x})
        t = []
        for _ in range(50):
            a = time.perf_counter()
            s.run(None, {'x': x})
            t.append(time.perf_counter() - a)
        print(
            f'threads {thr}, 480 px crop (plane {p}x{p}): median {np.median(t) * 1e3:.1f} ms, min {min(t) * 1e3:.1f}, max {max(t) * 1e3:.1f} (time.perf_counter, 50 runs after 5 warm-ups)'
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--onnx', required=True)
    ap.add_argument('--export', required=True)
    ap.add_argument('--feat', nargs='+', required=True)
    ap.add_argument('--frame-scores', required=True)
    ap.add_argument('--skip-g', action='store_true')
    a = ap.parse_args()
    part_time(a.onnx)
    part_combo(a)
    if not a.skip_g:
        part_g(a.onnx)


if __name__ == '__main__':
    main()
