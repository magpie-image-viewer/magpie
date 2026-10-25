# PROTOTYPE, not runtime code (eagle 2026-10-25, signal gate)
"""recompute/<stack>.json (sg-recompute) -> one extra JSON for sg-eval: {stack: {frame_i: readings}}, sharper = larger (-log2 s):
  EWr   shipped RAW Edge Width replayed (check: equals the stored reading)
  EWx   core detected on R / B, energies G1 x G2 (no noise selection)
  EWxc  EWx with table-floor readings censored (pinned -> no reading)
  EWx5  EWx with the profile exponent held at the step value p = 0.5 (no texture correction): L1 = 2 p L1_eff recovered from the
        stored s and p, then s = table(L1); L1 past the table end reads the floor 0.40 px (an upper bound; ties at the sharp end)
usage: .venv/bin/python notes/eagle/proto/2026-10-25-sg-extra.py RECOMPUTE_DIR OUT_JSON"""

import glob
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from field import rawedge  # noqa: E402

LOGS = np.log(rawedge.S_GRID)
L1T = rawedge.CAL_L1  # falls as s grows


def step_reading(s, p, pinned):
    if pinned:
        return -math.log2(rawedge.S_GRID[0])
    l1_eff = float(np.interp(math.log(s), LOGS, L1T))
    return -math.log2(rawedge.s_from_step_L1(l1_eff * 2 * p))


out = {}
for fn in sorted(glob.glob(os.path.join(sys.argv[1], '*.json'))):
    d = json.load(open(fn))
    o = {}
    for i, r in d['frames'].items():
        x = r.get('EWx')
        o[i] = dict(
            EWr=r.get('EW'),
            EWx=x,
            EWxc=None if (x is None or r.get('pinned_x')) else x,
            EWx5=None if x is None else step_reading(r['s_x'], r['p_x'], r.get('pinned_x')),
        )
    out[str(d['stack'])] = o
json.dump(out, open(sys.argv[2], 'w'))
print('stacks', len(out))
