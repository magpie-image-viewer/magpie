"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): tables from cardshift.json (burst vs alone levels of the
whole card). usage: python cardreport.py cardshift.json"""

import json
import os
import sys
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import envpaths  # noqa: E402

E = envpaths.eagle()
LV = ('sharp', 'likely', 'soft', 'vsoft')
SIX = (
    '102/R52_1071.CR3',
    '102/R52_1733.CR3',
    '102/R52_1595.CR3',
    '101/R52_0214.CR3',
    '101/R52_0392.CR3',
    '102/R52_0435.CR3',
)


def pct(a):
    a = np.asarray(a, float)
    return ' '.join('%+.2f' % v for v in np.percentile(a, [0, 5, 25, 50, 75, 95, 100])) if len(a) else '-'


def main():
    d = json.load(open(sys.argv[1]))
    v = list(d.values())
    # check against eagle's stored shipped levels (main 5257188) for the same frames
    lev = json.load(open(os.path.join(E, 'levels.json')))
    both = [
        (x, lev[x['id']]) for x in v if x['set'] == 'card' and x['id'] in lev and lev[x['id']].get('s_S') is not None
    ]
    bad = [x['id'] for x, e in both if abs(x['S_b'] - e['s_S']) > 1e-6]
    bad1 = [x['id'] for x, e in both if e.get('s_S1') is not None and abs(x['S_a'] - e['s_S1']) > 1e-6]
    print(
        f'check vs eagle levels.json: {len(both)} frames, burst S differs on {len(bad)}, alone S differs on {len(bad1)}'
    )
    print(
        'bursts:',
        len({(x['set'], x['burst']) for x in v}),
        'burst size median',
        int(np.median([x['n_burst'] for x in v])),
        'single-frame bursts',
        sum(1 for x in v if x['n_burst'] == 1),
    )
    for name, sel in (('edge path', [x for x in v if x['edge']]), ('fallback path', [x for x in v if not x['edge']])):
        ch = [x for x in sel if x['lv_a'] != x['lv_b']]
        worse = [x for x in ch if x['lv_a'] > x['lv_b']]
        better = [x for x in ch if x['lv_a'] < x['lv_b']]
        dS = [x['S_a'] - x['S_b'] for x in sel]
        du = [x['u_a'] - x['u_b'] for x in sel]
        print(f'{name}: n={len(sel)}  level changes {len(ch)} (alone better {len(better)}, alone worse {len(worse)})')
        print('   transitions burst->alone:', dict(Counter(f'{LV[x["lv_b"]]}->{LV[x["lv_a"]]}' for x in ch)))
        print('   S alone - S burst  min/5/25/50/75/95/max:', pct(dS))
        print('   u_abs alone - burst min/5/25/50/75/95/max:', pct(du), ' max |du| %.2e' % max(abs(t) for t in du))
        print('   cap reason differs alone vs burst:', sum(1 for x in sel if x['capped'] != x['cap_a']))
    print('the six owner-sharp fallback frames of the brief (burst of the card vs alone):')
    for k in SIX:
        x = d.get('card:' + k)
        if x:
            print(
                f"  {k:18s} burst {x['burst']:4d} n={x['n_burst']:3d} edge={int(x['edge'])} cap={x['capped'] or '-':8s} u {x['u_b']:5.2f} -> {x['u_a']:5.2f}  S {x['S_b']:5.1f} -> {x['S_a']:5.1f}  {LV[x['lv_b']]} -> {LV[x['lv_a']]}"
            )
    print('level shares, burst (main) vs one-shot fallback (fallback frames alone, edge frames as is):')
    for name, sel in (('whole card', v), ('fallback path', [x for x in v if not x['edge']])):
        cb = Counter(x['lv_b'] for x in sel)
        ca = Counter(x['lv_a'] if not x['edge'] else x['lv_b'] for x in sel)
        n = len(sel)
        print(
            '  %-14s n=%d  before' % (name, n),
            ' '.join(f'{LV[i]} {100 * cb[i] / n:4.1f}%' for i in range(4)),
            ' after',
            ' '.join(f'{LV[i]} {100 * ca[i] / n:4.1f}%' for i in range(4)),
        )
    fb = [x for x in v if not x['edge']]
    print(
        'fallback frames changing level vs main-in-burst:', sum(1 for x in fb if x['lv_a'] != x['lv_b']), 'of', len(fb)
    )
    print('whole card frames changing level:', sum(1 for x in fb if x['lv_a'] != x['lv_b']), 'of', len(v))
    # fallback frames by burst size
    for lo, hi in ((1, 1), (2, 9), (10, 29), (30, 999)):
        s = [x for x in fb if lo <= x['n_burst'] <= hi]
        if s:
            print(
                f'  fallback, burst size {lo}-{hi}: n={len(s)} level changes {sum(1 for x in s if x["lv_a"] != x["lv_b"])}  median dS {np.median([x["S_a"] - x["S_b"] for x in s]):+.1f}'
            )


if __name__ == '__main__':
    main()
