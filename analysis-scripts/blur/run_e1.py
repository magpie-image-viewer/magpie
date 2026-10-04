# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike): run the estimators on the cached frames, print a table.
Usage: python run_e1.py <cache-dir> [R52_0094 ...]"""

import os, sys, json, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import estimators as E

cache = sys.argv[1]
names = sys.argv[2:] or sorted(f[:-4] for f in os.listdir(cache) if f.endswith('.npz'))
print('frame      exp     L_med  th_med  L_p90  th_p90   w0  tiles   ms')
for n in names:
    z = np.load(os.path.join(cache, n + '.npz'))
    d = json.loads(str(z['meta']))
    t0 = time.perf_counter()
    r = E.edge_ellipse(z["g"], z["m"])
    ms = (time.perf_counter() - t0) * 1e3
    print(
        f"{n} 1/{round(1 / d['exp_s']):<5} {r['L_med']:6.1f} {r['th_med']:6.1f} {r['L_p90']:6.1f} {r['th_p90']:6.1f} {r['w0']:5.1f} {r['n_tiles']:4d} {ms:7.0f}"
    )
