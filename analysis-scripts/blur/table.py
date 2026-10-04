# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike): table of estimator results per cached frame.
Usage: python table.py <cache-dir> e1,e2b,e2g [R52_0088 ...]   (frames default to the whole cache)
Estimates are agent output (algorithms), not human ratings."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

import estimators as E

cache, ests = sys.argv[1], sys.argv[2].split(',')
names = sys.argv[3:] or sorted(f[:-4] for f in os.listdir(cache) if f.endswith('.npz'))
print('frame     exp    mask  ' + ' | '.join(f'{e:>3}: L  th  hi  ms' for e in ests))
for n in names:
    z = np.load(os.path.join(cache, n + '.npz'))
    d = json.loads(str(z['meta']))
    row = []
    for e in ests:
        r = E.run(e, z['g'], z['m'])
        row.append(f"{r['L']:6.1f} {r['th']:3.0f} {r['L_hi']:5.1f} {r['ms']:3.0f}")
    print(n, f"1/{round(1 / d['exp_s']):<5}", int(d.get('has_mask', 0)), ' | '.join(row))
