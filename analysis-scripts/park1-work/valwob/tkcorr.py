"""Claim 4 per-takeoff exposure test: is 'moire exposure' (which scales with how often the box is in focus) confounded with
wobble? Within-batch Spearman of per-takeoff in-focus share (box on) vs episode rate, bird-sim2."""

import sys

sys.path.insert(0, '.')
from vlib import *

E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
F = FL[FL.batch.isin(SIM2)].copy()
F['defb'] = (F.zf - F.z_box_mm) / (F.dof_mm / 2)
T = (
    F[F.use]
    .groupby('tk')
    .agg(batch=('batch', 'first'), n=('use', 'size'), inf=('defb', lambda x: (x.abs() <= 1).mean()))
)
T['ep'] = E.groupby('tk').size().reindex(T.index).fillna(0) / (F.groupby('tk').on.sum().reindex(T.index) / 30)
T = T[T.n >= 15]
rs = [spearman(g.inf, g.ep) for b, g in T.groupby('batch')]
print(
    'per-takeoff in-focus share (box on) vs episodes per box-on s, within-batch Spearman:',
    np.round(rs, 2),
    'n',
    T.groupby('batch').size().to_dict(),
)
# excluding the episode stills themselves from the in-focus share
epset = set()
for r in E.itertuples():
    g = FL[FL.tk == r.tk]
    for f in g.file.values[max(0, r.a - 1) : r.c + 2]:
        epset.add((r.batch, f))
F2 = F[F.use & ~pd.Series([(b, f) in epset for b, f in zip(F.batch, F.file)], index=F.index)]
T['inf_noep'] = F2.groupby('tk').defb.apply(lambda x: (x.abs() <= 1).mean()).reindex(T.index)
rs2 = [spearman(g.inf_noep, g.ep) for b, g in T.groupby('batch')]
print('same, in-focus share computed without the episode stills (+-1):', np.round(rs2, 2))
