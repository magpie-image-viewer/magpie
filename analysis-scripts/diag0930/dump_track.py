"""THROWAWAY diagnosis script (diag0930): print stored track entries of a burst from a tracked.json copy.

Usage: python dump_track.py <tracked.json> <burst> <first frame number> <last frame number>
Prints per frame: p, band, rank, how, box, AF band, AF p, and the subject dict without the mask body
(mask header fields x0,y0,x1,y1,gw,gh only) plus the fusion zone keys."""

import json
import sys

t = json.load(open(sys.argv[1]))
d = list(t.values())[0]
b = d[sys.argv[2]]['frames']
for n in range(int(sys.argv[3]), int(sys.argv[4]) + 1):
    k = 'R52_%04d.CR3' % n
    e = b.get(k)
    if not e:
        print(k, 'none')
        continue
    s = dict(e[8] or {})
    m = s.pop('mask', '')
    fu = s.pop('fusion', None) or {}
    fu = {
        x: fu.get(x)
        for x in ('fa_sm_zone', 'fa_sm_mg_p', 'fa_sm_tiles_meas', 'fa_sm_tiles_rej', 'fa_sm_rej', 'fa_sm_tiles_q')
        if x in fu
    }
    print(k, e[:8], s, 'mask', m.split(',')[:6], 'fusion', fu)
