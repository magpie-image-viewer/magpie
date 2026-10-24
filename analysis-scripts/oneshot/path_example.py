#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- pair crops whose path / level changes with the feature parity of step 1.
Old inputs = the stored inputs minus rawgate.PARITY_KEYS (what pairscore sent before); new = as stored. Both go through arms.levels A1 (= merged.explain, one frame). usage: path_example.py collect.json"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import arms  # noqa: E402

from field import rawgate  # noqa: E402


def main():
    with open(sys.argv[1], encoding='utf-8') as f:
        cache = json.load(f)
    n = ch = pth = 0
    shown = 0
    for ck, e in cache.items():
        for k, f in enumerate(e['feats']):
            x = e['frames'][k]
            if f is None or x.get('logit_crop') is None:
                continue
            new = dict(f, gd_z=x.get('gd_z'), bl_rel=x.get('bl_rel'))
            old = {a: b for a, b in new.items() if a not in rawgate.PARITY_KEYS}
            la, lb = arms.levels([old], 'A1'), arms.levels([new], 'A1')
            if not (la['S'][0] == la['S'][0] and lb['S'][0] == lb['S'][0]):
                continue
            n += 1
            pa, pb = bool(la['edge'][0]), bool(lb['edge'][0])
            pth += pa != pb
            if la['lv'][0] != lb['lv'][0] or pa != pb:
                ch += 1
                if shown < 8:
                    shown += 1
                    print(
                        f'{ck} {e["names"][k]}: old level {la["lv"][0]} S {la["S"][0]:.1f} edge {pa} | new level {lb["lv"][0]} S {lb["S"][0]:.1f} edge {pb}'
                    )
    print(f'{n} main-model crops; {pth} change path; {ch} change path or level')


if __name__ == '__main__':
    main()
