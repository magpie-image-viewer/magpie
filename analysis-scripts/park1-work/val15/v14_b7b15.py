"""Is batch 15 'better tracking' than batch 7 once the type mix is matched? Box lag 100 ms..twig A and 100-200 ms,
first-crossing held, by type; b7 twig series split TS -2/0 vs TS +2; slow flights of the b7 twig series in time order."""

import numpy as np
from vlib import *
from v2_primary import outcome


def fl(batch):
    rows = load(batch)
    out = []
    for k, f in enumerate(flights_by_time(rows)):
        out.append(
            dict(
                n=k + 1,
                TS=f[0]['TS'],
                AD=f[0]['AD'],
                scen=int(f[0]['scen']),
                fl=f,
                s=flight_stills(f, 'T'),
                twig=any((d['occl'] or 0) > 0 for d in f),
                t0=f[0]['time'][11:19],
            )
        )
    return out


b7 = [f for f in fl('batch7') if f['twig'] and f['AD'] == 0]
b15 = [f for f in fl('batch15') if f['n'] >= 5]


def prelag(f):
    cr = crossings(f['s'])
    if not cr:
        return np.nan
    i = cr[0][0]
    x = [d['af_lag_ms'] for d in f['s'][:i] if d['t_ms'] >= 100 and d['af_lag_ms'] is not None]
    return np.median(x) if x else np.nan


def held(f):
    o = outcome(f['fl'], order='T')[0]
    return None if o is None else bool(o['held'])


for lab, g in (
    ('b7 twig TS-2/0', [f for f in b7 if f['TS'] in (-2, 0)]),
    ('b7 twig TS+2', [f for f in b7 if f['TS'] == 2]),
    ('b15 TS-2', [f for f in b15 if f['TS'] == -2]),
    ('b15 TS+2', [f for f in b15 if f['TS'] == 2]),
):
    for sc in (1, 2):
        gg = [f for f in g if f['scen'] == sc]
        h = [held(f) for f in gg if held(f) is not None]
        print(
            '%-15s %s: n %2d  box lag 100ms..twig A median %.0f ms  first crossing held %d/%d'
            % (lab, ('slow', 'medium')[sc - 1], len(gg), np.nanmedian([prelag(f) for f in gg]), sum(h), len(h))
        )
print('\nbatch 7 twig series, slow and medium flights in time order (TS, held):')
for sc in (1, 2):
    print(
        '  %s:' % ('slow', 'medium')[sc - 1],
        ' '.join(
            '%s[%+d]%s' % (f['t0'][3:], f['TS'], {True: 'H', False: 'L', None: '-'}[held(f)])
            for f in b7
            if f['scen'] == sc
        ),
    )
