"""Detection and box metrics per set / phase, with run-cluster bootstrap CIs (FIELD-PARK1-BOX.md §2).

usage: python3 bx_detect.py > detect.txt
Unit = burst-phase (a burst's frames in that phase); CIs = two-stage bootstrap (runs, then bursts in run).
Shares are means over bursts (each burst weighs 1); rates (flips, jumps, losses per s) are pooled: sum events /
sum pair-time of the group, so short phases don't dominate.
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, diff_boot, mean_of, pooled, fmt

ph = pd.read_csv(OUT + 'phase_metrics.csv')
ph['pair_t'] = ph.t_ss
ph['loss_t'] = ph.n / 30.0  # approx pair time for losses (all frames)
GROUPS = [
    ('no_takeoff', 'all'),
    ('takeoff', 'pre'),
    ('takeoff', 'post'),
    ('takeoff', 'late'),
    ('unclear', 'all'),
    ('short', 'all'),
    ('jay_watoff', 'all'),
]


def row(d, name):
    r = dict(group=name, bursts=len(d), runs=d.run.nunique(), frames=int(d.n.sum()))
    r['single'] = fmt(boot(d, mean_of('p_single')), pct=True)
    r['multi'] = fmt(boot(d, mean_of('p_multi')), pct=True)
    dh = d[d.n_single > 0]
    r['head_of_single'] = fmt(boot(dh, mean_of('p_head')), pct=True)
    dp = d[d.t_ss > 0]
    r['flips_per_s'] = fmt(boot(dp, pooled('flips', 't_ss')), 1)
    r['jumps_per_s'] = fmt(boot(dp, pooled('jumps', 't_ss')), 2)
    r['losses_per_s'] = fmt(boot(d, pooled('losses', 'loss_t')), 2)
    r['same_box'] = fmt(boot(dp, mean_of('p_same')), pct=True)
    r['frozen'] = fmt(boot(dh, mean_of('p_frozen')), pct=True)
    r['t_pair_s'] = round(d.t_ss.sum(), 1)
    return r


rows = []
for s, p in GROUPS:
    d = ph[(ph.bset == s) & (ph.phase == p)]
    if len(d):
        rows.append(row(d, s + ':' + p))
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
print('== detection / box metrics per set and phase (95% CI, run-cluster bootstrap)')
print(pd.DataFrame(rows).set_index('group').to_string())

# without in-air-at-start takeoffs (t0 = 0) and restricted to af_on_bird_pre = yes (the takeoff-fate sample)
d = ph[(ph.bset == 'takeoff') & (ph.pre_on == 'yes')]
rows = [row(d[d.phase == p], 'takeoff(pre_on=yes):' + p) for p in ['pre', 'post', 'late']]
print('\n== takeoff bursts with af_on_bird_pre = yes')
print(pd.DataFrame(rows).set_index('group').to_string())

# within-burst paired contrast pre vs post (same bird, same scene)
print(
    '\n== within takeoff burst: post - pre (paired over bursts with both phases; run-cluster bootstrap of the mean difference)'
)
t = ph[ph.bset == 'takeoff']
w = t.pivot_table(
    index='B', columns='phase', values=['p_single', 'p_head', 'flips', 't_ss', 'jumps', 'p_multi', 'p_frozen']
)
w = w.dropna(subset=[('p_single', 'pre'), ('p_single', 'post')])
w.columns = ['%s_%s' % c for c in w.columns]
w = w.join(t.groupby('B').run.first())
for m in ['p_single', 'p_multi', 'p_head', 'p_frozen']:
    x = w.assign(dd=w[m + '_post'] - w[m + '_pre']).dropna(subset=['dd'])
    print(
        '  %-9s pre %.3f post %.3f  diff %s  (n=%d bursts, %d runs)'
        % (m, x[m + '_pre'].mean(), x[m + '_post'].mean(), fmt(boot(x, mean_of('dd')), 3), len(x), x.run.nunique())
    )
x = w[(w.t_ss_pre > 0) & (w.t_ss_post > 0)]
for m in ['flips', 'jumps']:
    st = lambda d, m=m: d[m + '_post'].sum() / d.t_ss_post.sum() - d[m + '_pre'].sum() / d.t_ss_pre.sum()
    print(
        '  %s/s pooled: pre %.2f post %.2f diff %s (n=%d)'
        % (
            m,
            x[m + '_pre'].sum() / x.t_ss_pre.sum(),
            x[m + '_post'].sum() / x.t_ss_post.sum(),
            fmt(boot(x, st), 2),
            len(x),
        )
    )

# NT vs takeoff-pre, within runs that have both (mean over runs of the within-run difference)
print(
    '\n== no-takeoff vs takeoff-pre, within runs holding both (difference pre - NT, averaged over runs; bootstrap runs)'
)
a = ph[(ph.bset == 'no_takeoff')]
b = ph[(ph.bset == 'takeoff') & (ph.phase == 'pre')]
common = sorted(set(a.run) & set(b.run))
print('  runs with both:', common)
for m, st in [
    ('p_single', 'mean'),
    ('p_multi', 'mean'),
    ('p_head', 'mean'),
    ('flip', 'rate'),
    ('jump', 'rate'),
    ('p_frozen', 'mean'),
]:
    diffs = []
    for r in common:
        A, Bb = a[a.run == r], b[b.run == r]
        if st == 'mean':
            diffs.append(Bb[m].mean() - A[m].mean())
        else:
            ta, tb = A.t_ss.sum(), Bb.t_ss.sum()
            if ta > 0 and tb > 0:
                diffs.append(Bb[m + 's'].sum() / tb - A[m + 's'].sum() / ta)
    diffs = np.array([x for x in diffs if np.isfinite(x)])
    bs = [np.mean(np.random.default_rng(k).choice(diffs, len(diffs))) for k in range(2000)]
    print(
        '  %-9s %+.3f [%+.3f, %+.3f] over %d runs'
        % (m, diffs.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5), len(diffs))
    )

# by tone within set
print('\n== by tone (no-takeoff all / takeoff pre): single, head-of-single, flips/s, jumps/s')
for s, p in [('no_takeoff', 'all'), ('takeoff', 'pre'), ('takeoff', 'post')]:
    d = ph[(ph.bset == s) & (ph.phase == p)]
    for tn, g in d.groupby('tone'):
        if len(g) < 3:
            continue
        gp = g[g.t_ss > 0]
        print(
            '  %-10s %-5s %-6s n=%3d runs=%2d single %.2f multi %.3f head %.2f flips/s %.2f jumps/s %.2f frozen %.3f'
            % (
                s,
                p,
                tn,
                len(g),
                g.run.nunique(),
                g.p_single.mean(),
                g.p_multi.mean(),
                g.p_head.mean(),
                gp.flips.sum() / gp.t_ss.sum(),
                gp.jumps.sum() / gp.t_ss.sum(),
                g.p_frozen.mean(),
            )
        )
