"""batch13 per-type breakdown of lag metrics; stills-level lag vs depth speed curve; leave-one-block-out.
usage: python3 a13c.py"""

import pickle, numpy as np
from lib import *

X, S = pickle.load(open('xs13.pkl', 'rb'))
X = [d for d in X if d['b'] == 'batch13']
print('### per type x A/D (means per takeoff): n | dlag_v2 | dlag_v3 | tau_h | tau_b | abserr | if15 | on')
for sc in (11, 12, 13, 14, 15):
    for ad in (-2, 0, 2):
        L = [d for d in X if d['sc'] == sc and d['ad'] == ad]
        f = lambda k: np.nanmean([d.get(k, np.nan) for d in L])
        print(
            f'  {TYPES[sc]:8s} {ad:+d} n={len(L):2d}  {f("dlag_v2"):+6.1f} {f("dlag_v3"):+6.1f} {f("tau_h"):6.1f} {f("tau_b"):6.1f} {f("abserr"):5.1f} {f("if15"):.2f} {f("on"):.2f}'
        )
# leave-one-block-out for dlag_v2, tau_h, abserr (+2 minus -2, type-stratified)
x13 = sorted(X, key=lambda d: d['time0'])
blk = 0
prev = None
for d in x13:
    k = (d['ad'], d['fnum'])
    if prev is not None and k != prev:
        blk += 1
    d['blk'] = blk
    prev = k
print('\n### leave-one-block-out, +2 minus -2 (type-stratified point estimate)')
for k in ('dlag_v2', 'tau_h', 'tau_b', 'abserr', 'if15'):
    out = []
    for b in sorted({d['blk'] for d in x13}):
        L = [d for d in x13 if d['blk'] != b]
        e = strat_diff([d for d in L if d['ad'] == -2], [d for d in L if d['ad'] == 2], k, lambda d: d['sc'], n=10)[0]
        out.append(e)
    print(f'  {k:8s} ' + ' '.join(f'{v:+6.2f}' for v in out))
