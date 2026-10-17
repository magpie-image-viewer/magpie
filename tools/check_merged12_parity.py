#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parity of the runtime merged12 (field/merged.py) with eagle's v2 prototype on the cached rows of the refit scratch folder.

usage: python tools/check_merged12_parity.py <ref.json> [<refit scratch folder>]

ref.json is written by running the prototype (notes/eagle/proto/2026-10-18-merged12-v2.py with M12V2_DROP=z_fa_p,les, from a
checkout whose field/merged.py has the structure it loads) over the cached rows: valset/afbox3.json (the validation set, AF
box, bursts = folders), valR/scores.json (set R, judged crop) and val/scores.json (stacks H and C); per burst the frame names,
the airy discs used, u_hat, p and the option B levels. This script scores the same frames with the runtime burst_explain and
prints the largest differences in u_hat and p (to be below 1e-9), the number of level mismatches (to be 0) and the option B
level shares beside the spec's. It also checks the order inside bursts, which those numbers cannot see when a fit and its
runtime share a bug: on a fixed list of owner pair picks (the last decisive row of each pair in the H, C, P and R picks.csv of
the scratch folder, for pairs whose two frames are in one cached burst) the runtime must pick the same winner as the prototype
on every pair and agree with the owner on at least PAIR_FLOOR of them. The refit scratch folder defaults to
../magpie-data/_scratch/refit-2026-10-18 beside the repository."""

import csv
import json
import os
import sys
from collections import Counter

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, REPO)
from field import merged  # noqa: E402

LV = ('sharp', 'likely', 'soft', 'verysoft')
SPEC = {  # spec section 9.4, v2 option B (valset: prototype, AF box, without Green Detail and Band Ladder)
    ('valset', 'B'): '21.7 / 49.2 / 25.8 / 3.3',
    ('R', 'B'): '25.9 / 42.8 / 19.2 / 12.1',
}
PAIR_FLOOR = 0.80  # lowest owner agreement of the runtime order on the fixed list (v2 scores 0.846; the v1 stage B scored 0.70 on R alone)
PICKS = ('H', 'C', 'P', 'R')  # owner pair-pick files of the scratch folder


_FILES = {}  # path -> parsed json, each cache file is read once


def frames_of(scratch, st, key, names):
    """the cached input rows of one burst, in the reference's order"""
    f = os.path.join(scratch, {'valset': 'valset/afbox3.json', 'R': 'valR/scores.json'}.get(st, 'val/scores.json'))
    d = _FILES.setdefault(f, json.load(open(f)))
    if st == 'valset':
        return [dict(d[n], fa_p=d[n].get('lib_p')) for n in names]
    return d[key]['frames']


def pair_list(scratch, caches):
    """the fixed pair list (cache key, name a, name b, winner name): the last decisive row of each pair in the picks files, kept
    when both frames are in one cached burst of that set and crop; sorted, so it is the same on every run"""
    last = {}
    for st in PICKS:
        f = os.path.join(scratch, st, 'picks.csv')
        if not os.path.exists(f):
            continue
        for r in csv.DictReader(open(f)):
            if r['pick'] not in ('L', 'R') or r['a'].startswith('anchor') or r['b'].startswith('anchor'):
                continue
            last[('|'.join((st, r['burst'], r['crop'])), r['a'], r['b'])] = r['a'] if r['pick'] == 'L' else r['b']
    return [
        (ck, a, b, w) for (ck, a, b), w in sorted(last.items()) if a in caches.get(ck, ()) and b in caches.get(ck, ())
    ]


def main():
    ref = json.load(open(sys.argv[1]))
    scratch = (
        sys.argv[2]
        if len(sys.argv) > 2
        else os.path.join(os.path.dirname(REPO), 'magpie-data', '_scratch', 'refit-2026-10-18')
    )
    du = dp = 0.0
    bad = n = 0
    cnt = Counter()
    run_u, ref_u = {}, {}  # burst key -> {frame name: u_hat}
    merged.LEVEL_SET = 'B'
    for r in ref:
        st, key = r['set'], r['key']
        fr = frames_of(scratch, st, key, r['names'])
        res = merged.burst_explain([dict(f, airy=a) for f, a in zip(fr, r['airy'])])
        run_u[key], ref_u[key] = {}, {}
        for nm, e, uh, p, lv in zip(r['names'], res, r['uhat'], r['p'], r['lvB']):
            if uh is None:
                bad += lv != 'withheld'
                continue
            du, dp = max(du, abs(e['uhat'] - uh)), max(dp, abs(e['p'] - p))
            n += 1
            bad += LV[lv] != e['level']
            cnt[(st, e['level'])] += 1
            run_u[key][nm], ref_u[key][nm] = e['uhat'], uh
    print(
        f'frames scored {n}; max |u_hat - proto| {du:.3g}; max |p - proto| {dp:.3g}; level mismatches (option B) {bad}'
    )
    for st in ('valset', 'R', 'stack'):
        t = sum(cnt[(st, x)] for x in LV)
        sh = ' / '.join(f'{100 * cnt[(st, x)] / max(t, 1):.1f}' for x in LV)
        print(f'  {st:7s} option B: {sh} (n {t}); spec {SPEC.get((st, "B"), "-")}')
    same = agree = tot = 0
    for ck, a, b, w in pair_list(scratch, run_u):
        tot += 1
        same += (run_u[ck][a] < run_u[ck][b]) == (ref_u[ck][a] < ref_u[ck][b])
        agree += (a if run_u[ck][a] < run_u[ck][b] else b) == w
    rate = agree / max(tot, 1)
    print(
        f'within-burst order: {tot} owner pairs; runtime winner = prototype winner on {same}; agrees with the owner {rate:.3f}'
    )
    ok = du < 1e-9 and dp < 1e-9 and not bad and same == tot and tot > 0 and rate >= PAIR_FLOOR
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
