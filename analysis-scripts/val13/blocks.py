import pickle, numpy as np, itertools
from stats import sdiff, cluster_diff

X, EV = pickle.load(open('x13_drop_0.pkl', 'rb'))
X.sort(key=lambda x: x['time0'])
# blocks = runs of same (A/D,fnum) in time order
blk = 0
prev = None
for x in X:
    key = (x['ad'], x['fnum'])
    if prev is not None and key != prev:
        blk += 1
    x['blk'] = blk
    prev = key
bm = {(x['b'], x['tk']): x['blk'] for x in X}
for e in EV:
    e['blk'] = bm[(e['b'], e['tk'])]
print(
    'blocks',
    [
        (
            b,
            X[[x['blk'] for x in X].index(b)]['ad'],
            X[[x['blk'] for x in X].index(b)]['fnum'],
            sum(x['blk'] == b for x in X),
        )
        for b in range(blk + 1)
    ],
)
keys = ['if_on', 'abserr', 'al2', 'al_all', 'tau']
print('\n-- f/1.4 only, +2 minus -2 (type-strat)')
F = [x for x in X if x['fnum'] == 1.4]
for k in keys:
    e, ci, ci90, _ = sdiff([x for x in F if x['ad'] == -2], [x for x in F if x['ad'] == 2], k)
    s = 100 if k == 'if_on' else 1
    print(f'{k:7s} {e * s:+6.2f} 95%[{ci[0] * s:+.2f},{ci[1] * s:+.2f}] 90%[{ci90[0] * s:+.2f},{ci90[1] * s:+.2f}]')
print('\n-- f/1.6 block vs rest of -2 (raw means)')
for k in keys + ['zh', 'dof']:
    a = [x.get(k, np.nan) for x in X if x['fnum'] == 1.6]
    b = [x.get(k, np.nan) for x in X if x['fnum'] == 1.4 and x['ad'] == -2]
    print(
        k,
        np.round(np.nanmean(a), 2),
        np.round(np.nanmean(b), 2),
        [x['sc'] for x in X if x['fnum'] == 1.6] if k == 'if_on' else '',
    )
# block-level permutation: 8 blocks of -2/+2 (block 0 f/1.6 included), block means after removing type means
print('\n-- block-level permutation (type-adjusted residuals averaged per block, -2/+2 blocks)')
for k in keys:
    V = [x for x in X if np.isfinite(x.get(k, np.nan)) and x['ad'] != 0]
    tm = {s: np.mean([x[k] for x in V if x['sc'] == s]) for s in {x['sc'] for x in V}}
    B = {}
    for x in V:
        B.setdefault(x['blk'], []).append(x[k] - tm[x['sc']])
    bl = sorted(B)
    lab = {b: [x['ad'] for x in V if x['blk'] == b][0] for b in bl}
    mv = {b: np.mean(B[b]) for b in bl}
    obs = np.mean([mv[b] for b in bl if lab[b] == 2]) - np.mean([mv[b] for b in bl if lab[b] == -2])
    n2 = sum(lab[b] == 2 for b in bl)
    cnt = tot = 0
    for comb in itertools.combinations(bl, n2):
        d = np.mean([mv[b] for b in comb]) - np.mean([mv[b] for b in bl if b not in comb])
        tot += 1
        cnt += abs(d) >= abs(obs) - 1e-9
    s = 100 if k == 'if_on' else 1
    print(
        f'{k:7s} blocks {len(bl)} obs {obs * s:+.2f}  perm p {cnt / tot:.3f} ({tot} perms)  block means',
        {b: round(mv[b] * s, 1) for b in bl},
    )
