# PROTOTYPE, not runtime code. eagle probe 2026-10-07: the Gemini report's "uncertainty-weighted modal clustering"
# pooling, applied offline to the existing Edge Spread contour dump (no decode).
#
# Data: <scratch>/rawnoise/es2/contours854.csv (per-contour sigma, sd_log2, chi2r, t, n of the Split-Green Edge Fit, 208
# rows of the 854 set) and zones854.csv; labels: the 854 study table (the user's own HUMAN grades), via v3lib.load854.
# Run with PYTHONPATH = <repo>:<repo>/analysis-scripts/rawnoise:{v3,v3n,es,edge} and MAGPIE_SCRATCH set.
#
# Units: contour sigma in SENSOR px (the dump); the report states its constants in HALF-res px, so every report
# constant is doubled here (0.35 half px -> 0.70 sensor px, bin 0.1 -> 0.2, window +-0.2 -> +-0.4, h 0.15 -> 0.30).
#
# Report weights: w = L * CNR / (1 + Var(sigma) / sigma_prior^2). The dump has no amplitude, so
#   CNR * sqrt(L) ~ t (combined contrast significance), L ~ n (fit samples)  ->  L * CNR ~ t * sqrt(n);
#   Var(sigma) = (sigma * ln2 * sd_log2)^2; sigma_prior = 0.5 half px = 1.0 sensor px (report: not given; my choice).
# Report outlier rule: drop sigma < 0.70 sensor px, and sd(sigma) > 0.4 sigma (sd_log2 * ln2 > 0.4).
import csv
import os
import sys

import numpy as np

import v3lib as L

SCR = os.environ.get('MAGPIE_SCRATCH', '.')
ES2 = os.path.join(SCR, 'rawnoise', 'es2')
LN2 = np.log(2.0)


def load(path):
    by = {}
    for r in csv.DictReader(open(path)):
        by.setdefault((r['path'], r['fit']), []).append(r)
    out = {}
    for k, rs in by.items():
        out[k] = {
            c: np.array([float(r[c]) for r in rs]) for c in ('sigma', 'sd_log2', 'chi2r', 't', 'n', 'floor', 'valid')
        }
    return out


def keep_mask(c, scope):
    """scope 'sig': every contour with t >= 6 not on the grid floor (no chi2 gate); 'val': the spike's valid contours"""
    ok = np.isfinite(c['sigma']) & np.isfinite(c['sd_log2'])
    if scope == 'val':
        return ok & (c['valid'] == 1)
    return ok & (c['t'] >= 6.0) & (c['floor'] == 0)


def report_weights(c, m):
    s = c['sigma'][m]
    var = (s * LN2 * c['sd_log2'][m]) ** 2
    return c['t'][m] * np.sqrt(c['n'][m]) / (1.0 + var / 1.0**2)


def modal_hist(s, w):
    """report p15 step 3: weighted histogram over [0.7, 8] sensor px, bin 0.2; the lowest-sigma local mode whose
    windowed weight (+-0.4) exceeds 15 % of the total; zone value = weighted mean inside the window"""
    edges = np.arange(0.7, 8.0001, 0.2)
    h, _ = np.histogram(s, edges, weights=w)
    tot = w.sum()
    ctr = 0.5 * (edges[1:] + edges[:-1])
    for k in range(len(h)):
        left = h[k - 1] if k > 0 else -1
        right = h[k + 1] if k + 1 < len(h) else -1
        if h[k] > 0 and h[k] >= left and h[k] >= right:
            win = np.abs(s - ctr[k]) <= 0.4
            if w[win].sum() >= 0.15 * tot:
                return float(np.average(s[win], weights=w[win]))
    return float(np.average(s, weights=w))


def modal_kde(s, w):
    """report p8: KDE over [0.6, 8] sensor px, h 0.30; the first local mode whose density is >= 20 % of the max"""
    g = np.linspace(0.6, 8.0, 371)
    p = (w[None, :] * np.exp(-0.5 * ((g[:, None] - s[None, :]) / 0.30) ** 2)).sum(1)
    pk = [k for k in range(1, len(g) - 1) if p[k] >= p[k - 1] and p[k] >= p[k + 1]]
    for k in pk:
        if p[k] >= 0.2 * p.max():
            return float(g[k])
    return float(g[np.argmax(p)])


def zone_value(c, scope, kind):
    m = keep_mask(c, scope)
    if kind.startswith('rep'):  # report outlier rule on top of the scope
        m &= (c['sigma'] >= 0.70) & (c['sd_log2'] * LN2 <= 0.4)
    if m.sum() < 3:
        return np.nan
    s, w = c['sigma'][m], report_weights(c, m)
    if kind.endswith('hist'):
        return modal_hist(s, w)
    if kind.endswith('kde'):
        return modal_kde(s, w)
    raise ValueError(kind)


def pair_acc(x, y, g):
    c = n = 0.0
    for b in np.unique(g):
        mb = g == b
        a, d = x[mb & (y == 1)], x[mb & (y == 0)]
        if len(a) and len(d):
            dd = a[:, None] - d[None, :]
            c += (dd > 0).sum() + 0.5 * (dd == 0).sum()
            n += dd.size
    return c / n if n else np.nan, int(n)


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    D = L.load854()
    zr = {r['path']: r for r in csv.DictReader(open(os.path.join(ES2, 'zones854.csv')))}
    have = np.array([p in zr for p in D['path']])
    D = {k: (v[have] if isinstance(v, np.ndarray) and len(v) == len(have) else v) for k, v in D.items()}
    cons = load(os.path.join(ES2, 'contours854.csv'))
    y, grp, paths = D['y_a'], D['group'], list(D['path'])
    S, cover = {'v1': D['lum_r2post']}, {}
    for fit in ('es', 'rgb'):
        for scope in ('sig', 'val'):
            for kind in ('hist', 'kde', 'rep_hist', 'rep_kde'):
                name = f'{fit}|{scope}|{kind}'
                v = np.array([zone_value(cons[(p, fit)], scope, kind) if (p, fit) in cons else np.nan for p in paths])
                cover[name] = np.isfinite(v).mean()
                x = -np.log2(v)  # sharper = higher
                S[name] = np.where(np.isfinite(x), x, np.nanmin(x) - 1.0)  # no reading ranks worst
    RS = L.resamples(grp, nb)
    names = [k for k in S if k != 'v1']
    obs, cis, df = L.cond_stats(S, y, np.ones(len(y), bool), RS, ['v1'] + names, [(k, 'v1') for k in names])
    print(f'rows {len(y)} pos {int(y.sum())} bursts {len(set(grp))}; human grades (854 table), target a')
    pa, npair = pair_acc(S['v1'], y, grp)
    print(f'v1 AUC {L.f3(obs["v1"], *cis["v1"])}  within-burst {pa:.3f} ({npair} pairs)')
    for k in names:
        pa, _ = pair_acc(S[k], y, grp)
        print(
            f'{k:22s} AUC {L.f3(obs[k], *cis[k])}  diff {L.f3(*df[(k, "v1")])}  within {pa:.3f}  cover {cover[k]:.2f}'
        )


if __name__ == '__main__':
    main()
