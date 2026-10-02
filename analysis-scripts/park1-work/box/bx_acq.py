"""First acquisition: subject box at burst start, and AF area (Spot vs Flexible Zone 1) x tone (FIELD-PARK1-BOX.md §2.5).

usage: python3 bx_acq.py > acq.txt
Pre-capture: the first frame of a burst is ~0.5 s before the full press; the half-press came earlier, so frame 0
shows whether the camera already had a subject then. Also every segment start after an in-burst gap > 70 ms
(release and re-press).
Measures per burst: box0 = single subject box at frame 0; first_box_j; multi_start = any multi/none frame in frames 0-4;
p_multi_perched = share multi/none over perched frames (no-takeoff bursts: all; takeoff bursts: pre-t0).
Unit = burst; CIs = run-cluster bootstrap; contrast Spot - FZ1 by burst permutation stratified by run (and tone),
so only runs holding both areas inform it.
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, mean_of, fmt, strat_perm

f = pd.read_pickle(OUT + 'frames_box2.pkl')
b = pd.read_csv(OUT + 'bursts_box.csv', index_col=0)
b = b[~b.jay_watoff.astype(bool)]
f = f[~f.jay_watoff]
b['box0'] = (b.bs0.isin(['head', 'body'])).astype(float)
b['head0'] = (b.bs0 == 'head').astype(float)
ms = f[f.j <= 4].groupby('B').single.apply(lambda v: float((~v).any()))
b['multi_start'] = ms.reindex(b.index)
perched = f[(f.phase == 'all') | (f.phase == 'pre')]
b['p_multi_perched'] = perched.groupby('B').single.apply(lambda v: 1 - v.mean()).reindex(b.index)
b['never_box'] = b.first_box_j.isna().astype(float)
b['tone2'] = np.where(
    b.tone.isin(['dark']),
    'dark',
    np.where(b.tone.isin(['light']), 'light', np.where(b.tone.isin(['bw', 'jay']), 'bw/jay', 'other/none')),
)
b['area2'] = np.where(b.area.str.startswith('Spot'), 'Spot', 'FZ1')

print('== box at burst start, all bursts (WAT on; >=10 and short)')
print(
    'bursts %d; frame 0 single box %.1f%%; head box %.1f%%; never any box %d; first box j: %s'
    % (
        len(b),
        100 * b.box0.mean(),
        100 * b.head0.mean(),
        int(b.never_box.sum()),
        b.first_box_j.value_counts().sort_index().to_dict(),
    )
)
nb = b[b.box0 == 0]
print('bursts without a box at frame 0:')
print(nb[['bset', 'first', 'n', 'bs0', 'first_box_j', 'area', 'tone', 'species', 'clutter', 'fd_m', 'set']].to_string())

print('\n== segment starts after an in-burst gap (re-press): single box in the first frame of the segment')
fs = f.sort_values(['B', 'j'])
segstart = fs[fs.pair == False]
segstart = segstart[segstart.j > 0]
print(
    'segments %d; single box at segment start %.1f%%; head %.1f%%'
    % (len(segstart), 100 * segstart.single.mean(), 100 * (segstart.bs == 'head').mean())
)

print('\n== by AF area x tone (bursts); multi_start = any no-subject frame in frames 0-4; p_multi over perched frames')
g = b.groupby(['area2', 'tone2']).agg(
    bursts=('n', 'size'),
    runs=('run', 'nunique'),
    box0=('box0', 'mean'),
    multi_start=('multi_start', 'mean'),
    p_multi_perched=('p_multi_perched', 'mean'),
    first_box_j=('first_box_j', 'mean'),
    fd_m=('fd_m', 'median'),
)
print(g.round(3).to_string())
print('\n== Spot - FZ1 (burst permutation within run; within run x tone), CI from run-cluster bootstrap per group')
for m in ['box0', 'multi_start', 'p_multi_perched']:
    d = b.dropna(subset=[m])
    st = lambda x, m=m: x[m].mean()
    o1, p1 = strat_perm(d, 'area2', st, 'FZ1', 'Spot', ['run'])
    o2, p2 = strat_perm(d, 'area2', st, 'FZ1', 'Spot', ['run', 'tone2'])
    both = d.groupby('run').area2.nunique()
    dd = d[d.run.isin(both[both > 1].index)]
    # within-run mean difference, bootstrap over runs
    diffs = [
        dd[(dd.run == r) & (dd.area2 == 'Spot')][m].mean() - dd[(dd.run == r) & (dd.area2 == 'FZ1')][m].mean()
        for r in sorted(dd.run.unique())
    ]
    diffs = np.array(diffs)
    bs = [np.random.default_rng(k).choice(diffs, len(diffs)).mean() for k in range(2000)]
    print(
        '  %-16s pooled Spot %.3f FZ1 %.3f | within-run diff %+.3f [%+.3f, %+.3f] over %d runs | perm p (run) %.3f, (run x tone) %.3f'
        % (
            m,
            d[d.area2 == 'Spot'][m].mean(),
            d[d.area2 == 'FZ1'][m].mean(),
            diffs.mean(),
            np.percentile(bs, 2.5),
            np.percentile(bs, 97.5),
            len(diffs),
            p1,
            p2,
        )
    )
    for tn in ['dark', 'light']:
        x = d[d.tone2 == tn]
        if x.area2.nunique() == 2:
            o, p = strat_perm(x, 'area2', st, 'FZ1', 'Spot', ['run'])
            print(
                '      %-6s Spot %.3f (n=%d) FZ1 %.3f (n=%d) diff %+.3f perm-within-run p %.3f'
                % (
                    tn,
                    x[x.area2 == 'Spot'][m].mean(),
                    (x.area2 == 'Spot').sum(),
                    x[x.area2 == 'FZ1'][m].mean(),
                    (x.area2 == 'FZ1').sum(),
                    o,
                    p,
                )
            )

print('\n== frames 0-4 of the burst: multi share by area x tone (pooled frames)')
q = f[f.j <= 4].copy()
q['area2'] = np.where(q.AFAreaMode.str.startswith('Spot'), 'Spot', 'FZ1')
q['tone2'] = q.B.map(b.tone2)
print(q.groupby(['area2', 'tone2']).single.apply(lambda v: 1 - v.mean()).unstack().round(3))
print('\n== dark vs light, perched multi share (all areas): per-burst means')
for tn in ['dark', 'light', 'bw/jay']:
    x = b[b.tone2 == tn].dropna(subset=['p_multi_perched'])
    print(
        '  %-7s %s (n=%d bursts, %d runs)' % (tn, fmt(boot(x, mean_of('p_multi_perched')), 3), len(x), x.run.nunique())
    )
