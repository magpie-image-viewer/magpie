# THROWAWAY analysis code (model-improve spike, 2026-10-15). Not runtime. numpy only (pandas for the csv read).
"""Where does NN run 2 disagree with the user's picks on the high-ISO series, compared with Band Ladder and Green Detail?

Reads the cached per-frame readings of 01_features.py (nn_run2, bl_rel, gd_z, registered frames of series 0-11), the user's picks
(a scratch copy of picks.csv, HUMAN picks, read only) through picks_util, and the local 480 px crops (burst.npz per series, for
frame brightness). Prints tables; with --out writes the pair-level disagreement list as csv.
Usage: python 11_nn_diagnose.py <features-all.csv> <features-c.csv> <picks.csv> <local5 dir> [--out <dir>]
Sections: 1 pairwise accuracy by group (all, top round, other; by user-BT gap; by ISO), 2 per-series rank correlation with the
user's Bradley-Terry order and the reading's roughness along the stack, 3 what the NN reading tracks besides sharpness (partial
rank correlation with brightness and frame noise given the user's order), 4 the pairs where NN is wrong and Band Ladder right.
Bootstrap: series level, 4000 draws, percentile 95 % CI.
"""

import argparse
import csv
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import picks_util as P  # noqa: E402

SC = ('bl_rel', 'gd_z', 'nn_run2', 'nn_run1', 'nn_run2s', 'nn_run2-seed1')


def bt_fit(n, pairs, lam=0.05, iters=60):
    """Bradley-Terry scores of n items from (winner, loser, weight) triples, ridge lam, Newton steps; ties pass as two half wins"""
    s = np.zeros(n)
    for _ in range(iters):
        g = -lam * s
        H = lam * np.eye(n)
        for w, l, c in pairs:
            p = 1 / (1 + np.exp(-(s[w] - s[l])))
            g[w] += c * (1 - p)
            g[l] -= c * (1 - p)
            h = c * p * (1 - p)
            H[w, w] += h
            H[l, l] += h
            H[w, l] -= h
            H[l, w] -= h
        s = s + np.linalg.solve(H, g)
    return s


def rank(x):
    o = np.argsort(np.argsort(x))
    return o.astype(float)


def spear(a, b):
    ra, rb = rank(a), rank(b)
    ra -= ra.mean()
    rb -= rb.mean()
    d = np.sqrt((ra * ra).sum() * (rb * rb).sum())
    return float((ra * rb).sum() / d) if d > 0 else float('nan')


def boot_ci(vals_by_series, num, draws=4000, seed=3):
    """series-level bootstrap of sum(num)/sum(den) from {series: (num, den)}"""
    ks = sorted(vals_by_series)
    nu = np.array([vals_by_series[k][0] for k in ks], float)
    de = np.array([vals_by_series[k][1] for k in ks], float)
    ix = np.random.default_rng(seed).integers(0, len(ks), (draws, len(ks)))
    b = nu[ix].sum(1) / np.maximum(de[ix].sum(1), 1)
    return np.percentile(b, [2.5, 97.5])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('feat', nargs=2)
    ap.add_argument('picks')
    ap.add_argument('local')
    ap.add_argument('--out', default='')
    a = ap.parse_args()
    F = pd.concat([pd.read_csv(p) for p in a.feat]).set_index(['series', 'k'])
    rows = [
        r
        for r in P.pick_rows(a.picks)
        if r['a'] < 30 and r['b'] < 30 and r['series'] in set(F.index.get_level_values(0))
    ]
    print(
        f'frame-vs-frame pair judgments in series 0-11: {len(rows)}, ties {sum(r["pick"] == "t" for r in rows)}, top round {sum(r["top"] for r in rows)}'
    )
    # winner/loser per judged non-tie pair; user BT per series (all judgments, ties as half)
    bt = {}
    for s in sorted({r['series'] for r in rows}):
        tr = []
        for r in rows:
            if r['series'] != s:
                continue
            if r['pick'] == 't':
                tr += [(r['a'], r['b'], 0.5), (r['b'], r['a'], 0.5)]
            else:
                w, l = (r['a'], r['b']) if r['pick'] == 'a' else (r['b'], r['a'])
                tr.append((w, l, 1.0))
        bt[s] = bt_fit(30, tr)
    iso = {s: int(F.loc[s].iso.iloc[0]) for s in bt}
    # pair table with every scorer difference (winner minus loser), NaN when a frame lacks the reading
    pt = []
    for r in rows:
        if r['pick'] == 't':
            continue
        w, l = (r['a'], r['b']) if r['pick'] == 'a' else (r['b'], r['a'])
        s = r['series']
        d = dict(series=s, w=w, l=l, top=r['top'], iso=iso[s], gap=bt[s][w] - bt[s][l])
        for c in SC:
            x, y = F.loc[(s, w), c], F.loc[(s, l), c]
            d[c] = x - y if np.isfinite(x) and np.isfinite(y) else np.nan
        pt.append(d)
    pt = pd.DataFrame(pt)
    pt['both_peak'] = pt.top
    pt['gapbin'] = pd.cut(pt.gap.abs(), [0, 1, 2, 3, 99], labels=['<1', '1-2', '2-3', '>3'])
    print(
        f'non-tie pairs {len(pt)}; with a reading for both frames: '
        + ', '.join(f'{c} {int(pt[c].notna().sum())}' for c in SC)
    )
    print(
        '\n== 1. pairwise accuracy (winner scores higher), series bootstrap 95 % CI; common rows = rows where all of bl_rel gd_z nn_run2 exist =='
    )
    com = pt.dropna(subset=['bl_rel', 'gd_z', 'nn_run2'])
    print(f'common rows {len(com)}')

    def acc(df, c):
        v = df[c].dropna()
        return (v > 0).sum() + 0.5 * (v == 0).sum(), len(v)

    def line(name, df):
        out = f'{name:28s} n {len(df):4d}'
        for c in SC:
            sub = df[df[c].notna()]
            by = {s: acc(g, c) for s, g in sub.groupby('series')}
            if not by:
                continue
            n, d = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
            lo, hi = boot_ci(by, None)
            out += f' | {c} {n / d:.3f} [{lo:.3f},{hi:.3f}]'
        print(out)

    line('all pairs (common)', com)
    line('top-round pairs', com[com.top])
    line('non-top pairs', com[~com.top])
    for g in ('<1', '1-2', '2-3', '>3'):
        line(f'user gap {g}', com[com.gapbin == g])
    for lo, hi in ((0, 6400), (6400, 12800 + 1), (12800 + 1, 25600 + 1), (25600 + 1, 1e9)):
        line(f'ISO {lo}-{hi}', com[(com.iso >= lo) & (com.iso < hi)] if lo else com[com.iso < hi])
    print(
        '\n== 2. per series: Spearman of reading vs the user BT order over the frames with a reading; roughness = rms step along the stack in sd of the reading over the 10 frames around the BT peak =='
    )
    for s in sorted(bt):
        sub = F.loc[s]
        ok = sub.registered.values == 1
        line = f'S{s:02d} ISO {iso[s]:5d} n {int(ok.sum()):2d}'
        pk = int(np.argmax(bt[s]))
        for c in ('bl_rel', 'gd_z', 'nn_run2', 'nn_run1'):
            v = sub[c].values.astype(float)
            m = ok & np.isfinite(v)
            rho = spear(v[m], bt[s][m]) if m.sum() > 3 else float('nan')
            lo, hi = max(0, pk - 5), min(30, pk + 5)
            seg = v[lo:hi]
            seg = seg[np.isfinite(seg)]
            rough = float(np.sqrt(np.mean(np.diff(seg) ** 2)) / (seg.std() + 1e-9)) if len(seg) > 3 else float('nan')
            line += f' | {c} rho {rho:+.2f} rough {rough:.2f}'
        print(line + f' | BT peak k {pk}')
    print(
        '\n== 3. what NN run 2 follows besides sharpness: Spearman of (reading - its linear fit on the user BT score) with frame mean luma and frame noise a, per series =='
    )
    rr = {c: [] for c in ('luma', 'noise_a', 'k')}
    for s in sorted(bt):
        z = np.load(os.path.join(a.local, f's{s:02d}', 'burst.npz'), allow_pickle=True)
        luma = z['pix'][:30].reshape(30, -1, 3).mean(axis=(1, 2))
        noise_a = z['noise'][:30, 0]
        sub = F.loc[s]
        v = sub['nn_run2'].values.astype(float)
        m = (sub.registered.values == 1) & np.isfinite(v)
        if m.sum() < 8:
            continue
        A = np.stack([bt[s][m], np.ones(m.sum())], 1)
        res = v[m] - A @ np.linalg.lstsq(A, v[m], rcond=None)[0]
        for name, x in (('luma', luma), ('noise_a', noise_a), ('k', np.arange(30.0))):
            rr[name].append(spear(res, x[m]))
    for name, v in rr.items():
        print(
            f'  residual vs {name}: mean rho {np.mean(v):+.2f} (series {len(v)}; pos {sum(x > 0.3 for x in v)}, neg {sum(x < -0.3 for x in v)} beyond 0.3)'
        )
    print(
        '\n== 4. pairs where NN run 2 is wrong and Band Ladder right (nn diff < 0, bl diff > 0); top-round pairs first =='
    )
    bad = com[(com.nn_run2 < 0) & (com.bl_rel > 0)].sort_values(['top', 'gap'], ascending=[False, False])
    print(
        f'  {len(bad)} of {len(com)} common pairs; of them top-round {int(bad.top.sum())}; by series: {bad.groupby("series").size().to_dict()}'
    )
    bad2 = com[(com.nn_run2 > 0) & (com.bl_rel < 0)]
    print(f'  reverse (NN right, Band Ladder wrong): {len(bad2)}; top {int(bad2.top.sum())}')
    for _, r in bad.head(25).iterrows():
        print(
            f'  S{int(r.series):02d} frame {int(r.w)} beats {int(r.l)} (user BT gap {r.gap:+.1f}{" top" if r.top else ""}): NN run2 {r.nn_run2:+.2f}, run1 {r.nn_run1:+.2f}, Band Ladder {r.bl_rel:+.2f}, Green Detail {r.gd_z:+.3f}'
        )
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        pt.to_csv(os.path.join(a.out, 'pair_table.csv'), index=False)
        bad.to_csv(os.path.join(a.out, 'nn_wrong_bl_right.csv'), index=False)
        with open(os.path.join(a.out, 'bt_scores.csv'), 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['series', 'k', 'bt'])
            for s in sorted(bt):
                for k in range(30):
                    w.writerow([s, k, f'{bt[s][k]:.4f}'])


if __name__ == '__main__':
    main()
