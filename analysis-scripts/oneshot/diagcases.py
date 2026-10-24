#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- the owner's diagnostic cases (testsets/diag-2026-10/CASES.txt) per arm.

ACCEPTANCE ONLY, never a tuning target: prints the level and S of each named frame under A0 (the runtime, in its real burst) and every
cfg, and PASS / FAIL against the owner's verdict written in CASES (sharp = S >= 74; soft = level soft or very soft; order = burst logit (A0) or -u_fb (arms) higher).
Frames are resolved by explicit file name inside the diag folder; a frame without a rated record is a FAIL (never skipped).
Rows 0522 ("does look kinda soft") and the motion cases 0009 / 0004 have no level rule here: levels are listed, no verdict (motion is out
of scope of the refit and not changed).

usage: diagcases.py --work DIR --sub diag --cfg A1 --cfg A2 ... [--coefs F]"""

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import arms  # noqa: E402
import evalarms  # noqa: E402

from field import merged  # noqa: E402

SHARP = (
    '0348',
    '0491',
    '1145',
    '1343',
    '1262',
    '1969',
    '1966',
    '2193',
    '2191',
    '0031',
    '0032',
    '0608',
    '0609',
    '0010',
)  # owner: sharp
SOFT = ('0805',)  # owner: soft
ORDER = (('1262', '1261'), ('1969', '1966'), ('0609', '0608'))  # owner: first above second
INFO = ('0522', '0009', '0004', '1261')  # listed without a verdict


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--work', required=True)
    ap.add_argument('--sub', default='diag')
    ap.add_argument('--cfg', action='append', default=[])
    ap.add_argument('--coefs')
    a = ap.parse_args()
    coefs = json.load(open(a.coefs, encoding='utf-8')) if a.coefs else None
    recs = evalarms.load(a.work, a.sub)
    by = {r['key'].split('/')[-1]: k for k, r in enumerate(recs)}
    cfgs = ['A0'] + a.cfg
    lv = {'A0': np.array([merged.LEVELS.index(r['level']) for r in recs])}
    sc = {'A0': np.array([r['score'] for r in recs])}
    rk = {
        'A0': np.array([r['logit'] for r in recs])
    }  # order key, higher = sharper: A0 the burst logit (p_blur3 = P(D < 3 px)), arms -u_fb (own readings)
    for c in a.cfg:
        lv[c], sc[c] = evalarms.arm_levels(recs, c, coefs)
        arm, _, sw = c.partition(':')
        cf = fill = None
        if arm == 'A2':
            cf, fill = np.array(coefs[sw or 'none']['coef']), tuple(coefs[sw or 'none']['fill'])
        rk[c] = -arms.levels([r['feats'] for r in recs], arm, cf, fill, sw or None)['u_fb']
    print('| frame | path | ' + ' | '.join(cfgs) + ' |')
    print('|---|---|' + '---|' * len(cfgs))
    fails = {c: [] for c in cfgs}
    for f in sorted(set(SHARP + SOFT + INFO + tuple(x for p in ORDER for x in p))):
        k = by.get(f'R52_{f}.CR3')
        if k is None:
            print(f'| {f} | MISSING | ' + ' | '.join('FAIL (no record)' for _ in cfgs) + ' |')
            for c in cfgs:
                if f in SHARP + SOFT:
                    fails[c].append(f)
            continue
        cells = []
        for c in cfgs:
            v = f'{merged.LEVELS[lv[c][k]]} {sc[c][k]:.1f}'
            if f in SHARP:
                ok = sc[c][k] >= 74
            elif f in SOFT:
                ok = lv[c][k] >= 2
            else:
                ok = None
            if ok is not None and not ok:
                fails[c].append(f)
            cells.append(v + ('' if ok is None else (' PASS' if ok else ' FAIL')))
        print(f'| {f} | {"edge" if recs[k]["has_edge"] else "fallback"} | ' + ' | '.join(cells) + ' |')
    for hi, lo in ORDER:
        cells = []
        for c in cfgs:
            kh, kl = by.get(f'R52_{hi}.CR3'), by.get(f'R52_{lo}.CR3')
            if kh is None or kl is None:
                cells.append('FAIL (no record)')
                fails[c].append(f'{hi}>{lo}')
                continue
            ok = rk[c][kh] > rk[c][kl]
            if not ok:
                fails[c].append(f'{hi}>{lo}')
            cells.append(f'{rk[c][kh]:.2f} vs {rk[c][kl]:.2f} ' + ('PASS' if ok else 'FAIL'))
        print(f'| order {hi} > {lo} (by logit / -u_fb) | - | ' + ' | '.join(cells) + ' |')
    for c in cfgs:
        print(f'{c}: {len(fails[c])} FAIL {fails[c]}')


if __name__ == '__main__':
    main()
