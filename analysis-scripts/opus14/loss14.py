"""First-loss lead: first loss with >=1 / >=2 / >=3 consecutive off stills (overlap < 0.25), 'never lost' share,
how the box leaves (frozen vs trailing), per arm; paired over matched pairs. usage: python3 loss14.py"""

import pickle, collections
from lib14 import *

D = {o['tk']: o for o in pickle.load(open(f'{SP}/sec14.pkl', 'rb'))}
T, I = get()
rng = np.random.default_rng(145)
R = []
for x in I:
    if x['tk'] not in D:
        continue
    o = D[x['tk']]
    fly, t = prep(T[x['key']], 'drop')
    ov = np.nan_to_num(A(fly, 'af_overlap'))
    fz = np.array([r['af_frozen'] == '1' for r in fly])
    off = ov < 0.25
    for k in (1, 2, 3):
        fl = 4000.0
        for i in range(len(off) - k + 1):
            if off[i : i + k].all():
                fl = t[i] * 1000
                break
        o[f'fl{k}'] = fl
    o['never'] = float(not off.any())
    i0 = np.argmax(off) if off.any() else None
    o['how'] = 'never' if i0 is None else ('frozen' if fz[i0] or (i0 + 1 < len(fz) and fz[i0 + 1]) else 'unfrozen')
    o['tend'] = t[-1] * 1000
    R.append(o)
for k in ('fl1', 'fl2', 'fl3', 'never'):
    a = np.array([o[k] for o in R if o['ad'] == -2])
    b = np.array([o[k] for o in R if o['ad'] == 2])
    bs = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(4000)]
    print(
        f"{k:6s} -2 {a.mean():7.1f}  +2 {b.mean():7.1f}  diff {b.mean() - a.mean():+7.1f} [{np.percentile(bs, 2.5):+.1f}, {np.percentile(bs, 97.5):+.1f}]  median -2 {np.median(a):.0f} +2 {np.median(b):.0f}"
    )
print('how the box first left:', {a: collections.Counter(o['how'] for o in R if o['ad'] == a) for a in (-2, 2)})
print('flight length (ms) median:', {a: np.median([o['tend'] for o in R if o['ad'] == a]) for a in (-2, 2)})
by = collections.defaultdict(list)
for o in R:
    by[(o['sess'], o['pair'], o['pathrep'])].append(o)
for k in ('fl1', 'fl2', 'fl3', 'never'):
    d = []
    for L in by.values():
        a = [o for o in L if o['ad'] == -2]
        b = [o for o in L if o['ad'] == 2]
        if len(a) == 1 and len(b) == 1:
            d.append(b[0][k] - a[0][k])
    d = np.array(d)
    sf = np.mean([abs(np.mean(d * rng.choice([-1, 1], len(d)))) >= abs(d.mean()) - 1e-12 for _ in range(10000)])
    print(f"paired {k:6s} n {len(d)} diff {d.mean():+7.1f}  sign-flip p {sf:.3f}")
