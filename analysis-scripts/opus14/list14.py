"""List stall takeoffs (P, S_floor) with magnitude, EXIF agreement; per-path stall table. usage: python3 list14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, numpy as np, collections

SP = f'{PATHS.SCRATCH}/opus14'
O = [o for o in pickle.load(open(f'{SP}/stall_batch14.pkl', 'rb')) if not o['qc_bad'] and o['nfly'] >= 8]
print('file          AD  blk path  P  Sfl  len  mean   min   dur  onset  edge  exif  zh   files')
for o in sorted(O, key=lambda o: o['order']):
    if o['S_floor'] or o['P'] or o.get('S_floor_len', 0) >= 4:
        k = 'P' if o['P'] else 'S_floor'
        print(
            f"{o['f0']} {o['ad']:+d} {o['gblock']:3d} {o['pathrep']:3d}  {int(o['P'])}  {int(o['S_floor'])}  {o[k + '_len']:3d} {o.get(k + '_mean', np.nan):6.0f} {o.get(k + '_min', np.nan):6.0f} {o.get(k + '_dur', np.nan):5.0f} {o.get(k + '_t0', np.nan):5.0f} {o.get(k + '_edge', 0):3d}  {o.get('P_exif_agree', np.nan):.2f} {o['zh']:5.0f}  {o.get('P_files', '')}"
        )
print('\nper pathRep: stalls (P) at -2 / +2  [takeoffs]   order: (sess,block,AD,P)')
for pr in range(30):
    L = sorted([o for o in O if o['pathrep'] == pr], key=lambda o: o['order'])
    a = [o for o in L if o['ad'] == -2]
    b = [o for o in L if o['ad'] == 2]
    print(
        f"  path {pr:2d}: -2 {sum(o['P'] for o in a)}/{len(a)}  +2 {sum(o['P'] for o in b)}/{len(b)}   "
        + ' '.join(f"({o['sess']},{o['block']},{o['ad']:+d},{int(o['P'])})" for o in L)
    )
# concordance of stalling within path (does the path predict a stall?)
st = collections.Counter()
for pr in range(30):
    L = [o for o in O if o['pathrep'] == pr]
    st[sum(o['P'] for o in L) > 0] += 1
print('paths with >=1 P stall:', st[True], 'of 30')
# ICC-ish: stall rate among other takeoffs of the same path, for stalled vs non-stalled takeoffs
x1, x0 = [], []
for o in O:
    oth = [p['P'] for p in O if p['pathrep'] == o['pathrep'] and p is not o]
    (x1 if o['P'] else x0).append(np.mean(oth))
print(
    f'stall rate of the same path\'s other flights: after a stall {np.mean(x1):.2f}, after no stall {np.mean(x0):.2f}'
)
