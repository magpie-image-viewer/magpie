"""F18-style head-box share (head/eye-sized box among on-bird flight stills, box on bird = strict) before the first twig,
while behind a twig (occl > 0), and after the first twig has cleared; plus box lag in the same phases.
Batch 7 twig TS series (all types, and slow + medium only) vs batch 15 flights 5-84.  usage: python3 f18_15.py > f18_15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

B7 = set(range(1, 15)) | set(range(66, 82)) | set(range(93, 108))
for b, sel in [('batch7', lambda t: t[t.takeoff.isin(B7)]), ('batch15', lambda t: t[t.flight > 4])]:
    d = load(b)
    t = sel(takeoff_table(d))
    rows = []
    for _, r in t.iterrows():
        s = flight(d[d.takeoff == r.takeoff])
        occ = s.occl.values > 0
        if not occ.any():
            continue
        i = int(np.argmax(occ))
        j = i
        while j < len(s) and occ[j]:
            j += 1
        for ph, part in [('before', s.iloc[:i]), ('during', s[occ]), ('after', s.iloc[j:])]:
            for x in part.itertuples():
                rows.append(dict(TS=r.TS, scen=r.scen, ph=ph, on=x.on_s, head=x.head, lag=x.af_lag_ms))
    X = pd.DataFrame(rows)
    for lab, Y in [('all types', X), ('slow + medium', X[X.scen.isin([1, 2])])]:
        print(
            f'== {b}, {lab}: head-box share of on-bird stills  before -> during -> after first twig  (on-bird share; median lag ms)'
        )
        for ts, g in Y.groupby('TS'):
            parts = []
            for ph in ('before', 'during', 'after'):
                h = g[(g.ph == ph)]
                parts.append(
                    f"{h[h.on]['head'].mean():4.0%} (on {h.on.mean():4.0%}, n {len(h):3d}, lag {h[h.on].lag.median():3.0f})"
                )
            print(f'   TS {ts:+.0f}: ' + '  ->  '.join(parts))
