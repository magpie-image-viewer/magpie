"""Batch 15 exploratory look at twig B (second crossing): per slow/medium takeoff, the stills around twig B
(t_ms, occl, af_overlap, lag, box size, frozen), and box-state at the clear still.  usage: python3 twigB15.py > twigB15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
t = t[t.flight > 4]
rows = []
for _, r in t.iterrows():
    s = flight(d[d.takeoff == r.takeoff])
    cs = crossings(d[d.takeoff == r.takeoff])
    if len(cs) < 2:
        continue
    c = cs[1]
    w = s.iloc[max(0, c['i'] - 3) : c['j'] + 3]
    trace = ' '.join(
        f"{int(x.t_ms)}:{'#' if x.occl > 0 else ''}{x.af_overlap:.2f}{'F' if x.af_frozen == 1 else ''}"
        f"{'' if pd.isna(x.af_lag_ms) else '/' + str(int(x.af_lag_ms))}{'h' if x.af_box_rel < 0.8 else 'b'}"
        for x in w.itertuples()
    )
    rows.append(
        dict(
            flight=r.flight,
            TS=r.TS,
            scen=r.scen,
            elig=c['eligible'],
            held=c['held'],
            t0=c['t_start'],
            tc=c['t_clear'],
            nocc=c['n_occ'],
            maxo=c['max_occl'],
            lag_pre=s.iloc[c['i'] - 1].af_lag_ms if c['i'] > 0 else np.nan,
            rel_pre=s.iloc[c['i'] - 1].af_box_rel if c['i'] > 0 else np.nan,
            ov_pre=s.iloc[c['i'] - 1].af_overlap if c['i'] > 0 else np.nan,
            last_t=s.t_ms.max(),
            trace=trace,
        )
    )
X = pd.DataFrame(rows)
pd.set_option('display.width', 400)
pd.set_option('display.max_colwidth', 300)
for sc in (1, 2):
    print(f'\n===== {TYPE[sc]} (trace: t_ms:[# = behind twig]overlap[F = frozen][/lag ms][h head | b body box]) =====')
    for ts in (-2, 2):
        g = X[(X.scen == sc) & (X.TS == ts)]
        print(
            f'-- TS {ts:+d}: eligible {int(g.elig.sum())}/{len(g)}, held {int(g[g.elig].held.sum())}; '
            f'twig B start median {g.t0.median():.0f} ms, clear {g.tc.median():.0f}, stills behind {g.nocc.median():.0f}, '
            f'lag before (eligible) median {g[g.elig].lag_pre.median():.0f} ms, overlap before {g[g.elig].ov_pre.median():.2f}, '
            f'box size before {g[g.elig].rel_pre.median():.2f} body h, last flight still {g.last_t.median():.0f} ms'
        )
        for x in g.itertuples():
            print(f'  flt {x.flight:2d} elig {str(x.elig)[0]} held {x.held if x.elig else "-"}  {x.trace}')
