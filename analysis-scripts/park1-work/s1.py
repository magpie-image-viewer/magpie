import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np, sys

R = f'{PATHS.REPO}/'
df = pd.read_csv(R + 'cr3/batch14/bird_frames.csv')
df = df[(df.status == 'ok') & (df.code_fmt == 5)].copy()
df['ts'] = pd.to_datetime(df.time.str.slice(0, 22), format='%Y:%m:%d %H:%M:%S.%f')
df = df.sort_values('ts')
# stall files from list14
st = [l.split() for l in open(R + 'analysis-scripts/opus14/list14.txt') if l.startswith('R52_')]
rows = []
stallfiles = set()
for s in st:
    if len(s) >= 15 and s[4] == '1':
        a, b = s[14].split('-')
        stallfiles |= set(f'R52_{i:04d}.CR3' for i in range(int(a[4:8]), int(b[4:8]) + 1))
df['stall'] = df.file.isin(stallfiles)
fl = df[(df.t_ms >= 0) & (df.bird_in == 1)].copy()
fl['boxon'] = (fl.af_overlap >= 0.25) & (fl.af_frozen != 1) & (fl.af_mode == 'single')
fl['box_m_head'] = fl.z_box_mm - fl.z_head_mm
fl['foc_m_box'] = fl.z_focus_mm - fl.z_box_mm
g = fl[fl.boxon & (fl.focus_state == 'ok')]
for name, sub in [('stall stills', g[g.stall]), ('other box-on', g[~g.stall])]:
    print(name, len(sub))
    for c in [
        'focus_err_mm',
        'box_m_head',
        'foc_m_box',
        'af_box_rel',
        'af_overlap',
        'af_eye_dist',
        'af_lag_ms',
        'z_head_mm',
    ]:
        q = sub[c].quantile([0.1, 0.25, 0.5, 0.75, 0.9]).round(1).tolist()
        print(f'  {c:14s} {q}')
    print('  head box share (box_rel<0.8):', round((sub.af_box_rel < 0.8).mean(), 2))
print()
print(
    g[g.stall][
        [
            'file',
            'AFAccelDecelTracking',
            't_ms',
            'z_head_mm',
            'z_box_mm',
            'z_focus_mm',
            'focus_err_mm',
            'af_box_rel',
            'af_overlap',
            'af_eye_dist',
            'fd_lo',
            'fd_hi',
        ]
    ]
    .head(60)
    .to_string()
)
