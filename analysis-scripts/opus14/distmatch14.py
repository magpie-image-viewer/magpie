"""Primary stall rate restricted to matched distances; z_head gap inside matched pairs. usage: python3 distmatch14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, numpy as np, sys, collections

sys.path.insert(0, f'{PATHS.SCRATCH}/val13')
from fisher import fisher_exact

D = pickle.load(open(f'{PATHS.SCRATCH}/opus14/sec14.pkl', 'rb'))
for lo, hi in ((850, 940), (865, 925)):
    L = [o for o in D if lo <= o['zh'] <= hi]
    k1 = sum(o['P'] for o in L if o['ad'] == -2)
    n1 = sum(o['ad'] == -2 for o in L)
    k2 = sum(o['P'] for o in L if o['ad'] == 2)
    n2 = sum(o['ad'] == 2 for o in L)
    print(
        f"z_head {lo}-{hi}: -2 {k1}/{n1}  +2 {k2}/{n2}  RD {(k2 / n2 - k1 / n1) * 100:+.1f}  Fisher p {fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]:.3f}  median zh -2 {np.median([o['zh'] for o in L if o['ad'] == -2]):.0f} +2 {np.median([o['zh'] for o in L if o['ad'] == 2]):.0f}"
    )
by = collections.defaultdict(list)
for o in D:
    by[(o['sess'], o['pair'], o['pathrep'])].append(o)
gap = [
    b[0]['zh'] - a[0]['zh']
    for L in by.values()
    for a, b in [([o for o in L if o['ad'] == -2], [o for o in L if o['ad'] == 2])]
    if len(a) == 1 and len(b) == 1
]
print(
    f"matched pairs: z_head(+2) - z_head(-2) median {np.median(gap):+.0f} mm, IQR {np.percentile(gap, 25):+.0f} to {np.percentile(gap, 75):+.0f}, n {len(gap)}"
)
