"""THROWAWAY diagnosis script (diag0930): per-frame table of a tracked burst joined with the AF box and the ratings.

Usage: python table_burst.py <state dir copy> <ratings.csv> <burst> <first frame> <last frame>
Reads tracked.json and cache.json of the state copy and the user's ratings file (read only; human labels).
Per frame prints: rating, tracked Fusion Score p and band, how_p, source of the subject (mask = network,
ellipse = Box Ellipse), network confidence, mask box area over tracked box area, share of the AF box (the AF point,
on the head or eyes) that lies inside the decoded mask, whether the Subject-mode zone overlaps the AF box, the
zone's share inside the mask, the zone centre, and tiles measured/rejected (from the stored fusion dict)."""

import csv
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import subject_cpu  # noqa: E402

st, rat, burst, a, b = sys.argv[1:6]
d = list(json.load(open(os.path.join(st, 'tracked.json'))).values())[0][burst]['frames']
cache = {v['file']: v for v in json.load(open(os.path.join(st, 'cache.json'))).values()}
rt = {}
for r in csv.DictReader(open(rat)):
    rt[r['file']] = r['rating']
print(
    'file      rate      p     band    how    src     conf  maskA/boxA  AFinMask  zoneOverAF zoneInMask  zoneCentre  meas/rej'
)
for n in range(int(a), int(b) + 1):
    k = 'R52_%04d.CR3' % n
    e = d.get(k)
    if not e:
        continue
    s = e[8] or {}
    fu = s.get('fusion') or {}
    af = [int(v) for v in (cache[k].get('af_boxes') or '0,0,0,0').split(',')[:4]]
    mk = subject_cpu.unpack_mask(s.get('mask') or '')
    tb = e[5]
    ta = (tb[2] - tb[0]) * (tb[3] - tb[1])
    ma = afin = zin = float('nan')
    z = fu.get('fa_sm_zone') or ''
    zo = float('nan')
    zc = ''
    if mk:
        x0, y0, x1, y1, M = mk
        ma = (x1 - x0) * (y1 - y0) / ta
        ax0, ay0, ax1, ay1 = af[0] - x0, af[1] - y0, af[2] - x0, af[3] - y0
        sub = M[max(0, ay0) : max(0, ay1), max(0, ax0) : max(0, ax1)]
        afin = float(sub.mean()) if sub.size else 0.0
        if z:
            zz = [int(v) for v in z.split(',')]
            sz = M[max(0, zz[1] - y0) : max(0, zz[3] - y0), max(0, zz[0] - x0) : max(0, zz[2] - x0)]
            zin = float(sz.mean()) if sz.size else 0.0
            ix = max(0, min(af[2], zz[2]) - max(af[0], zz[0])) * max(0, min(af[3], zz[3]) - max(af[1], zz[1]))
            zo = ix / ((af[2] - af[0]) * (af[3] - af[1]))
            zc = '%d,%d' % ((zz[0] + zz[2]) // 2, (zz[1] + zz[3]) // 2)
    print(
        '%s %-8s %.3f %-7s %-7s %-7s %.2f  %.2f  %.2f  %.2f  %.2f  %-10s %s/%s'
        % (
            k[4:8],
            rt.get(k, ''),
            e[0] or 0,
            e[1],
            s.get('how_p'),
            s.get('src'),
            s.get('conf') or 0,
            ma,
            afin,
            zo,
            zin,
            zc,
            fu.get('fa_sm_tiles_meas'),
            fu.get('fa_sm_tiles_rej'),
        )
    )
