"""Batch 7 re-derivation: session timeline (setting, twigs, type, perched distance, turn), the TS twig contrast
(all crossings, first crossing), within-block trends, geometry jumps and outcome by geometry."""

import collections
import numpy as np
from vlib import *
from v2_primary import outcome, report

rows = load('batch7')
fls = flights_by_time(rows)
print('batch 7 flights (own segmentation):', len(fls))
FL = []
for k, fl in enumerate(fls):
    per = [d for d in fl if d['t_ms'] < 0 and d['z_head_mm'] is not None]
    s = flight_stills(fl)
    twig = any((d['occl'] or 0) > 0 for d in fl)
    FL.append(
        dict(
            n=k + 1,
            TS=fl[0]['TS'],
            AD=fl[0]['AD'],
            scen=int(fl[0]['scen']),
            fl=fl,
            twig=twig,
            t0=fl[0]['time'][11:22],
            T=fl[0]['T'],
            tk=int(fl[0]['takeoff']),
            zper=np.median([d['z_head_mm'] for d in per]) if per else np.nan,
            turn=np.median([d['screen_turn'] for d in fl if d['screen_turn'] is not None]),
            zfl=np.median([d['z_head_mm'] for d in s if d['z_head_mm'] is not None and d['t_ms'] < 300])
            if s
            else np.nan,
            bpx=np.median([d['bird_px'] / float(d['img_w']) * 1000 for d in fl if d['bird_px']]),
            ntk={d['takeoff'] for d in fl},
        )
    )
# merged/split check vs af_bird ids
print('own flights spanning >1 af_bird id:', sum(len(f['ntk']) > 1 for f in FL))
# timeline blocks
print('\nsession timeline (runs of identical setting & twig state):')
for key, g in itertools.groupby(FL, key=lambda f: (f['TS'], f['AD'], f['twig'])):
    g = list(g)
    sc = collections.Counter(f['scen'] for f in g)
    print(
        '  %s-%s  TS %+d AD %+d twigs %d  n=%2d  af_bird tk %3d-%3d  types %s  perched z %4.0f-%4.0f  turn %.1f..%.1f  bird px/1000 %.1f'
        % (
            g[0]['t0'],
            g[-1]['t0'],
            key[0],
            key[1],
            key[2],
            len(g),
            g[0]['tk'],
            g[-1]['tk'],
            dict(sorted(sc.items())),
            np.nanmin([f['zper'] for f in g]),
            np.nanmax([f['zper'] for f in g]),
            min(f['turn'] for f in g),
            max(f['turn'] for f in g),
            np.median([f['bpx'] for f in g]),
        )
    )

tw = [f for f in FL if f['twig'] and f['AD'] == 0]
print('\nTS twig series (A/D 0, twigs on):', collections.Counter(f['TS'] for f in tw))
# all crossings (af_compare 'loose' rule: overlap >= 0.25 only)
print('\nall eligible crossings, af_compare rule (overlap only):')
for t in (-2, 0, 2):
    n = k = 0
    for f in tw:
        if f['TS'] != t:
            continue
        o, allc, cr, seq = outcome(f['fl'], excl_frozen=False, need_single=False)
        n += len(allc)
        k += sum(c['held'] for c in allc)
    print('  TS %+d: %d/%d' % (t, k, n))
print('\nfirst eligible crossing per takeoff (primary rule), by type:')
res = []
for f in tw:
    o, allc, cr, seq = outcome(f['fl'])
    if o:
        res.append(
            dict(
                TS=f['TS'],
                scen=f['scen'],
                held=bool(o['held']),
                n=f['n'],
                zper=f['zper'],
                turn=f['turn'],
                t0=f['t0'],
                frz=o['frz_clear'] == 1,
                ov=o['ov_clear'],
            )
        )
for t in (-2, 0, 2):
    per = []
    for sc in range(1, 6):
        v = [r['held'] for r in res if r['TS'] == t and r['scen'] == sc]
        per.append('%d/%d' % (sum(v), len(v)))
    v = [r['held'] for r in res if r['TS'] == t]
    print('  TS %+d: types1-5 %s  all %d/%d' % (t, ' '.join(per), sum(v), len(v)))
sm = [r for r in res if r['scen'] in (1, 2) and r['TS'] in (-2, 2)]
report(sm, 'batch 7 slow+medium TS-2 vs +2 (first crossing)')

print('\nTS twig takeoffs in time order (n, time, TS, type, perched z, turn, held, frozen at clear, overlap):')
for r in sorted(res, key=lambda r: r['n']):
    print(
        '  %3d %s TS %+d type %d  zper %4.0f  turn %5.1f  held %d  frz %d  ov %s'
        % (r['n'], r['t0'], r['TS'], r['scen'], r['zper'], r['turn'], r['held'], r['frz'], r['ov'])
    )

print('\nwithin-block time trend (first vs second half of each TS block, all types):')
for t in (-2, 0, 2):
    v = sorted([r for r in res if r['TS'] == t], key=lambda r: r['n'])
    h = len(v) // 2
    print(
        '  TS %+d: first half %d/%d, second half %d/%d'
        % (t, sum(r['held'] for r in v[:h]), h, sum(r['held'] for r in v[h:]), len(v) - h)
    )
print('\nTS +2 by geometry (perched z < 920 vs >= 920):')
for lab, sel in (('near', lambda r: r['zper'] < 920), ('far', lambda r: r['zper'] >= 920)):
    v = [r for r in res if r['TS'] == 2 and sel(r)]
    print(
        '  %s: n %d held %d  types %s  zper %s'
        % (
            lab,
            len(v),
            sum(r['held'] for r in v),
            collections.Counter(r['scen'] for r in v),
            [int(r['zper']) for r in v],
        )
    )
# perched distance jumps in the TS twig series
print('\nperched-z jumps > 20 mm between consecutive flights (whole session):')
for a, b in zip(FL, FL[1:]):
    if not np.isnan(a['zper']) and not np.isnan(b['zper']) and abs(b['zper'] - a['zper']) > 20:
        print(
            '  flights %d->%d (%s->%s, af_bird tk %d->%d, TS %+d->%+d): %+.0f mm  turn %.1f -> %.1f'
            % (
                a['n'],
                b['n'],
                a['t0'],
                b['t0'],
                a['tk'],
                b['tk'],
                a['TS'],
                b['TS'],
                b['zper'] - a['zper'],
                a['turn'],
                b['turn'],
            )
        )
# clean (no twig) runs: box on bird at the still nearest the twig-clear time (slow ~360 ms, medium ~264 ms)
print(
    '\nno-twig baseline: box on bird (primary rule) at the first still >= typical clear time; batch 7 clean vs twig runs'
)
clr = {1: 360, 2: 264}
for lab, sel in (
    ('clean TS0 AD0', lambda f: not f['twig'] and f['TS'] == 0 and f['AD'] == 0),
    ('clean all', lambda f: not f['twig']),
    ('twig TS-2', lambda f: f['twig'] and f['TS'] == -2 and f['AD'] == 0),
    ('twig TS0', lambda f: f['twig'] and f['TS'] == 0 and f['AD'] == 0),
    ('twig TS+2', lambda f: f['twig'] and f['TS'] == 2 and f['AD'] == 0),
):
    out = []
    for sc in (1, 2):
        v = []
        for f in FL:
            if f['scen'] != sc or not sel(f):
                continue
            s = flight_stills(f['fl'])
            d = next((d for d in s if d['t_ms'] >= clr[sc]), None)
            if d is not None:
                v.append(on_bird(d))
        out.append('%s %d/%d' % (('slow', 'medium')[sc - 1], sum(v), len(v)))
    print('  %-14s %s' % (lab, '  '.join(out)))
