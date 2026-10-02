"""Stall magnitude per arm (batch 14) and a descriptive batch-13 dart comparison. usage: python3 mag14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, numpy as np

SP = f'{PATHS.SCRATCH}/opus14'
B14 = [o for o in pickle.load(open(f'{SP}/stall_batch14.pkl', 'rb')) if not o['qc_bad'] and o['nfly'] >= 8]
B13 = [o for o in pickle.load(open(f'{SP}/stall_batch13.pkl', 'rb')) if o.get('nfly', 0) >= 8]


def summ(L, lab):
    S = [o for o in L if o['P']]
    if not S:
        print(f"  {lab}: no stalls")
        return
    g = lambda k: np.array([o[k] for o in S])
    print(
        f"  {lab}: n {len(S)}  run {np.median(g('P_len')):.0f} stills (range {g('P_len').min()}-{g('P_len').max()}), dur median {np.median(g('P_dur')):.0f} ms ({g('P_dur').min():.0f}-{g('P_dur').max():.0f}),"
        f" mean behind {np.median(g('P_mean')):.0f} mm ({g('P_mean').max():.0f} to {g('P_mean').min():.0f}), worst {np.median(g('P_min')):.0f} mm ({g('P_min').max():.0f} to {g('P_min').min():.0f}), onset {np.median(g('P_t0')):.0f} ms, EXIF agree median {np.nanmedian(g('P_exif_agree')):.2f} (min {np.nanmin(g('P_exif_agree')):.2f})"
    )


print('batch 14 stall magnitude (primary P runs):')
for a in (-2, 2):
    summ([o for o in B14 if o['ad'] == a], f'AD {a:+d}')
summ(B14, 'both')
print(
    '\nnear-end clipped flight stills per arm (batch 14):',
    {
        a: (
            sum(o.get('n_near_clip', 0) for o in B14 if o['ad'] == a),
            sum(o.get('n_near_clip', 0) > 0 for o in B14 if o['ad'] == a),
        )
        for a in (-2, 2)
    },
    '(stills, takeoffs)',
)
print('\nbatch 13 darts (scen 14) vs batch 14, descriptive:')
for nm, L in (('batch13', [o for o in B13 if o['sc'] == 14]), ('batch14', B14)):
    for a in (-2, 0, 2):
        M = [o for o in L if o['ad'] == a]
        if not M:
            continue
        print(
            f"  {nm} AD {a:+d}: darts {len(M)}  stalls P {sum(o['P'] for o in M)}  S_floor {sum(o.get('S_floor', False) for o in M)}  z_head median {np.median([o['zh'] for o in M]):.0f} mm  DOF {np.median([o['dof'] for o in M]):.1f} mm"
            f"  vmax {np.median([o['vmax'] for o in M]):.0f} mm/s  in-focus box-on {np.nanmean([o['if_on'] for o in M]) * 100:.0f}%  along 200-400 {np.nanmean([o['al2'] for o in M]):+.1f} mm"
        )
    summ([o for o in L if o['ad'] == -2], f'{nm} -2 stall magnitude')
