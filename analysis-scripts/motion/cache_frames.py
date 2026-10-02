# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike). Decode every frame of the bursts in burst_meta.json to the 1/4 grey
frame and store one .npz per burst in the scratch folder (the CR3 files are only read). Usage:
MOTION_RAWS=<raws>/DCIM/101EOSR5 python cache_frames.py <scratch>"""

import os, sys, json
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motionlib as M

S = sys.argv[1]
meta = json.load(open(os.path.join(S, 'burst_meta.json')))
for key, rows in meta.items():
    gs, ms, WH = [], [], None
    for r in rows:
        g, W, H, ms_ = M.frame_grey(os.path.join(M.RAWS, r['name']))
        gs.append(g)
        ms.append(ms_)
        WH = (W, H)
    np.savez(os.path.join(S, f'frames_{key}.npz'), g=np.stack(gs), wh=np.array(WH), ms=np.array(ms))
    print(key, len(gs), gs[0].shape, WH, 'read+decode ms/frame median', round(float(np.median(ms)), 1))
