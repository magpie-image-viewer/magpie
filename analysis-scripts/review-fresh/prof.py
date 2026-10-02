import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np
from rev import load

R = f'{PATHS.REPO}/'
E = pd.read_pickle('rev14b.pkl')
df = load('batch14')
st = [l.split() for l in open(R + 'analysis-scripts/opus14/list14.txt') if l.startswith('R52_')]
onset = {s[14].split('-')[0] for s in st if len(s) >= 15 and s[4] == '1'}
fl = df[(df.t_ms >= 0) & (df.bird_in == 1)]
g2 = dict(tuple(fl.groupby('takeoff')))
# stall onset time relative to nearest preceding near turn
rows = []
for tk, g in g2.items():
    hit = g[g.file.isin(onset)]
    if hit.empty:
        continue
    t0 = hit.t_ms.iloc[0]
    ev = E[(E.takeoff == tk)]
    prev = ev[ev.t_turn <= t0 + 50].sort_values('t_turn')
    rows.append(
        dict(
            tk=tk,
            AD=g.AFAccelDecelTracking.iloc[0],
            onset=t0,
            dt_near=(t0 - prev[prev.kind == 'near'].t_turn.max()) if (prev.kind == 'near').any() else np.nan,
            dt_far=(t0 - prev[prev.kind == 'far'].t_turn.max()) if (prev.kind == 'far').any() else np.nan,
        )
    )
S = pd.DataFrame(rows)
print(S.round(0).to_string(index=False))
# profile around near turns: lens - box and box - head, along new travel direction (+ = ahead)
bins = np.arange(-100, 501, 50)
acc = {(-2, 'fb'): [], (-2, 'bh'): [], (2, 'fb'): [], (2, 'bh'): []}
for _, e in E[E.kind == 'near'].iterrows():
    g = g2[e.takeoff]
    g = g[np.r_[True, np.diff(g.t_ms.values) > 0]]
    dt = g.t_ms.values - e.t_turn
    on = (g.af_overlap >= 0.25) & (g.af_frozen != 1) & (g.focus_state == 'ok')
    fb = (g.z_focus_mm - g.z_box_mm).values
    bh = (g.z_box_mm - g.z_head_mm).values
    for k, arr in (('fb', fb), ('bh', bh)):
        acc[(e.AD, k)].append(pd.DataFrame(dict(dt=dt[on], x=arr[on])))
print('\nmedian along-new-travel offsets around near-side turns (mm; + = ahead). fb = lens - box, bh = box - head')
print('bin      ' + ' '.join(f'{b:>6d}' for b in bins[:-1]))
for key, lst in acc.items():
    d = pd.concat(lst)
    d['b'] = pd.cut(d.dt, bins, labels=bins[:-1])
    m = d.groupby('b', observed=False).x.median()
    print(f'AD{key[0]:+d} {key[1]}  ' + ' '.join(f'{v:6.0f}' for v in m.values))
