# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst-label permutation test (family-wise error) for the within-burst win rates from auc.py.

    python3 perm.py WORKDIR

Scratch record of the 2026-09-25 CR3 tag sweep; see ../README.md.
"""

import sys, numpy as np, pandas as pd

P = sys.argv[1] if len(sys.argv) > 1 else '.'  # work folder (dump, pickles, tables)
df = pd.read_pickle(f'{P}/features.pkl')
o = pd.read_csv(f'{P}/auc_all.csv')
X = df[o.feat].apply(pd.to_numeric, errors='coerce').values.astype(float)
R = df['rating'].fillna('').values
key = (df['dir'] + '_' + df['burst'].astype(str)).values
rng = np.random.default_rng(0)


def run(negset, nperm=500):
    lab = np.isin(R, ['sharp'] + negset)
    groups = []
    for b in np.unique(key[lab]):
        idx = np.where((key == b) & lab)[0]
        y = R[idx] == 'sharp'
        if y.any() and (~y).any():
            groups.append((idx, y))

    def stat(perm):
        num = np.zeros(X.shape[1])
        den = 0
        for idx, y in groups:
            yy = rng.permutation(y) if perm else y
            p = X[idx[yy]]
            n = X[idx[~yy]]
            d = p[:, None, :] - n[None, :, :]
            ok = ~np.isnan(d)
            num += np.sum(((d > 0) + 0.5 * (d == 0)) * ok, axis=(0, 1))
            den = den + ok.sum(axis=(0, 1))
        return num / np.where(np.asarray(den) > 0, den, np.nan)

    obs = stat(False)
    mx = np.array([np.nanmax(np.abs(stat(True) - 0.5)) for _ in range(nperm)])
    print(
        negset,
        'bursts',
        len(groups),
        'sharp',
        sum(y.sum() for _, y in groups),
        'neg',
        sum((~y).sum() for _, y in groups),
        'pairs',
        sum(y.sum() * (~y).sum() for _, y in groups),
    )
    print(' null max|w-0.5| quantiles 50/95/99:', np.round(np.quantile(mx, [0.5, 0.95, 0.99]), 3))
    s = np.abs(obs - 0.5)
    order = np.argsort(-s)[:10]
    for i in order:
        print(f'  {o.feat[i]:45s} w={obs[i]:.3f} p_fwer={np.mean(mx >= s[i]):.3f}')
    return obs


run(['soft', 'motion', 'wrongpart'])
run(['slight', 'soft', 'motion', 'wrongpart'])
run(['motion'], 300)
run(['soft'], 300)
run(['wrongpart'], 300)
