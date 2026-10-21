#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-23 -- level shares (sharp / likely / soft / very soft) of the Fusion Score on scored af_field tables (park AF
boxes, the validation set) for the shipped constants and candidate STAGE_A / STAGE_B / K_SLOPE sets (notes/eagle/2026-10-23-fusion-tdm-refit.md).
No labels. Every frame with a finite stored mg_uhat is scored again with field/merged.burst_explain per burst (rawgate.burst_keys,
rawgate.merged_inputs), with the module constants swapped in-process for each arm. Not runtime code.

usage: python levels.py --table park=<park1 frames.csv> --table park=<park30sep frames.csv> --table val=<val frames.csv>
       [--arms arms.json]   (arms.json: {name: {"STAGE_A": [12], "STAGE_B": [7], "K_SLOPE": k}}, missing keys = shipped)"""

import argparse
import collections
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

from field import merged, rawgate  # noqa: E402

LV = ('sharp', 'likely', 'soft', 'verysoft')


def load_bursts(path):
    import pandas as pd

    f = pd.read_csv(path, low_memory=False)
    ok = np.isfinite(f['mg_uhat'].to_numpy(float))
    bk = rawgate.burst_keys(f)
    rp = f.to_dict('records')
    out = []
    for b in np.unique(bk[ok]):
        idx = np.flatnonzero((bk == b) & ok)
        out.append([rawgate.merged_inputs(rp[i])[0] for i in idx])
    return out


def shares(bursts, arm):
    keep = (merged.STAGE_A, merged.STAGE_B, merged.K_SLOPE)
    try:
        merged.STAGE_A = np.array(arm.get('STAGE_A', keep[0]), float)
        merged.STAGE_B = tuple(arm.get('STAGE_B', keep[1]))
        merged.K_SLOPE = float(arm.get('K_SLOPE', keep[2]))
        c = collections.Counter()
        for feats in bursts:
            for e in merged.burst_explain(feats):
                if e and e.get('level') in LV:
                    c[e['level']] += 1
    finally:
        merged.STAGE_A, merged.STAGE_B, merged.K_SLOPE = keep
    n = sum(c.values())
    return n, [100.0 * c[k] / n for k in LV]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', action='append', required=True)
    ap.add_argument('--arms')
    a = ap.parse_args()
    arms = {'shipped': {}}
    if a.arms:
        arms.update(json.load(open(a.arms)))
    tabs = collections.defaultdict(list)
    for t in a.table:
        name, path = t.split('=', 1)
        tabs[name] += load_bursts(path)
    for name, bursts in tabs.items():
        print(f'\n{name}: {len(bursts)} bursts; sharp / likely / soft / very soft %, and the shift vs shipped')
        base = None
        for arm, spec in arms.items():
            n, s = shares(bursts, spec)
            base = base or s
            d = ' '.join(f'{x - y:+5.1f}' for x, y in zip(s, base))
            print(
                f'  {arm:>14} n {n}: '
                + ' / '.join(f'{x:5.1f}' for x in s)
                + f'   shift {d}   max |shift| {max(abs(x - y) for x, y in zip(s, base)):.1f}'
            )


if __name__ == '__main__':
    main()
