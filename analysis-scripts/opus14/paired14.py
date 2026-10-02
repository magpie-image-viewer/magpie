"""True matched pairs: same session, adjacent blocks 2j/2j+1 with different A/D, same pathRep (same flight path).
Stall: McNemar exact on discordant pairs; continuous: paired mean diff (+2 - -2), bootstrap over pairs and over
block pairs (cluster), sign-flip p over pairs. Also: all-path paired estimate with sign-flip p (30 paths).
usage: python3 paired14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, collections, numpy as np, math

SP = f'{PATHS.SCRATCH}/opus14'
D = pickle.load(open(f'{SP}/sec14.pkl', 'rb'))
rng = np.random.default_rng(142)
pairs = []
by = collections.defaultdict(list)
for o in D:
    by[(o['sess'], o['pair'], o['pathrep'])].append(o)
for k, L in by.items():
    a = [o for o in L if o['ad'] == -2]
    b = [o for o in L if o['ad'] == 2]
    if len(a) == 1 and len(b) == 1:
        pairs.append((k, a[0], b[0]))
pairs.sort(key=lambda p: p[1]['order'])
bp = collections.Counter(p[0][:2] for p in pairs)
print('matched pairs', len(pairs), 'in block pairs', dict(bp))
# stall McNemar
for var in ('P', 'S_floor', 'S_len3', 'S_60', 'S_an13'):
    n10 = sum(1 for _, a, b in pairs if a[var] and not b[var])
    n01 = sum(1 for _, a, b in pairs if b[var] and not a[var])
    n11 = sum(1 for _, a, b in pairs if a[var] and b[var])
    n = n10 + n01
    p = min(1, 2 * sum(math.comb(n, i) for i in range(0, min(n10, n01) + 1)) / 2**n) if n else 1
    ka = sum(a[var] for _, a, _ in pairs)
    kb = sum(b[var] for _, _, b in pairs)
    d = np.array([float(b[var]) - float(a[var]) for _, a, b in pairs])
    cl = np.array([hash(k[:2]) for k, _, _ in pairs])
    bs = [rng.choice(d, len(d)).mean() for _ in range(5000)]
    cls = sorted(set(k[:2] for k, _, _ in pairs))
    cd = {c: d[[k[:2] == c for k, _, _ in pairs]] for c in cls}
    bsc = []
    for _ in range(5000):
        s = [cd[cls[i]] for i in rng.integers(0, len(cls), len(cls))]
        bsc.append(np.concatenate(s).mean())
    print(
        f"{var:8s} -2 {ka}/{len(pairs)}  +2 {kb}/{len(pairs)}  both {n11}  only -2 {n10}  only +2 {n01}  McNemar exact p = {p:.3f}   "
        f"RD {d.mean() * 100:+.1f} pts, boot pairs [{np.percentile(bs, 2.5) * 100:+.1f}, {np.percentile(bs, 97.5) * 100:+.1f}], cluster(block pair) [{np.percentile(bsc, 2.5) * 100:+.1f}, {np.percentile(bsc, 97.5) * 100:+.1f}]"
    )
MET = [
    ('on_share', 100),
    ('first_loss', 1),
    ('boxlag', 1),
    ('ifx', 100),
    ('absx', 1),
    ('al_allx', 1),
    ('al2x', 1),
    ('al4', 1),
    ('al_acc', 1),
    ('al_dec', 1),
    ('p90', 1),
    ('frac_behind40', 100),
    ('tau_x', 1),
    ('tau_fb', 1),
    ('tau_bh', 1),
    ('f_minus_b', 1),
    ('P_len', 1),
]
print(
    f"\n{'metric':16s} {'n':>3} {'diff':>7}  {'boot pairs':>18} {'cluster':>18}  signflip_p   (+2 - -2, matched pairs)"
)
for k, sc in MET:
    rows = [(kk[:2], float(b.get(k, np.nan)) * sc - float(a.get(k, np.nan)) * sc) for kk, a, b in pairs]
    rows = [(c, v) for c, v in rows if np.isfinite(v)]
    d = np.array([v for _, v in rows])
    cls = sorted(set(c for c, _ in rows))
    cd = {c: np.array([v for cc, v in rows if cc == c]) for c in cls}
    bs = [rng.choice(d, len(d)).mean() for _ in range(4000)]
    bsc = [np.concatenate([cd[cls[i]] for i in rng.integers(0, len(cls), len(cls))]).mean() for _ in range(4000)]
    sf = np.mean([abs(np.mean(d * rng.choice([-1, 1], len(d)))) >= abs(d.mean()) - 1e-12 for _ in range(10000)])
    print(
        f"{k:16s} {len(d):3d} {d.mean():+7.1f}  [{np.percentile(bs, 2.5):+7.1f},{np.percentile(bs, 97.5):+7.1f}] [{np.percentile(bsc, 2.5):+7.1f},{np.percentile(bsc, 97.5):+7.1f}]  {sf:.3f}"
    )
# all-30-path paired estimate with sign-flip
print('\nall 30 paths (per-path mean of +2 minus mean of -2, sessions mixed for paths 0-14):')
path = np.array([o['pathrep'] for o in D])
ad = np.array([o['ad'] for o in D])
for k, sc in MET:
    y = np.array([float(o.get(k, np.nan)) for o in D]) * sc
    dif = np.array(
        [np.nanmean(y[(path == p) & (ad == 2)]) - np.nanmean(y[(path == p) & (ad == -2)]) for p in range(30)]
    )
    dif = dif[np.isfinite(dif)]
    sf = np.mean([abs(np.mean(dif * rng.choice([-1, 1], len(dif)))) >= abs(dif.mean()) - 1e-12 for _ in range(10000)])
    print(f"  {k:16s} {dif.mean():+7.1f}  sign-flip p = {sf:.3f}")
