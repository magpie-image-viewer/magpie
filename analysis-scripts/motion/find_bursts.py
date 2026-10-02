# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike). Burst extent from CR3 timestamps (field.burst GAP, 0.3 s) around the
given start frames. Usage: MOTION_RAWS=<raws>/DCIM/101EOSR5 python find_bursts.py R52_0142 R52_0340 ...
Writes burst_meta.json (per frame: name, ts, AF box, size) into the scratch folder given as the last argument."""

import os, sys, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motionlib as M

starts, out = sys.argv[1:-1], sys.argv[-1]
names = sorted(f for f in os.listdir(M.RAWS) if f.upper().endswith('.CR3'))
res = {}
for s in starts:
    i0 = names.index(s + '.CR3')
    rows = []
    for j in range(max(0, i0 - 40), min(len(names), i0 + 120)):
        p = os.path.join(M.RAWS, names[j])
        e, _ = M.meta_of(p)
        rows.append(
            dict(
                name=names[j],
                ts=M.stamp(e),
                af=M.af_box_of(e),
                n_af=int(e.get('ValidAFPoints') or 0),
                W=e.get('ImageWidth') or e.get('ExifImageWidth'),
                H=e.get('ImageHeight') or e.get('ExifImageHeight'),
                fl=e.get('FocalLength'),
                exp=e.get('ExposureTime'),
                iso=e.get('ISO'),
                setting=meta_s if (meta_s := M.meta.settings_key(e)) else '',
            )
        )
    k = [r['name'] for r in rows].index(names[i0])
    a = k
    while a > 0 and rows[a]['ts'] - rows[a - 1]['ts'] <= 0.3 and rows[a]['setting'] == rows[a - 1]['setting']:
        a -= 1
    b = k
    while (
        b + 1 < len(rows) and rows[b + 1]['ts'] - rows[b]['ts'] <= 0.3 and rows[b + 1]['setting'] == rows[b]['setting']
    ):
        b += 1
    res[s] = rows[a : b + 1]
    print(
        s,
        'burst',
        rows[a]['name'],
        '..',
        rows[b]['name'],
        len(res[s]),
        'frames; first frame before:',
        a,
        'frames; truncated' if b + 1 >= len(rows) else '',
    )
json.dump(res, open(out, 'w'))
