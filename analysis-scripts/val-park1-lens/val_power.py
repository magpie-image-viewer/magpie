"""Variance of the per-burst off1 share on ground-scene NT bursts, for sizing the next test (unpaired normal approx,
two-sided 0.05, power 0.8). Usage: python3 val_power.py > val_power.txt"""
import warnings; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V
f = pd.read_pickle(V + 'val_frames.pkl')
ph = pd.read_csv(V + 'val_phases.csv'); ph = ph[(ph.n_fd >= 3) & (ph.phase == 'perch')]
g = ph[ph.scene == 'ground']
fr = f[f.o.notna() & (f.phase == 'perch') & (f.scene == 'ground')]
late = fr[fr.j >= 8].groupby('B').agg(off=('o', lambda v: np.mean(np.abs(v) >= 1)), n=('o', 'size'))
print('ground NT bursts %d: off1 mean %.3f SD %.3f; exc1/s mean %.2f SD %.2f; lens s/burst median %.2f' % (
    len(g), g.off1.mean(), g.off1.std(), (g.n_exc1 / g.dur_s).mean(), (g.n_exc1 / g.dur_s).std(), g.dur_s.median()))
print('frames j >= 8: off1 mean %.3f SD %.3f (median %d frames)' % (late.off.mean(), late.off.std(), late.n.median()))
m = g.groupby('run').off1.transform('mean'); w = ((g.off1 - m) ** 2).sum() / (len(g) - g.run.nunique())
print('ICC(run) within ground: %.2f' % (1 - w / g.off1.var()))
print(g.assign(long=g.n_fd >= 30).groupby('long').off1.agg(['mean', 'std', 'size']).round(3).to_string())
for sd, mu, lab in ((g.off1.std(), g.off1.mean(), '20-frame bursts'), (late.off.std(), late.off.mean(), 'j>=8 only'),
                    (0.11, g.off1.mean(), 'bursts >= 30 lens frames (SD from 7 bursts)')):
    for red in (0.5, 0.33):
        n = 2 * (1.96 + 0.84) ** 2 * sd ** 2 / (mu * red) ** 2
        print(f'  {lab}: SD {sd:.3f}, mean {mu:.3f}, {red:.0%} reduction -> ~{n:.0f} bursts per arm')
