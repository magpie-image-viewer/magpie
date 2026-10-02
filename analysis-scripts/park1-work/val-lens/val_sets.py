"""Claim 1: per-set lens SD, share >= 1 / >= 0.5 DOF, concentration; diff vs the analyst's phases.csv.
Usage: python3 val_sets.py > val_sets.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd
from val_load import V
from val_stats import boot_runs

ph = pd.read_csv(V + 'val_phases.csv')
ph = ph[ph.n_fd >= 3].copy()
ep = pd.read_csv(V + 'val_episodes.csv')
an = pd.read_csv(f'{PATHS.RAWS}/park1-work/lens/phases.csv')

# diff vs analyst
m = ph.merge(
    an[['B', 'phase', 'n_fd', 'sd', 'off1', 'off05', 'n_exc1', 'dof_mm']], on=['B', 'phase'], suffixes=('', '_an')
)
print('== diff vs analyst phases.csv:', len(m), 'phases matched of', len(ph))
for c in ('n_fd', 'sd', 'off1', 'off05', 'n_exc1', 'dof_mm'):
    dd = (m[c] - m[c + '_an']).abs()
    print(f'  {c}: max |diff| {dd.max():.3g}, phases differing (>1e-9) {int((dd > 1e-9).sum())}')

ph['grp'] = np.where(ph.cls == 'TO', 'TO-' + ph.phase, ph.cls)
print(
    '\n== per set (mean over phases for shares, median for SD; 95% CI run bootstrap; [..]2L = two-level run+burst bootstrap)'
)
for g in ('NT', 'JAY', 'TO-pre', 'TO-post'):
    d = ph[ph.grp == g]
    line = f'{g:8s} phases {len(d):3d} runs {d.run.nunique():2d} lens-s {d.dur_s.sum():6.1f} '
    for name, fn in (
        ('SDmed', lambda x: x.sd.median()),
        ('off1', lambda x: x.off1.mean()),
        ('off05', lambda x: x.off05.mean()),
        ('off1_pooled', lambda x: x.n_off1.sum() / x.n_fd.sum()),
        ('anyexc1', lambda x: (x.n_exc1 > 0).mean()),
    ):
        v = fn(d)
        if d.run.nunique() >= 3:
            lo, hi, _ = boot_runs(d, fn, 3000)
            lo2, hi2, _ = boot_runs(d, fn, 3000, two_level=True)
            line += f'| {name} {v:.3f} [{lo:.3f},{hi:.3f}] 2L[{lo2:.3f},{hi2:.3f}] '
        else:
            line += f'| {name} {v:.3f} '
    print(line)

d = ph[ph.grp == 'NT'].copy().sort_values('n_off1', ascending=False)
tot = d.n_off1.sum()
print(
    f'\n== NT concentration: {tot} of {d.n_fd.sum()} lens frames >= 1 DOF ({tot / d.n_fd.sum():.4f}); bursts with any '
    f'{(d.n_off1 > 0).sum()} of {len(d)}; top5 {d.n_off1.head(5).sum() / tot:.3f} top10 {d.n_off1.head(10).sum() / tot:.3f} '
    f'top11 {d.n_off1.head(11).sum() / tot:.3f}'
)
print(f'   >= 0.5: {d.n_off05.sum()} ({d.n_off05.sum() / d.n_fd.sum():.4f}) in {(d.n_off05 > 0).sum()} bursts')
print('   top 11:', d.head(11)[['B', 'run', 'species', 'scene', 'area', 'n_off1', 'n_fd']].to_string(index=False))
print(
    '   per-run share of NT off1 frames:',
    (d.groupby('run').n_off1.sum() / tot).sort_values(ascending=False).round(3).head(6).to_dict(),
)
e = ep[(ep.cls == 'NT')]
print(
    f'\n== NT exc1 episodes {len(e)} in {e.B.nunique()} bursts; dur median {e.dur.median()} p90 {e.dur.quantile(0.9)}; '
    f'|peak| median {e.peak.abs().median():.2f}; near share {np.mean(e.peak < 0):.2f}; at start {e.at_start.mean():.2f}'
)
# scene split of NT and of off frames
print('\n== NT by scene: bursts / off1 frames / lens frames')
print(
    d.groupby('scene')
    .agg(
        bursts=('B', 'size'),
        runs=('run', 'nunique'),
        off1=('n_off1', 'sum'),
        fr=('n_fd', 'sum'),
        mean_off1=('off1', 'mean'),
    )
    .to_string()
)
