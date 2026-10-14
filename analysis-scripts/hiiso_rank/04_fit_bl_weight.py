# THROWAWAY analysis code (Band Ladder noise-gated weight fit, 2026-10-15). Not runtime. numpy only.
"""Fit of a noise-gated Band Ladder weight on the user's HUMAN Pair Rating picks (not agent labels).

Pair set: P (set P of notes/2026-10-14-band-ladder-runtime.md: the within-burst pairs |du| > 0.28 of
analysis-scripts/nn/ladder.py pair_index, 40 bursts, ISO 400 .. 12800) pooled with the high-ISO series' frame-vs-frame non-tie
picks (hiiso_rank/02_eval.py replay; series 0..7 of the 2026-10-14 high-ISO shoot, ISO 6400 .. 51200; S07's picks were made on
the little plant in the back of the window, not the foreground leaves).

Score of a frame: s = off + W_GD x_rel + Wbl(Ln) bl_term, off = the logit of the shipped base score (P: merged11 p; high-ISO
frames: none exists, off = 0, offset-free form), W_GD = 2.19 as shipped, bl_term = clip(bl_rel / 5, -0.6, 0.5), Ln =
log2(rb_sn / s0), the Fusion Score's own noise level (merged.noise_term WITHOUT the clip to [lo, hi]: the clip would flatten
everything above rb_sn 8.9). Wbl(Ln) = W g(Ln), g a gate: step, sigmoid (scale s), ramp (width w) or 1 (always on).
Fit: pair logistic P(i beats j) = sigmoid(s_i - s_j), W by 1-D Newton (ridge 0.01), the gate parameters by grid on the log
likelihood. Evaluation: leave-one-burst-out (the whole fit, grid included, redone without the held-out burst), pair accuracy
with half credit for a tie, paired difference against the shipped score on the same pairs, bootstrap 95 % CI over bursts
(2000 draws; a burst drawn k times weighs k) and over pairs. Pairs need both frames with gd and bl readings.
Usage: python 04_fit_bl_weight.py <picks snapshot> <features.csv> <out dir>
"""

import csv
import importlib.util
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
DATA = os.environ['MAGPIE_DATA']
SCR = os.path.join(DATA, '_scratch')
from field import bandladder, merged  # noqa: E402


def load(name, path):
    sp = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(sp)
    sys.modules[name] = m
    sp.loader.exec_module(m)
    return m


lad = load('ladder', os.path.join(REPO, 'analysis-scripts', 'nn', 'ladder.py'))
ev = load('hev', os.path.join(HERE, '02_eval.py'))
S0 = merged.MAIN['s0']
WGD = 2.19
NBOOT = 2000
BANDS = (('ISO<1600', 0, 1600), ('ISO1600-5000', 1600, 6400), ('ISO>=6400', 6400, 1e9))


def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def build_p():
    """set P -> frame arrays and pairs: dict(burst, iso, ln, off, x, t, I, J, S)"""
    T = lad.build_table(SCR, os.path.join(SCR, 'rgd-spec', 'golden_P.csv'))
    R, lab = lad.readings(T)
    burst, L = lab['burst'], lab['L']
    bl = {(r['item'], r['frame']): r for r in csv.DictReader(open(os.path.join(SCR, 'sparrow-bl', 'P_bl.csv')))}
    n = len(T)
    E, mloc, m = np.full((n, 5), np.nan), np.full(n, np.nan), np.full(n, np.nan)
    a, b = np.full(n, np.nan), np.full(n, np.nan)
    for i, t in enumerate(T):
        r = bl.get((t['u']['item'], t['u']['frame']))
        if r:
            E[i] = [float(r['E%d' % k]) for k in range(5)]
            mloc[i], m[i], a[i], b[i] = float(r['mloc']), float(r['m']), float(r['a']), float(r['b'])
    brel = np.full(n, np.nan)
    for bid in np.unique(burst):
        ix = np.flatnonzero(burst == bid)
        ab = bandladder.pool_noise(a[ix], b[ix])
        if ab is None:
            continue
        ok = ix[np.isfinite(m[ix])]
        _, brel[ok] = bandladder.burst_scores(E[ok], mloc[ok], m[ok], ab[0], ab[1])
    sn = np.array([num(t['a'].get('rb_noise_sigma')) for t in T])
    P = lad.pair_index(burst, lab['u'], lab['D'])
    return dict(
        burst=burst,
        iso=lab['iso'],
        ln=np.log2(sn / S0),
        off=L,
        x=lab['x_rel'],
        t=np.clip(brel / 5.0, -0.6, 0.5),
        I=P[0],
        J=P[1],
        S=P[2],
    )


def build_h(picks_csv, feat_csv, series):
    """high-ISO series -> the same dict; burst ids 1000 + series; pairs are the picks (winner, loser) -> I winner, S +1"""
    picks, _, _ = ev.replay(picks_csv)
    F = {}
    for r in csv.DictReader(open(feat_csv)):
        F.setdefault(int(r['series']), []).append(r)
    off = 0
    out = dict(burst=[], iso=[], ln=[], off=[], x=[], t=[], I=[], J=[])
    for s in series:
        rows = sorted(F[s], key=lambda r: int(r['k']))
        col = lambda c: np.array([num(r[c]) for r in rows])
        reg = np.array([int(r['registered']) for r in rows], bool)
        t = np.clip(col('bl_rel') / 5.0, -0.6, 0.5)
        x = col('gd_rel')
        ok = reg & np.isfinite(t) & np.isfinite(x)
        out['burst'] += [1000 + s] * len(rows)
        out['iso'] += list(col('iso'))
        out['ln'] += list(np.log2(col('rb_sn') / S0))
        out['off'] += [math.nan] * len(rows)  # no Fusion Score for these frames (AF mode multi): offset-free form
        out['x'] += list(np.where(ok, x, np.nan))
        out['t'] += list(np.where(ok, t, np.nan))
        for w, l in picks.get(s, []):
            out['I'].append(off + w)
            out['J'].append(off + l)
        off += len(rows)
    for k in out:
        out[k] = np.array(out[k])
    out['I'], out['J'] = out['I'].astype(int), out['J'].astype(int)
    out['S'] = np.ones(len(out['I']))
    return out


def merge(a, b):
    n = len(a['burst'])
    o = {k: np.concatenate([a[k], b[k]]) for k in ('burst', 'iso', 'ln', 'off', 'x', 't')}
    o['I'] = np.concatenate([a['I'], b['I'] + n])
    o['J'] = np.concatenate([a['J'], b['J'] + n])
    o['S'] = np.concatenate([a['S'], b['S']])
    return o


def gate(ln, shape, L0, w):
    """g(Ln) in [0, 1]"""
    if shape == 'always':
        return np.ones_like(ln)
    z = (ln - L0) / max(w, 1e-9)
    if shape == 'step':
        return (ln >= L0).astype(float)
    if shape == 'sigmoid':
        return 1 / (1 + np.exp(-np.clip(z, -30, 30)))
    if shape == 'ramp':
        return np.clip(z, 0.0, 1.0)
    raise ValueError(shape)


def prep(D):
    """pair arrays with the oriented base difference; pairs with a missing gd/bl value of either frame dropped"""
    I, J, S = D['I'], D['J'], D['S']
    ok = np.isfinite(D['x'][I]) & np.isfinite(D['x'][J]) & np.isfinite(D['t'][I]) & np.isfinite(D['t'][J])
    ok &= np.isfinite(D['ln'][I]) & np.isfinite(D['ln'][J])
    I, J, S = I[ok], J[ok], S[ok]
    off = np.nan_to_num(D['off'], nan=0.0)
    bothoff = np.isfinite(D['off'][I]) & np.isfinite(D['off'][J])
    off_d = np.where(bothoff, off[I] - off[J], 0.0) * S
    base = off_d + WGD * (D['x'][I] - D['x'][J]) * S  # the shipped score difference, oriented to the winner
    return dict(
        I=I,
        J=J,
        S=S,
        base=base,
        ti=D['t'][I] * S,
        tj=D['t'][J] * S,
        li=D['ln'][I],
        lj=D['ln'][J],
        burst=D['burst'][I],
        iso=D['iso'][I],
    )


def feat(Q, shape, L0, w):
    """the oriented Band Ladder feature of each pair for unit W: g_i t_i - g_j t_j"""
    return gate(Q['li'], shape, L0, w) * Q['ti'] - gate(Q['lj'], shape, L0, w) * Q['tj']


def newton(f, base, lam=0.01, iters=40):
    """W of P(win) = sigmoid(base + W f), ridge lam; returns (W, log likelihood)"""
    w = 0.0
    for _ in range(iters):
        z = base + w * f
        q = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
        g = np.sum(f * (q - 1)) + lam * w
        h = np.sum(f * f * q * (1 - q)) + lam
        w -= g / h
    z = base + w * f
    return w, float(-np.sum(np.logaddexp(0, -z)) - 0.5 * lam * w * w)


GRID = (
    [('always', 0.0, 1.0)]
    + [('step', l0, 1.0) for l0 in np.arange(-0.4, 3.61, 0.1)]
    + [('sigmoid', l0, s) for l0 in np.arange(-0.4, 3.61, 0.1) for s in (0.15, 0.25, 0.5, 1.0)]
    + [('ramp', l0, w) for l0 in np.arange(-0.4, 3.61, 0.1) for w in (0.25, 0.5, 1.0, 2.0)]
)


def fit(Q, shapes):
    """best (shape, L0, w, W, ll) over the grid restricted to the shapes, by log likelihood"""
    best = None
    for shape, l0, w in GRID:
        if shape not in shapes:
            continue
        W, ll = newton(feat(Q, shape, l0, w), Q['base'])
        if best is None or ll > best[4]:
            best = (shape, float(l0), float(w), float(W), ll)
    return best


def sub(Q, m):
    return {k: v[m] for k, v in Q.items()}


def credit(d):
    return (d > 0) + 0.5 * (d == 0)


def lobo(Q, shapes):
    """held-out pair credit of the model and of the shipped score, and the fold fits"""
    cm, fits = np.zeros(len(Q['base'])), {}
    for b in np.unique(Q['burst']):
        te = Q['burst'] == b
        shape, l0, w, W, ll = fit(sub(Q, ~te), shapes)
        T = sub(Q, te)
        cm[te] = credit(T['base'] + W * feat(T, shape, l0, w))
        fits[b] = (shape, l0, w, W)
    return cm, fits


def boot(Q, x, mask, rng, by_burst=True):
    """mean of x over the masked pairs and its 95 % CI (burst bootstrap or pair bootstrap)"""
    xs, bs = x[mask], Q['burst'][mask]
    if len(xs) == 0:
        return math.nan, math.nan, math.nan, 0
    if by_burst:
        ub = np.unique(bs)
        pos = np.searchsorted(ub, bs)
        sums, cnt = np.bincount(pos, xs, len(ub)), np.bincount(pos, minlength=len(ub)).astype(float)
        idx = rng.integers(0, len(ub), (NBOOT, len(ub)))
        m = sums[idx].sum(1) / np.maximum(cnt[idx].sum(1), 1)
    else:
        idx = rng.integers(0, len(xs), (NBOOT, len(xs)))
        m = xs[idx].mean(1)
    return float(xs.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5)), len(xs)


def table(Q, cm, cs, label, rng, out):
    """accuracy of the model (LOBO), the shipped score and the paired difference per group"""
    is_h = Q['burst'] >= 1000
    groups = [
        ('pooled', np.ones(len(cm), bool)),
        ('P only', ~is_h),
        ('highISO', is_h),
        ('highISO w/o S07', is_h & (Q['burst'] != 1007)),
        ('pooled w/o S07', Q['burst'] != 1007),
    ]
    for n, lo, hi in BANDS:
        groups.append((n + ' (all)', (Q['iso'] >= lo) & (Q['iso'] < hi)))
        groups.append((n + ' (w/o S07)', (Q['iso'] >= lo) & (Q['iso'] < hi) & (Q['burst'] != 1007)))
    for n, lo, hi in BANDS:
        groups.append((n + ' P', (Q['iso'] >= lo) & (Q['iso'] < hi) & ~is_h))
        groups.append((n + ' highISO', (Q['iso'] >= lo) & (Q['iso'] < hi) & is_h))
    out.append('\n== %s' % label)
    out.append(
        '%-22s %5s %5s | %-24s %-24s | %-34s %-34s'
        % (
            'group',
            'pairs',
            'bursts',
            'model LOBO acc',
            'shipped acc',
            'diff, burst-boot 95 % CI',
            'diff, pair-boot 95 % CI',
        )
    )
    for g, mk in groups:
        if mk.sum() == 0:
            continue
        a = boot(Q, cm, mk, rng)
        s = boot(Q, cs, mk, rng)
        d1 = boot(Q, cm - cs, mk, rng)
        d2 = boot(Q, cm - cs, mk, rng, False)
        out.append(
            '%-22s %5d %5d | %.3f [%.3f, %.3f]   %.3f [%.3f, %.3f]   | %+.3f [%+.3f, %+.3f]   %+.3f [%+.3f, %+.3f]'
            % (g, a[3], len(np.unique(Q['burst'][mk])), *a[:3], *s[:3], *d1[:3], *d2[:3])
        )


def main():
    picks, feat_csv, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    rng = np.random.default_rng(5)
    D = merge(build_p(), build_h(picks, feat_csv, range(8)))
    Q = prep(D)
    out = [
        'picks %s; features %s; human picks (Pair Rating), not agent labels'
        % (os.path.basename(picks), os.path.basename(feat_csv))
    ]
    is_h = Q['burst'] >= 1000
    out.append(
        'pairs used: P %d (%d bursts), highISO %d (%d series); dropped for a missing reading: %d'
        % (
            (~is_h).sum(),
            len(np.unique(Q['burst'][~is_h])),
            is_h.sum(),
            len(np.unique(Q['burst'][is_h])),
            len(D['I']) - len(Q['I']),
        )
    )
    cs = credit(Q['base'])
    for shapes in (('always',), ('step',), ('sigmoid',), ('ramp',)):
        full = fit(Q, shapes)
        out.append('in-sample %s: shape %s L0 %.2f w %.2f W %.3f ll %.1f' % (shapes[0], *full[:4], full[4]))
        # also without S07
    for shapes in (('always',), ('step',), ('sigmoid',), ('ramp',)):
        cm, fits = lobo(Q, shapes)
        Ws = np.array([f[3] for f in fits.values()])
        L0s = np.array([f[1] for f in fits.values()])
        out.append(
            '\nLOBO %s: fold W %.2f..%.2f (median %.2f), L0 %.2f..%.2f (median %.2f)'
            % (shapes[0], Ws.min(), Ws.max(), np.median(Ws), L0s.min(), L0s.max(), np.median(L0s))
        )
        table(Q, cm, cs, 'LOBO ' + shapes[0], rng, out)
    Qn = sub(Q, Q['burst'] != 1007)
    out.append('\n---- fit WITHOUT S07 (S07 picks left out of fit and of the held-out rows)')
    csn = credit(Qn['base'])
    for shapes in (('step',), ('sigmoid',), ('ramp',)):
        full = fit(Qn, shapes)
        out.append('in-sample %s: shape %s L0 %.2f w %.2f W %.3f ll %.1f' % (shapes[0], *full[:4], full[4]))
        cm, fits = lobo(Qn, shapes)
        table(Qn, cm, csn, 'LOBO %s (no S07)' % shapes[0], rng, out)
    open(os.path.join(outdir, 'fit.txt'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
