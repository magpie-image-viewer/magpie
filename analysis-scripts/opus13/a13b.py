"""batch13: per-block consistency, clustered stop analysis, distance covariate, MDE, and pooling with batch10-12.
usage: python3 a13b.py"""

import numpy as np, collections
from lib import *

rows = load(['batch13', 'batch10', 'batch11', 'batch12'])
tk = group(rows)
X = []
S = []
for k, seq in tk.items():
    x, s = takeoff_metrics(seq)
    if x.get('n', 0) >= 8:
        X.append(x)
        S += s
# batch13 block index (time-ordered runs of the same setting) and epoch
x13 = sorted([d for d in X if d['b'] == 'batch13'], key=lambda d: d['time0'])
blk = 0
prev = None
for d in x13:
    key = (d['ad'], d['fnum'])
    if prev is not None and key != prev:
        blk += 1
    d['blk'] = blk
    prev = key
    t = d['time0'][11:19]
    d['ep'] = 'E1' if t < '00:56:45' else ('E2' if t < '00:59:30' else 'E3')
for d in X:
    if d['b'] != 'batch13':
        d['ep'] = d['b']
        d['blk'] = -1
    # batch11 splits into A/D 0 then +2 in one session
T = {(d['b'], d['tk']): d for d in X}
for e in S:
    e['ep'] = T[(e['b'], e['tk'])]['ep']
    e['blk'] = T[(e['b'], e['tk'])]['blk']

KEY = [
    'if_on',
    'if15',
    'abserr',
    'dlag_mm',
    'dlag_v2',
    'dlag_v3',
    'tau_h',
    'tau_b',
    'tau_bh',
    'g_h',
    'rv1',
    'on',
    'zhead',
    'dof',
]
print('### batch13 per block (time order): means per takeoff')
print('blk  AD  f    ntk ' + ''.join(f'{k:>8}' for k in KEY) + '   stops s0  settle7')
for b in range(max(d['blk'] for d in x13) + 1):
    L = [d for d in x13 if d['blk'] == b]
    ev = [e for e in S if e['b'] == 'batch13' and e['blk'] == b]
    print(
        f'{b:3d} {L[0]["ad"]:+3d} {L[0]["fnum"]:>4} {len(L):4d} '
        + ''.join(f'{np.nanmean([d.get(k, np.nan) for d in L]):8.2f}' for k in KEY)
        + f'   {len(ev):3d} {np.nanmean([e["s0"] for e in ev]) if ev else np.nan:5.1f} {np.nanmean([e.get("settle7", np.nan) for e in ev]) if ev else np.nan:5.0f}'
    )

# adjacent-block pairs -2 vs +2 (time-local contrasts): block pairs (1,2),(3,2),(3,4),(5,4),(5,7)
print('\n### adjacent -2/+2 block pairs, type-stratified diff (+2 minus -2), per key metric')
pairs = [(1, 2), (3, 2), (3, 4), (5, 4), (5, 7)]
for k in ['if15', 'abserr', 'dlag_v2', 'dlag_v3', 'tau_h', 'tau_b', 'rv1']:
    out = []
    for a, b in pairs:
        A = [d for d in x13 if d['blk'] == a]
        B = [d for d in x13 if d['blk'] == b]
        out.append(np.nanmean([d.get(k, np.nan) for d in B]) - np.nanmean([d.get(k, np.nan) for d in A]))
    print(f'  {k:8s} ' + ' '.join(f'{v:+7.2f}' for v in out) + f'   sign +: {sum(v > 0 for v in out)}/5')

# distance covariate: OLS metric ~ type FE + AD dummies + zhead (batch13), bootstrap over takeoffs
print('\n### batch13 OLS with type fixed effects + z_head covariate (coef of A/D +2 and 0 vs -2), bootstrap 2000')


def ols(L, k):
    L = [d for d in L if np.isfinite(d.get(k, np.nan))]
    ys = np.array([d[k] for d in L])
    sc = sorted({d['sc'] for d in L})
    Xm = np.array(
        [
            [1.0, d['ad'] == 2, d['ad'] == 0, d['zhead'] - 910, d['fnum'] == '1.6'] + [d['sc'] == s for s in sc[1:]]
            for d in L
        ],
        float,
    )
    return np.linalg.lstsq(Xm, ys, rcond=None)[0][:5], len(L)


for k in ['if15', 'abserr', 'dlag_mm', 'dlag_v2', 'dlag_v3', 'tau_h', 'tau_b', 'g_h', 'rv1', 'on', 'first']:
    c, n = ols(x13, k)
    bs = []
    for _ in range(2000):
        Lb = [x13[i] for i in rng.integers(0, len(x13), len(x13))]
        try:
            bs.append(ols(Lb, k)[0])
        except Exception:
            pass
    bs = np.array(bs)
    lo, hi = np.percentile(bs, 2.5, 0), np.percentile(bs, 97.5, 0)
    print(
        f'  {k:8s} n={n:2d}  +2: {c[1]:+7.2f} [{lo[1]:+.2f},{hi[1]:+.2f}]   0: {c[2]:+7.2f} [{lo[2]:+.2f},{hi[2]:+.2f}]   per 10 mm z_head: {10 * c[3]:+.2f}'
    )

# stops aggregated per takeoff (cluster unit)
print('\n### batch13 stops, mean per takeoff (cluster = takeoff), type-stratified')


def agg(Ev):
    g = collections.defaultdict(list)
    for e in Ev:
        g[(e['b'], e['tk'])].append(e)
    out = []
    for k, v in g.items():
        d = dict(ad=v[0]['ad'], sc=v[0]['sc'], b=v[0]['b'], ep=v[0]['ep'])
        for kk in ('pre', 's0', 'peak', 's1', 'settle7', 'settle15', 'settle_fab', 'vin'):
            d[kk] = np.nanmean([e.get(kk, np.nan) for e in v])
        d['nev'] = len(v)
        out.append(d)
    return out


A13 = agg([e for e in S if e['b'] == 'batch13'])
for ad in (-2, 0, 2):
    L = [d for d in A13 if d['ad'] == ad]
    print(
        f'  A/D {ad:+d}: takeoffs {len(L)} events {sum(d["nev"] for d in L)}  '
        + '  '.join(
            f'{k} {bootm([d[k] for d in L])[0]:.1f}'
            for k in ('pre', 's0', 'peak', 's1', 'settle7', 'settle_fab', 'vin')
        )
    )
for k in ('pre', 's0', 'peak', 's1', 'settle7', 'settle_fab'):
    A = [d for d in A13 if d['ad'] == -2]
    B = [d for d in A13 if d['ad'] == 2]
    e_, lo, hi, na, nb = strat_diff(A, B, k, lambda d: d['sc'], 2000)
    p = strat_perm(A, B, k, lambda d: d['sc'], 2000)
    print(f'  +2 - -2 {k:10s}: {e_:+.1f} [{lo:+.1f},{hi:+.1f}] p={p:.3f} (n {na}/{nb})')

# stop overshoot vs approach speed (all batches, event level)
print('\n### stop overshoot s0 vs approach depth speed, per batch x A/D (event level)')
for b in ('batch10', 'batch11', 'batch12', 'batch13'):
    for ad in (-2, 0, 2):
        E = [e for e in S if e['b'] == b and e['ad'] == ad and np.isfinite(e['s0'])]
        if len(E) < 3:
            continue
        x = np.array([e['vin'] for e in E])
        y = np.array([e['s0'] for e in E])
        sl = np.polyfit(x, y, 1)
        print(
            f'  {b} A/D {ad:+d}: n={len(E):2d} vin med {np.median(x):4.0f}  s0 mean {y.mean():+5.1f}  peak {np.nanmean([e["peak"] for e in E]):5.1f}'
            f'  settle_fab {np.nanmean([e.get("settle_fab", np.nan) for e in E]):4.0f}  settle7 {np.nanmean([e.get("settle7", np.nan) for e in E]):4.0f}'
            f'  slope {100 * sl[0]:+.2f} mm/100mm/s  zhead {np.median([e["zhead"] for e in E]):.0f}'
        )
# pooled regression: s0 ~ AD + vin + batch FE, event level with takeoff-cluster bootstrap
print('\n### pooled stops: s0 / settle_fab ~ A/D dummies + vin + batch FE (only batches with both arms identify A/D)')


def reg(E, k, fe=True):
    E = [e for e in E if np.isfinite(e.get(k, np.nan))]
    bs_ = sorted({e['b'] for e in E})
    Xm = np.array(
        [
            [1.0, e['ad'] == 2, e['ad'] == 0, (e['vin'] - 350) / 100] + ([e['b'] == b for b in bs_[1:]] if fe else [])
            for e in E
        ],
        float,
    )
    y = np.array([e[k] for e in E])
    return np.linalg.lstsq(Xm, y, rcond=None)[0][:4], len(E)


def cboot(E, k, fe, n=2000):
    c, N = reg(E, k, fe)
    cl = collections.defaultdict(list)
    for e in E:
        cl[(e['b'], e['tk'])].append(e)
    keys = list(cl)
    bs = []
    for _ in range(n):
        Eb = [e for i in rng.integers(0, len(keys), len(keys)) for e in cl[keys[i]]]
        try:
            bs.append(reg(Eb, k, fe)[0])
        except Exception:
            pass
    bs = np.array(bs)
    return c, np.percentile(bs, 2.5, 0), np.percentile(bs, 97.5, 0), N


for label, E, fe in (
    ('batch11+13, batch FE (within-session contrasts only)', [e for e in S if e['b'] in ('batch11', 'batch13')], True),
    ('batch10-13, batch FE', S, True),
    ('batch10-13, NO batch FE (cross-session, confounded)', S, False),
):
    for k in ('s0', 'peak', 's1', 'settle_fab'):
        c, lo, hi, N = cboot(E, k, fe)
        print(
            f'  {label:52s} {k:10s} n={N:3d}  +2 vs -2: {c[1]:+6.1f} [{lo[1]:+.1f},{hi[1]:+.1f}]  0 vs -2: {c[2]:+6.1f} [{lo[2]:+.1f},{hi[2]:+.1f}]  per 100 mm/s: {c[3]:+.1f}'
        )

# pooled per-takeoff lag/gain: tau_h etc. by batch x A/D, and batch-stratified contrasts
print('\n### per batch x A/D, per-takeoff means')
KP = [
    'tau_h',
    'tau_b',
    'tau_bh',
    'g_h',
    'dlag_mm',
    'dlag_v2',
    'dlag_v3',
    'if15',
    'abserr',
    'rv1',
    'zhead',
    'dof',
    'vz_p90',
]
print('batch    AD  ntk ' + ''.join(f'{k:>8}' for k in KP))
for b in ('batch10', 'batch11', 'batch12', 'batch13'):
    for ad in (-2, 0, 2):
        L = [d for d in X if d['b'] == b and d['ad'] == ad]
        if L:
            print(
                f'{b} {ad:+3d} {len(L):4d} ' + ''.join(f'{np.nanmean([d.get(k, np.nan) for d in L]):8.2f}' for k in KP)
            )
print('\n### pooled contrasts stratified by batch x type (A/D pairs only identified where a batch has both)')
for k in ['tau_h', 'tau_b', 'g_h', 'dlag_mm', 'dlag_v2', 'dlag_v3', 'if15', 'abserr', 'rv1']:
    line = f'  {k:8s}'
    for a, b_ in ((-2, 2), (0, 2), (-2, 0)):
        A = [d for d in X if d['ad'] == a]
        B = [d for d in X if d['ad'] == b_]
        e_, lo, hi, na, nb = strat_diff(A, B, k, lambda d: (d['b'], d['sc']), 2000)
        line += f'  {b_:+d}-{a:+d}: {e_:+.2f} [{lo:+.2f},{hi:+.2f}]'
    print(line)
print(
    '\n### cross-session pooled (batch10-13), type-stratified only; distance/DOF differ between batches: LABEL AS CONFOUNDED'
)
for k in ['tau_h', 'tau_b', 'g_h', 'dlag_mm', 'dlag_v2', 'dlag_v3', 'if15', 'abserr']:
    A = [d for d in X if d['ad'] == -2]
    B = [d for d in X if d['ad'] == 2]
    e_, lo, hi, na, nb = strat_diff(A, B, k, lambda d: d['sc'], 2000)
    p = strat_perm(A, B, k, lambda d: d['sc'], 2000)
    print(f'  +2 - -2 {k:8s}: {e_:+.2f} [{lo:+.2f},{hi:+.2f}] p={p:.3f} n {na}/{nb}')

# MDE (80% power, two-sided 5%) for batch13 n's: 2.8 * sqrt(sA^2/nA + sB^2/nB)
print('\n### MDE batch13 -2 vs +2 (80% power, alpha .05, unstratified SD)')
for k in [
    'if_on',
    'if15',
    'abserr',
    'dlag_mm',
    'dlag_v2',
    'dlag_v3',
    'tau_h',
    'tau_b',
    'g_h',
    'rv1',
    'rv_settle',
    'on',
    'first',
]:
    a = np.array([d.get(k, np.nan) for d in x13 if d['ad'] == -2])
    b = np.array([d.get(k, np.nan) for d in x13 if d['ad'] == 2])
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    print(
        f'  {k:10s} sd {np.std(np.r_[a, b], ddof=1):7.3f}  n {len(a)}/{len(b)}  MDE {2.8 * np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b)):.3f}'
    )
E = [e for e in S if e['b'] == 'batch13']
for k in ('s0', 'settle7', 'settle_fab'):
    a = np.array([e.get(k, np.nan) for e in E if e['ad'] == -2])
    b = np.array([e.get(k, np.nan) for e in E if e['ad'] == 2])
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    print(
        f'  stop {k:10s} sd {np.std(np.r_[a, b], ddof=1):6.1f}  n {len(a)}/{len(b)}  MDE {2.8 * np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b)):.1f}'
    )
