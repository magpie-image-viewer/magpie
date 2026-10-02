"""Drivers of detection and box behaviour (FIELD-PARK1-BOX.md §5).

usage: python3 bx_drivers.py > drivers.txt
Unit = burst (perched phase: no-takeoff bursts + pre-t0 of takeoff bursts) or takeoff (fate sample of bx_fate.py).
Univariate: group means with run-cluster bootstrap CIs. Multivariable: OLS (linear probability / linear rate) with
standardised continuous covariates; CIs from a two-stage run-cluster bootstrap of the coefficients (2000 reps).
Every covariate is confounded with scene/run (FIELD-PARK1-ANALYSIS.md §2.3, §7.1); results are associations.
Tests counted for multiplicity: 6 outcomes x ~9 covariates ~ 54; Bonferroni 0.05/54 ~ 0.001.
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, mean_of, pooled, fmt, _cl_index, _draw

RNG = np.random.default_rng(11)
f = pd.read_pickle(OUT + 'frames_box2.pkl')
b = pd.read_csv(OUT + 'bursts_box.csv', index_col=0)
ph = pd.read_csv(OUT + 'phase_metrics.csv')
tk = pd.read_csv(OUT + 'fate_takeoffs.csv', index_col=0)


def ols_boot(d, y, xs, n=2000, w=None):
    d = d.dropna(subset=[y] + xs).reset_index(drop=True)
    X = np.column_stack([np.ones(len(d))] + [d[x].values.astype(float) for x in xs])
    Y = d[y].values.astype(float)
    W = np.ones(len(d)) if w is None else d[w].values.astype(float)

    def fit(ix):
        sw = np.sqrt(W[ix])
        beta, *_ = np.linalg.lstsq(X[ix] * sw[:, None], Y[ix] * sw, rcond=None)
        return beta

    est = fit(np.arange(len(d)))
    cls = _cl_index(d, 'run')
    B = np.array([fit(_draw(cls, RNG)) for _ in range(n)])
    lo, hi = np.percentile(B, 2.5, axis=0), np.percentile(B, 97.5, axis=0)
    p = [2 * min((B[:, k] <= 0).mean(), (B[:, k] >= 0).mean()) for k in range(B.shape[1])]
    out = pd.DataFrame(dict(coef=est, lo=lo, hi=hi, p_boot=p), index=['const'] + xs)
    return out, len(d), d.run.nunique()


def z(x):
    return (x - x.mean()) / x.std()


# ---------- perched phase ----------
P = ph[((ph.bset == 'no_takeoff') & (ph.phase == 'all')) | ((ph.bset == 'takeoff') & (ph.phase == 'pre'))].copy()
P = P[~P.jay_watoff.astype(bool)]
P['dark'] = (P.tone == 'dark').astype(float)
P['bwjay'] = P.tone.isin(['bw', 'jay']).astype(float)
P['dense'] = (P.clutter == 'dense').astype(float)
P['some'] = (P.clutter == 'some').astype(float)
P['ext14'] = (P.ext == '1.4x').astype(float)
P['spot'] = (P.area == 'Spot AF').astype(float)
P['lpx'] = np.log(P.bird_px)
P['lfd'] = np.log(P.fd_m)
P['liso'] = np.log(P.iso)
P['pre'] = (P.bset == 'takeoff').astype(float)
P['foliage'] = (P.scene == 'foliage').astype(float)
P['ts'] = P.TS.astype(float) / 2
P['flip_rate'] = P.flips / P.t_ss
P['jump_rate'] = P.jumps / P.t_ss

print('== perched phase: head (eye) share of single-box frames vs estimated bird size / distance / tone / clutter')
for col, bins in [('bird_px', [0, 800, 1200, 1600, 2000, 3000, 20000]), ('fd_m', [0, 8, 12, 16, 25, 40, 200])]:
    P['bin'] = pd.cut(P[col], bins)
    g = (
        P[P.n_single > 0]
        .groupby('bin', observed=True)
        .agg(
            bursts=('p_head', 'size'),
            runs=('run', 'nunique'),
            head=('p_head', 'mean'),
            multi=('p_multi', 'mean'),
            head_px=('head_px', 'median'),
            body_px=('body_px', 'median'),
        )
    )
    print('  by', col)
    print(g.round(2).to_string())
for col in ['tone', 'clutter', 'scene', 'ext', 'area', 'bset']:
    print(
        '  by %-8s' % col,
        '; '.join(
            '%s head %.2f multi %.3f flips/s %.2f jumps/s %.2f (n=%d, runs %d)'
            % (
                k,
                g.p_head.mean(),
                g.p_multi.mean(),
                g.flips.sum() / g.t_ss.sum(),
                g.jumps.sum() / g.t_ss.sum(),
                len(g),
                g.run.nunique(),
            )
            for k, g in P.groupby(col)
        ),
    )

print(
    '\n== perched phase, multivariable OLS (coef per 1 SD for lpx, lfd, liso; 0/1 otherwise); run-cluster bootstrap CIs'
)
xs = ['pre', 'dark', 'bwjay', 'dense', 'some', 'lpx', 'lfd', 'liso', 'ext14', 'spot', 'ts']
PP = P.copy()
for c in ['lpx', 'lfd', 'liso']:
    PP[c] = z(PP[c])
for y, w, dd in [
    ('p_head', None, PP[PP.n_single > 0]),
    ('p_multi', None, PP),
    ('flip_rate', 't_ss', PP[PP.t_ss >= 0.2]),
    ('jump_rate', 't_ss', PP[PP.t_ss >= 0.2]),
]:
    o, n, r = ols_boot(dd, y, xs, w=w)
    print('  --', y, '(n=%d bursts, %d runs%s)' % (n, r, ', weighted by pair time' if w else ''))
    print(o.round(3).to_string())

# ---------- takeoffs ----------
T = tk.copy()
T['fly'] = (T.ttype == 'fly').astype(float)
T['dark'] = (T.tone == 'dark').astype(float)
T['dense'] = (T.clutter == 'dense').astype(float)
T['clear'] = (T.clutter == 'clear').astype(float)
T['ext14'] = (T.ext == '1.4x').astype(float)
T['spot'] = (T.area == 'Spot AF').astype(float)
T['lpx'] = z(np.log(T.bird_px))
T['lfd'] = z(np.log(T.fd_m))
T['liso'] = z(np.log(T.iso))
T['ts'] = T.TS.astype(float) / 2
T['ground'] = (T.scene == 'ground').astype(float)
T['lost'] = (T.fate != 'followed').astype(float)
T['perch'] = (T.fate == 'perch').astype(float)
print('\n== takeoffs (n=%d): share of t0..t0+14 frames with the box on the bird; univariate (run bootstrap)' % len(T))
for col in ['ttype', 'tone', 'clutter', 'scene', 'ext', 'area', 'set']:
    parts = []
    for k, g in T.groupby(col):
        if len(g) >= 3:
            e = boot(g, mean_of('share_on'), n=1000)
            parts.append('%s %.2f [%.2f, %.2f] n=%d' % (k, e[0], e[1], e[2], len(g)))
        else:
            parts.append('%s %.2f n=%d' % (k, g.share_on.mean(), len(g)))
    print('  by %-8s' % col, '; '.join(parts))
T['pxbin'] = pd.qcut(T.bird_px, 4)
print(
    '  by est. bird size quartile:',
    T.groupby('pxbin', observed=True).share_on.agg(['mean', 'size']).round(2).to_dict('index'),
)
T['fdbin'] = pd.cut(T.fd_m, [0, 8, 12, 20, 200])
print('  by distance:', T.groupby('fdbin', observed=True).share_on.agg(['mean', 'size']).round(2).to_dict('index'))
print('  tone x type:', T.groupby(['tone', 'ttype']).share_on.agg(['mean', 'size']).round(2).to_dict('index'))
print('  clutter x type:', T.groupby(['clutter', 'ttype']).share_on.agg(['mean', 'size']).round(2).to_dict('index'))
for y in ['share_on', 'lost']:
    for xs in [
        ['fly', 'dark', 'dense', 'clear', 'lpx', 'lfd'],
        ['fly', 'dark', 'dense', 'clear', 'lpx', 'lfd', 'ext14', 'spot', 'liso', 'ts'],
    ]:
        o, n, r = ols_boot(T, y, xs)
        print('\n  -- OLS %s (n=%d takeoffs, %d runs)' % (y, n, r))
        print(o.round(3).to_string())

# ---------- flicker with the box on the bird after takeoff, vs screen ----------
t = pd.read_pickle(OUT + 'fate_frames.pkl').sort_values(['B', 'j'])
p = t.groupby('B').shift(1)
ok = t.pair_ss & (p.rel == t.rel - 1)
on2 = ok & (t.bob == 1) & (p.bob == 1)
post = on2 & (t.rel >= 1) & (t.rel <= 14)
pre = ok & (t.rel <= -1)
print('\n== head<->body flips per second: after t0 with the box on the bird in both frames (rater), vs perched pre-t0')
for name, m in [('post, box on bird', post), ('pre-t0 (t0-8..t0-1)', pre & (t.rel >= -8))]:
    g = t[m]
    per = g.groupby('B').agg(fl=('flip', 'sum'), n=('flip', 'size'))
    per = per.join(b.run)
    e = boot(per.reset_index(), pooled('fl', 'n'), n=2000)
    print(
        '  %-22s pairs %d, flips %d -> %.2f /s [%.2f, %.2f] (%d takeoffs)'
        % (name, len(g), int(g.flip.sum()), 30 * e[0], 30 * e[1], 30 * e[2], per.shape[0])
    )
