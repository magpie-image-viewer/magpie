"""Batch 15 SECONDARY metrics, TS -2 vs +2, flights 5-84, per takeoff; stratified by takeoff type.
Family (Holm-corrected together): launch cost before twig A, after-twig tracking and focus, twig B hold (lead found in
robust15), whole-flight first loss / freeze.  Per-takeoff values; statistic = MH-weighted (n1 n0 / N) mean of
per-type differences (-2 minus +2); 95% CI by stratified bootstrap over takeoffs; p by permutation of TS labels
within type (20k).  Focus metrics use stills with focus_state == 'ok' only.
usage: python3 secondary15.py > secondary15.txt ; writes sec15.csv"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
t = t[t.flight > 4]
R = []
for _, r in t.iterrows():
    s = flight(d[d.takeoff == r.takeoff])
    cs = crossings(d[d.takeoff == r.takeoff])
    A = cs[0]
    tA = A['t_start']
    tAc = A['t_clear']
    pre = s[s.t_ms < tA]
    pre1 = pre[pre.t_ms >= 100]
    fo = lambda x: x[x.focus_state == 'ok']
    post = s[(s.t_ms >= tAc) & (s.t_ms < tAc + 150)]
    w34 = s[(s.t_ms >= 300) & (s.t_ms < 400)]
    lag = pre1[pre1.on_s].af_lag_ms.dropna()
    offs = s[~s.on_s]
    soft = fo(s)[fo(s).focus_err_dof.abs() > 1]
    B = [c for c in cs[1:] if c['eligible']]
    R.append(
        dict(
            flight=r.flight,
            TS=r.TS,
            scen=r.scen,
            zh=r.zh,
            tA=tA,
            pre_off=float((~pre.on_s).any()),  # any box-off still before twig A
            pre_frozen=float((pre.af_frozen == 1).any()),
            pre_head=pre[pre.on_s]['head'].mean() if pre.on_s.any() else np.nan,  # head-box share before twig A
            pre_lag=lag.median() if len(lag) else np.nan,  # box lag 100 ms .. twig A
            pre_soft=float((fo(pre).focus_err_dof.abs() > 1).any()) if len(fo(pre)) else np.nan,
            pre_infocus=(fo(pre1).focus_err_dof.abs() <= 1).mean() if len(fo(pre1)) else np.nan,
            pre_err=fo(pre1).focus_err_mm.mean() if len(fo(pre1)) else np.nan,  # signed mm, - = focus nearer than head
            pre_abserr=fo(pre1).focus_err_mm.abs().mean() if len(fo(pre1)) else np.nan,
            pre_flag=pre1.focus_lag_ms.dropna().median() if pre1.focus_lag_ms.notna().any() else np.nan,
            first_soft=soft.t_ms.min() if len(soft) else 600,
            first_loss=offs.t_ms.min() if len(offs) else 600,
            froze=float((s.af_frozen == 1).any()),
            on_300_400=w34.on_s.mean() if len(w34) else np.nan,
            post_infocus=(fo(post).focus_err_dof.abs() <= 1).mean() if len(fo(post)) else np.nan,
            post_abserr=fo(post).focus_err_mm.abs().mean() if len(fo(post)) else np.nan,
            post_head=post[post.on_s]['head'].mean() if post.on_s.any() else np.nan,
            twigB_held=float(B[0]['held']) if B else np.nan,
        )
    )
S = pd.DataFrame(R)
S.to_csv(f'{SP}/sec15.csv', index=False)

M = [
    ('pre_off', 'any box-off still before twig A (share of takeoffs)', 1),
    ('pre_frozen', 'box froze before twig A', 1),
    ('pre_head', 'head-box share, box on bird, before twig A', 1),
    ('pre_lag', 'box lag ms, 100 ms .. twig A', 0),
    ('pre_soft', 'any soft still (|err| > DOF/2) before twig A', 1),
    ('pre_infocus', 'in-focus share 100 ms .. twig A', 1),
    ('pre_err', 'signed focus - head mm, 100 ms .. twig A', 0),
    ('pre_abserr', '|focus - head| mm, 100 ms .. twig A', 0),
    ('pre_flag', 'focus lag ms, 100 ms .. twig A', 0),
    ('first_soft', 'first soft still ms (600 = never)', 0),
    ('first_loss', 'first box-off still ms (600 = never)', 0),
    ('froze', 'box froze at any time in flight', 1),
    ('on_300_400', 'box on bird share 300-400 ms', 1),
    ('post_infocus', 'in-focus share, 0-150 ms after clearing twig A', 1),
    ('post_abserr', '|focus - head| mm, 0-150 ms after clearing twig A', 0),
    ('post_head', 'head-box share, box on bird, 0-150 ms after twig A', 1),
    ('twigB_held', 'twig B held (first eligible twig-B crossing)', 1),
]


def sd(v, g, s):
    return strat_diff(v, g, s, g1=-2)


rng = np.random.default_rng(15)
out = []
print(
    f"{'metric':52} {'-2 slow':>8} {'+2 slow':>8} {'-2 med':>8} {'+2 med':>8} {'n-2/n+2':>8} {'diff [95% CI]':>24} {'perm p':>7} {'MDE80':>6}"
)
for k, lab, pct in M:
    X = S[['TS', 'scen', k]].dropna()
    v, g, s = X[k].values.astype(float), X.TS.values, X.scen.values
    obs, p = perm_strat(v, g, s, sd, B=20000, seed=15)
    bs = []
    cells = {(a, b): X[(X.TS == a) & (X.scen == b)][k].values for a in (-2, 2) for b in (1, 2)}
    for _ in range(5000):
        vv, gg, ss = [], [], []
        for (a, b), c in cells.items():
            if len(c):
                cc = rng.choice(c, len(c))
                vv += list(cc)
                gg += [a] * len(c)
                ss += [b] * len(c)
        bs.append(sd(np.array(vv), np.array(gg), np.array(ss)))
    lo, hi = np.percentile(bs, [2.5, 97.5])
    f = (lambda x: f'{x * 100:7.0f}%') if pct else (lambda x: f'{x:8.1f}')
    fd = (lambda x: f'{x * 100:+.1f}') if pct else (lambda x: f'{x:+.1f}')
    cm = lambda a, b: cells[(a, b)].mean() if len(cells[(a, b)]) else np.nan
    print(
        f'{lab:52} {f(cm(-2, 1))} {f(cm(2, 1))} {f(cm(-2, 2))} {f(cm(2, 2))} {int((g == -2).sum()):4d}/{int((g == 2).sum()):<3d}'
        f' {fd(obs):>7} [{fd(lo)}, {fd(hi)}] {p:7.3f} {fd(2.8 * (hi - lo) / 3.92)[1:]:>6}'
    )
    out.append((k, lab, obs, lo, hi, p))
ps = [o[5] for o in out]
adj = holm(ps)
print(f'\nHolm over the {len(M)} secondary metrics (family-wise alpha 0.05):')
for (k, lab, obs, lo, hi, p), a in zip(out, adj):
    print(f'  {lab:52} raw p {p:.3f}  Holm p {a:.3f}' + ('   <-- survives' if a < 0.05 else ''))
print(
    'MDE80 = 2.8 x bootstrap SE (SE = CI width / 3.92): true difference detectable with 80% power at two-sided 0.05, before multiplicity'
)
print(
    '\nunits: shares in points (-2 minus +2), times in ms, errors in mm; negative signed error = focus nearer than the head (bird recedes)'
)
print(f'twig A start (ms, median): slow {S[S.scen == 1].tA.median():.0f}, medium {S[S.scen == 2].tA.median():.0f}')
