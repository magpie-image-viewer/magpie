# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike): E3, the physical prediction of the blur length.
The subject's in-frame displacement between neighbouring frames (centre of the subject box, px) over the frame
interval (s) times the exposure (s) is the smear the subject leaves on the sensor when the camera does not move it
back; a panning camera cancels the subject's motion, so this is a lower bound for the subject's own parts (wings),
and says nothing about defocus. Usage: python e3_physical.py <cache-dir> [R52_0088 ...]
Estimates are agent output (an algorithm), not human ratings."""

import json
import os
import re
import sys
from datetime import datetime

import numpy as np


def stamp(s):
    """seconds of 'YYYY:MM:DD HH:MM:SS.ss' (SubSecDateTimeOriginal, a zone suffix ignored)"""
    m = re.match(r'(\d+):(\d+):(\d+) (\d+):(\d+):(\d+)(?:\.(\d+))?', str(s))
    if not m:
        return None
    y, mo, d, h, mi, se = (int(v) for v in m.groups()[:6])
    fr = float('0.' + m.group(7)) if m.group(7) else 0.0
    return datetime(y, mo, d, h, mi, se).timestamp() + fr


def main():
    cache = sys.argv[1]
    names = sys.argv[2:] or sorted(f[:-4] for f in os.listdir(cache) if f.endswith('.npz'))
    rows = []
    for n in names:
        z = np.load(os.path.join(cache, n + '.npz'))
        d = json.loads(str(z['meta']))
        b = d.get('subj_box')
        rows.append(
            (n, d['exp_s'], stamp(d.get('time')), None if b is None else ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
        )
    print('frame     exp      interval_s  speed_px_s  E3_px')
    for i, (n, e, t, c) in enumerate(rows):
        sp = []
        for j in (i - 1, i + 1):
            if (
                0 <= j < len(rows)
                and rows[j][2] is not None
                and t is not None
                and rows[j][3] is not None
                and c is not None
            ):
                dt = abs(rows[j][2] - t)
                if 0 < dt < 1.0:
                    sp.append(np.hypot(rows[j][3][0] - c[0], rows[j][3][1] - c[1]) / dt)
        v = float(np.mean(sp)) if sp else float('nan')
        dt = abs(rows[i + 1][2] - t) if i + 1 < len(rows) and rows[i + 1][2] and t else float('nan')
        print(f'{n} 1/{round(1 / e):<6} {dt:8.3f}  {v:10.0f}  {v * e:6.1f}')


if __name__ == '__main__':
    main()
