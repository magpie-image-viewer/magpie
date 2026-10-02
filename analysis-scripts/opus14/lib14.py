"""Batch 14 helpers: takeoffs in camera-time order with session / page rep / block / pathRep / pair.
Uses the batch-13 validator's loader and metric code (scratchpad/val13/met.py) unchanged.
- takeoffs 45 and 47 are one flight split by the stray fmt-4 still R52_3918 (+2 no-code stills): merged.
- takeoff 11 (R52_0149-0200, first of session 2) has garbage t_ms (19 non-advancing, 17 jumps > 120 ms): QC-excluded
  (flag 'qc_bad'; included only in a sensitivity run).
- page rep: barcode rep = page rep & 31; a new session starts when rep != (prev + 1) & 31 ('r' restart).
- block = page rep // 5, pathRep = (block // 2) * 5 + page rep % 5 (bird-sim2.html at shooting time)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, collections, numpy as np

sys.path.insert(0, f'{PATHS.SCRATCH}/val13')
from met import load, takeoffs, ct, f, A, prep, vel, lagfit, metrics

SP = f'{PATHS.SCRATCH}/opus14'
MERGE = {'47': '45'}
QC_BAD = {'11'}


def get(b='batch14'):
    rows = load(b)
    for r in rows:
        if r['takeoff'] in MERGE:
            r['takeoff'] = MERGE[r['takeoff']]
    T = takeoffs(rows)
    info = []
    for k, s in T.items():
        info.append(
            dict(
                key=k,
                tk=k[1],
                rep=int(s[0]['rep']),
                ad=int(s[0]['AFAccelDecelTracking']),
                t0=ct(s[0]),
                t1=ct(s[-1]),
                f0=s[0]['file'],
                f1=s[-1]['file'],
                sc=int(s[0]['scen']),
            )
        )
    info.sort(key=lambda x: x['t0'])
    sess, prev, pr = 0, None, -1
    for i, x in enumerate(info):
        if prev is not None and x['rep'] != (prev + 1) & 31:
            sess += 1
            pr = -1
        pr += 1
        x.update(
            order=i,
            sess=sess,
            prep=pr,
            block=pr // 5,
            pathrep=(pr // 5 // 2) * 5 + pr % 5,
            pair=(pr // 5) // 2,
            qc_bad=x['tk'] in QC_BAD,
            tmin=(x['t0'] - info[0]['t0']) / 60,
        )
        assert pr & 31 == x['rep'], (x, pr)
        prev = x['rep']
    # global block id in time order (session, block)
    gb = {}
    for x in info:
        gb.setdefault((x['sess'], x['block']), len(gb))
        x['gblock'] = gb[(x['sess'], x['block'])]
    return T, info
