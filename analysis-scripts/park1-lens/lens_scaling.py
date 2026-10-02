"""How lens jitter and excursions scale with distance, at fixed optics (500 mm f/7.1 bare, where DOF ~ s^2). The aperture
was always wide open (f/5-f/7.1 by focal length, f/10 with the 1.4x), so stopping down cannot be tested directly; the
question is whether lens moves are constant in DOF units (slope 2 of log mm on log distance) or smaller.
Per perched burst (NT / JAY perch, TO pre): median |step| (mm), SD of fd2 (mm), and per exc1 / exc05 episode |peak| (mm)
regressed on log distance (OLS slope with run-bootstrap CI). Usage: python3 lens_scaling.py > scaling.txt"""

import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import boot

ph = pd.read_csv(OUT + 'phases.csv')
ep = pd.read_csv(OUT + 'episodes.csv')
per = (ph.cls.isin(['NT', 'JAY']) & (ph.phase == 'perch')) | ((ph.cls == 'TO') & (ph.phase == 'pre'))
b = ph[per & (ph.n_fd >= 5) & (ph.fl == 500) & (ph.fnum == 7.1) & (ph.ext == 'bare')].copy()
b['step_mm'] = b.med_step * b.dof_mm
b['sd_mm'] = b.sd * b.dof_mm
b = b[(b.step_mm > 0) & (b.sd_mm > 0)]
print(
    f'bursts 500 mm f/7.1 bare, >= 5 lens frames: {len(b)} ({b.run.nunique()} runs), distance {b.ref_m.min():.1f}-{b.ref_m.max():.1f} m'
)


def slope(d, y):
    x = np.log(d.ref_m.values)
    z = np.log(d[y].values)
    return np.polyfit(x, z, 1)[0]


for y in ('step_mm', 'sd_mm'):
    s = slope(b, y)
    lo, hi, _ = boot(b, lambda d: slope(d, y), 'run', 2000)
    print(
        f'  log {y} on log distance: slope {s:.2f} [{lo:.2f}, {hi:.2f}]  (2 = constant in DOF units; tag quantisation grows with distance too)'
    )
e = ep.merge(b[['B', 'phase']], on=['B', 'phase'])
for k in ('exc1', 'exc05'):
    x = e[e.kind == k].copy()
    x['pk'] = x.peak_mm.abs()
    if len(x) < 8:
        continue
    s = slope(x.rename(columns={'ref_m': 'ref_m'}), 'pk')
    lo, hi, _ = boot(x, lambda d: slope(d, 'pk'), 'run', 2000)
    print(f'  {k}: {len(x)} episodes, log |peak| mm on log distance: slope {s:.2f} [{lo:.2f}, {hi:.2f}]')
b['band'] = pd.cut(b.ref_m, [0, 8, 12, 16, 25, 1e3])
print(
    b.groupby('band', observed=True)
    .agg(
        bursts=('B', 'size'),
        step_mm=('step_mm', 'median'),
        sd_mm=('sd_mm', 'median'),
        dof_mm=('dof_mm', 'median'),
        med_step_dof=('med_step', 'median'),
        sd_dof=('sd', 'median'),
    )
    .round(2)
    .to_string()
)
