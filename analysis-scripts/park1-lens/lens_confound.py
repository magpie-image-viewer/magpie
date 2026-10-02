"""Confound checks for the driver leads of lens_drivers.py (NT + JAY perch bursts):
  light (MeasuredEV, log ISO), AF area (Spot vs FZ1), log distance, focal < 500 mm vs outcomes off1 / exc1, with the
  permutation strata refined to run x scene (ground vs other) and run x scene x distance band, and restricted to
  ground-only / non-ground bursts. Spearman for continuous covariates, difference of means for binary ones.
Usage: python3 lens_confound.py > confound.txt"""

import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import perm_within, boot

ph = pd.read_csv(OUT + 'phases.csv')
b = ph[ph.cls.isin(['NT', 'JAY']) & (ph.n_fd >= 3)].copy()
b['exc1'] = b.n_exc1 / b.dur_s
b['ground'] = (b.scene == 'ground').astype(int)
b['band'] = pd.cut(b.ref_m, [0, 8, 12, 16, 25, 40, 1e3]).astype(str)
b['st_rs'] = b.run.astype(str) + '_' + b.ground.astype(str)
b['st_rsb'] = b.st_rs + '_' + b.band
b['logiso'] = np.log(b.iso)
b['logd'] = np.log(b.ref_m)
b['spot'] = (b.area == 'Spot AF').astype(int)
b['wide'] = (b.fl < 490).astype(int)


def spear(x, y):
    m = np.isfinite(x) & np.isfinite(y)
    rx, ry = pd.Series(x[m]).rank().values, pd.Series(y[m]).rank().values
    return np.corrcoef(rx, ry)[0, 1] if m.sum() > 5 else np.nan


print(
    f'bursts {len(b)}; ground {int(b.ground.sum())}; MeasuredEV by scene: '
    + str(b.groupby('scene').mev.median().round(2).to_dict())
    + '; ISO by scene: '
    + str(b.groupby('scene').iso.median().to_dict())
)
print(
    f'Spearman MEV vs log distance {spear(b.mev.values, b.logd.values):+.2f}; MEV vs ground {spear(b.mev.values, b.ground.values.astype(float)):+.2f}'
)
for out in ('off1', 'exc1'):
    print(f'\n== {out}')
    for c in ('mev', 'logiso', 'logd'):
        for sub, dd in (('all', b), ('ground', b[b.ground == 1]), ('not ground', b[b.ground == 0])):
            for st in ('run', 'st_rs', 'st_rsb'):
                if sub != 'all' and st != 'run':
                    continue
                obs, p = perm_within(dd, c, lambda x, L: spear(L.astype(float), x[out].values), st, 2000)
                print(f'  {c:6s} {sub:10s} strata {st:6s}: rho {obs:+.2f}, p {p:.3f} (n {len(dd)})')
    for c in ('spot', 'wide'):
        for st in ('run', 'st_rs', 'st_rsb'):
            both = b.groupby(st)[c].transform('nunique') == 2
            dd = b[both]
            fn = lambda x, L: np.mean(x[out].values[L == 1]) - np.mean(x[out].values[L == 0])
            if dd[st].nunique() < 1 or len(dd) < 4:
                print(f'  {c} strata {st}: no stratum holds both')
                continue
            obs, p = perm_within(dd, c, fn, st, 2000)
            print(
                f'  {c:6s} strata {st:6s}: {obs:+.3f}, p {p:.3f} ({dd[st].nunique()} strata hold both, {len(dd)} bursts)'
            )
