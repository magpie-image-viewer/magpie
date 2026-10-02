"""Primary + sensitivity stall-rate tests, batch 14. usage: python3 primary14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, itertools, math, collections, numpy as np, sys

sys.path.insert(0, f'{PATHS.SCRATCH}/val13')
from fisher import fisher_exact

SP = f'{PATHS.SCRATCH}/opus14'
O = pickle.load(open(f'{SP}/stall_batch14.pkl', 'rb'))
rng = np.random.default_rng(14)


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def newcombe(k1, n1, k2, n2):  # CI for p2 - p1
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    p1, p2 = k1 / n1, k2 / n2
    d = p2 - p1
    return d - math.sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2), d + math.sqrt((u2 - p2) ** 2 + (p1 - l1) ** 2)


def analyse(var, D, verbose=True):
    y = np.array([bool(o.get(var, False)) for o in D])
    ad = np.array([o['ad'] for o in D])
    a, b = y[ad == -2], y[ad == 2]
    k1, n1, k2, n2 = a.sum(), len(a), b.sum(), len(b)
    p = fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]
    rd = k2 / n2 - k1 / n1
    nl, nu = newcombe(k1, n1, k2, n2)
    bs = [rng.choice(b, n2).mean() - rng.choice(a, n1).mean() for _ in range(5000)]
    # exact block permutation: blocks labelled by A/D; statistic = rate(+2) - rate(-2) over takeoffs
    gb = collections.defaultdict(list)
    for o, yy in zip(D, y):
        gb[o['gblock']].append((o['ad'], yy))
    blocks = sorted(gb)
    bad = {g: gb[g][0][0] for g in blocks}
    bs_y = {g: [v for _, v in gb[g]] for g in blocks}
    plus = [g for g in blocks if bad[g] == 2]

    def stat(P):
        yp = sum(sum(bs_y[g]) for g in P)
        np_ = sum(len(bs_y[g]) for g in P)
        ym = sum(sum(bs_y[g]) for g in blocks if g not in P)
        nm = sum(len(bs_y[g]) for g in blocks if g not in P)
        return yp / np_ - ym / nm

    obs = stat(set(plus))
    allp = [stat(set(c)) for c in itertools.combinations(blocks, len(plus))]
    p_blk = np.mean([abs(s) >= abs(obs) - 1e-12 for s in allp])
    # session-stratified block permutation
    sess = collections.defaultdict(list)
    for g in blocks:
        sess[[o['sess'] for o in D if o['gblock'] == g][0]].append(g)
    combs = [list(itertools.combinations(sess[s], sum(bad[g] == 2 for g in sess[s]))) for s in sorted(sess)]
    allp2 = [stat(set(sum(map(list, cc), []))) for cc in itertools.product(*combs)]
    p_blk_s = np.mean([abs(s) >= abs(obs) - 1e-12 for s in allp2])

    # takeoff-level permutation within strata (pathRep; path pair = (sess, pair); time tercile)
    def strat_perm(keyf, nperm=20000):
        strata = collections.defaultdict(list)
        for i, o in enumerate(D):
            strata[keyf(o)].append(i)
        idx = [np.array(v) for v in strata.values()]

        def st(lab):
            return y[lab == 2].mean() - y[lab == -2].mean()

        o_ = st(ad)
        cnt = 0
        for _ in range(nperm):
            lab = ad.copy()
            for ii in idx:
                lab[ii] = rng.permutation(lab[ii])
            cnt += abs(st(lab)) >= abs(o_) - 1e-12
        return cnt / nperm

    p_path = strat_perm(lambda o: o['pathrep'])
    p_pair = strat_perm(lambda o: (o['sess'], o['pair']))
    ter = np.quantile([o['tmin'] for o in D], [1 / 3, 2 / 3])
    p_time = strat_perm(lambda o: int(np.searchsorted(ter, o['tmin'])))
    # Mantel-Haenszel risk difference by pathRep (strata with both arms)
    num = den = 0
    for pr in set(o['pathrep'] for o in D):
        S = [(o['ad'], bool(o.get(var, False))) for o in D if o['pathrep'] == pr]
        m1 = [v for a_, v in S if a_ == -2]
        m2 = [v for a_, v in S if a_ == 2]
        if m1 and m2:
            w = len(m1) * len(m2) / (len(m1) + len(m2))
            num += w * (np.mean(m2) - np.mean(m1))
            den += w
    rd_mh = num / den
    # paired by pathRep: per-path difference, sign-flip test, bootstrap over paths
    dif = []
    for pr in sorted(set(o['pathrep'] for o in D)):
        m1 = [bool(o.get(var, False)) for o in D if o['pathrep'] == pr and o['ad'] == -2]
        m2 = [bool(o.get(var, False)) for o in D if o['pathrep'] == pr and o['ad'] == 2]
        if m1 and m2:
            dif.append(np.mean(m2) - np.mean(m1))
    dif = np.array(dif)
    flips = [np.mean(dif * rng.choice([-1, 1], len(dif))) for _ in range(20000)]
    p_sf = np.mean(np.abs(flips) >= abs(dif.mean()) - 1e-12)
    bsp = [rng.choice(dif, len(dif)).mean() for _ in range(5000)]
    r = dict(var=var, k1=k1, n1=n1, k2=k2, n2=n2, rd=rd, p=p)
    if verbose:
        w1 = wilson(k1, n1)
        w2 = wilson(k2, n2)
        print(
            f"{var:9s} -2: {k1}/{n1} = {k1 / n1:5.1%} [{w1[0]:.1%}, {w1[1]:.1%}]   +2: {k2}/{n2} = {k2 / n2:5.1%} [{w2[0]:.1%}, {w2[1]:.1%}]"
        )
        print(
            f"          RD(+2 - -2) = {rd * 100:+.1f} pts, Newcombe [{nl * 100:+.1f}, {nu * 100:+.1f}], bootstrap [{np.percentile(bs, 2.5) * 100:+.1f}, {np.percentile(bs, 97.5) * 100:+.1f}]; MH-by-path RD {rd_mh * 100:+.1f}"
        )
        print(
            f"          Fisher p = {p:.3f}; block perm (exact, {len(allp)}) p = {p_blk:.3f}; session-strat block perm ({len(allp2)}) p = {p_blk_s:.3f}"
        )
        print(
            f"          takeoff perm within pathRep p = {p_path:.3f}; within path pair p = {p_pair:.3f}; within time tercile p = {p_time:.3f}"
        )
        print(
            f"          paired by path ({len(dif)} paths): mean diff {dif.mean() * 100:+.1f} pts [{np.percentile(bsp, 2.5) * 100:+.1f}, {np.percentile(bsp, 97.5) * 100:+.1f}], sign-flip p = {p_sf:.3f}"
        )
    return r


D = [o for o in O if not o['qc_bad'] and o['nfly'] >= 8]
print('takeoffs analysed', len(D), collections.Counter(o['ad'] for o in D))
for v in ['P', 'S_floor', 'S_upper', 'S_len3', 'S_60', 'S_ahead', 'S_either', 'S_an13']:
    analyse(v, D)
print('\n-- S_qc: include takeoff 11 --')
analyse('P', [o for o in O if o['nfly'] >= 8])
print('\n-- by session / time half --')
for nm, sub in (
    ('session 1', [o for o in D if o['sess'] == 0]),
    ('session 2', [o for o in D if o['sess'] == 1]),
    ('first half (t<11.1 min)', [o for o in D if o['tmin'] < 11.1]),
    ('second half', [o for o in D if o['tmin'] >= 11.1]),
):
    y = collections.Counter((o['ad'], bool(o['P'])) for o in sub)
    k1, n1, k2, n2 = y[(-2, True)], y[(-2, True)] + y[(-2, False)], y[(2, True)], y[(2, True)] + y[(2, False)]
    print(f"  {nm:24s} -2 {k1}/{n1}  +2 {k2}/{n2}  Fisher p = {fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]:.3f}")
print('\n-- per block (time order) P stalls / takeoffs --')
for g in sorted(set(o['gblock'] for o in D)):
    L = [o for o in D if o['gblock'] == g]
    print(
        f"  block {g:2d} sess {L[0]['sess']} pair {L[0]['pair']} AD {L[0]['ad']:+d}  {sum(o['P'] for o in L)}/{len(L)}  S_floor {sum(o['S_floor'] for o in L)}  S_upper {sum(o['S_upper'] for o in L)}"
    )
# MDE: 80% power, two-sided alpha .05, n=45/44, by normal approx for base rate p0
from math import sqrt

n1 = sum(o['ad'] == -2 for o in D)
n2 = sum(o['ad'] == 2 for o in D)
print(f'\nMDE (80 pct power, alpha .05, n={n1}/{n2}), simulated Fisher:')
for p0 in (0.05, 0.1, 0.2, 0.3):
    for p1 in np.arange(p0 + 0.05, 0.95, 0.025):
        pw = np.mean(
            [
                fisher_exact([[a := rng.binomial(n1, p0), n1 - a], [c := rng.binomial(n2, p1), n2 - c]])[1] < 0.05
                for _ in range(600)
            ]
        )
        if pw >= 0.8:
            print(f"  base {p0:.2f}: detect {p1:.3f} (+{(p1 - p0) * 100:.0f} pts), power {pw:.2f}")
            break
