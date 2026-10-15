# THROWAWAY analysis code (model-improve spike, 2026-10-15). Not runtime. numpy only (pandas for the csv read).
"""Do the NN's mu reading and its sd reading add up, and do they add to Band Ladder? Pairwise accuracy on the user's high-ISO picks.

Reads the cell maps saved by 12_nn_aggregators.py (maps_run2.npz, run 2) and the cached Band Ladder / Green Detail readings of
01_features.py. Each reading is z-scored inside its own series (over the registered frames: burst-relative, uses no label), then
readings are added with equal weight (no fit, so nothing to overfit). Labels: the user's HUMAN picks through picks_util.
Usage: python 13_nn_combo.py <maps_run2.npz> <features-all.csv> <features-c.csv> <picks.csv>
"""

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import picks_util as P  # noqa: E402


def main():
    z = np.load(sys.argv[1])
    F = pd.concat([pd.read_csv(p) for p in sys.argv[2:4]])
    rows = [
        r for r in P.pick_rows(sys.argv[4]) if r['a'] < 30 and r['b'] < 30 and r['series'] <= 11 and r['pick'] != 't'
    ]
    R = {}  # (series, k) -> readings
    for key in z.files:
        _, s, k = key.split('_')
        y = z[key]
        mu, sd = y[0], np.clip(y[1], -4, 3)
        w = np.exp(-2 * sd)
        R[(int(s), int(k))] = {
            'mu': -(mu * w).sum() / w.sum(),
            'q25': -np.percentile(mu, 25),
            'neg_s': -float(sd.mean()),
            'neg_sharp5': -float(np.sort(sd.ravel())[: sd.size // 20].mean()),
        }
    for _, f in F.iterrows():
        d = R.get((int(f.series), int(f.k)))
        if d is not None:
            d['bl'], d['gd'] = f.bl_rel, f.gd_z
    zs = {}
    for s in range(12):
        ks = [k for (ss, k) in R if ss == s and 'bl' in R[(ss, k)]]
        for c in ('mu', 'q25', 'neg_s', 'neg_sharp5', 'bl', 'gd'):
            v = np.array([R[(s, k)][c] for k in ks], float)
            for k, x in zip(ks, (v - np.nanmean(v)) / (np.nanstd(v) + 1e-9)):
                zs[(s, k, c)] = x
    combos = {
        'mu (shipped)': ['mu'],
        'q25': ['q25'],
        'neg_s': ['neg_s'],
        'mu + neg_s': ['mu', 'neg_s'],
        'q25 + neg_s': ['q25', 'neg_s'],
        'bl (Band Ladder)': ['bl'],
        'bl + mu': ['bl', 'mu'],
        'bl + q25 + neg_s': ['bl', 'q25', 'neg_s'],
        'gd (Green Detail)': ['gd'],
        'gd + mu': ['gd', 'mu'],
        'gd + q25 + neg_s': ['gd', 'q25', 'neg_s'],
    }
    print('pairwise accuracy, series bootstrap 95 % CI (4000 draws); all pairs | top-round pairs')
    for name, cs in combos.items():
        out = []
        for top in (False, True):
            by = {}
            for r in rows:
                if top and not r['top']:
                    continue
                w, l = (r['a'], r['b']) if r['pick'] == 'a' else (r['b'], r['a'])
                try:
                    d = sum(zs[(r['series'], w, c)] - zs[(r['series'], l, c)] for c in cs)
                except KeyError:
                    continue
                t = by.setdefault(r['series'], [0.0, 0])
                t[0] += 0.5 if d == 0 else float(d > 0)
                t[1] += 1
            ks = sorted(by)
            nu, de = np.array([by[k][0] for k in ks]), np.array([by[k][1] for k in ks])
            ix = np.random.default_rng(5).integers(0, len(ks), (4000, len(ks)))
            b = nu[ix].sum(1) / de[ix].sum(1)
            lo, hi = np.percentile(b, [2.5, 97.5])
            out.append(f'{nu.sum() / de.sum():.3f} [{lo:.3f}, {hi:.3f}] n {int(de.sum())}')
        print(f'  {name:20s} {out[0]} | {out[1]}')


if __name__ == '__main__':
    main()
