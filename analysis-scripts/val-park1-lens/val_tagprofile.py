"""Raw tag 0x4058 profile at the burst start (NT perch phases): share of frames whose RAW tag (lag 0) is >= 1 DOF from
the median raw tag of frames j >= 6 of the same burst, by j; split by whether the burst has a skipped interval between
frames 0 and 1 (gap 0.045-0.075 s). Also the frame-interval profile by j.
Usage: python3 val_tagprofile.py > val_tagprofile.txt"""
import warnings; warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V
f = pd.read_pickle(V + 'val_frames.pkl')
rows = []
for B, d in f[f.cls == 'NT'].groupby('B'):
    d = d.sort_values('j')
    seg0 = d.seg.iloc[0]; d = d[d.seg == seg0]          # first gap-free segment only
    late = d[d.j >= 6]
    if len(late) < 4:
        continue
    ref = late.fd_mm.median(); dref = 2 * d.fnum.median() * 0.03 * ref ** 2 / d.fl.median() ** 2
    sk = bool(d[d.j == 1].skip.any())
    for _, r in d[d.j <= 10].iterrows():
        rows.append(dict(B=B, j=r.j, off=abs(r.fd_mm - ref) / dref >= 1, o=(r.fd_mm - ref) / dref, skip01=sk,
                         dt=r.dtB))
X = pd.DataFrame(rows)
print('bursts', X.B.nunique(), ' with skip between frames 0 and 1:', X.groupby('B').skip01.first().sum())
print('\nraw-tag share >= 1 DOF from the late (j>=6) raw median, by j:')
print(X.groupby(['skip01', 'j']).off.mean().unstack().round(3).to_string())
print('\nmedian |o| raw tag by j:')
print(X.groupby(['skip01', 'j']).o.apply(lambda v: np.median(np.abs(v))).unstack().round(2).to_string())
print('\nframe interval (s) by j, all kept frames:')
print(f[f.j <= 6].groupby('j').dtB.apply(lambda v: v.round(2).value_counts().head(3).to_dict()).to_string())
# is the j=1 skip related to the burst's time since the previous burst (re-press) or to pre-capture?
b = f.groupby('B').agg(t=('ts', 'min'), n=('j', 'size'), sk=('skip', lambda s: bool(s.iloc[1]) if len(s) > 1 else False), cls=('cls', 'first'))
b['gap_prev'] = b.t - (f.groupby('B').ts.max().shift())
print('\nbursts with j=1 skip by set:', b.groupby('cls').sk.agg(['sum', 'size']).to_dict())
print('median gap to previous burst (s): skip', b[b.sk].gap_prev.median(), ' no skip', b[~b.sk].gap_prev.median())
