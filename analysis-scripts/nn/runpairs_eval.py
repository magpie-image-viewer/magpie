# THROWAWAY analysis code (nn run_pairs evaluation, 2026-10-15). Not runtime. numpy only (pandas for csv reads, onnxruntime for the net).
"""Score the Gemini-trained `run_pairs` net on the owner's high-ISO picks, next to Band Ladder, Green Detail and mg_p.

Steps: (1) read the training export (pairs.csv, series.json, planes/sNN.npz: HUMAN picks of the owner, 23 series of 30 frames),
(2) score every usable frame (ok flag 1) with the handoff recipe: noise-normalised G1 and half-shifted G2 planes, ONNX net, margin cells
dropped, inverse-variance mean of mu, score = -mean (higher = sharper), (3) join the cached per-frame readings of 01_features.py
(bl_rel, gd_z, gd_rel, mg_p; series 0-11 only), (4) print pairwise accuracy of every scorer on the same pairs, series-level bootstrap
95 % CI (resample series, 4000 draws), by split (val = series 8,9,10,11, the series the best epoch was picked on; train = the rest),
by ISO, top-round pairs apart, paired differences net minus X on identical pairs, mg_p with coverage (covered rows only, and missing
counted as 0.5; never as lowest), a shuffled-score test, and the per-frame scores saved to <out>/frame_scores.csv.
Usage: python runpairs_eval.py --export <nn-train-export dir> --feat <features.csv> <features.csv> --onnx <name>=<model.onnx> ... --out <dir>
"""

import argparse
import math
import os

import numpy as np
import onnxruntime as ort
import pandas as pd

CELL = 8
MARGIN_PLANE = 16  # 32 sensor px margin
OFFSET = (0.5, -0.5)  # G2 grid relative to G1
HALF_TAPS = 8
VAL = (8, 9, 10, 11)  # the series run_pairs picked its best epoch on
NBOOT = 4000


def half_shift_taps(s, n=HALF_TAPS):
    m = np.arange(-n + 1, n + 1, dtype=np.float64)
    x = s - m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):
    m, h = half_shift_taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (-m[0], m[-1])
    Q = np.pad(P, pad, mode='reflect')
    out = np.zeros_like(P, dtype=np.float64)
    L = P.shape[axis]
    for mi, hi in zip(m, h):
        sl = [slice(None), slice(None)]
        sl[axis] = slice(mi - m[0], mi - m[0] + L)
        out += hi * Q[tuple(sl)]
    return out


def box_mean(x, r):
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def network_input(G1, G2, a, b):
    """[2, H, W] float32: G1 and shifted G2 in noise sd units (the handoff section 3.2 recipe, same code as train_pairs.py)"""
    g2s = shift_axis(shift_axis(G2.astype(np.float64), -OFFSET[0], 0), -OFFSET[1], 1)
    G1 = G1.astype(np.float64)
    m1, m2 = box_mean(G1, 3), box_mean(g2s, 3)
    m = np.maximum(0.5 * (m1 + m2), 0.0)
    sd = np.maximum(np.sqrt(a * m + b), 1e-3)
    return np.stack([(G1 - m1) / sd, (g2s - m2) / sd]).astype(np.float32)


def score_map(y, hp, wp):
    """handoff section 4 steps 3-4: margin cells dropped, inverse-variance mean of mu; returns sharpness (-mean)"""
    c0 = math.ceil(MARGIN_PLANE / CELL)
    c1 = (hp - MARGIN_PLANE) // CELL
    d1 = (wp - MARGIN_PLANE) // CELL
    mu = y[0, c0:c1, c0:d1]
    s = np.clip(y[1, c0:c1, c0:d1], -4.0, 3.0)
    w = np.exp(-2.0 * s)
    return -float((mu * w).sum() / w.sum())


def frame_scores(export, onnx_paths):
    """{name: {(series, k): score}} for every ok frame with planes"""
    sess = {}
    for n, p in onnx_paths.items():
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        sess[n] = ort.InferenceSession(p, so, providers=['CPUExecutionProvider'])
    out = {n: {} for n in onnx_paths}
    for f in sorted(os.listdir(os.path.join(export, 'planes'))):
        s = int(f[1:3])
        z = np.load(os.path.join(export, 'planes', f))
        for k in range(len(z['ok'])):
            if not z['ok'][k]:
                continue
            x = network_input(z['g1'][k], z['g2'][k], float(z['a'][k]), float(z['b'][k]))
            for n, se in sess.items():
                y = se.run(None, {'x': x[None]})[0][0]
                out[n][(s, k)] = score_map(y, x.shape[1], x.shape[2])
    return out


def boot(by, rng_seed=3):
    """series-level bootstrap of sum(num)/sum(den) from {series: (num, den)}; returns (value, lo, hi)"""
    ks = sorted(by)
    nu = np.array([by[k][0] for k in ks], float)
    de = np.array([by[k][1] for k in ks], float)
    if de.sum() == 0:
        return float('nan'), float('nan'), float('nan')
    ix = np.random.default_rng(rng_seed).integers(0, len(ks), (NBOOT, len(ks)))
    b = nu[ix].sum(1) / np.maximum(de[ix].sum(1), 1)
    lo, hi = np.percentile(b, [2.5, 97.5])
    return nu.sum() / de.sum(), lo, hi


def pboot(cred, rng_seed=3):
    """pair-level bootstrap of the mean of a per-pair array (optimistic: pairs share frames); returns (value, lo, hi)"""
    cred = np.asarray(cred, float)
    if len(cred) == 0:
        return float('nan'), float('nan'), float('nan')
    ix = np.random.default_rng(rng_seed).integers(0, len(cred), (NBOOT, len(cred)))
    lo, hi = np.percentile(cred[ix].mean(1), [2.5, 97.5])
    return cred.mean(), lo, hi


def cred(d, missing=None):
    """per-pair credit from winner-minus-loser differences: 1, 0.5, 0; NaN stays NaN (or `missing` when given)"""
    c = np.where(d > 0, 1.0, np.where(d == 0, 0.5, 0.0))
    c = np.where(np.isnan(d), np.nan if missing is None else missing, c)
    return c


def by_series(df, c):
    """{series: (sum credit, count)} over finite credits"""
    out = {}
    for s, g in df.assign(_c=c).groupby('series'):
        v = g['_c'].values
        v = v[np.isfinite(v)]
        out[s] = (float(v.sum()), len(v))
    return out


def fmt(t):
    return f'{t[0]:.3f} [{t[1]:.3f}, {t[2]:.3f}]'


def report(df, scorers, title, miss_cols=()):
    """one table: pairwise accuracy per scorer on the rows where ALL `scorers` exist (same pairs), series bootstrap"""
    ok = np.ones(len(df), bool)
    for c in scorers:
        ok &= df['d_' + c].notna().values
    g = df[ok]
    ns = g.series.nunique()
    print(f'\n-- {title}: {len(g)} pairs, {ns} series (of {df.series.nunique()} with pairs, {len(df)} decided pairs)')
    for c in scorers:
        print(f'   {c:10s} {fmt(boot(by_series(g, cred(g["d_" + c].values))))}')
    for c in miss_cols:
        full = df['d_' + c].values
        cov = np.isfinite(full).mean()
        print(
            f'   {c:10s} coverage {cov:.2f} ({int(np.isfinite(full).sum())} of {len(df)} pairs): covered only '
            f'{fmt(boot(by_series(df, cred(full))))}; missing = 0.5 {fmt(boot(by_series(df, cred(full, 0.5))))}'
        )


def diff_report(df, a, b, title):
    """paired difference a minus b on identical pairs (both finite): series bootstrap, plus pair bootstrap when < 3 series"""
    ok = df['d_' + a].notna().values & df['d_' + b].notna().values
    g = df[ok]
    if len(g) == 0:
        print(f'   {a} - {b} {title}: no pairs')
        return
    ca, cb = cred(g['d_' + a].values), cred(g['d_' + b].values)
    by = {}
    for s, idx in g.reset_index(drop=True).groupby('series').groups.items():
        by[s] = (float((ca[idx] - cb[idx]).sum()), len(idx))
    v = boot(by)
    s = f'   {a} - {b} {title:22s} pairs {len(g):4d} series {g.series.nunique():2d}: acc {ca.mean():.3f} vs {cb.mean():.3f}  diff {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]'
    if g.series.nunique() < 3:
        p = pboot(ca - cb)
        s += f'  | pair-level (optimistic) [{p[1]:+.3f}, {p[2]:+.3f}]'
    print(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--export', required=True)
    ap.add_argument('--feat', nargs='+', required=True)
    ap.add_argument('--onnx', nargs='+', required=True, help='name=path')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    nets = dict(x.split('=', 1) for x in a.onnx)
    sc = frame_scores(a.export, nets)
    F = pd.concat([pd.read_csv(p) for p in a.feat]).set_index(['series', 'k'])
    P = pd.read_csv(os.path.join(a.export, 'pairs.csv'))
    P = P[(P.a < 30) & (P.b < 30)]
    ties = P[P.label == 0.5]
    P = P[P.label != 0.5]
    rows = []
    for r in P.itertuples():
        w, l = (r.a, r.b) if r.label == 1.0 else (r.b, r.a)
        d = dict(series=r.series, w=w, l=l, top=bool(r.top), iso=r.iso, split='val' if r.series in VAL else 'train')
        for n in nets:
            x, y = sc[n].get((r.series, w)), sc[n].get((r.series, l))
            d['d_' + n] = x - y if x is not None and y is not None else np.nan
        for c in ('bl_rel', 'gd_z', 'gd_rel', 'mg_p'):
            try:
                x, y = float(F.loc[(r.series, w), c]), float(F.loc[(r.series, l), c])
            except KeyError:
                x = y = np.nan
            d['d_' + c] = x - y if np.isfinite(x) and np.isfinite(y) else np.nan
        rows.append(d)
    T = pd.DataFrame(rows)
    T.to_csv(os.path.join(a.out, 'pair_table.csv'), index=False)
    with open(os.path.join(a.out, 'frame_scores.csv'), 'w') as f:
        f.write('series,k,' + ','.join(nets) + '\n')
        for key in sorted(sc[next(iter(nets))]):
            f.write(f'{key[0]},{key[1]},' + ','.join(f'{sc[n][key]:.5f}' for n in nets) + '\n')
    print(
        f'frame-vs-frame pairs: {len(P) + len(ties)}, ties {len(ties)} (excluded), decided {len(P)}, top-round {int(P.top.sum())}'
    )
    print(f'decided pairs with both frames usable by the net: {T.d_run_pairs.notna().sum()} ({len(T)} total)')
    # reproduce the handoff headline and the log
    rp = T.d_run_pairs.notna()
    print(
        f'REPRO run_pairs all {cred(T.d_run_pairs[rp].values).mean():.4f} (handoff 0.8881), top {cred(T.d_run_pairs[rp & T.top].values).mean():.4f} '
        f'(0.9308), val {cred(T.d_run_pairs[rp & (T.split == "val")].values).mean():.4f} (log best 0.8359), val top {cred(T.d_run_pairs[rp & (T.split == "val") & T.top].values).mean():.4f} (log 0.898), '
        f'train {cred(T.d_run_pairs[rp & (T.split == "train")].values).mean():.4f} (log train_acc 0.9038 at epoch 119)'
    )
    hasbl = T.d_bl_rel.notna()
    print(f'rows with Band Ladder and Green Detail: {hasbl.sum()} (series {sorted(T[hasbl].series.unique())})')
    print(f'series with picks but no cached baseline: {sorted(set(T.series) - set(T[hasbl].series))}')
    S3 = ['run_pairs', 'bl_rel', 'gd_z']
    S4 = S3 + ([c for c in nets if c != 'run_pairs'])
    sets = [
        ('VAL series 8-11, all', T[T.split == 'val']),
        ('VAL series 8-11, top-round', T[(T.split == 'val') & T.top]),
        ('TRAIN series 0-7 (with baselines), all', T[(T.split == 'train') & (T.series <= 11)]),
        ('TRAIN series 0-7, top-round', T[(T.split == 'train') & (T.series <= 11) & T.top]),
        ('ALL series 0-11 (val + train 0-7), all', T[T.series <= 11]),
        ('ALL series 0-11, top-round', T[(T.series <= 11) & T.top]),
    ]
    for title, g in sets:
        report(g, S4, title, miss_cols=('mg_p', 'gd_rel'))
        for o in ('bl_rel', 'gd_z'):
            diff_report(g, 'run_pairs', o, 'pooled')
        # mg_p covered rows: net, Band Ladder, Green Detail on the same rows
        gm = g[g.d_mg_p.notna()]
        if len(gm):
            print(f'   -- rows where mg_p exists ({len(gm)}):')
            for c in ('run_pairs', 'bl_rel', 'gd_z', 'mg_p'):
                print(f'      {c:10s} {fmt(boot(by_series(gm, cred(gm["d_" + c].values))))}')
            diff_report(gm, 'run_pairs', 'mg_p', 'mg_p covered rows')
    print('\n== per ISO (series with baselines, 0-11), net minus Band Ladder / Green Detail, split shown')
    for iso in (6400, 12800, 25600, 51200):
        for sp in ('val', 'train'):
            g = T[(T.iso == iso) & (T.split == sp) & (T.series <= 11)]
            gt = g[g.top]
            print(f' ISO {iso} {sp}: series {sorted(g.series.unique())}')
            for o in ('bl_rel', 'gd_z'):
                diff_report(g, 'run_pairs', o, 'all')
                diff_report(gt, 'run_pairs', o, 'top-round')
    print(
        '\n== per ISO, net only, all 20 series with picks (train = every series but 8-11; val = 8-11), series bootstrap'
    )
    for iso in (6400, 12800, 25600, 51200):
        for sp in ('val', 'train'):
            g = T[(T.iso == iso) & (T.split == sp) & T.d_run_pairs.notna()]
            by = by_series(g, cred(g.d_run_pairs.values))
            p = pboot(cred(g.d_run_pairs.values))
            print(
                f' ISO {iso} {sp:5s}: series {sorted(g.series.unique())} pairs {len(g)} net {fmt(boot(by))} pair-level [{p[1]:.3f}, {p[2]:.3f}]'
            )
    print('\n== per series: net / Band Ladder / Green Detail pairwise accuracy (rows where all exist)')
    for s in sorted(T.series.unique()):
        g = T[T.series == s]
        parts = [
            f'S{s:02d} {"val" if s in VAL else "train"} ISO {int(g.iso.iloc[0])} n {int(g.d_run_pairs.notna().sum()):3d}'
        ]
        for c in ('run_pairs', 'bl_rel', 'gd_z', 'mg_p', 'run2'):
            if 'd_' + c not in g:
                continue
            v = cred(g['d_' + c].values)
            v = v[np.isfinite(v)]
            parts.append(f'{c} {v.mean():.3f} (n {len(v)})' if len(v) else f'{c} --')
        print('  ' + ' | '.join(parts))
    # test the test: shuffled frame order inside each series, same pairs
    rng = np.random.default_rng(11)
    accs = []
    for _ in range(200):
        c = []
        for s, g in T[T.d_run_pairs.notna()].groupby('series'):
            ks = sorted({k for k in g.w} | {k for k in g.l})
            perm = dict(zip(ks, rng.permutation(len(ks))))
            c += list(cred(np.array([perm[w] - perm[l] for w, l in zip(g.w, g.l)], float)))
        accs.append(np.mean(c))
    print(
        f'\nshuffle test (frame order permuted within a series, 200 draws): mean {np.mean(accs):.3f} sd {np.std(accs):.3f}'
    )


if __name__ == '__main__':
    main()
