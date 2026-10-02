"""Continuous outcome: AF box centre to the bird's eye at the first clear still after twig A (body heights; frozen
boxes included, multi-box stills = nearest box), and the mean over the clear stills before twig B. TS -2 minus +2."""

import numpy as np
from vlib import *

rows = load('batch15')
fls = flights_by_time(rows)
main = [dict(TS=fl[0]['TS'], scen=int(fl[0]['scen']), fl=fl) for k, fl in enumerate(fls) if k >= 4]


def dist(d):
    if not d['af_boxes'] or d['eye_x'] in (None, ''):
        return np.nan
    ex, ey = float(d['eye_x']), float(d['eye_y'])
    best = 1e9
    for b in d['af_boxes'].split(';'):
        x0, y0, x1, y1 = map(float, b.split(','))
        best = min(best, np.hypot((x0 + x1) / 2 - ex, (y0 + y1) / 2 - ey))
    return best / d['bird_px']


v1, v2, v3 = [], [], []
for f in main:
    s = flight_stills(f['fl'], 'T')
    cr = crossings(s)
    i, j = cr[0]
    nxt = cr[1][0] if len(cr) > 1 else len(s)
    v1.append((f['TS'], f['scen'], dist(s[j])))
    v2.append((f['TS'], f['scen'], np.nanmean([dist(d) for d in s[j:nxt]])))
    v3.append((f['TS'], f['scen'], np.log(dist(s[j]) + 0.05)))
for lab, v in (
    ('box-eye distance at 1st clear still (body h)', v1),
    ('mean over clear stills A..B', v2),
    ('log(distance+0.05) at 1st clear', v3),
):
    per = ' '.join(
        '%s%+d %.2f' % (('S', 'M')[sc - 1], t, np.nanmedian([x[2] for x in v if x[0] == t and x[1] == sc]))
        for sc in (1, 2)
        for t in (-2, 2)
    )
    o, p, ci = strat_perm(v)
    print('%-46s medians %s  mean diff %+.2f [%+.2f, %+.2f] p %.3f' % (lab, per, o, ci[0], ci[1], p))
