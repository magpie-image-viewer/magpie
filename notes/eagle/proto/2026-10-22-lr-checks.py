#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-22). Checks of the low-ISO result (2026-10-22-lr-eval.py), run after it.
"""Checks: (1) the refit J arm orders every selection pair as the frozen merged14 J of the selection table (merged14 is the
all-rows fit of the same harness); (2) the frames with no arm reading and whether a strict listed answer touches them; (3) Green
Detail / Burst Octaves of this run against the Pair Rating page's own stored scores (pair_scores.json); (4) the primary under a
coarser cluster (a scene proxy: items of one camera folder whose first frames are within 60 file numbers); (5) the full-order
secondary with the page's review row as the stop instead of the recomputed rank_done; (6) the primary with the listed pairs that
lost a frame to a skip put back. Labels: owner picks HUMAN; everything else machine output.

usage: lr-checks.py --work DIR"""

import argparse
import importlib.util
import json
import os
import re

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('lreval', os.path.join(HERE, '2026-10-22-lr-eval.py'))
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def ht(xs, k, unit_of, keep_skipped=False):
    per = {}
    for x in xs:
        st = x['st']
        firsts = dict(st['first'])
        if keep_skipped:  # put back the listed pairs whose first answer was dropped because a frame was later skipped
            seen = set(firsts)
            for r in [r for r in x['rows'] if r['pick'] in ('L', 'R', 'T')]:
                kk = frozenset((r['a'], r['b']))
                if kk in st['listed'] and kk not in seen and kk & st['skipped']:
                    firsts[kk] = r
                    seen.add(kk)
        nd = dd = 0.0
        for kk, r in firsts.items():
            if r['pick'] == 'T' or kk not in x['sel']:
                continue
            w = 1.0 / max(float(x['sel'][kk]['pi']), 1e-3)
            i, j = x['names'].index(r['a']), x['names'].index(r['b'])
            vx, vj = M.verdict(x['u'][k], i, j, r['pick']), M.verdict(x['u']['J'], i, j, r['pick'])
            if vx is None or vj is None:
                continue
            nd += w * (vx - vj)
            dd += w
        u = unit_of(x)
        a, b = per.get(u, (0.0, 0.0))
        per[u] = (a + nd, b + dd)
    return M.ratio_boot(np.array(list(per.values()))), len(per)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    a = ap.parse_args()
    X, _rows = M.load_set(a.work)
    for x in X:
        x['st'] = M.item_state(x)
    _D, _vv, fits = M.harness(a.work, print)
    for x in X:
        x['u'] = M.item_arm_u(x, fits)
    # (1)
    same = diff = 0
    for x in X:
        for s in x['sel'].values():
            i, j = x['names'].index(s['a']), x['names'].index(s['b'])
            u = x['u']['J']
            if u[i] is None or u[j] is None:
                continue
            same += (u[i] < u[j]) == (float(s['dC_J']) > 0)
            diff += (u[i] < u[j]) != (float(s['dC_J']) > 0)
    print(
        f'(1) refit J vs frozen merged14 J (selection dC_J) on the selection pairs: same order {same}, other order {diff}'
    )
    # (2)
    miss = []
    for x in X:
        for k, fr in enumerate(x['cache']['frames']):
            if not fr or any((fr.get('arms') or {}).get(m) is None for m in M.ARMS):
                nm = x['names'][k]
                touch = sum(1 for kk, r in x['st']['first'].items() if nm in kk and r['pick'] != 'T')
                miss.append((x['it']['id'], nm, touch))
    print(
        f'(2) frames with a missing arm reading: {len(miss)}; strict first answers to listed pairs touching them: {sum(t for _a, _b, t in miss)}'
    )
    # (3)
    ps = json.load(open(os.path.join(a.work, 'in', 'pair_scores.json')))
    nm_ok = nm_n = 0
    md = []
    for e in ps.values():
        fr = e.get('frames') or []
        g = [f.get('gd_z') for f in fr]
        b = [f.get('bl_rel') for f in fr]
        for x in X:
            if not x['gdbo'] or len(x['gdbo']['gd_z']) != len(g):
                continue
            mg = x['gdbo']['gd_z']
            if all((p is None) == (q is None) and (p is None or abs(p - q) < 1e-6) for p, q in zip(g, mg)):
                nm_ok += 1
                mb = x['gdbo']['bl_rel']
                md += [abs(p - q) for p, q in zip(b, mb) if p is not None and q is not None]
                break
        nm_n += 1
    print(
        f'(3) page-stored bursts {nm_n}: GD identical to this run on {nm_ok}; BO max |diff| on them {max(md) if md else None}'
    )
    # (4)
    fx = [x for x in X if x['it']['kind'] == 'lowiso-field']
    order = sorted(fx, key=lambda x: (os.path.dirname(os.path.realpath(x['it']['frames'][0]['path'])), x['names'][0]))
    cl, last, c = {}, None, 0
    for x in order:
        d = os.path.dirname(os.path.realpath(x['it']['frames'][0]['path']))
        n = int(re.search(r'(\d{4})\.CR3$', x['names'][0]).group(1))
        if last is None or last[0] != d or n - last[1] > 60:
            c += 1
        cl[x['it']['id']] = c
        last = (d, n)
    for k in M.CAND + ('S',):
        r, nu = ht(fx, k, lambda x: cl[x['it']['id']])
        print(f'(4) scene proxy ({nu} clusters), {M.LAB[k]} - J: {M.fmt_r(r)}')
    # (6)
    for k in M.CAND:
        r, _n = ht(fx, k, lambda x: x['it']['id'], keep_skipped=True)
        print(f'(6) listed pairs lost to a skip put back, {M.LAB[k]} - J: {M.fmt_r(r)}')
    # (5)
    for k in M.CAND:
        items = []
        for x in fx:
            prs = []
            u = x['u']
            for s in x['sel'].values():
                if s['a'] in x['st']['skipped'] or s['b'] in x['st']['skipped']:
                    continue
                i, j = x['names'].index(s['a']), x['names'].index(s['b'])

                def sg(uu):
                    return 0 if uu[i] is None or uu[j] is None or uu[i] == uu[j] else (1 if uu[i] < uu[j] else -1)

                prs.append([i, j, sg(u[k]), sg(u['J'])])
            items.append(dict(n=len(x['names']), stopped=x['st']['reviewed'], comps=x['st']['comps'], pairs=prs))
        print(f'(5) full order, stop = review row, {M.LAB[k]} - J: ' + M.FO.fmt(M.FO.fullorder(items, 2000, 0)))


if __name__ == '__main__':
    main()
