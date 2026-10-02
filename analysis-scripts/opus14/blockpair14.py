"""Cluster-level checks: exact sign-flip over the 7 matched block pairs (per-block-pair mean of paired differences);
block overdispersion of stall counts; continuous paired metrics with stall takeoffs removed.
usage: python3 blockpair14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, collections, itertools, numpy as np

SP = f'{PATHS.SCRATCH}/opus14'
D = pickle.load(open(f'{SP}/sec14.pkl', 'rb'))
rng = np.random.default_rng(144)
by = collections.defaultdict(list)
for o in D:
    by[(o['sess'], o['pair'], o['pathrep'])].append(o)
pairs = []
for k, L in by.items():
    a = [o for o in L if o['ad'] == -2]
    b = [o for o in L if o['ad'] == 2]
    if len(a) == 1 and len(b) == 1:
        pairs.append((k[:2], a[0], b[0]))
cls = sorted(set(c for c, _, _ in pairs))


def exact_signflip(vals):
    vals = np.array(vals)
    obs = abs(vals.mean())
    alls = [abs(np.mean(vals * np.array(s))) for s in itertools.product([-1, 1], repeat=len(vals))]
    return np.mean([a >= obs - 1e-12 for a in alls])


MET = [
    ('P', 100),
    ('S_floor', 100),
    ('al_allx', 1),
    ('al2x', 1),
    ('al_dec', 1),
    ('p90', 1),
    ('absx', 1),
    ('tau_x', 1),
    ('first_loss', 1),
    ('ifx', 100),
]
print(
    'block-pair level (7 clusters): per-cluster mean paired diff (+2 - -2), exact sign-flip p (min possible 2/128 = 0.016)'
)
for k, sc in MET:
    cm = []
    for c in cls:
        d = [
            float(b[k]) * sc - float(a[k]) * sc
            for cc, a, b in pairs
            if cc == c and np.isfinite(float(a.get(k, np.nan))) and np.isfinite(float(b.get(k, np.nan)))
        ]
        cm.append(np.mean(d))
    print(f"  {k:12s} clusters {np.round(cm, 1)}  mean {np.mean(cm):+.1f}  exact p = {exact_signflip(cm):.3f}")
# overdispersion of stall counts across blocks, within arm
print('\nblock stall counts (P) by arm and a dispersion test (simulated binomial, arm-specific rate):')
for a in (-2, 2):
    G = collections.defaultdict(list)
    for o in D:
        if o['ad'] == a:
            G[o['gblock']].append(o['P'])
    cnt = np.array([sum(v) for v in G.values()])
    n = np.array([len(v) for v in G.values()])
    p = cnt.sum() / n.sum()
    chi = np.sum((cnt - n * p) ** 2 / (n * p * (1 - p)))
    sim = [np.sum((c - n * p) ** 2 / (n * p * (1 - p))) for c in (rng.binomial(n, p) for _ in range(20000))]
    print(
        f"  AD {a:+d}: counts {cnt.tolist()} (n {n.tolist()}), dispersion chi2 {chi:.1f} on {len(n) - 1} df, sim p = {np.mean(np.array(sim) >= chi):.3f}"
    )
# continuous metrics without stall takeoffs (pairs where neither takeoff is a stall, P and S_floor)
print('\nmatched pairs with neither takeoff a stall (P or S_floor): paired diff, sign-flip p over pairs')
for excl in ('P', 'S_floor'):
    pp = [(c, a, b) for c, a, b in pairs if not a[excl] and not b[excl]]
    for k, sc in MET[2:]:
        d = np.array([float(b[k]) * sc - float(a[k]) * sc for c, a, b in pp])
        d = d[np.isfinite(d)]
        bs = [rng.choice(d, len(d)).mean() for _ in range(4000)]
        sf = np.mean([abs(np.mean(d * rng.choice([-1, 1], len(d)))) >= abs(d.mean()) - 1e-12 for _ in range(10000)])
        print(
            f"  excl {excl:7s} n {len(d):2d} {k:12s} {d.mean():+7.1f} [{np.percentile(bs, 2.5):+7.1f}, {np.percentile(bs, 97.5):+7.1f}]  p = {sf:.3f}"
        )
# unpaired, all takeoffs, stall takeoffs excluded
print('\nall takeoffs, stall (P) takeoffs excluded, unpaired: mean -2, +2, diff [boot]')
for k, sc in MET[2:]:
    a = np.array([float(o[k]) * sc for o in D if o['ad'] == -2 and not o['P']])
    b = np.array([float(o[k]) * sc for o in D if o['ad'] == 2 and not o['P']])
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    bs = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(4000)]
    print(
        f"  {k:12s} {a.mean():7.1f} {b.mean():7.1f} {b.mean() - a.mean():+7.1f} [{np.percentile(bs, 2.5):+7.1f}, {np.percentile(bs, 97.5):+7.1f}]  n {len(a)}/{len(b)}"
    )
