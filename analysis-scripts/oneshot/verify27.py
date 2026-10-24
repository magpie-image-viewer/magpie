#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- checks of merged27 (one-shot fallback level) on the scratch records.

For every work subfolder: records_m26.json (the runtime at merged26, the A0 level in its real burst) and records.json (the runtime at
merged27, same RAW readings). Per folder it prints the frames whose level changed A0 -> merged27 and the A1 count of evalarms, and asserts
  1. the merged27 level and S of every rated frame equal arms A1 (the one-shot fallback arm),
  2. the merged27 level and S of every rated frame in its real burst equal merged.explain of the frame ALONE (burst-independence on every
     path), and
  3. the rank values (logit, mg_rank) did not change from merged26 (the rank path is untouched).
usage: verify27.py --work DIR sub1 sub2 ...   (exit 1 on any assertion failure)"""

import argparse
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import arms  # noqa: E402

from field import merged  # noqa: E402

LV = merged.LEVELS


def rated(path):
    with open(path, encoding='utf-8') as f:
        return {r['key']: r for r in json.load(f) if r.get('rated')}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--work', required=True)
    ap.add_argument('subs', nargs='+')
    a = ap.parse_args()
    bad = 0
    tot = dict(n=0, chg=0, fb=0, a1=0)
    for sub in a.subs:
        old = rated(os.path.join(a.work, sub, 'records_m26.json'))
        new = rated(os.path.join(a.work, sub, 'records.json'))
        keys = sorted(new)
        miss = [k for k in keys if k not in old]
        feats = [new[k]['feats'] for k in keys]
        a1 = arms.levels(feats, 'A1')
        chg = fb = a1chg = 0
        for i, k in enumerate(keys):
            r = new[k]
            lv = LV.index(r['level'])
            alone = merged.burst_explain([r['feats']])[0]
            ok1 = lv == a1['lv'][i] and abs(r['score'] - a1['S'][i]) < 1e-6
            ok2 = r['level'] == alone['level'] and abs(r['score'] - alone['score']) < 1e-6
            if not (ok1 and ok2):
                bad += 1
                print(
                    f'  ASSERT {sub} {k}: m27 {r["level"]} {r["score"]:.2f}  A1 {LV[a1["lv"][i]]} {a1["S"][i]:.2f}  alone {alone["level"]} {alone["score"]:.2f}'
                )
            if k in old:
                o = old[k]
                if abs(o['logit'] - r['logit']) > 1e-9 or (o['rank'] or 0) != (r['rank'] or 0):
                    bad += 1
                    print(f'  RANK CHANGED {sub} {k}')
                chg += o['level'] != r['level']
                a1chg += LV.index(o['level']) != a1['lv'][i]
            fb += not r['has_edge']
        print(
            f'{sub}: {len(keys)} rated ({len(miss)} not in m26), {fb} fallback; level changed m26 -> m27: {chg}; A1 vs m26 changed: {a1chg}'
        )
        tot['n'] += len(keys)
        tot['chg'] += chg
        tot['fb'] += fb
        tot['a1'] += a1chg
    print(
        f'total {tot["n"]} frames, {tot["fb"]} fallback, level changes {tot["chg"]} (A1 count {tot["a1"]}); assertion failures {bad}'
    )
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
