"""Check of the 'withpre' driver sensitivity (lens_drivers.py withpre): adding the TO pre phases raises the number of runs
holding both levels of scene (ground vs other) and AF area (Spot vs FZ1), and their within-run p drops below 0.05. But
within a run the added pre phases are short (median 8 frames against 20) and mostly foliage tits, so the new
within-run contrast can be NT-on-ground vs TO-pre-in-foliage, i.e. phase type and window length rather than scene.
Here the same statistic (difference of burst means, level 1 - level 0) is permuted within run x phase type (NT/JAY perch
vs TO pre) instead of within run, and computed separately inside the NT/JAY perch phases and inside the TO pre phases.
Outcomes off1 (share >= 1 DOF from the phase median) and exc1 (episodes /s). CI: run bootstrap (2000).
Usage: python3 lens_sens_strata.py > sens_strata.txt"""

import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import boot, perm_within

ph = pd.read_csv(OUT + 'phases.csv')
keep = (ph.cls.isin(['NT', 'JAY']) & (ph.phase == 'perch')) | ((ph.cls == 'TO') & (ph.phase == 'pre'))
b = ph[keep & (ph.n_fd >= 3)].copy()
b['exc1'] = b.n_exc1 / b.dur_s
b['ground'] = (b.scene == 'ground').astype(float)
b['spot'] = (b.area == 'Spot AF').astype(float)
b['ptype'] = np.where(b.phase == 'pre', 'pre', 'perch')
b['run_pt'] = b.run.astype(int).astype(str) + '_' + b.ptype
print(
    f'withpre sample: {len(b)} phases ({b.ptype.value_counts().to_dict()}), runs {b.run.nunique()}; '
    f'median lens frames perch {b[b.ptype == "perch"].n_fd.median():.0f}, pre {b[b.ptype == "pre"].n_fd.median():.0f}'
)
print('\nscene x phase type (phases):')
print(pd.crosstab(b.scene, b.ptype).to_string())
print('\narea x phase type (phases):')
print(pd.crosstab(b.area, b.ptype).to_string())

rows = []
for cov in ('ground', 'spot'):
    for out in ('off1', 'exc1'):
        fn = lambda dd, L=None, c=cov, o=out: (
            np.mean(dd[o].values[(dd[c].values if L is None else L) == 1])
            - np.mean(dd[o].values[(dd[c].values if L is None else L) == 0])
        )
        for name, d, strata in (
            ('all, within run', b, 'run'),
            ('all, within run x phase type', b, 'run_pt'),
            ('NT/JAY perch only, within run', b[b.ptype == 'perch'], 'run'),
            ('TO pre only, within run', b[b.ptype == 'pre'], 'run'),
        ):
            d = d[d[out].notna()]
            both = d.groupby(strata)[cov].transform('nunique') == 2
            dd = d[both]
            if dd[strata].nunique() >= 2:
                _, p = perm_within(dd, cov, lambda x, L: fn(x, L), strata, 4000)
            else:
                p = np.nan
            lo, hi, _ = boot(d, lambda x: fn(x), 'run', 2000) if d[cov].nunique() == 2 else (np.nan, np.nan, np.nan)
            rows.append(
                dict(
                    covariate=cov,
                    outcome=out,
                    sample=name,
                    n1=int((d[cov] == 1).sum()),
                    n0=int((d[cov] == 0).sum()),
                    effect=fn(d) if d[cov].nunique() == 2 else np.nan,
                    lo=lo,
                    hi=hi,
                    p=p,
                    informative=f'{dd[strata].nunique()} strata hold both ({len(dd)} phases)',
                )
            )
pd.set_option('display.width', 250)
print('\n' + pd.DataFrame(rows).round(3).to_string(index=False))
