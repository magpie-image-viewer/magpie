#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- self-checks of arms.py on a collect.json.
1. box_z clone == merged._box_z (max abs diff).  2. A1 level == merged.explain on every frame (S and level).
3. A0 (merged.burst_explain on the stored inputs) == the runtime's stored s_crop and level_crop.
usage: verify.py collect.json"""

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
import arms  # noqa: E402
import pairarms  # noqa: E402

from field import merged  # noqa: E402


def main():
    with open(sys.argv[1], encoding='utf-8') as f:
        cache = json.load(f)
    feats = []
    for e in cache.values():
        for k, f in enumerate(e['feats']):
            x = e['frames'][k]
            if f is not None and x.get('logit_crop') is not None:
                feats.append(dict(f, gd_z=x.get('gd_z'), bl_rel=x.get('bl_rel')))
    print('frames with inputs:', len(feats))
    print('1. box_z clone max diff:', arms.check_clone(feats))
    lv = arms.levels(feats, 'A1')
    bad = n = nfb = 0
    for k, f in enumerate(feats):
        x = merged.explain(f)
        if x.get('model') != 'main' or not np.isfinite(lv['S'][k]):
            continue
        n += 1
        nfb += not lv['edge'][k]
        if abs(x['score'] - lv['S'][k]) > 1e-6 or merged.LEVELS.index(x['level']) != lv['lv'][k]:
            bad += 1
    print(f'2. A1 vs merged.explain: {bad} differ of {n} frames ({nfb} on the fallback path)')
    n, bad = pairarms.check_a0(cache)
    print(f'3. A0 recompute vs stored: {bad} differ of {n}')


if __name__ == '__main__':
    main()
