"""Far/near excess of F1: mm threshold (10 mm) vs a DOF-scaled threshold (0.36 DOF, = 10 mm at the bird-sim2 median DOF 28 mm).
Episode starts per 1000 usable stills by the head's depth tercile within batch (bird-sim2)."""

import sys

sys.path.insert(0, '.')
from vlib import *

FL = pd.read_pickle('fl.pkl')
F = FL[FL.batch.isin(SIM2)].copy()
F['zt'] = F.groupby('batch').z_head_mm.transform(lambda x: pd.qcut(x, 3, labels=['near', 'mid', 'far']))


def starts(scale):
    out = []
    for tk, h in F.groupby('tk'):
        z = h.z.values
        thr = (0.36 * h.dof_mm.values) if scale else np.full(len(h), 10.0)
        d = np.diff(z)
        cnt = 0
        st = None
        for k in range(len(d)):
            ok = np.isfinite(d[k]) and abs(d[k]) >= thr[k]
            if ok and cnt > 0 and np.sign(d[k]) != np.sign(d[k - 1]):
                cnt += 1
            else:
                if cnt >= 3:
                    out.append(h.index[st])
                cnt, st = (1, k) if ok else (0, None)
        if cnt >= 3:
            out.append(h.index[st])
    return out


for nm, sc in (('10 mm', False), ('0.36 DOF', True)):
    s = F.loc[starts(sc)]
    rate = (s.groupby('zt', observed=True).size() / F[F.use].groupby('zt', observed=True).size() * 1000).round(1)
    print(
        f'{nm:9}: F1 starts {len(s)}; per 1000 usable stills by head-depth tercile {rate.to_dict()}; far/near {rate["far"] / rate["near"]:.2f}'
    )
print('median DOF by tercile (mm):', F.groupby('zt', observed=True).dof_mm.median().round(1).to_dict())
