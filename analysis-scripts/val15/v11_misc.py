"""Misc re-derivations: all eligible crossings (clustered by takeoff), first box-off time, freeze any time."""

import numpy as np
from vlib import *
from v2_primary import outcome

rows = load('batch15')
fls = flights_by_time(rows)
main = [dict(TS=fl[0]['TS'], scen=int(fl[0]['scen']), fl=fl) for k, fl in enumerate(fls) if k >= 4]
k = {-2: [0, 0], 2: [0, 0]}
vals = []
for f in main:
    o, allc, cr, seq = outcome(f['fl'], order='T')
    k[f['TS']][0] += sum(c['held'] for c in allc)
    k[f['TS']][1] += len(allc)
    vals.append((f['TS'], f['scen'], np.mean([c['held'] for c in allc])))
print('all eligible crossings: TS-2 %d/%d  TS+2 %d/%d' % (*k[-2], *k[2]))
o, p, ci = strat_perm(vals)
print(
    '  per-takeoff share held (type-weighted) %+.1f pts [%+.1f, %+.1f] permutation p %.3f'
    % (100 * o, 100 * ci[0], 100 * ci[1], p)
)
fo = [(f['TS'], f['scen'], next((d['t_ms'] for d in flight_stills(f['fl'], 'T') if not on_bird(d)), 600)) for f in main]
o, p, ci = strat_perm(fo)
print('first box-off still (600 = never): diff %+.1f ms [%+.1f, %+.1f] p %.3f' % (o, ci[0], ci[1], p))
fz = [(f['TS'], f['scen'], float(any(d['af_frozen'] == 1 for d in flight_stills(f['fl'], 'T')))) for f in main]
o, p, ci = strat_perm(fz)
print(
    'box froze at any time (bird in frame): diff %+.1f pts [%+.1f, %+.1f] p %.3f'
    % (100 * o, 100 * ci[0], 100 * ci[1], p)
)
