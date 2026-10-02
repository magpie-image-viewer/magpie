"""Lag / alignment and DOF checks.
(1) skipped frames (0.045-0.075 s gaps) inside lens segments: how many, where in the burst (j), and how many NT lens
    frames have a skip between j and j+2 (lag-2 then spans 3 intervals).
(2) NT off1 / off05 / start-off share recomputed with lag 1 and lag 3 (and lag 2 with skip-spanning frames dropped).
(3) DOF: EXIF focal / f-number by lens; exact thin-lens total DOF vs the 2Nc s^2/f^2 approximation at the NT refs.
Usage: python3 val_lag.py > val_lag.txt"""

import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V, raw_frames

f = pd.read_pickle(V + 'val_frames.pkl')
print(
    '== (1) skipped frames (gap 0.045-0.075 s) among kept frames:',
    int(f.skip.sum()),
    ' by j:',
    f[f.skip].j.value_counts().sort_index().head(25).to_dict(),
)
f['skip_span'] = f.groupby('seg').skip.transform(
    lambda s: s.shift(-1, fill_value=False) | s.shift(-2, fill_value=False)
)
nt = f[(f.cls == 'NT') & f.fd2.notna()]
print('   NT lens frames whose lag-2 tag spans a skip:', int(nt.skip_span.sum()), 'of', len(nt))
print('   gap distribution inside bursts (s):', f.dtB.round(2).value_counts().sort_index().head(12).to_dict())


def nt_metrics(col, drop_skip=False):
    out = []
    for B, d in f[f.cls == 'NT'].groupby('B'):
        L = d[d[col].notna()].sort_values('j')
        if drop_skip:
            L = L[~L.skip_span]
        if len(L) < 3:
            continue
        ref = L[col].median()
        dref = 2 * d.fnum.median() * 0.03 * ref**2 / d.fl.median() ** 2
        o = (L[col].values - ref) / dref
        late = L[L.j >= 4]
        s0 = np.nan
        if len(late) >= 3 and L.j.iloc[0] == 0:
            s0 = abs((L[col].values[0] - late[col].median()) / dref) >= 1
        out.append(dict(off1=np.mean(np.abs(o) >= 1), off05=np.mean(np.abs(o) >= 0.5), sd=np.std(o, ddof=1), s0=s0))
    x = pd.DataFrame(out)
    return f'off1 {x.off1.mean():.3f}  off05 {x.off05.mean():.3f}  SDmed {x.sd.median():.3f}  start>=1 {np.nanmean(x.s0.astype(float)):.3f} (n {len(x)})'


print('\n== (2) NT metrics by lag')
for c, lab in (('fd_mm', 'lag 0'), ('fd1', 'lag 1'), ('fd2', 'lag 2'), ('fd3', 'lag 3')):
    print(f'  {lab}: ' + nt_metrics(c))
print('  lag 2, skip-spanning frames dropped: ' + nt_metrics('fd2', True))
# fd_img column (af_field lag-2) agreement with own fd2
m = f[f.fd2.notna() & f.fd_img.notna()]
print(f'  own fd2 vs af_field fd_img: identical in {np.mean(np.isclose(m.fd2, m.fd_img)):.3f} of {len(m)} frames')
print('\n== (3) EXIF focal / f-number by lens (kept frames)')
print(f.groupby('ext14')[['fl', 'fnum']].agg(['min', 'median', 'max']).to_string())
ph = pd.read_csv(V + 'val_phases.csv')
ph = ph[(ph.cls == 'NT') & ph.dof_mm.notna()]
H = ph.fl**2 / (ph.N * 0.03)
s = ph.ref_m * 1000
ex = 2 * H * s**2 / (H**2 - s**2)
r = ex / ph.dof_mm
print(
    f'  exact/approx DOF at NT refs: median {r.median():.3f}, max {r.max():.3f}, share > 1.1: {np.mean(r > 1.1):.3f}; '
    f'bursts with s/H > 0.3: {int((s / H > 0.3).sum())}'
)
print('  off1 of NT bursts with exact/approx > 1.1:', ph[r > 1.1].off1.round(3).tolist())
