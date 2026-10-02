#!/usr/bin/env python3
"""Out-of-sample AUC of small logistic combinations of hiso_features.csv columns.

Two validations: (1) train on one rating round, test on the other; (2) 10-fold
cross-validation over both rounds pooled, folds grouped by burst-free frame key.
Plain numpy logistic regression (L2 1e-2) on standardised inputs."""

import os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from anchor2_eval import auc

d = pd.read_csv(os.path.join(HERE, 'hiso_features.csv'))
d = d[d.rating.isin(['sharp', 'slight', 'soft', 'motion'])].copy()
d['y'] = (d.rating == 'sharp').astype(float)
d['hi'] = d.iso > 3200
d.loc[d.sn <= 0, 'sn'] = np.nan
d['l_hfsnr'] = np.log(d.p_hi / d.sn**2)
d['l_phi'] = np.log(d.p_hi)
d['l_sn'] = np.log(d.sn)
d['l_iso'] = np.log(d.iso)
d['l_pmid'] = np.log(d.p_mid)
d['l_plo'] = np.log(d.p_lo)
d['hi_lo'] = np.log(d.p_hi / d.p_lo)  # spectral tilt: contrast-free
d['l_hft'] = np.log(d.hfsnr_tmax)


def fit(X, y, lam=1e-2, it=300):
    X = np.c_[np.ones(len(X)), X]
    w = np.zeros(X.shape[1])
    for _ in range(it):  # Newton steps
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (p - y) + lam * np.r_[0, w[1:]]
        Hm = (X * (p * (1 - p))[:, None]).T @ X + lam * np.diag(np.r_[0, np.ones(len(w) - 1)])
        w -= np.linalg.solve(Hm, g)
    return w


def predict(w, X):
    return np.c_[np.ones(len(X)), X] @ w


def oof(cols, train, test):
    mu, sd = train[cols].mean(), train[cols].std()
    w = fit(((train[cols] - mu) / sd).values, train.y.values)
    return predict(w, ((test[cols] - mu) / sd).values), w


COMBOS = {
    'es40': ['es40'],
    'es60': ['es60'],
    'coh0.7': ['es40_coh0.7'],
    'hf_snr': ['l_hfsnr'],
    'tilt': ['hi_lo'],
    'es60+hf_snr': ['es60', 'l_hfsnr'],
    'coh0.7+hf_snr': ['es40_coh0.7', 'l_hfsnr'],
    'es60+p_hi+sn': ['es60', 'l_phi', 'l_sn'],
    'es60+hf_snr+iso': ['es60', 'l_hfsnr', 'l_iso'],
    'es80': ['es80'],
    'tile75_40': ['tile_p75_40'],
    'tile75_60': ['tile_p75_60'],
    'hft': ['l_hft'],
    'es80+hf_snr': ['es80', 'l_hfsnr'],
    'es80+hft': ['es80', 'l_hft'],
    'tile75_40+hft': ['tile_p75_40', 'l_hft'],
    'tile75_60+hft': ['tile_p75_60', 'l_hft'],
    'tile75_40+hf_snr': ['tile_p75_40', 'l_hfsnr'],
    'tile75_40+es80+hft': ['tile_p75_40', 'es80', 'l_hft'],
}


def main():
    rng = np.random.default_rng(0)
    out = []
    for name, cols in COMBOS.items():
        dd = d.dropna(subset=cols)
        row = dict(combo=name, n=len(dd))
        s = pd.Series(np.nan, index=dd.index)
        for tr, te in ((1, 2), (2, 1)):  # cross-round
            p, _ = oof(cols, dd[dd['round'] == tr], dd[dd['round'] == te])
            s[dd['round'] == te] = p
        for g, m in (
            ('xr r2 all', dd['round'] == 2),
            ('xr r2 >3200', (dd['round'] == 2) & dd.hi),
            ('xr r1 all', dd['round'] == 1),
            ('xr r1 >3200', (dd['round'] == 1) & dd.hi),
        ):
            row[g] = round(auc(s[m & (dd.y == 1)], s[m & (dd.y == 0)]), 3)
        fold = rng.permutation(len(dd)) % 10
        s = np.zeros(len(dd))
        for k in range(10):
            p, _ = oof(cols, dd[fold != k], dd[fold == k])
            s[fold == k] = p
        for g, m in (('cv all', np.ones(len(dd), bool)), ('cv >3200', dd.hi.values), ('cv <=3200', ~dd.hi.values)):
            row[g] = round(auc(s[m & (dd.y.values == 1)], s[m & (dd.y.values == 0)]), 3)
        out.append(row)
    print(pd.DataFrame(out).to_string(index=False))


if __name__ == '__main__':
    main()
