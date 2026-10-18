# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os

# shares (no labels), N grades (HUMAN), owner's level words on stack 9641-9670 (HUMAN), AF-box runtime readings
import sys, json, math
import numpy as np, pandas as pd

S = _os.environ['MAGPIE_SCRATCH'] + '/eagle-roi/ana/'
BETA, DPIX = 0.12, 0.9


def load(n):
    o = pd.read_csv(S + f'{n}_us.csv')
    o['e'] = o.u1s - np.log2(np.hypot(DPIX, o.airy)) - BETA * o.ln
    o['S'] = 100 * 2.0 ** -np.maximum(0, o.e)
    return o


M = pd.concat([load('park1'), load('park30sep')])
V = load('val')
N = load('N') if False else None
N = pd.read_csv(S + 'N_us.csv')
N['e'] = N.u1s - np.log2(np.hypot(DPIX, N.airy)) - BETA * N.ln
N['S'] = 100 * 2.0 ** -np.maximum(0, N.e)
ST = load('stack')
W = {'R52_9655.CR3': 0, 'R52_9656.CR3': 0, 'R52_9654.CR3': 1, 'R52_9657.CR3': 2, 'R52_9653.CR3': 3, 'R52_9658.CR3': 3}
print(
    'S percentiles main shoots 50/80/95/99:',
    np.percentile(M.S, [50, 80, 95, 99]).round(1),
    ' share S=100:',
    round(100 * (M.S >= 99.999).mean(), 1),
)
print('S at the owner-worded frames:', {k: round(float(ST[ST.file == k].S.iloc[0]), 1) for k in W})
for bands in ((74, 45, 28), (75, 45, 28), (70, 45, 28), (74, 45, 25), (80, 45, 28)):
    lv = lambda s: np.select([s >= bands[0], s >= bands[1], s >= bands[2]], [0, 1, 2], 3)
    sh = np.bincount(lv(M.S.values), minlength=4) / len(M) * 100
    bb = pd.Series(lv(M.S.values)).groupby((M['burst'].astype(str) + M['dir'].astype(str)).values).min()
    nl = {
        g: (np.bincount(lv(N[N.grade == g].S.values), minlength=4) / (N.grade == g).sum() * 100)
        .round(0)
        .astype(int)
        .tolist()
        for g in ('sharp', 'slight')
    }
    ys = (N.grade == 'sharp').values
    ps = lv(N.S.values) == 0
    ba = 0.5 * (ps[ys].mean() + (~ps[~ys]).mean())
    words = sum(int(lv(np.array([float(ST[ST.file == k].S.iloc[0])]))[0] == v) for k, v in W.items())
    print(
        f'bands {bands}: main shares {sh.round(1)} bursts w/ Sharp {100 * (bb == 0).mean():.0f}% | N sharp->{nl["sharp"]} slight->{nl["slight"]} BA(sharp) {ba:.3f} | owner words exact {words}/6'
    )
