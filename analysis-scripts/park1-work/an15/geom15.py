"""Session geometry: perched-bird distance (median z_head of pre-takeoff stills; the perch is fixed on the page, so this is
a pure camera/monitor geometry reading) and screen turn per takeoff in time order, batch 7 twig TS series vs batch 15.
Flags jumps > 15 mm between consecutive takeoffs.  usage: python3 geom15.py > geom15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

for b, sel in [('batch7', lambda t: t[t.nocc > 0]), ('batch15', lambda t: t)]:
    d = load(b)
    t = sel(takeoff_table(d))
    per = (
        d[(d.t_ms < 0) & (d.bird == 1)]
        .groupby('takeoff')
        .agg(pz=('z_head_mm', 'median'), pturn=('screen_turn', 'median'))
    )
    t = t.merge(per, left_on='takeoff', right_index=True, how='left')
    t['jump'] = t.pz.diff()
    print(f'\n===== {b}: perched z_head / turn per takeoff, time order =====')
    for ts, g in t.groupby('TS', sort=False):
        print(
            f'  TS {ts:+.0f}: perched z_head median {g.pz.median():.0f} (range {g.pz.min():.0f}-{g.pz.max():.0f}), '
            f'turn median {g.pturn.median():.1f} (range {g.pturn.min():.1f} to {g.pturn.max():.1f}), {len(g)} takeoffs, '
            f'{str(g.t0.min().time())[:8]}-{str(g.t1.max().time())[:8]}'
        )
    J = t[t.jump.abs() > 15]
    print(
        '  jumps > 15 mm between consecutive takeoffs: '
        + (
            '; '.join(
                f'before tk {x.takeoff} (TS {x.TS:+.0f}, {str(x.t0.time())[:8]}): {x.jump:+.0f} mm, turn {x.pturn:.1f}'
                for x in J.itertuples()
            )
            or 'none'
        )
    )
    ok = t.pz.notna().values
    q = np.polyfit(np.arange(len(t))[ok], t.pz.values[ok], 1)
    print(f'  takeoffs without perched stills: {(~ok).sum()}')
    print(
        f'  linear drift of perched z_head: {q[0] * len(t):+.0f} mm over {len(t)} takeoffs; first 5 median {t.pz.iloc[:5].median():.0f}, last 5 {t.pz.iloc[-5:].median():.0f}'
    )
    if b == 'batch7':
        print('  per takeoff: ' + ' '.join(f'{x.takeoff}:{x.pz:.0f}/{x.pturn:.1f}' for x in t.itertuples()))
