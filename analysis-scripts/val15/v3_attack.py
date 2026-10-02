"""Attacks on the batch 15 primary: crossing geometry, threshold dips, 2-still definitions, ordering, frozen
handling, recovery, second bird, clustering by run, distance.
NOTE: the both2 / maj3 variants in section 3 read seq[j+1..] even when that still is behind twig B (11 medium
takeoffs have one clear still between the twigs); v4_outcomes.py has the twig-B-aware versions used in the review."""

import collections, math
import numpy as np
from vlib import *
from v2_primary import outcome, report, table

rows = load('batch15')
fls = flights_by_time(rows)
rng = np.random.default_rng(15)
FL = [dict(flight=k + 1, TS=fl[0]['TS'], scen=int(fl[0]['scen']), fl=fl) for k, fl in enumerate(fls)]
main = [f for f in FL if f['flight'] >= 5]

print('=== 1. crossing geometry: where along the path are the occluded runs? ===')
# perch position: median decoded bx,by of perched stills (t<0); path distance in canvas heights
pos = collections.defaultdict(list)
for f in main:
    fl = f['fl']
    per = [d for d in fl if d['t_ms'] < 0]
    asp = np.median([float(d['aspect']) for d in fl])
    seq = flight_stills(fl)
    # decode positions are not in the CSV; use bird_box centre in image px relative to the t=0 still, in body px
    ref = seq[0]

    def ctr(d):
        x0, y0, x1, y1 = map(float, d['bird_box'].split(','))
        return (x0 + x1) / 2, (y0 + y1) / 2

    cx0, cy0 = ctr(ref)
    bpx = ref['bird_px']
    for ci, (i, j) in enumerate(crossings(seq)):
        cx, cy = ctr(seq[i])
        ex, ey = ctr(seq[j - 1])
        pos[(len(crossings(seq)), ci)].append(
            (
                math.hypot(cx - cx0, cy - cy0) / bpx,
                math.hypot(ex - cx0, ey - cy0) / bpx,
                seq[i]['t_ms'],
                seq[j - 1]['t_ms'],
                j - i,
                f['scen'],
            )
        )
for k in sorted(pos):
    v = np.array([p[:5] for p in pos[k]])
    print(
        '  runs/takeoff=%d run#%d: n=%2d  start %.2f-%.2f body-h from t0 pos, end %.2f-%.2f; t_start %d-%d ms; stills %d-%d'
        % (
            k[0],
            k[1],
            len(v),
            v[:, 0].min(),
            v[:, 0].max(),
            v[:, 1].min(),
            v[:, 1].max(),
            v[:, 2].min(),
            v[:, 2].max(),
            v[:, 4].min(),
            v[:, 4].max(),
        )
    )
one = [f for f in main if len(crossings(flight_stills(f['fl']))) == 1]
for f in one:
    s = flight_stills(f['fl'])
    print(
        '  takeoff with 1 run: flight',
        f['flight'],
        'TS',
        f['TS'],
        'scen',
        f['scen'],
        'occl seq',
        [d['occl'] for d in s],
        'last t',
        s[-1]['t_ms'],
    )
# occl gaps: any run separated by a single clear still (split crossings)?
split = 0
for f in main:
    s = flight_stills(f['fl'])
    cr = crossings(s)
    for (i1, j1), (i2, j2) in zip(cr, cr[1:]):
        if i2 - j1 <= 1:
            split += 1
            print('  run split by <=1 clear still: flight', f['flight'], [d['t_ms'] for d in s[j1 - 1 : i2 + 1]])
print('  runs separated by <= 1 clear still:', split)
print('  occl values seen:', sorted(collections.Counter(d['occl'] for d in rows).items()))

print('\n=== 2. launch before twig A: box on bird in every flight still before the first occluded still ===')
bad = 0
for f in main:
    s = flight_stills(f['fl'])
    i = crossings(s)[0][0]
    if not all(on_bird(d) for d in s[:i]):
        bad += 1
print('  takeoffs with any off/frozen/multi still before twig A:', bad, 'of', len(main))

print('\n=== 3. outcome definitions (validator) ===')
defs = [
    ('primary', {}),
    ('capture-time order instead of t_ms order', dict(order='T')),
    ('overlap only (af_compare)', dict(excl_frozen=False, need_single=False)),
    ('held = on at 1st AND 2nd clear still', dict(rule='both2')),
    ('held = on at 1st OR 2nd clear still', dict(rule='either2')),
    ('held = on at >=2 of first 3 clear stills', dict(rule='maj3')),
    ('thr 0.15', dict(thr=0.15)),
    ('thr 0.35', dict(thr=0.35)),
    ('occlusion = occl >= 0.29 (2/7)', dict(occ_thr=0.2)),
]
store = {}
for lab, kw in defs:
    res = []
    for f in main:
        o, allc, cr, seq = outcome(f['fl'], **kw)
        if o is None:
            continue
        res.append(dict(TS=f['TS'], scen=f['scen'], held=bool(o['held']), flight=f['flight'], o=o))
    store[lab] = res
    report(res, lab)
prim = {r['flight']: r for r in store['primary']}
for lab in store:
    ch = [r['flight'] for r in store[lab] if r['flight'] in prim and r['held'] != prim[r['flight']]['held']]
    print('  %-46s outcomes changed vs primary: %d %s' % (lab, len(ch), ch[:12]))

print('\n=== 4. how close to the 0.25 threshold are the first-clear-still overlaps? ===')
ov = [
    (r['o']['ov_clear'] or 0, r['TS'], r['scen'], r['held'], r['o']['frz_clear'], r['o']['rel_clear'])
    for r in store['primary']
]
for lo, hi in [(0, 0.001), (0.001, 0.1), (0.1, 0.25), (0.25, 0.4), (0.4, 0.7), (0.7, 1.01)]:
    sel = [o for o in ov if lo <= o[0] < hi]
    print(
        '  overlap [%.2f,%.2f): n=%2d  TS-2 %d  TS+2 %d  frozen %d'
        % (lo, hi, len(sel), sum(o[1] == -2 for o in sel), sum(o[1] == 2 for o in sel), sum(o[4] == 1 for o in sel))
    )
near = [o for o in ov if 0.1 <= o[0] < 0.4]
print('  within 0.10-0.40 (could flip with a small threshold change):', len(near), [(o[0], o[1], o[2]) for o in near])

print('\n=== 5. what is the box doing at the first clear still (not held) and later ===')
for ts_ in (-2, 2):
    for sc in (1, 2):
        sel = [r for r in store['primary'] if r['TS'] == ts_ and r['scen'] == sc and not r['held']]
        tags = collections.Counter()
        back = []
        for r in sel:
            f = FL[r['flight'] - 1]
            s = flight_stills(f['fl'])
            j = r['o']['j']
            d = s[j]
            if d['af_mode'] != 'single':
                tags['multi'] += 1
            elif d['af_frozen'] == 1:
                tags['frozen'] += 1
            elif (d['af_overlap2'] or 0) >= 0.25:
                tags['bird2'] += 1
            elif d['af_lag_ms'] is not None:
                tags['trailing'] += 1
            else:
                tags['off'] += 1
            b = next((s[k]['t_ms'] - s[j]['t_ms'] for k in range(j, len(s)) if on_bird(s[k])), None)
            back.append(b)
        print(
            '  TS %+d %s: not held %d  %s  back on bird later: %d (ms %s)'
            % (
                ts_,
                ('slow', 'medium')[sc - 1],
                len(sel),
                dict(tags),
                sum(b is not None for b in back),
                [b for b in back if b is not None],
            )
        )

print('\n=== 6. second bird: box on bird2 at any flight still after twig A ===')
for ts_ in (-2, 2):
    n = sum(
        any((d['af_overlap2'] or 0) >= 0.25 and (d['af_overlap'] or 0) < 0.25 for d in flight_stills(f['fl']))
        for f in main
        if f['TS'] == ts_
    )
    print('  TS %+d: %d takeoffs' % (ts_, n))

print('\n=== 7. clustering by run (TS labels permuted over runs, type strata kept per takeoff) ===')
# runs in flight order over flights 5-84
runs = []
for k, g in itertools.groupby(main, key=lambda f: f['TS']):
    runs.append(list(g))
held = {r['flight']: r['held'] for r in store['primary']}


def stat(runs_ts):
    # MH RD with run-level TS labels
    res = []
    for rr, t in zip(runs, runs_ts):
        for f in rr:
            res.append(dict(TS=t, scen=f['scen'], held=held[f['flight']]))
    return mh_rd(table(res))[0]


obs_ts = [rr[0]['TS'] for rr in runs]
obs = stat(obs_ts)
perm = [stat(list(rng.permutation(obs_ts))) for _ in range(20000)]
print(
    '  runs:',
    len(runs),
    ' obs RD %+.1f  permutation p (two-sided |RD|) %.3f' % (100 * obs, np.mean(np.abs(perm) >= abs(obs) - 1e-12)),
)
# adjacent-run pairs: difference in held share
pairs = [(runs[k], runs[k + 1]) for k in range(0, len(runs) - 1, 2)]
dif = []
for a, b in pairs:
    A = [held[f['flight']] for f in (a if a[0]['TS'] == -2 else b)]
    B = [held[f['flight']] for f in (b if a[0]['TS'] == -2 else a)]
    dif.append(np.mean(A) - np.mean(B))
dif = np.array(dif)
flip = [np.mean(dif * rng.choice([-1, 1], len(dif))) for _ in range(20000)]
print(
    '  %d adjacent run pairs: mean diff %+.1f pts, favour -2 %d, +2 %d, tie %d, sign-flip p %.3f'
    % (
        len(dif),
        100 * dif.mean(),
        (dif > 0).sum(),
        (dif < 0).sum(),
        (dif == 0).sum(),
        np.mean(np.abs(flip) >= abs(dif.mean()) - 1e-12),
    )
)

print('\n=== 8. distance at the twig per TS x type (z_head at first occluded still), mm ===')
for sc in (1, 2):
    for ts_ in (-2, 2):
        z = [
            flight_stills(f['fl'])[crossings(flight_stills(f['fl']))[0][0]]['z_head_mm']
            for f in main
            if f['TS'] == ts_ and f['scen'] == sc
        ]
        dof = [
            flight_stills(f['fl'])[crossings(flight_stills(f['fl']))[0][0]]['dof_mm']
            for f in main
            if f['TS'] == ts_ and f['scen'] == sc
        ]
        print(
            '  %s TS %+d: n %d  z_head at twig median %.0f [%.0f-%.0f]  DOF %.1f'
            % (
                ('slow', 'medium')[sc - 1],
                ts_,
                len(z),
                np.median(z),
                np.percentile(z, 25),
                np.percentile(z, 75),
                np.median([x for x in dof if x]),
            )
        )
# held vs z at twig within type (logistic-free: compare medians)
for sc in (1, 2):
    for h in (True, False):
        z = [
            flight_stills(f['fl'])[crossings(flight_stills(f['fl']))[0][0]]['z_head_mm']
            for f in main
            if f['scen'] == sc and held[f['flight']] == h
        ]
        print('  %s held=%s: n %d z median %.0f' % (('slow', 'medium')[sc - 1], h, len(z), np.median(z)))

print('\n=== 9. time trend of held within type (both TS) ===')
for sc in (1, 2):
    for part, lo, hi in (('5-30', 5, 30), ('31-57', 31, 57), ('58-84', 58, 84)):
        for ts_ in (-2, 2):
            v = [held[f['flight']] for f in main if f['scen'] == sc and lo <= f['flight'] <= hi and f['TS'] == ts_]
            print('  %s flights %s TS %+d: %d/%d' % (('slow', 'medium')[sc - 1], part, ts_, sum(v), len(v)), end=';')
        print()
