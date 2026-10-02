"""Batch 15 vs batch 7 (cross-session): perched distance drift/jumps, bird size in frame, box lag windows by type,
first box-loss time vs twig timing, twig cost vs no-twig baseline, slow TS+2 across batches."""

import collections
import numpy as np
from vlib import *
from v2_primary import outcome, report


def flights(batch):
    rows = load(batch)
    out = []
    for k, fl in enumerate(flights_by_time(rows)):
        per = [d for d in fl if d['t_ms'] < 0 and d['z_head_mm'] is not None]
        s = flight_stills(fl, 'T')
        out.append(
            dict(
                n=k + 1,
                TS=fl[0]['TS'],
                AD=fl[0]['AD'],
                scen=int(fl[0]['scen']),
                fl=fl,
                s=s,
                twig=any((d['occl'] or 0) > 0 for d in fl),
                zper=np.median([d['z_head_mm'] for d in per]) if per else np.nan,
                turn=np.median([d['screen_turn'] for d in fl if d['screen_turn'] is not None]),
                bpx=np.median([d['bird_px'] / float(d['img_w']) * 1000 for d in per if d['bird_px']])
                if per
                else np.nan,
            )
        )
    return out


b15 = flights('batch15')
b7 = flights('batch7')
m15 = [f for f in b15 if f['n'] >= 5]

print('=== batch 15 perched distance per flight ===')
z = [f['zper'] for f in b15]
jumps = [
    (b15[k]['n'], b15[k + 1]['n'], z[k + 1] - z[k])
    for k in range(len(z) - 1)
    if not np.isnan(z[k]) and not np.isnan(z[k + 1])
]
print(
    '  first/last perched z: %.0f / %.0f ; min %.0f max %.0f'
    % (np.nanmin(z[:5]), np.nanmax(z[-5:]), np.nanmin(z), np.nanmax(z))
)
print('  largest |jump| between consecutive flights: %s' % sorted(jumps, key=lambda j: -abs(j[2]))[:4])
print('  turn range %.1f..%.1f' % (min(f['turn'] for f in b15), max(f['turn'] for f in b15)))
for t in (-2, 2):
    print(
        '  TS %+d perched z median %.0f  bird px per 1000 px width (perched) %.1f'
        % (
            t,
            np.nanmedian([f['zper'] for f in m15 if f['TS'] == t]),
            np.nanmedian([f['bpx'] for f in m15 if f['TS'] == t]),
        )
    )

print('\n=== bird size in frame (perched, body px per 1000 px image width) ===')
tw7 = [f for f in b7 if f['twig'] and f['AD'] == 0]
for lab, g in (
    ('b7 twig TS-2', [f for f in tw7 if f['TS'] == -2]),
    ('b7 twig TS0', [f for f in tw7 if f['TS'] == 0]),
    ('b7 twig TS+2', [f for f in tw7 if f['TS'] == 2]),
    ('b7 clean', [f for f in b7 if not f['twig']]),
    ('b15 all', m15),
):
    print(
        '  %-13s bird %.1f  perched z %.0f  turn %.1f'
        % (
            lab,
            np.nanmedian([f['bpx'] for f in g]),
            np.nanmedian([f['zper'] for f in g]),
            np.median([f['turn'] for f in g]),
        )
    )

print('\n=== box lag (af_lag_ms, on-bird single boxes) by window, slow+medium only, per-takeoff medians ===')


def lagw(g, lo, hi, sc):
    v = []
    for f in g:
        if f['scen'] != sc:
            continue
        x = [d['af_lag_ms'] for d in f['s'] if lo <= d['t_ms'] < hi and d['af_lag_ms'] is not None]
        if x:
            v.append(np.median(x))
    return np.median(v) if v else np.nan, len(v)


for lab, g in (
    ('b7 twig TS-2', [f for f in tw7 if f['TS'] == -2]),
    ('b7 twig TS0', [f for f in tw7 if f['TS'] == 0]),
    ('b7 twig TS+2', [f for f in tw7 if f['TS'] == 2]),
    ('b7 clean (TS0)', [f for f in b7 if not f['twig']]),
    ('b15 TS-2', [f for f in m15 if f['TS'] == -2]),
    ('b15 TS+2', [f for f in m15 if f['TS'] == 2]),
):
    print(
        '  %-15s' % lab,
        '  '.join(
            '%s %d-%d: %.0f ms (n%d)' % (('slow', 'med')[sc - 1], lo, hi, *lagw(g, lo, hi, sc))
            for sc in (1, 2)
            for lo, hi in ((100, 200),)
        ),
    )

print('\n=== first box-off still (primary on-bird rule) vs twig-A start, medium and slow ===')


def first_off(f):
    return next((d['t_ms'] for d in f['s'] if not on_bird(d)), 600)


for lab, g in (
    ('b7 clean (TS0, no twigs)', [f for f in b7 if not f['twig']]),
    ('b15 (twigs)', m15),
    ('b7 twig TS-2/0', [f for f in tw7 if f['TS'] in (-2, 0)]),
    ('b7 twig TS+2', [f for f in tw7 if f['TS'] == 2]),
):
    for sc in (1, 2):
        v = sorted(first_off(f) for f in g if f['scen'] == sc)
        print(
            '  %-26s %s: n %2d  first box-off median %.0f  IQR %.0f-%.0f  share lost before 250 ms %.0f%%  before 330 ms %.0f%%'
            % (
                lab,
                ('slow', 'medium')[sc - 1],
                len(v),
                np.median(v),
                np.percentile(v, 25),
                np.percentile(v, 75),
                100 * np.mean(np.array(v) < 250),
                100 * np.mean(np.array(v) < 330),
            )
        )
# in batch 15: first loss before, during or at the end of twig A
print('\n  batch 15: where does the first box-off still fall relative to twig A?')
for sc in (1, 2):
    for t in (-2, 2):
        c = collections.Counter()
        for f in m15:
            if f['scen'] != sc or f['TS'] != t:
                continue
            s = f['s']
            i, j = crossings(s)[0]
            k = next((q for q, d in enumerate(s) if not on_bird(d)), None)
            c[
                'never'
                if k is None
                else 'before A'
                if k < i
                else 'during A'
                if k < j
                else 'first clear'
                if k == j
                else 'later'
            ] += 1
        print('   %s TS %+d: %s' % (('slow', 'medium')[sc - 1], t, dict(c)))

print('\n=== slow TS +2, first crossing held: batch 7 vs batch 15 (cross-session) ===')


def held_first(g):
    out = []
    for f in g:
        o = outcome(f['fl'])[0]
        if o:
            out.append(bool(o['held']))
    return out


a = held_first([f for f in tw7 if f['TS'] == 2 and f['scen'] == 1])
b = held_first([f for f in m15 if f['TS'] == 2 and f['scen'] == 1])
print(
    '  b7 %d/%d  b15 %d/%d  Fisher p %.4f' % (sum(a), len(a), sum(b), len(b), fisher2(sum(a), len(a), sum(b), len(b)))
)
a = held_first([f for f in tw7 if f['TS'] == -2 and f['scen'] == 1])
b = held_first([f for f in m15 if f['TS'] == -2 and f['scen'] == 1])
print('  slow TS-2: b7 %d/%d  b15 %d/%d' % (sum(a), len(a), sum(b), len(b)))
for sc in (2,):
    for t in (-2, 0, 2):
        a = held_first([f for f in tw7 if f['TS'] == t and f['scen'] == sc])
        print('  medium TS %+d b7: %d/%d' % (t, sum(a), len(a)), end=';')
    b = held_first([f for f in m15 if f['scen'] == sc])
    print('  medium b15 both TS %d/%d' % (sum(b), len(b)))

print('\n=== descriptive pooling b7 (slow/medium, TS -2 vs +2) + b15, strata batch x type (not pre-planned) ===')
tabs = []
for g, lab in ((tw7, 'b7'), (m15, 'b15')):
    for sc in (1, 2):
        a = held_first([f for f in g if f['TS'] == -2 and f['scen'] == sc])
        c = held_first([f for f in g if f['TS'] == 2 and f['scen'] == sc])
        tabs.append((sum(a), len(a), sum(c), len(c)))
e = exact_strat(tabs)
rd = mh_rd(tabs)
print('  tables', tabs, ' MH RD %+.1f [%+.1f, %+.1f]  exact p %.3f' % (100 * rd[0], 100 * rd[1], 100 * rd[2], e['p2']))
