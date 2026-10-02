"""Sensitivity of the primary outcome definition (same crossing, flights 5-84), a no-twig baseline from batch 7's clean
runs at the same flight phase, a descriptive batch 7 + batch 15 pooled estimate, and where 'edge' strip readings fall.
usage: python3 sens15.py > sens15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
t = t[t.flight > 4]


def tabs_of(E, y, strata='scen'):
    out = []
    for s in sorted(E[strata].unique()):
        a = E[(E[strata] == s) & (E.TS == -2)][y].dropna()
        b = E[(E[strata] == s) & (E.TS == 2)][y].dropna()
        if len(a) and len(b):
            out.append((int(a.sum()), len(a), int(b.sum()), len(b)))
    return out


def line(label, tabs):
    ex = exact_strat(tabs)
    rd, lo, hi = mh_rd(tabs)
    x1 = sum(t[0] for t in tabs)
    n1 = sum(t[1] for t in tabs)
    x0 = sum(t[2] for t in tabs)
    n0 = sum(t[3] for t in tabs)
    per = '  '.join(f'[{a}/{b} vs {c}/{e}]' for a, b, c, e in tabs)
    print(
        f'  {label:52} -2 {x1:3d}/{n1:<3d} +2 {x0:3d}/{n0:<3d}  RD {rd * 100:+5.1f} [{lo * 100:+5.1f}, {hi * 100:+5.1f}]  exact p {ex["p_two"]:.3f}   {per}'
    )


R = []
for _, r in t.iterrows():
    S0 = d[d.takeoff == r.takeoff]
    s = flight(S0)
    c = first_eligible(S0)
    j = c['j']
    after = s.iloc[j:]
    ov = s.iloc[j].af_overlap
    single = s.iloc[j].af_mode == 'single'
    fr = s.iloc[j].af_frozen == 1
    R.append(
        dict(
            flight=r.flight,
            TS=r.TS,
            scen=r.scen,
            held=float(c['held']),
            held2=float(after.iloc[:2].on_s.any()),
            notlost=float(after.on_s.any()),
            ov10=float(single and not fr and ov >= 0.10),
            ov50=float(single and not fr and ov >= 0.50),
            on_bird_centre=float(single and not fr and (s.iloc[j].af_on_bird or 0) > 0),
            frz4=float((after.iloc[:4].af_frozen == 1).any()),
        )
    )
R = pd.DataFrame(R)
print('=== primary crossing, alternative outcome definitions (flights 5-84, type-stratified exact test) ===')
line('held at first clear still (PRIMARY)', tabs_of(R, 'held'))
line('on bird at first or second clear still', tabs_of(R, 'held2'))
line('box back on bird at any later flight still', tabs_of(R, 'notlost'))
line('held, overlap threshold 0.10', tabs_of(R, 'ov10'))
line('held, overlap threshold 0.50', tabs_of(R, 'ov50'))
line('held, box centre inside bird box', tabs_of(R, 'on_bird_centre'))
line('box frozen within 4 stills of clearing (bad outcome)', tabs_of(R, 'frz4'))

# ---- no-twig baseline at the same flight phase: batch 7 clean runs (TS 0, A/D -2/0/+2, no twigs, -24..-29 deg) ----
print('\n=== no-twig baseline: P(box on at the phase of twig-A clearing | on just before the twig-A phase) ===')
ref = {1: (276, 360), 2: (202, 264)}  # batch 15 median twig-A start / clear (ms), slow / medium
d7 = load('batch7')
t7 = takeoff_table(d7)


def phase_held(dd, tk, sc):
    s = flight(dd[dd.takeoff == tk])
    a, b = ref[sc]
    pre = s[s.t_ms < a]
    clr = s[s.t_ms >= b]
    if not len(pre) or not len(clr) or not pre.iloc[-1].on_s:
        return np.nan
    return float(clr.iloc[0].on_s)


for lab, tks, dd in [
    ('batch 7 clean, TS 0 (A/D -2/0/+2)', t7[t7.nocc == 0], d7),
    ('batch 7 twig series, TS -2', t7[(t7.nocc > 0) & (t7.TS == -2)], d7),
    ('batch 7 twig series, TS 0', t7[(t7.nocc > 0) & (t7.TS == 0)], d7),
    ('batch 7 twig series, TS +2', t7[(t7.nocc > 0) & (t7.TS == 2)], d7),
    ('batch 15, TS -2', t[t.TS == -2], d),
    ('batch 15, TS +2', t[t.TS == 2], d),
]:
    parts = []
    for sc in (1, 2):
        v = [phase_held(dd, x, sc) for x in tks[tks.scen == sc].takeoff]
        v = [x for x in v if not np.isnan(x)]
        parts.append(f'{TYPE[sc]} {int(sum(v))}/{len(v)} ({np.mean(v) if v else np.nan:.0%})')
    print(f'  {lab:36} ' + ';  '.join(parts))

# ---- descriptive pooling batch 7 (slow+medium, TS -2 vs +2) with batch 15 primary ----
print(
    '\n=== descriptive only (not a test planned in advance): batch 7 TS -2 vs +2 slow/medium first eligible crossings + batch 15 ==='
)
T = pd.read_csv(f'{SP}/b7cmp15.csv')
T7 = T[(T.set == 'b7') & T.elig & T.scen.isin([1, 2]) & T.TS.isin([-2, 2])]
T7 = T7.assign(st='b7_' + T7.scen.astype(str))
T15 = T[(T.set == 'b15') & T.elig].assign(st=lambda x: 'b15_' + x.scen.astype(str))
line('batch 7 alone (slow, medium strata)', tabs_of(T7, 'held', 'st'))
line('batch 15 alone (primary)', tabs_of(T15, 'held', 'st'))
line('pooled, strata = batch x type', tabs_of(pd.concat([T7, T15]), 'held', 'st'))

# ---- where do 'edge' strip readings fall (batch 15) ----
print('\n=== batch 15 strip "edge" readings (focus peak at a strip end) ===')
e = d[d.bird == 1]
print(
    f"  edge share by TS: "
    + ', '.join(
        f'TS {k:+.0f} {v:.1%}' for k, v in e.groupby('TS').focus_state.apply(lambda x: (x == 'edge').mean()).items()
    )
)
e2 = e[e.focus_state == 'edge']
print(
    f'  edge stills: {len(e2)}; t_ms quartiles {e2.t_ms.quantile([0.25, 0.5, 0.75]).tolist()}; bird_in share {(e2.bird_in == 1).mean():.0%};'
    f' focus_u median {e2.focus_u.median():.3f}; box frozen share {(e2.af_frozen == 1).mean():.0%}'
)
