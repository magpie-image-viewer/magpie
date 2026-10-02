"""Big lens-lag takeoffs (box on bird, lens far behind) per batch x A/D x type. usage: python3 a13e.py"""

import numpy as np, collections
from lib import *

rows = load(['batch10', 'batch11', 'batch12', 'batch13'])
tk = group(rows)
X = [takeoff_metrics(s)[0] for s in tk.values()]
X = [x for x in X if x.get('n', 0) >= 8]
big = lambda x: (x.get('dlag_v2', np.nan) < -15) or (x.get('tau_h', np.nan) > 50)
print(
    'batch   AD  type     n_takeoffs  n_big  (big = mean err along travel at 200-400 mm/s < -15 mm or fitted lag > 50 ms, box on bird)'
)
for b in ('batch10', 'batch11', 'batch12', 'batch13'):
    for ad in (-2, 0, 2):
        L = [x for x in X if x['b'] == b and x['ad'] == ad]
        if not L:
            continue
        per = collections.Counter(x['sc'] for x in L if big(x))
        tot = collections.Counter(x['sc'] for x in L)
        print(
            f'{b} {ad:+d}  all {len(L):3d} big {sum(per.values()):2d}   dart {per[14]}/{tot[14]}  '
            + ' '.join(f'{TYPES[s]} {per[s]}/{tot[s]}' for s in (11, 12, 13, 15))
        )
print()
for x in X:
    if big(x):
        print(
            f"  {x['b']} AD{x['ad']:+d} {TYPES[x['sc']]:8s} {x['file0']} dlag_v2 {x.get('dlag_v2', np.nan):+.1f} tau_h {x.get('tau_h', np.nan):.0f} on {x['on']:.2f} abserr {x['abserr']:.1f} zhead {x['zhead']:.0f}"
        )
