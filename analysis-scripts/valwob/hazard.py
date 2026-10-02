"""Hazard of an episode onset in the next 1-3 flight stills, by the current still's focus state at the AF box (all usable
box-on bird-sim2 flight stills not inside an episode). If an in-focus screen (moire present) triggered wobble, the hazard
would be highest in focus."""

import sys

sys.path.insert(0, '.')
from vlib import *

E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
F = FL[FL.batch.isin(SIM2)].copy()
F['defb'] = ((F.zf - F.z_box_mm) / (F.dof_mm / 2)).abs()
F['soon'] = False
on0 = {}
for r in E[E.batch.isin(SIM2)].itertuples():
    on0.setdefault(r.tk, []).append(r.a)
rows = []
for tk, h in F.groupby('tk'):
    a = on0.get(tk, [])
    j = h.j.values
    soon = np.array([any(1 <= x - jj <= 3 for x in a) for jj in j])
    rows.append(pd.Series(soon, index=h.index))
F['soon'] = pd.concat(rows)
q = F[F.use & (F.ep == '')].copy()
q['db'] = pd.cut(q.defb, [0, 0.5, 1, 2, 4, 1000], right=False)
t = q.groupby('db', observed=True).agg(n=('soon', 'size'), hazard=('soon', 'mean'))
print(t.round(4).to_string())
inf = q[q.defb <= 1]
out = q[q.defb > 1]
r0, lo, hi = boot_tk(q.assign(i=q.defb <= 1), lambda d: d[d.i].soon.mean() / d[~d.i].soon.mean(), n=500)
print(f'hazard ratio in focus / out of focus: {r0:.2f} [{lo:.2f}, {hi:.2f}] (takeoff bootstrap)')
