"""Setting balance over time and actual vs ABBA-prompted block settings. usage: python3 balance14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, numpy as np

SP = f'{PATHS.SCRATCH}/opus14'
D = pickle.load(open(f'{SP}/sec14.pkl', 'rb'))
for a in (-2, 2):
    t = [o['tmin'] for o in D if o['ad'] == a]
    print(
        f"AD {a:+d}: n {len(t)}  mean time {np.mean(t):.1f} min, median {np.median(t):.1f}; session 1 {sum(o['sess'] == 0 for o in D if o['ad'] == a)}, session 2 {sum(o['sess'] == 1 for o in D if o['ad'] == a)}"
    )
for s in (0, 1):
    blocks = sorted(set(o['block'] for o in D if o['sess'] == s))
    act = ''.join('A' if [o['ad'] for o in D if o['sess'] == s and o['block'] == b][0] == -2 else 'B' for b in blocks)
    abba = ''.join('A' if b % 4 in (0, 3) else 'B' for b in blocks)
    print(f"session {s + 1}: actual {act}  ABBA prompt {abba}  (A = A/D -2)")
