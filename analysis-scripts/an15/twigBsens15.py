"""Exploratory: is the twig-B lead (TS +2 holds the second twig more often) robust to outcome definition, session half,
and the box type (head / body) on the still before twig B?  usage: python3 twigBsens15.py > twigBsens15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
t = t[t.flight > 4]
R = []
for _, r in t.iterrows():
    S0 = d[d.takeoff == r.takeoff]
    s = flight(S0)
    cs = crossings(S0)
    B = [c for c in cs[1:] if c['eligible']]
    if not B:
        continue
    c = B[0]
    after = s.iloc[c['j'] :]
    pre = s.iloc[c['i'] - 1]
    R.append(
        dict(
            flight=r.flight,
            TS=r.TS,
            scen=r.scen,
            held=float(c['held']),
            held2=float(after.iloc[:2].on_s.any()),
            notlost=float(after.on_s.any()),
            pre_head=bool(pre['head']),
            pre_ov=pre.af_overlap,
            pre_rel=pre.af_box_rel,
            half='5-44' if r.flight <= 44 else '45-84',
        )
    )
R = pd.DataFrame(R)


def tabs(E, y, st='scen'):
    o = []
    for s_ in sorted(E[st].unique()):
        a = E[(E[st] == s_) & (E.TS == -2)][y]
        b = E[(E[st] == s_) & (E.TS == 2)][y]
        if len(a) and len(b):
            o.append((int(a.sum()), len(a), int(b.sum()), len(b)))
    return o


def line(lab, tb):
    ex = exact_strat(tb)
    rd, lo, hi = mh_rd(tb)
    print(
        f'  {lab:48} '
        + '  '.join(f'[{a}/{b} vs {c}/{e}]' for a, b, c, e in tb)
        + f'  RD {rd * 100:+.1f} [{lo * 100:+.1f}, {hi * 100:+.1f}]  exact p {ex["p_two"]:.3f}'
    )


print('twig B, first eligible per takeoff, flights 5-84 (strata = type unless noted); cells [-2 held/n vs +2 held/n]')
line('held at first clear still', tabs(R, 'held'))
line('on at first or second clear still', tabs(R, 'held2'))
line('back on bird at any later still', tabs(R, 'notlost'))
for h, g in R.groupby('half'):
    line(f'held, flights {h}', tabs(g, 'held'))
R['st'] = R.scen.astype(str) + np.where(R.pre_head, 'h', 'b')
line('held, strata = type x head/body box before twig B', tabs(R, 'held', 'st'))
print(
    f"  head box on the still before twig B: "
    + ', '.join(f'TS {k[0]:+.0f} {TYPE[k[1]]} {v:.0%}' for k, v in R.groupby(['TS', 'scen']).pre_head.mean().items())
)
print(
    f"  held | head box before: {R[R.pre_head].held.mean():.0%} (n {R.pre_head.sum()}), | body box before: {R[~R.pre_head].held.mean():.0%} (n {(~R.pre_head).sum()})"
)
