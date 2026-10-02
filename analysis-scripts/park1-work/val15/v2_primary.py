"""Primary test re-derived: first eligible twig crossing per takeoff, held = on bird at first clear still."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import collections, csv, sys
import numpy as np
from vlib import *

rows = load('batch15')
fls = flights_by_time(rows)


def outcome(fl, thr=0.25, excl_frozen=True, order='t', occ_thr=0.0, k_clear=1, rule='first_clear', need_single=True):
    """returns dict for the first eligible crossing, or None"""
    seq = flight_stills(fl, order)
    ob = lambda d: on_bird(d, thr, need_single, excl_frozen)
    obp = lambda d: on_bird(d, 0.25, True, True)  # eligibility always uses the primary on-bird rule
    cr = crossings(seq, occ_thr)
    allc = []
    for ci, (i, j) in enumerate(cr):
        if i > 0 and obp(seq[i - 1]) and j < len(seq):
            clear = seq[j : j + k_clear]
            if rule == 'first_clear':
                held = ob(seq[j])
            elif rule == 'both2':  # on at both the 1st and 2nd clear still
                held = all(ob(d) for d in seq[j : j + 2]) and len(seq) >= j + 2
            elif rule == 'either2':  # on at the 1st or 2nd clear still
                held = any(ob(d) for d in seq[j : j + 2])
            elif rule == 'maj3':  # on at >= 2 of the first 3 clear stills
                held = sum(ob(d) for d in seq[j : j + 3]) >= 2
            allc.append(
                dict(
                    ci=ci,
                    i=i,
                    j=j,
                    held=held,
                    t0=seq[i]['t_ms'],
                    t1=seq[j]['t_ms'],
                    nocc=j - i,
                    maxocc=max(d['occl'] for d in seq[i:j]),
                    ov_clear=seq[j]['af_overlap'],
                    frz_clear=seq[j]['af_frozen'],
                    rel_clear=seq[j]['af_box_rel'],
                    file=seq[j]['file'],
                    ov2=[d['af_overlap'] for d in seq[j : j + 3]],
                    bx=None,
                )
            )
    return (allc[0] if allc else None), allc, cr, seq


def table(res, key='held'):
    tabs = []
    for sc in (1, 2):
        a = sum(r[key] for r in res if r['TS'] == -2 and r['scen'] == sc)
        n1 = sum(1 for r in res if r['TS'] == -2 and r['scen'] == sc)
        c = sum(r[key] for r in res if r['TS'] == 2 and r['scen'] == sc)
        n2 = sum(1 for r in res if r['TS'] == 2 and r['scen'] == sc)
        tabs.append((a, n1, c, n2))
    return tabs


def report(res, label, key='held'):
    tabs = table(res, key)
    e = exact_strat(tabs)
    rd = mh_rd(tabs)
    A = sum(t[0] for t in tabs)
    N1 = sum(t[1] for t in tabs)
    Cc = sum(t[2] for t in tabs)
    N2 = sum(t[3] for t in tabs)
    per = '  '.join('%s %d/%d vs %d/%d' % (('slow', 'med')[k], *tabs[k]) for k in range(2))
    print(
        '%-46s TS-2 %2d/%2d  TS+2 %2d/%2d  MH RD %+5.1f [%+5.1f, %+5.1f]  exact p %.3f  (%s)'
        % (label, A, N1, Cc, N2, 100 * rd[0], 100 * rd[1], 100 * rd[2], e['p2'], per)
    )
    return tabs, e, rd


if __name__ == '__main__':
    res = []
    for k, fl in enumerate(fls):
        o, allc, cr, seq = outcome(fl)
        res.append(
            dict(
                flight=k + 1,
                TS=fl[0]['TS'],
                scen=int(fl[0]['scen']),
                o=o,
                allc=allc,
                ncross=len(cr),
                held=bool(o['held']) if o else None,
                elig=o is not None,
            )
        )
    main = [r for r in res if r['flight'] >= 5]
    print('flights 5-84:', len(main), ' eligible:', sum(r['elig'] for r in main))
    print('first eligible crossing index (0 = first occluded run):', collections.Counter(r['o']['ci'] for r in main))
    print('number of occluded runs per takeoff:', collections.Counter(r['ncross'] for r in main))
    tabs, e, rd = report(main, 'PRIMARY (first eligible crossing)')
    print('  exact: S=%d E=%.2f p2=%.4f mid-p=%.4f P(S>=obs)=%.4f' % (e['S'], e['E'], e['p2'], e['midp2'], e['p_ge']))
    for k, (a, n1, c, n2) in enumerate(tabs):
        d, lo, hi = newcombe(a, n1, c, n2)
        print(
            '  %s newcombe %+.1f [%+.1f, %+.1f]  fisher p %.3f'
            % (('slow', 'medium')[k], 100 * d, 100 * lo, 100 * hi, fisher2(a, n1, c, n2))
        )
    # check exact test implementation on batch 7's 6/16 vs 0/16 (Fisher p = 0.018)
    print('  implementation check: fisher 6/16 vs 0/16 p = %.4f' % fisher2(6, 16, 0, 16))
    allf = [r for r in res if r['elig']]
    report(allf, 'all 84 flights')
    # diff vs analyst's prim15.csv
    try:
        an = {}
        for r in csv.DictReader(open(f'{PATHS.REPO}/analysis-scripts/an15/prim15.csv')):
            an[r.get('idx') or r.get('flight') or r.get('order')] = r
        print('\nanalyst prim15.csv columns:', list(next(iter(an.values())).keys()))
    except Exception as ex:
        print('prim15 read fail', ex)
    with open('prim_val15.csv', 'w') as f:
        w = csv.writer(f)
        w.writerow(
            [
                'flight',
                'TS',
                'scen',
                'held',
                't_occ0',
                't_clear',
                'nocc',
                'maxocc',
                'ov_clear',
                'frz_clear',
                'rel_clear',
                'ov_next3',
                'file_clear',
            ]
        )
        for r in res:
            o = r['o']
            w.writerow(
                [
                    r['flight'],
                    r['TS'],
                    r['scen'],
                    int(r['held']) if o else '',
                    o and o['t0'],
                    o and o['t1'],
                    o and o['nocc'],
                    o and o['maxocc'],
                    o and o['ov_clear'],
                    o and o['frz_clear'],
                    o and o['rel_clear'],
                    o and '/'.join(str(x) for x in o['ov2']),
                    o and o['file'],
                ]
            )
