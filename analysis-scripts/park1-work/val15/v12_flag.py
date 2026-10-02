"""Focus-lag lead: does it survive restricting to head-box stills (box mix), and per half? Slow and medium."""

import numpy as np
from vlib import *

rows = load('batch15')
fls = flights_by_time(rows)
main = [dict(n=k + 1, TS=fl[0]['TS'], scen=int(fl[0]['scen']), fl=fl) for k, fl in enumerate(fls) if k >= 4]


def pre(f):
    s = flight_stills(f['fl'], 'T')
    i = crossings(s)[0][0]
    return [d for d in s[:i] if d['t_ms'] >= 100]


for lab, sel in (
    ('all pre stills', lambda d: True),
    ('head-box stills only (box_rel<0.8)', lambda d: (d['af_box_rel'] or 9) < 0.8),
    ('body-box stills only', lambda d: (d['af_box_rel'] or 0) >= 0.8),
):
    v = []
    for f in main:
        x = [d['focus_lag_ms'] for d in pre(f) if sel(d) and d['focus_lag_ms'] is not None]
        v.append((f['TS'], f['scen'], np.median(x) if x else np.nan))
    o, p, ci = strat_perm(v)
    print('%-36s focus lag diff %+.1f ms [%+.1f, %+.1f] p %.3f' % (lab, o, ci[0], ci[1], p))
for lo, hi in ((5, 44), (45, 84)):
    v = []
    for f in main:
        if not lo <= f['n'] <= hi:
            continue
        x = [d['focus_lag_ms'] for d in pre(f) if d['focus_lag_ms'] is not None]
        v.append((f['TS'], f['scen'], np.median(x) if x else np.nan))
    o, p, ci = strat_perm(v)
    print('flights %d-%d focus lag diff %+.1f ms [%+.1f, %+.1f] p %.3f' % (lo, hi, o, ci[0], ci[1], p))
# head-box share pre-twig
v = [(f['TS'], f['scen'], np.mean([(d['af_box_rel'] or 9) < 0.8 for d in pre(f)]) if pre(f) else np.nan) for f in main]
o, p, ci = strat_perm(v)
print('head-box share 100 ms..twig A: diff %+.1f pts [%+.1f, %+.1f] p %.3f' % (100 * o, 100 * ci[0], 100 * ci[1], p))
