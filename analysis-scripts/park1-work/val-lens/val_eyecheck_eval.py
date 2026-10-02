"""Validator's second rating of the analyst's 52 eye-check pairs vs the analyst's labels (key opened after
val_eyecheck_labels.csv was written, 23:46:56). E1/E2 excluded from agreement (validator saw their labels beforehand).
Population share for perched exc1 (S0 census + S1 weighted to 41), bootstrap of S1 resampling, plus a burst-cluster
bootstrap of S0+S1 (episodes within bursts are not independent).
Usage: python3 val_eyecheck_eval.py > val_eyecheck_eval.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

A = f'{PATHS.RAWS}/park1-work/lens/'
k = pd.read_csv(A + 'eyecheck_key.csv')
la = pd.read_csv(A + 'eyecheck_labels.csv')
lv = pd.read_csv(f'{PATHS.RAWS}/park1-work/val-lens/val_eyecheck_labels.csv')
d = k.merge(la, on='E').merge(lv, on='E', suffixes=('_an', '_v'))


def verdict(sh, peak_is):
    ref_is = np.where(peak_is == 'A', 'B', 'A')
    return np.select(
        [sh == 'cant', sh == 'same', sh == ref_is, sh == peak_is], ['UNJ', 'SAME', 'AWAY', 'REFOFF'], 'UNJ'
    )


d['v_an'] = verdict(d.sharper_an.values, d.peak_is.values)
d['v_v'] = verdict(d.sharper_v.values, d.peak_is.values)
ag = d[~d.E.isin(['E1', 'E2'])]
print('== verdict crosstab (rows analyst, cols validator), E3..E52')
print(pd.crosstab(ag.v_an, ag.v_v, margins=True).to_string())
cats = ['AWAY', 'SAME', 'REFOFF', 'UNJ']
po = np.mean(ag.v_an == ag.v_v)
pe = sum(np.mean(ag.v_an == c) * np.mean(ag.v_v == c) for c in cats)
print(f'raw agreement {po:.2f}, Cohen kappa {(po - pe) / (1 - pe):.2f} (n {len(ag)})')
jj = ag[ag.v_an.isin(['AWAY', 'SAME', 'REFOFF']) & ag.v_v.isin(['AWAY', 'SAME', 'REFOFF'])]
print(f'both judgeable: n {len(jj)}, agreement {np.mean(jj.v_an == jj.v_v):.2f}')
print('by stratum, AWAY count analyst / validator:')
print(
    d.groupby('stratum')
    .agg(
        n=('E', 'size'),
        away_an=('v_an', lambda v: (v == 'AWAY').sum()),
        away_v=('v_v', lambda v: (v == 'AWAY').sum()),
        unj_v=('v_v', lambda v: (v == 'UNJ').sum()),
        same_v=('v_v', lambda v: (v == 'SAME').sum()),
        refoff_v=('v_v', lambda v: (v == 'REFOFF').sum()),
    )
    .to_string()
)
dis = d[d.v_an != d.v_v][['E', 'stratum', 'B', 'peak', 'v_an', 'v_v', 'note_an', 'note_v']]
print('\n== disagreements')
print(dis.to_string(index=False))
# population estimate with each rater's labels
Nall, N0 = 53, 12
rng = np.random.default_rng(11)
for who in ('v_an', 'v_v'):
    s0 = d[d.stratum == 'S0']
    s1 = d[d.stratum == 'S1']
    print(f'\n== perched exc1 population estimate, labels {who}')
    for v in cats:
        est = ((s0[who] == v).sum() + (s1[who] == v).mean() * (Nall - N0)) / Nall
        bs = [
            ((s0[who] == v).sum() + (s1[who].values[rng.integers(0, len(s1), len(s1))] == v).mean() * (Nall - N0))
            / Nall
            for _ in range(4000)
        ]
        # burst-cluster bootstrap over S0 and S1 bursts separately
        g0 = [x.index.values for _, x in s0.groupby('B')]
        g1 = [x.index.values for _, x in s1.groupby('B')]
        bc = []
        for _ in range(4000):
            i0 = np.concatenate([g0[i] for i in rng.integers(0, len(g0), len(g0))])
            i1 = np.concatenate([g1[i] for i in rng.integers(0, len(g1), len(g1))])
            bc.append((np.mean(d.loc[i0, who] == v) * N0 + np.mean(d.loc[i1, who] == v) * (Nall - N0)) / Nall)
        print(
            f'  {v:6s} {est:.2f} [{np.quantile(bs, 0.025):.2f}, {np.quantile(bs, 0.975):.2f}]  burst-cluster boot incl. S0 '
            f'[{np.quantile(bc, 0.025):.2f}, {np.quantile(bc, 0.975):.2f}]'
        )
    # share among judgeable
    s01 = pd.concat([s0, s1])
# direction check with validator labels
d['dir'] = np.where(d.peak < 0, 'near', 'far')
exp = np.select(
    [
        (d.v_v == 'AWAY') & (d.other_v == 'FG'),
        (d.v_v == 'AWAY') & (d.other_v == 'BG'),
        (d.v_v == 'REFOFF') & (d.other_v == 'FG'),
        (d.v_v == 'REFOFF') & (d.other_v == 'BG'),
    ],
    ['near', 'far', 'far', 'near'],
    '',
)
ok = (exp == d.dir)[exp != '']
print(f'\n== direction check with validator labels: {int(ok.sum())} of {len(ok)} agree')
print(
    'S0+S1 AWAY/REFOFF, what is sharp (validator):',
    d[d.stratum.isin(['S0', 'S1']) & d.v_v.isin(['AWAY', 'REFOFF'])].other_v.value_counts().to_dict(),
)
print(
    'per-burst clustering of S0+S1:',
    d[d.stratum.isin(['S0', 'S1'])].groupby('B').size().sort_values(ascending=False).head(8).to_dict(),
)
d.to_csv(f'{PATHS.RAWS}/park1-work/val-lens/val_eyecheck_eval.csv', index=False)
