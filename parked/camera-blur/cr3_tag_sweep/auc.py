# SPDX-License-Identifier: GPL-3.0-or-later
"""Rank every feature in P/features.pkl by how well it separates frames rated sharp from soft/motion/wrongpart:
pooled AUC and within-burst pair win rate. Writes P/auc_all.csv.

    python3 auc.py WORKDIR

Scratch record of the 2026-09-25 CR3 tag sweep; see ../README.md.
"""

import sys, numpy as np, pandas as pd

P = sys.argv[1] if len(sys.argv) > 1 else '.'  # work folder (dump, pickles, tables)
df = pd.read_pickle(f'{P}/features.pkl')
meta = {'meta_path', 'rating', 'burst', 'dir', 'file', 'subsec_time'}
cols = [c for c in df.columns if c not in meta]
X = df[cols].apply(pd.to_numeric, errors='coerce')
X = X.loc[:, X.nunique() > 1]


def rank(a):
    return pd.Series(a).rank().values


def auc(pos, neg):
    pos = pos[~np.isnan(pos)]
    neg = neg[~np.isnan(neg)]
    if len(pos) < 3 or len(neg) < 3:
        return np.nan
    r = rank(np.concatenate([pos, neg]))
    return (r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def spear(a, b):
    m = ~(np.isnan(a) | np.isnan(b))
    if m.sum() < 5:
        return np.nan
    return np.corrcoef(rank(a[m]), rank(b[m]))[0, 1]


R = df['rating'].fillna('')
S = (R == 'sharp').values
NA = R.isin(['soft', 'motion', 'wrongpart']).values
NB = R.isin(['slight', 'soft', 'motion', 'wrongpart']).values
key = (df['dir'] + '_' + df['burst'].astype(str)).values


def within(x, negmask):
    num = 0
    den = 0
    for b in np.unique(key):
        m = key == b
        p = x[m & S]
        n = x[m & negmask]
        p = p[~np.isnan(p)]
        n = n[~np.isnan(n)]
        if len(p) == 0 or len(n) == 0:
            continue
        d = p[:, None] - n[None, :]
        num += (d > 0).sum() + 0.5 * (d == 0).sum()
        den += d.size
    return num / den if den else np.nan, den


iso = df['iso_csv'].values.astype(float)
pos = df['burst_posrel'].values.astype(float)
ts = df['t_s'].values.astype(float)
out = []
for c in X.columns:
    x = X[c].values.astype(float)
    if np.isnan(x).all():
        continue
    # skip features constant among labeled rows
    lab = S | NB
    if np.nanstd(x[lab]) == 0:
        continue
    a = auc(x[S], x[NA])
    b = auc(x[S], x[NB])
    w, den = within(x, NA)
    wb, _ = within(x, NB)
    out.append(
        dict(
            feat=c,
            aucA=a,
            aucB=b,
            wA=w,
            wB=wb,
            pairsA=den,
            rho_iso=spear(x, iso),
            rho_pos=spear(x, pos),
            rho_t=spear(x, ts),
            nuniq=int(pd.Series(x[lab]).nunique()),
        )
    )
o = pd.DataFrame(out)
o['sepA'] = (o.aucA - 0.5).abs()
o['sepW'] = (o.wA - 0.5).abs()
o.to_csv(f'{P}/auc_all.csv', index=False)
print('n sharp', S.sum(), 'negA', NA.sum(), 'negB', NB.sum(), 'features', len(o))
pd.set_option('display.width', 250)
pd.set_option('display.max_colwidth', 60)
print(o.sort_values('sepA', ascending=False).head(40).round(3).to_string(index=False))
print()
print(o.sort_values('sepW', ascending=False).head(30).round(3).to_string(index=False))
