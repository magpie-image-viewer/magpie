# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike). Run field.track.track headless, tracker 'classic', seeded from the AF
box of the first single-box frame of each burst, and store the boxes (full-size px) in tracker_<burst>.json in the
scratch folder. Usage: MOTION_RAWS=<raws>/DCIM/101EOSR5 python run_tracker.py <scratch> [tracker]"""

import os, sys, json, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motionlib as M

S = sys.argv[1]
tr = sys.argv[2] if len(sys.argv) > 2 else 'classic'
meta = json.load(open(os.path.join(S, 'burst_meta.json')))
for key, rows in meta.items():
    seed = next(i for i, r in enumerate(rows) if r['af'])
    paths = [os.path.join(M.RAWS, r['name']) for r in rows]

    def read(i):
        _, jpg = M.cr3.read_cr3(paths[i])
        W, H, _ = M.tjdec.header(jpg)
        return jpg, W, H

    t = time.perf_counter()
    out = M.track.track(read, len(rows), seed, rows[seed]['af'], nn=False, tracker=tr)
    ms = 1e3 * (time.perf_counter() - t)
    json.dump(
        dict(seed=seed, ms=ms, boxes=[o['box'] for o in out], how=[o['how'] for o in out]),
        open(os.path.join(S, f'tracker_{tr}_{key}.json'), 'w'),
    )
    print(
        key,
        'seed',
        seed,
        'total ms',
        round(ms),
        'ms/frame',
        round(ms / len(rows)),
        {h: [o['how'] for o in out].count(h) for h in set(o['how'] for o in out)},
    )
