"""Batch 14 inventory: takeoffs in camera-time order, A/D from EXIF columns, rep sequence, gaps, blocks.
usage: python3 inv14.py [batch14]"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, collections, numpy as np

sys.path.insert(0, f'{PATHS.SCRATCH}/val13')
from met import load, takeoffs, ct, f

b = sys.argv[1] if len(sys.argv) > 1 else 'batch14'
T = takeoffs(load(b))
L = []
for k, s in T.items():
    fly = [r for r in s if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
    ads = collections.Counter(r['AFAccelDecelTracking'] for r in s)
    L.append(
        dict(
            tk=k[1],
            rep=int(s[0]['rep']),
            sc=int(s[0]['scen']),
            ad=int(s[0]['AFAccelDecelTracking']),
            nad=len(ads),
            ts=s[0]['AFTrackingSensitivity'],
            case=s[0]['ServoAFCharacteristics'],
            fn=s[0]['fnum'],
            mir=s[0]['mirror'],
            t0=ct(s[0]),
            t1=ct(s[-1]),
            f0=s[0]['file'],
            f1=s[-1]['file'],
            n=len(s),
            nfly=len(fly),
            zh=np.nanmedian([f(r['z_head_mm']) for r in fly]) if fly else np.nan,
            dof=np.nanmedian([f(r['dof_mm']) for r in fly]) if fly else np.nan,
            turn=np.nanmedian([f(r['screen_turn']) for r in s]),
            tmax=max(int(r['t_ms']) for r in s),
            hold=s[0]['hold_mode'],
        )
    )
L.sort(key=lambda x: x['t0'])
t00 = L[0]['t0']
print('#  tk  rep  sc  AD  nAD TS case fn mir   start(s) dur  gap   n nfly  tmax  zh    dof  turn  files')
for i, x in enumerate(L):
    gap = x['t0'] - L[i - 1]['t1'] if i else 0
    print(
        f"{i:3d} {x['tk']:>4} {x['rep']:3d} {x['sc']:3d} {x['ad']:+d} {x['nad']} {x['ts']:>2} {x['case'][:6]} {x['fn']} {x['mir']} {x['t0'] - t00:8.1f} {x['t1'] - x['t0']:4.1f} {gap:5.1f} {x['n']:3d} {x['nfly']:3d} {x['tmax']:5d} {x['zh']:5.0f} {x['dof']:5.1f} {x['turn']:6.1f} {x['f0']}-{x['f1']}"
    )
import pickle

pickle.dump(L, open(f'{PATHS.SCRATCH}/opus14/inv_{b}.pkl', 'wb'))
