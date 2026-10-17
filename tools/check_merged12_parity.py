#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parity of the runtime merged12 (field/merged.py) with eagle's prototype on the cached rows of the refit scratch folder.

usage: python tools/check_merged12_parity.py <ref.json> [<refit scratch folder>]

ref.json is written by running the prototype (notes/eagle/proto/2026-10-18-levels4.py, from a checkout with merged11z, whose
constants it was fitted with) over the cached rows: valset/afbox3.json (the validation set, AF box, bursts = folders),
valR/scores.json (set R, judged crop) and val/scores.json (stacks H and C); per burst the frame names, the airy discs used, u_hat,
p and the levels of options A and B. This script scores the same frames with the runtime burst_explain and prints the largest
differences in u_hat and p (to be below 1e-9), the number of level mismatches (to be 0) and the level shares of both options
beside the spec's. The refit scratch folder defaults to ../magpie-data/_scratch/refit-2026-10-18 beside the repository."""

import json
import math
import os
import sys
from collections import Counter

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, REPO)
from field import merged  # noqa: E402

LV = ('sharp', 'likely', 'soft', 'verysoft')
SPEC = {
    ('valset', 'A'): '5.3 / 12.2 / 35.6 / 46.9',
    ('valset', 'B'): '15.5 / 32.6 / 39.7 / 12.2',
    ('R', 'A'): '9.3 / 18.8 / 39.2 / 32.8',
    ('R', 'B'): '27.1 / 37.1 / 22.3 / 13.5',
}


def frames_of(scratch, st, key, names):
    """the cached input rows of one burst, in the reference's order"""
    if st == 'valset':
        d = json.load(open(os.path.join(scratch, 'valset', 'afbox3.json')))
        return [dict(d[n], fa_p=d[n].get('lib_p')) for n in names]
    f = 'valR/scores.json' if st == 'R' else 'val/scores.json'
    return json.load(open(os.path.join(scratch, f)))[key]['frames']


def main():
    ref = json.load(open(sys.argv[1]))
    scratch = (
        sys.argv[2]
        if len(sys.argv) > 2
        else os.path.join(os.path.dirname(REPO), 'magpie-data', '_scratch', 'refit-2026-10-18')
    )
    cache = {}
    du = dp = 0.0
    bad = {'A': 0, 'B': 0}
    cnt = Counter()
    n = nu = 0
    for r in ref:
        st, key = r['set'], r['key']
        key_c = (st, key)
        if key_c not in cache:
            cache[key_c] = frames_of(scratch, st, key, r['names'])
        fr = cache[key_c]
        feats = [dict(f, airy=a) for f, a in zip(fr, r['airy'])]
        for opt in 'AB':
            merged.LEVEL_SET = opt
            res = merged.burst_explain(feats)
            for k, (e, uh, p, lv) in enumerate(zip(res, r['uhat'], r['p'], r['lv' + opt])):
                if uh is None:
                    bad[opt] += lv != 'withheld'
                    continue
                if opt == 'A':
                    du, dp = max(du, abs(e['uhat'] - uh)), max(dp, abs(e['p'] - p))
                    n += 1
                bad[opt] += LV[lv] != e['level']
                cnt[(st, opt, e['level'])] += 1
    print(
        f'frames scored {n}; max |u_hat - proto| {du:.3g}; max |p - proto| {dp:.3g}; level mismatches A {bad["A"]} B {bad["B"]}'
    )
    for st in ('valset', 'R', 'stack'):
        for opt in 'AB':
            t = sum(cnt[(st, opt, x)] for x in LV)
            sh = ' / '.join(f'{100 * cnt[(st, opt, x)] / max(t, 1):.1f}' for x in LV)
            print(f'  {st:7s} option {opt}: {sh} (n {t}); spec {SPEC.get((st, opt), "-")}')
    return 0 if du < 1e-9 and dp < 1e-9 and not any(bad.values()) else 1


if __name__ == '__main__':
    sys.exit(main())
