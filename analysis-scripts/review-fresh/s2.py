import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np

R = f'{PATHS.REPO}/'
df = pd.read_csv(R + 'cr3/batch14/bird_frames.csv', low_memory=False)
df = df[(df.status == 'ok') & (df.code_fmt == 5)].copy()
df['ts'] = pd.to_datetime(df.time.str.slice(0, 22), format='%Y:%m:%d %H:%M:%S.%f')
df = df.sort_values('ts')
st = [l.split() for l in open(R + 'analysis-scripts/opus14/list14.txt') if l.startswith('R52_')]
onsets = [s[14].split('-')[0] for s in st if len(s) >= 15 and s[4] == '1']
fl = df[(df.t_ms >= 0) & (df.bird_in == 1)].copy()
fl['head'] = (fl.af_box_rel < 0.8).astype(int)
fl['on'] = ((fl.af_overlap >= 0.25) & (fl.af_frozen != 1) & (fl.af_mode == 'single')).astype(int)
for tk, g in fl.groupby('takeoff'):
    g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
    hit = [o for o in onsets if (g.file == o).any()]
    if not hit:
        continue
    t = g.t_ms.values / 1000
    z = g.z_head_mm.values.astype(float)
    v = np.full(len(g), np.nan)
    v[2:-2] = (z[4:] - z[:-4]) / (t[4:] - t[:-4])
    g = g.assign(v=v, bmh=g.z_box_mm - g.z_head_mm, fmb=g.z_focus_mm - g.z_box_mm, fd=(g.fd_lo + g.fd_hi) / 2 * 1000)
    i0 = list(g.file).index(hit[0])
    w = g.iloc[max(0, i0 - 5) : i0 + 5]
    print(f'== AD {g.AFAccelDecelTracking.iloc[0]:+d} onset {hit[0]}')
    print(
        w[
            [
                'file',
                't_ms',
                'head',
                'on',
                'af_box_rel',
                'z_head_mm',
                'z_box_mm',
                'z_focus_mm',
                'fd',
                'bmh',
                'fmb',
                'focus_err_mm',
                'v',
            ]
        ]
        .round(0)
        .to_string(index=False)
    )
