"""TS -2 vs TS +2 (A/D +2): confound checks on the pre-declared box endpoint, and where the box goes when lost.

usage: python3 bx2_ts.py > ts2.txt      (reads box/fate_takeoffs.csv, box/eye/labels_S3.csv + key_S3.csv, box/phase_metrics.csv)
Sample = bx_ts.py Part A: takeoff = yes, af_on_bird_pre = yes, t0 >= 1, not B1 (the session's first takeoff; the
second, B2, has t0 = 0), >= 5 rated frames t0..t0+14, TS -2 / A/D +2 or TS +2 / A/D +2.
Adds: per-run table; leave-one-run-out jackknife; permutation stratified by extender / by takeoff type x extender;
without run 4 (the only TS +2 1.4x run); eye class at first loss (S3 labels) by TS; the perched dense-clutter
flicker contrast of bx_ts.py Part C broken down by run.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, itertools, numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/box')
from bx_stats import run_perm, mean_of, diff_boot

BOX = f'{PATHS.RAWS}/park1-work/box/'
A, Bl = 'TS-2 AD+2', 'TS+2 AD+2'
RNG = np.random.default_rng(31)
tk = pd.read_csv(BOX + 'fate_takeoffs.csv', index_col=0)
l3 = pd.read_csv(BOX + 'eye/labels_S3.csv').merge(pd.read_csv(BOX + 'eye/key_S3.csv')[['pid', 'B']], on='pid')
tk = tk.join(l3.set_index('B')[['at_loss', 'at_plus3']])
tk['cls'] = np.where(tk.fate == 'followed', 'followed', np.where(tk.fate == 'multi', 'no_box', tk.at_loss))
d = tk[tk.set.isin([A, Bl]) & (tk.index != 1) & (tk.n_rated >= 5)].copy()
d['g'] = d.set == Bl
print('sample: %d takeoffs (TS-2 %d, TS+2 %d)' % (len(d), (~d.g).sum(), d.g.sum()))


def perm(x, g, strata=None, n=20000):
    obs = x[g].mean() - x[~g].mean()
    st = [np.arange(len(x))] if strata is None else [np.flatnonzero(strata == s) for s in np.unique(strata)]
    c = 0
    m = 0
    for _ in range(n):
        G = g.copy()
        for s in st:
            G[s] = RNG.permutation(G[s])
        if G.all() or (~G).all():
            continue
        m += 1
        c += abs(x[G].mean() - x[~G].mean()) >= abs(obs) - 1e-12
    return obs, (c + 1) / (m + 1)


print('\n== per-run table (sample takeoffs)')
r = d.groupby('run').agg(
    set=('set', 'first'),
    n=('share_on', 'size'),
    share_on=('share_on', 'mean'),
    fly=('ttype', lambda v: (v == 'fly').mean()),
    ext=('ext', lambda v: '/'.join(sorted(set(v)))),
    area=('area', lambda v: '/'.join(sorted(set(a[:4] for a in v)))),
    fd_m=('fd_m', 'median'),
    dense=('clutter', lambda v: (v == 'dense').mean()),
    species=('species', lambda v: ', '.join('%s %d' % kv for kv in v.value_counts().items())),
)
print(r.round(2).to_string())

x, g = d.share_on.values, d.g.values
o, p = perm(x, g)
print(
    '\n== share of t0..t0+14 frames with the box on the bird: TS+2 - TS-2 = %+.3f, takeoff permutation p %.3f (pre-declared test)'
    % (o, p)
)
for nm, strata in [
    ('extender', d.ext.values),
    ('type x extender', (d.ttype + d.ext).values),
    ('time block', d.block.astype(str).values),
]:
    o2, p2 = perm(x, g, strata)
    print('   stratified by %-16s p %.3f' % (nm, p2))
# stratum-weighted difference by extender (only strata with both arms)
parts = []
for e, q in d.groupby('ext'):
    if q.g.any() and (~q.g).any():
        parts.append((len(q), q[q.g].share_on.mean() - q[~q.g].share_on.mean(), e, q.g.sum(), (~q.g).sum()))
print(
    '   within-extender differences: '
    + '; '.join('%s %+.3f (n %d vs %d)' % (e, dd, n2, n1) for _, dd, e, n2, n1 in parts)
)
print('\n== leave-one-run-out: TS+2 - TS-2 with each run dropped')
for run in sorted(d.run.unique()):
    q = d[d.run != run]
    print(
        '   drop run %2d (%s, %d takeoffs): %+.3f'
        % (run, d[d.run == run].set.iloc[0], (d.run == run).sum(), q[q.g].share_on.mean() - q[~q.g].share_on.mean())
    )
q = d[d.run != 4]
o4, p4 = perm(q.share_on.values, q.g.values)
o4r, p4r, n4 = run_perm(q, 'set', mean_of('share_on'), A, Bl)
db = diff_boot(q[~q.g].assign(one=1), q[q.g].assign(one=1), mean_of('share_on'), cl='one', n=4000)
print(
    '   without run 4: n %d vs %d, diff %+.3f [%+.3f, %+.3f] (takeoff bootstrap), takeoff perm p %.3f, run-level exact p %.3f (%d splits)'
    % ((~q.g).sum(), q.g.sum(), o4, db[1], db[2], p4, p4r, n4)
)
# run-level MDE: SD of run means, 7 vs 4 runs
rm = r.share_on
sd_a, sd_b = rm[r.set == A].std(), rm[r.set == Bl].std()
se = np.sqrt(sd_a**2 / (r.set == A).sum() + sd_b**2 / (r.set == Bl).sum())
print(
    '   run means: TS-2 %.2f (SD %.2f, %d runs), TS+2 %.2f (SD %.2f, %d runs); run-level MDE (2.8 SE) = %.2f'
    % (rm[r.set == A].mean(), sd_a, (r.set == A).sum(), rm[r.set == Bl].mean(), sd_b, (r.set == Bl).sum(), 2.8 * se)
)

print('\n== where the box went at first loss (eye class S3 + metadata), by TS: takeoffs')
ct = pd.crosstab(d.set, d.cls, margins=True)
print(ct.to_string())
print(pd.crosstab(d.set, d.cls, normalize='index').round(2).to_string())
for c in ['perch', 'near_clutter', 'followed', 'trail']:
    y = (d.cls == c).astype(float).values
    o, p = perm(y, g)
    orr, prr, nn = run_perm(d.assign(y=y), 'set', mean_of('y'), A, Bl)
    q = d[d.run != 4]
    yq = (q.cls == c).astype(float).values
    o5, p5 = perm(yq, q.g.values)
    print(
        '   %-12s TS-2 %.2f TS+2 %.2f diff %+.2f takeoff perm p %.3f | run-level p %.3f | without run 4 diff %+.2f p %.3f'
        % (c, y[~g].mean(), y[g].mean(), o, p, prr, o5, p5)
    )
print('   (clutter-destination = near_clutter + background at first loss)')
y = d.cls.isin(['near_clutter', 'background']).astype(float).values
o, p = perm(y, g)
print('   clutter/background: TS-2 %.2f TS+2 %.2f diff %+.2f p %.3f' % (y[~g].mean(), y[g].mean(), o, p))

print('\n== bx_ts Part C, perched dense clutter: head<->body flips per s by burst/run')
ph = pd.read_csv(BOX + 'phase_metrics.csv')
ph = ph[
    (((ph.bset == 'no_takeoff') & (ph.phase == 'all')) | ((ph.bset == 'takeoff') & (ph.phase == 'pre')))
    & ph.set.isin([A, Bl])
]
dn = ph[ph.clutter == 'dense']
print(
    dn.groupby(['set', 'run'])
    .agg(
        bursts=('B', 'size'),
        flips=('flips', 'sum'),
        t_ss=('t_ss', 'sum'),
        head=('p_head', 'mean'),
        ext=('ext', lambda v: '/'.join(sorted(set(v)))),
        species=('species', lambda v: ', '.join(sorted(set(v)))),
    )
    .assign(rate=lambda z: z.flips / z.t_ss)
    .round(2)
    .to_string()
)

print('\n== distance-matched (6-25 m) and light-bird subsets, with and without run 4')
for nm, q in [
    ('6-25 m', d[(d.fd_m >= 6) & (d.fd_m <= 25)]),
    ('light birds', d[d.tone == 'light']),
    ('clutter some/dense', d[d.clutter.isin(['some', 'dense'])]),
]:
    for tag, qq in [('with run 4', q), ('without run 4', q[q.run != 4])]:
        if qq.g.sum() < 2:
            print('   %-18s %-14s TS+2 n=%d: too few' % (nm, tag, qq.g.sum()))
            continue
        o, p = perm(qq.share_on.values, qq.g.values)
        try:
            _, pr, nn = run_perm(qq, 'set', mean_of('share_on'), A, Bl)
        except Exception:
            pr, nn = np.nan, 0
        print(
            '   %-18s %-14s n %d vs %d  diff %+.3f  takeoff perm p %.3f  run-level p %.3f (%d splits)'
            % (nm, tag, (~qq.g).sum(), qq.g.sum(), o, p, pr, nn)
        )

print('\n== by time block (runs 1-4 / 5-10 / 11-14 / 15-19)')
for bl, q in d.groupby('block'):
    print(
        '   block %d: TS-2 %.2f (n %d, runs %s)  TS+2 %.2f (n %d, runs %s)'
        % (
            bl,
            q[~q.g].share_on.mean(),
            (~q.g).sum(),
            [int(v) for v in sorted(q[~q.g].run.unique())],
            q[q.g].share_on.mean() if q.g.any() else np.nan,
            q.g.sum(),
            [int(v) for v in sorted(q[q.g].run.unique())],
        )
    )
