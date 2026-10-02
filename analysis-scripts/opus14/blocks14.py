"""Per-block inventory table (time order). usage: python3 blocks14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, numpy as np

SP = f'{PATHS.SCRATCH}/opus14'
O = pickle.load(open(f'{SP}/stall_batch14.pkl', 'rb'))
print(
    '| Block | Session | Page reps | Path pair (pathReps) | A/D | Takeoffs | Files | Minutes | Median z_head (mm) | DOF (mm) | Turn | Stalls P / S_floor |'
)
print('|---|---|---|---|---|---|---|---|---|---|---|---|')
for g in sorted(set(o['gblock'] for o in O)):
    L = sorted([o for o in O if o['gblock'] == g], key=lambda o: o['order'])
    K = [o for o in L if not o['qc_bad']]
    print(
        f"| {g} | {L[0]['sess'] + 1} | {L[0]['prep']}–{L[-1]['prep']} | {L[0]['pair']} ({L[0]['pathrep']}–{L[-1]['pathrep']}) | {L[0]['ad']:+d} | {len(K)}{' (+1 QC)' if len(K) < len(L) else ''} | {L[0]['f0'][4:8]}–{L[-1]['f1'][4:8]} | {L[0]['tmin']:.1f}–{L[-1]['tmin']:.1f} | {np.median([o['zh'] for o in K]):.0f} | {np.median([o['dof'] for o in K]):.1f} | – | {sum(o['P'] for o in K)} / {sum(o['S_floor'] for o in K)} |"
    )
