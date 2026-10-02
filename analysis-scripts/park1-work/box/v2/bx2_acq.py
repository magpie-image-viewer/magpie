"""Guide check (a): Spot vs Flexible Zone 1 acquisition (WAT on), with dark birds; re-acquisition after no-subject gaps.

usage: python3 bx2_acq.py > acq2.txt     (reads box/frames_box2.pkl, box/bursts_box.csv; jay WAT-off bursts excluded)
1. Frame 0 (pre-capture start, ~0.5 s before the full press; the half-press and the first acquisition came earlier and
   are not recorded): single subject box yes/no, by area x tone; one-sided 95 % upper bound of the failure rate
   (exact binomial; 0 failures -> 1 - 0.05^(1/n)).
2. Every no-subject stretch (multi/none frames) inside a gap-free segment: length in frames, whether a subject box
   returns within the segment; by area and tone; unit = stretch, with the burst count.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

BOX = f'{PATHS.RAWS}/park1-work/box/'
f = pd.read_pickle(BOX + 'frames_box2.pkl')
f = f[~f.jay_watoff].sort_values(['B', 'j'])
b = pd.read_csv(BOX + 'bursts_box.csv', index_col=0)
b = b[~b.jay_watoff.astype(bool)]
tone2 = lambda t: (
    'dark' if t == 'dark' else 'light' if t == 'light' else 'bw/jay' if t in ('bw', 'jay') else 'unlabelled'
)
b['tone2'] = b.tone.map(tone2)
b['area2'] = np.where(b.area.str.startswith('Spot'), 'Spot', 'FZ1')
b['box0'] = b.bs0.isin(['head', 'body'])


def ub(k, n, a=0.05):
    """one-sided upper bound of a binomial rate (Clopper-Pearson) by bisection"""
    from math import comb

    lo, hi = k / n, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        cdf = sum(comb(n, i) * m**i * (1 - m) ** (n - i) for i in range(k + 1))
        lo, hi = (m, hi) if cdf > a else (lo, m)
    return hi


print('== 1. subject box at frame 0, bursts (WAT on, >= 10 frames and short)')
for (a, t), g in b.groupby(['area2', 'tone2']):
    k = int((~g.box0).sum())
    n = len(g)
    print(
        '  %-4s %-10s bursts %3d runs %2d  no box at frame 0: %d  (95%% upper bound %.0f%%)  median distance %.0f m'
        % (a, t, n, g.run.nunique(), k, 100 * ub(k, n), g.fd_m.median())
    )
for a in ['Spot', 'FZ1']:
    g = b[b.area2 == a]
    k = int((~g.box0).sum())
    print(
        '  %-4s all        bursts %3d  no box at frame 0: %d  (upper bound %.0f%%)'
        % (a, len(g), k, 100 * ub(k, len(g)))
    )

print('\n== 2. no-subject stretches inside segments')
f['ns'] = ~f.single
f['brk'] = (f.ns != f.groupby('seg').ns.shift()) | (f.seg != f.seg.shift())
f['sid'] = f.brk.cumsum()
st = (
    f[f.ns]
    .groupby('sid')
    .agg(
        B=('B', 'first'),
        seg=('seg', 'first'),
        j0=('j', 'min'),
        n=('j', 'size'),
        phase=('phase', 'first'),
        bset=('bset', 'first'),
    )
)
last_j = f.groupby('seg').j.max()
first_j = f.groupby('seg').j.min()
st['ends_box'] = st.j0 + st.n - 1 < st.seg.map(last_j)
st['at_start'] = st.j0 == st.seg.map(first_j)
st = st.join(b[['area2', 'tone2', 'run']], on='B')
print(
    'stretches %d in %d bursts; returning to a subject box within the segment %d; starting at segment start %d'
    % (len(st), st.B.nunique(), st.ends_box.sum(), st.at_start.sum())
)
g = st[st.ends_box]
print(
    g.groupby(['area2', 'tone2'])
    .agg(
        stretches=('n', 'size'),
        bursts=('B', 'nunique'),
        runs=('run', 'nunique'),
        median_frames=('n', 'median'),
        mean_frames=('n', 'mean'),
        max_frames=('n', 'max'),
    )
    .round(2)
    .to_string()
)
print('  length distribution (frames) of stretches that end in a box:', g.n.value_counts().sort_index().to_dict())
print('  by phase:', g.groupby('phase').n.agg(['size', 'median', 'mean']).round(2).to_dict('index'))
# within-run Spot vs FZ1 on stretch length (runs holding both, stretch = unit, mean per run-area)
m = g.groupby(['run', 'area2']).n.mean().unstack()
m = m.dropna()
print(
    '  runs holding stretches in both areas: %d; within-run mean length Spot - FZ1: %s'
    % (len(m), ', '.join('%.1f' % v for v in (m.Spot - m.FZ1)) if len(m) else '-')
)
