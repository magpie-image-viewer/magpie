"""H3 extra: box state and lens motion by tone, all frames of candidate bursts (+ the 2 WAT-off jay bursts).
Per tone: share of frames with a single subject box / head box / multi ('lost', no subject), and the lens motion
(|d fd2| / DOF per step, median and share of steps >= 0.5 DOF) in steps where the box is single-head, single-body or
lost. Per burst means, pooled by tone (bursts weighted equally). Usage: python3 h3_lost.py"""

import numpy as np, pandas as pd
from load import load, P

f = load(keep=(190, 191))
f = f[f.nB >= 10].copy()
sp = pd.read_csv(P + 'h3/species.csv')
f = f.merge(sp[['B', 'tone', 'species']], on='B')
f.loc[f.af_boxes.astype(str) == '0,0,0,0', 'box_kind'] = 'lost'
g = f.groupby('seg')
f['step'] = g.fd2.diff().abs() / f.dof2
f['prevkind'] = g.box_kind.shift()
st = f[f.step.notna() & (f.box_kind == f.prevkind)]
out = []
for t, d in f.groupby('tone'):
    s = st[st.tone == t]
    r = dict(
        tone=t,
        bursts=d.B.nunique(),
        frames=len(d),
        single=(d.box_kind != 'lost').mean(),
        head=(d.box_kind == 'head').mean(),
        lost=(d.box_kind == 'lost').mean(),
        frozen=d.frozen.mean(),
    )
    for k in ('head', 'body', 'lost'):
        x = s[s.box_kind == k].step
        r[f'{k}_steps'] = len(x)
        r[f'{k}_med'] = x.median()
        r[f'{k}_ge05'] = (x >= 0.5).mean() if len(x) else np.nan
    out.append(r)
print(pd.DataFrame(out).round(3).to_string(index=False))
