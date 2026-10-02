"""Lens metrics per set / phase (lens/phases.csv, lens/episodes.csv from lens_metrics.py), with 95 % CIs from a
cluster bootstrap over settings runs (4000). Rates are pooled (sum of events / sum of lens time); shares and SD / range /
drift / step are means (or medians, marked) over phases, each phase weighted equally. Only phases with >= 3 lens frames.
Episodes: exc1 (|o| >= 1 DOF about the phase median; for 'post' about the pre-takeoff median), exc05, fast1.
Usage: python3 lens_sets.py > sets.txt"""

import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import boot

ph = pd.read_csv(OUT + 'phases.csv')
ep = pd.read_csv(OUT + 'episodes.csv')
ph = ph[ph.n_fd >= 3].copy()
ph['grp'] = ph.cls.where(~ph.cls.eq('TO'), 'TO-' + ph.phase)
G = ['NT', 'JAY', 'TO-pre', 'TO-post', 'TOair', 'UNC', 'NTnj', 'SHORT']
ep = ep.merge(ph[['B', 'phase', 'grp']], on=['B', 'phase'])


def pooled(col, tcol='dur_s'):
    return lambda d: d[col].sum() / d[tcol].sum()


def mean(col):
    return lambda d: np.nanmean(d[col].values)


def med(col):
    return lambda d: np.nanmedian(d[col].values)


METRICS = [
    ('lens time (s)', lambda d: d.dur_s.sum(), None),
    ('SD (DOF), median', med('sd'), 'cl'),
    ('range (DOF), median', med('rng'), 'cl'),
    ('drift |slope| (DOF/s), median', med('drift'), 'cl'),
    ('median step (DOF), median', med('med_step'), 'cl'),
    ('travel (DOF/s), pooled', lambda d: (d.travel * d.dur_s).sum() / d.dur_s.sum(), 'cl'),
    ('reversals >= 0.5 DOF /s', pooled('n_rev05'), 'cl'),
    ('reversals >= 1 DOF /s', pooled('n_rev10'), 'cl'),
    ('share frames |o| >= 0.5', mean('off05'), 'cl'),
    ('share frames |o| >= 1', mean('off1'), 'cl'),
    ('share frames |o| >= 2', mean('off2'), 'cl'),
    ('bursts with >= 1 exc1', lambda d: np.mean(d.n_exc1 > 0), 'cl'),
    ('exc1 episodes /s', pooled('n_exc1'), 'cl'),
    ('exc05 episodes /s', pooled('n_exc05'), 'cl'),
    ('fast1 episodes /s', pooled('n_fast1'), 'cl'),
    ('head-box frame share', mean('head'), 'cl'),
    ('lost frame share', mean('lost'), 'cl'),
]
rows = []
for g in G:
    d = ph[ph.grp == g]
    if not len(d):
        continue
    r = {'set': g, 'phases': len(d), 'runs': d.run.nunique()}
    for name, fn, ci in METRICS:
        v = fn(d)
        if ci and d.run.nunique() >= 3:
            lo, hi, _ = boot(d, fn, 'run', 2000)
            r[name] = f'{v:.2f} [{lo:.2f}, {hi:.2f}]'
        else:
            r[name] = f'{v:.2f}'
    rows.append(r)
T = pd.DataFrame(rows).set_index('set').T
pd.set_option('display.width', 250)
pd.set_option('display.max_colwidth', 30)
print(
    '== lens metrics per set (95 % CI: bootstrap over runs; o = offset from the phase median, post: from the pre median)'
)
print(T.to_string())

print('\n== exc1 episodes per set: duration (frames), return, box held, direction, at phase start')
e1 = ep[ep.kind == 'exc1']
for kind in ('exc1', 'exc05', 'fast1'):
    e = ep[ep.kind == kind]
    out = []
    for g in G:
        x = e[e.grp == g]
        if not len(x):
            continue
        out.append(
            dict(
                set=g,
                episodes=len(x),
                bursts=x.B.nunique(),
                dur_med=x.dur_fr.median(),
                dur_p90=x.dur_fr.quantile(0.9),
                peak_med=x.peak.abs().median(),
                peak_p90=x.peak.abs().quantile(0.9),
                peak_mm_med=x.peak_mm.abs().median(),
                ret=np.mean(x.ret == 'return'),
                partial=np.mean(x.ret == 'partial'),
                censored=np.mean(x.ret == 'censored'),
                held=x.held.mean(),
                near=np.mean(x.peak < 0),
                at_start=x.at_start.mean(),
                es_ratio_med=x.es_ratio.median(),
                ring_ratio_med=x.ring_ratio.median(),
                bg_rel_med=x.bg_rel.median(),
            )
        )
    print(f'\n-- {kind}')
    print(pd.DataFrame(out).round(2).to_string(index=False))

# concentration: how many bursts carry the off-frames (NT)
d = ph[ph.grp.isin(['NT'])].copy()
d['off1_fr'] = d.off1 * d.n_fd
d = d.sort_values('off1_fr', ascending=False)
tot = d.off1_fr.sum()
print(
    f'\n== NT: frames with |o| >= 1: {tot:.0f} of {d.n_fd.sum():.0f} lens frames ({tot / d.n_fd.sum():.3f}); bursts with any: '
    f'{int((d.off1_fr > 0).sum())} of {len(d)}; top 5 bursts hold {d.off1_fr.head(5).sum() / tot:.2f}, top 10 {d.off1_fr.head(10).sum() / tot:.2f}'
)
d['off05_fr'] = d.off05 * d.n_fd
print(
    f'   |o| >= 0.5: {d.off05_fr.sum():.0f} frames ({d.off05_fr.sum() / d.n_fd.sum():.3f}); bursts with any {int((d.off05_fr > 0).sum())}'
)
print(
    d[
        [
            'B',
            'run',
            'set',
            'species',
            'scene',
            'clutter',
            'fd_m',
            'dof_mm',
            'n_fd',
            'off1',
            'off05',
            'rng',
            'n_exc1',
            'n_rev05',
        ]
    ]
    .head(15)
    .round(2)
    .to_string(index=False)
)
