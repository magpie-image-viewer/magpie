"""THROWAWAY diagnosis script (diag0930): rated rows of a burst from a ratings copy, next to the tracked entry.

Usage: python ratings_rows.py <ratings.csv> <tracked.json> <burst> <first frame> <last frame>
Ratings are the user's human labels (read only). Per rated frame: rating, the band shown, the AF-box Fusion Score or
library p stored at rating time (fa_p, p_mix.yolo), tiles, ES, ISO, the AF box, the box kind, and the tracked entry's
p, band, how, source and zone."""

import csv
import json
import sys

rt, trk, burst, a, b = sys.argv[1:6]
d = list(json.load(open(trk)).values())[0][burst]['frames']
seen = {}
for r in csv.DictReader(open(rt)):
    seen[r['file']] = r  # the last rating of a file wins
print('file rating   shown   fa_p   tiles es    iso   af_box                  | tracked p band how_p src zone')
for n in range(int(a), int(b) + 1):
    k = 'R52_%04d.CR3' % n
    r = seen.get(k)
    if not r:
        continue
    e = d.get(k) or [None] * 9
    s = e[8] or {}
    fu = s.get('fusion') or {}
    print(
        k[4:8],
        '%-8s' % r['rating'],
        '%-7s' % r['band'],
        '%.3f' % float(r['fa_p'] or 0),
        r['fa_tiles'],
        '%.3f' % float(r['es'] or 0),
        r['iso'],
        r['af_boxes'],
        '|',
        e[0],
        e[1],
        s.get('how_p'),
        s.get('src'),
        fu.get('fa_sm_zone'),
    )
