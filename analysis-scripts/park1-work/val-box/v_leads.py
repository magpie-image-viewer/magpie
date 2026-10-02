"""Validator: leads L-B3 (bird size -> square share), L-B4 (pre-t0 vs no-takeoff), L-B5 (body vs square lens), each
with the exact-square rule (|w-h| <= 1 px; Canon's head box) and af_field's 2 % rule."""

import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(17)
b, rf, m = V.load()
x = pd.read_pickle('keyed/v_frames.pkl')  # from v_detect.py (phase, pair, flip on exact rule)
x['sq2'] = x.box_kind == 'head'
x['seg'] = (x.groupby('B').ts.diff().fillna(0) > 0.07).groupby(x.B).cumsum()
x['fd2'] = x.groupby(['B', 'seg']).fd_mm.shift(-2)
x['dof2'] = 2 * x.fnum * 0.03 * x.fd2**2 / x.fl**2
fs = V.fate_sample(b)
per = x[x.hb & ((x.phase == 'NT') | ((x.phase == 'pre') & x.B.isin(fs.B)))].copy()
sp = pd.read_csv(V.REPO + 'analysis-scripts/park1/phaseA2/species.csv')[['B', 'species']]
pb = (
    per.groupby('B')
    .agg(
        sq_exact=('square', 'mean'),
        sq2=('sq2', 'mean'),
        n=('square', 'size'),
        fl=('fl', 'median'),
        fd=('fd_mm', 'median'),
        phase=('phase', 'first'),
        run=('run', 'first'),
    )
    .reset_index()
    .merge(sp, on='B')
)
pb['lsize'] = np.log(pb.fl / pb.fd)  # bird px within a species ~ focal length / distance
print(
    'perched bursts %d; bursts whose square share changes by > 0.1 between rules: %d'
    % (len(pb), (np.abs(pb.sq_exact - pb.sq2) > 0.1).sum())
)
print('\nL-B3 within species: r(log(fl/distance), square share) exact rule | 2 % rule')
pos_e = pos_2 = 0
k = 0
for s, g in pb.groupby('species'):
    if len(g) < 8:
        continue
    re_, r2 = np.corrcoef(g.lsize, g.sq_exact)[0, 1], np.corrcoef(g.lsize, g.sq2)[0, 1]
    pos_e += re_ > 0
    pos_2 += r2 > 0
    k += 1
    print('  %-26s n %3d  r %+.2f | %+.2f' % (s, len(g), re_, r2))
print('  positive: exact %d/%d, 2 %% rule %d/%d' % (pos_e, k, pos_2, k))
# L-B4: within runs holding both NT and pre bursts
q = pb[pb.run.isin(pb[pb.phase == 'pre'].run) & pb.run.isin(pb[pb.phase == 'NT'].run)]


def within(d, col):
    v = []
    for r, g in d.groupby('run'):
        a, c = g[g.phase == 'pre'][col], g[g.phase == 'NT'][col]
        if len(a) and len(c):
            v.append(a.mean() - c.mean())
    return np.mean(v), len(v)


print(
    '\nL-B4 pre-t0 minus no-takeoff square share, within runs: exact %+.3f (%d runs) | 2 %% rule %+.3f'
    % (*within(q, 'sq_exact'), within(q, 'sq2')[0])
)


# flicker per burst with both rules
def flips(d, col):
    d = d.sort_values(['B', 'j'])
    pk = d.groupby('B')[col].shift()
    pr = d.hb & (d.prev_hb == True) & (d.dt <= 0.045)
    ev = pr & (d[col] != pk)
    return pd.DataFrame({'B': d.B, 'ev': ev, 'T': np.where(pr, d.dt, 0)}).groupby('B').sum()


for col in ['square', 'sq2']:
    xx = x[(x.phase == 'NT') | ((x.phase == 'pre') & x.B.isin(fs.B))]
    fb = flips(xx, col).join(pb.set_index('B')[['phase', 'run']])
    fb = fb[fb.index.isin(q.B)]
    v = []
    for r, g in fb.groupby('run'):
        a, c = g[g.phase == 'pre'], g[g.phase == 'NT']
        if len(a) and len(c) and a['T'].sum() > 0 and c['T'].sum() > 0:
            v.append(a.ev.sum() / a['T'].sum() - c.ev.sum() / c['T'].sum())
    print(
        'L-B4 flicker pre-t0 minus no-takeoff within runs (%s rule): %+.2f /s (%d runs)'
        % ('exact' if col == 'square' else '2 %', np.mean(v), len(v))
    )
# L-B5: perched lens deviation, body vs square, reference = burst median fd2 over small exact squares
for col, lab in [('square', 'exact'), ('sq2', '2 %')]:
    p = x[x.hb & x.fd2.notna() & ((x.phase == 'NT') | ((x.phase == 'pre') & x.B.isin(fs.B)))].copy()
    ref = p[p[col] & (p.bsz <= 350)].groupby('B').fd2.median().rename('ref')
    p = p.merge(ref, on='B')
    p['dofr'] = 2 * p.fnum * 0.03 * p.ref**2 / p.fl**2
    p['gt1'] = (np.abs(p.fd2 - p.ref) / p.dofr > 1).astype(float)
    p['k'] = np.where(p[col], 'sq', 'body')
    pp = p.groupby(['B', 'k']).gt1.mean().unstack().dropna()
    pp = pp.join(pb.set_index('B').run)
    d = pp.body - pp.sq
    runs = pp.run.unique()
    bs = []
    for _ in range(3000):
        rs = rng.choice(runs, len(runs))
        bs.append(pd.concat([d[pp.run == r] for r in rs]).mean())
    print(
        'L-B5 (%s rule): bursts with both %d: body %.3f vs square %.3f, diff %+.3f %s'
        % (lab, len(pp), pp.body.mean(), pp.sq.mean(), d.mean(), np.percentile(bs, [2.5, 97.5]).round(3))
    )
