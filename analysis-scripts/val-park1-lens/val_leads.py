"""Leads: ground scene and Spot vs FZ1 on off1 (share of lens frames >= 1 DOF from the phase median).
Sample main = NT + JAY perch phases; withpre = + TO pre phases. Diff of means over phases; CI run bootstrap; p =
permutation of the phase label within run (only runs holding both levels inform it), within run x phase type, within
run x scene (for area). Extra: off1 recomputed on frames j >= 8 only (after the burst start) and on frames j < 8, to see
whether the area effect is a first-acquisition effect (user ruling: with WAT on the area only matters at acquisition).
Usage: python3 val_leads.py > val_leads.txt"""

import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V
from val_stats import boot_runs, perm_within, holm

f = pd.read_pickle(V + 'val_frames.pkl')
ph = pd.read_csv(V + 'val_phases.csv')
ph = ph[ph.n_fd >= 3].copy()
# late / early off1 (phase-median ref)
fr = f[f.o.notna()].copy()
fr['a1'] = np.abs(fr.o) >= 1
late = fr[fr.j >= 8].groupby(['B', 'phase']).a1.mean().rename('off1_late')
early = fr[fr.j < 8].groupby(['B', 'phase']).a1.mean().rename('off1_early')
ph = ph.merge(late, on=['B', 'phase'], how='left').merge(early, on=['B', 'phase'], how='left')
ph['ground'] = (ph.scene == 'ground').astype(int)
ph['spot'] = ph.area.str.startswith('Spot').astype(int)
ph['exc1'] = ph.n_exc1 / ph.dur_s
ph['ptype'] = ph.phase
main = ph[ph.phase == 'perch'].copy()
wpre = ph[ph.phase.isin(['perch', 'pre'])].copy()


def test(d, lab, col, strata_list):
    d = d[d[col].notna()].copy()
    d['rs'] = d.run.astype(str) + '|' + d.scene.astype(str)
    d['rp'] = d.run.astype(str) + '|' + d.ptype.astype(str)
    d['rg'] = d.run.astype(str) + '|' + d.ground.astype(str)
    fn = lambda z: z[z[lab] == 1][col].mean() - z[z[lab] == 0][col].mean()
    st = lambda z, L: z[col].values[L == 1].mean() - z[col].values[L == 0].mean()
    lo, hi, _ = boot_runs(d, fn, 3000)
    out = f'{fn(d):+.3f} [{lo:+.3f},{hi:+.3f}]'
    for s in strata_list:
        g = d.groupby(s)[lab].nunique()
        inf = g[g == 2].index
        dd = d[d[s].isin(inf)]
        if len(dd) == 0:
            out += f' | {s}: no informative strata'
            continue
        _, p = perm_within(dd, lab, st, s, 4000)
        out += f' | p within {s} {p:.3f} ({len(inf)} strata)'
    return out


for name, d in (('main NT+JAY', main), ('withpre', wpre)):
    print(f'== {name}: {len(d)} phases, {d.run.nunique()} runs')
    for col in ('off1', 'exc1', 'off1_late', 'off1_early'):
        print(f'  ground vs other, {col:10s}: ' + test(d, 'ground', col, ['run', 'rp']))
    for col in ('off1', 'exc1', 'off1_late', 'off1_early'):
        print(f'  Spot vs FZ1,   {col:10s}: ' + test(d, 'spot', col, ['run', 'rs', 'rg', 'rp']))
# composition of the ground phases
print('\n== ground x area x species (main)')
print(pd.crosstab([main.ground, main.area], main.species.fillna('?')).loc[:, lambda t: t.sum() >= 4].to_string())
print('\nground phases by run:', main[main.ground == 1].run.value_counts().sort_index().to_dict())
print(
    'runs holding both ground and other (main):',
    sorted(main.groupby('run').ground.nunique().loc[lambda s: s == 2].index.tolist()),
)
g = main.groupby(['run', 'ground']).agg(n=('B', 'size'), off1=('off1', 'mean')).unstack()
print(g.round(3).to_string())
# distance of ground vs other
print(
    '\nmedian ref distance (m): ground %.1f other %.1f; median DOF (mm) ground %.0f other %.0f'
    % (
        main[main.ground == 1].ref_m.median(),
        main[main.ground == 0].ref_m.median(),
        main[main.ground == 1].dof_mm.median(),
        main[main.ground == 0].dof_mm.median(),
    )
)
# ground effect within wagtails only / non-wagtail ground
w = main[main.species == 'white wagtail']
print(
    f'wagtail phases {len(w)} (all ground? {w.ground.mean():.2f}); off1 mean {w.off1.mean():.3f}; non-wagtail ground '
    f'{main[(main.ground == 1) & (main.species != "white wagtail")].off1.mean():.3f} (n {int(((main.ground == 1) & (main.species != "white wagtail")).sum())}); '
    f'other scenes {main[main.ground == 0].off1.mean():.3f}'
)
