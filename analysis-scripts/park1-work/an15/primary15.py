"""Batch 15 PRIMARY test (pre-declared): first eligible twig crossing per takeoff held, TS -2 vs TS +2,
exact conditional test stratified by takeoff type, warm-up (first 4 flights) excluded.
Also: the same on all 84 flights (the user's quick check), per-takeoff listing, power / MDE.
usage: python3 primary15.py > primary15.txt ; writes prim15.csv (one row per takeoff)"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
rows = []
for _, r in t.iterrows():
    s = d[d.takeoff == r.takeoff]
    cs = crossings(s)
    c = next((x for x in cs if x['eligible']), None)
    why = ''
    if c is None:
        if not cs:
            why = 'no crossing'
        elif not any(x['pre_on'] for x in cs):
            why = 'box off before every crossing'
        else:
            why = 'no clear still after'
    rows.append(
        dict(
            flight=r.flight,
            takeoff=r.takeoff,
            TS=r.TS,
            scen=r.scen,
            type=r.type,
            run=r.run,
            tmin=r.tmin,
            zh=r.zh,
            ncross=len(cs),
            elig=c is not None,
            why=why,
            cross_k=c['k'] if c else np.nan,
            t_start=c['t_start'] if c else np.nan,
            t_clear=c['t_clear'] if c else np.nan,
            n_occ=c['n_occ'] if c else np.nan,
            max_occl=c['max_occl'] if c else np.nan,
            held=float(c['held']) if c else np.nan,
            file_pre=c['file_pre'] if c else None,
            file_clear=c['file_clear'] if c else None,
        )
    )
P = pd.DataFrame(rows)
P['warm'] = P.flight <= 4
P.to_csv(f'{SP}/prim15.csv', index=False)


def report(Q, label):
    E = Q[Q.elig]
    print(f'\n=== {label}: {len(Q)} takeoffs, {len(E)} with an eligible crossing ===')
    ne = Q[~Q.elig]
    if len(ne):
        print(
            '  not counted (no eligible crossing): '
            + '; '.join(f'flight {x.flight} TS {x.TS:+.0f} {x.type} ({x.why})' for x in ne.itertuples())
        )
    tabs = []
    print(f"  {'type':7} {'TS -2 held':>12} {'TS +2 held':>12}   RD (-2 minus +2)")
    for sc in (1, 2):
        a = E[(E.scen == sc) & (E.TS == -2)].held
        b = E[(E.scen == sc) & (E.TS == 2)].held
        tabs.append((int(a.sum()), len(a), int(b.sum()), len(b)))
        fz = exact_strat([tabs[-1]])
        print(
            f'  {TYPE[sc]:7} {int(a.sum()):4d}/{len(a):<3d} {a.mean():4.0%} {int(b.sum()):4d}/{len(b):<3d} {b.mean():4.0%}   '
            f'{a.mean() - b.mean():+.3f}   Fisher p = {fz["p_two"]:.3f}'
        )
    a = E[E.TS == -2].held
    b = E[E.TS == 2].held
    print(
        f'  {"pooled":7} {int(a.sum()):4d}/{len(a):<3d} {a.mean():4.0%} {int(b.sum()):4d}/{len(b):<3d} {b.mean():4.0%}   crude {a.mean() - b.mean():+.3f}'
    )
    ex = exact_strat(tabs)
    mle, lo, hi = exact_or_ci(tabs)
    rd, rlo, rhi = mh_rd(tabs)
    brd, blo, bhi = strat_boot_rd(E, B=20000)
    print(
        f'  exact conditional test stratified by type: S = {ex["S"]} held at TS -2 (E0 = {ex["ES"]:.2f}),'
        f' two-sided p = {ex["p_two"]:.3f} (mid-p {ex["p_mid_two"]:.3f}); one-sided P(S >= obs) = {ex["p_ge"]:.3f}, P(S <= obs) = {ex["p_le"]:.3f}'
    )
    print(f'  common odds ratio (TS -2 vs +2), conditional MLE {mle:.2f}, exact 95% CI [{lo:.2f}, {hi:.2f}]')
    print(
        f'  MH risk difference -2 minus +2: {rd * 100:+.1f} pts, 95% CI (Sato) [{rlo * 100:+.1f}, {rhi * 100:+.1f}];'
        f' stratified bootstrap (20k, takeoffs within type x TS) [{blo * 100:+.1f}, {bhi * 100:+.1f}]'
    )
    return tabs, ex


tab_all, _ = report(P, 'all 84 flights (the user\'s quick check)')
Q = P[~P.warm]
tab_pri, ex_pri = report(Q, 'PRIMARY: flights 5-84 (first 4 flights = pre-declared warm-up, excluded)')

# ---- power / minimum detectable effect at the primary n ----
rng = np.random.default_rng(15)
ns = [(n1, n0) for _, n1, _, n0 in tab_pri]
p0 = [(x1 + x0) / (n1 + n0) for x1, n1, x0, n0 in tab_pri]  # pooled rate per type (null)


def power(delta, B=4000):
    rej = 0
    for _ in range(B):
        tabs = []
        for (n1, n0), p in zip(ns, p0):
            q1 = np.clip(p + delta * n0 / (n1 + n0), 0, 1)
            q0 = np.clip(p - delta * n1 / (n1 + n0), 0, 1)
            tabs.append((rng.binomial(n1, q1), n1, rng.binomial(n0, q0), n0))
        rej += exact_strat(tabs)['p_two'] < 0.05
    return rej / B


print(
    f'\n=== power of the primary test at this n (per type n(-2)/n(+2) = {ns}, null held rates per type {[round(x, 2) for x in p0]}) ==='
)
print(
    '  true RD (-2 minus +2, same in both types, rates centred on the pooled rate)  ->  power at two-sided alpha 0.05'
)
grid = [-0.40, -0.30, -0.25, -0.20, -0.15, -0.10, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40]
pw = {}
for g in grid:
    pw[g] = power(g)
    print(f'  RD {g * 100:+4.0f} pts: power {pw[g]:.2f}')
print('  (MDE at 80% power = smallest |RD| in the grid with power >= 0.80, read in each direction above)')
obs_rd = mh_rd(tab_pri)[0]
print(f'  power at the observed RD ({obs_rd * 100:+.1f} pts): {power(obs_rd):.2f}  (post-hoc; only a restatement of p)')
# batch-7-sized effect: TS -2 3/3 vs TS +2 0/3 kept on slow crossings, 6/16 vs 0/16 overall = +38 pts
print(f'  power for the batch 7 effect size (+38 pts): {power(0.38):.2f}')

print('\n=== per-takeoff listing (primary crossing) ===')
print(
    f"{'flt':>3} {'tk':>3} {'TS':>3} {'type':>6} {'run':>3} {'z_head':>6} {'#cr':>3} {'elig':>4} {'k':>2} {'t_start':>7} {'t_clear':>7} {'n_occ':>5} {'maxocc':>6} {'held':>4} file_pre / file_clear"
)
for x in P.itertuples():
    print(
        f'{x.flight:3d} {x.takeoff:3d} {x.TS:+3.0f} {x.type:>6} {x.run:3d} {x.zh:6.0f} {x.ncross:3d} {str(x.elig)[0]:>4} '
        f'{x.cross_k if x.elig else "-":>2} {x.t_start if x.elig else "":>7} {x.t_clear if x.elig else "":>7} '
        f'{x.n_occ if x.elig else "":>5} {x.max_occl if x.elig else "":>6} {("" if not x.elig else int(x.held)):>4} '
        f'{x.file_pre or ""} / {x.file_clear or ""}'
        + ('   warm-up' if x.warm else '')
        + (f'   ({x.why})' if not x.elig else '')
    )
