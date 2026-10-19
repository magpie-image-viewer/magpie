#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Stage 3: tables from the pair predictions of 2026-10-20-tabicl-pairs.py.
"""Pair agreement per set and ISO band (decisive owner picks only; ties are scored by the calibration block), paired
burst bootstrap (2000 draws over bursts, pairs both arms order), reliability bins, ECE, Brier, log score, the cannot-tell share.

usage: tabicl-report.py PAIRS.json [PAIRS2.json ...]   (the arms of all files are merged; m14 comes from the metadata)"""

import json
import sys

import numpy as np

BANDS = [('<1600', 0, 1600), ('1600-5000', 1600, 6400), ('>=6400', 6400, 10**9)]


def load(paths):
    arms, meta, Y = {}, None, None
    for p in paths:
        d = json.load(open(p))
        meta, Y = d['meta'], np.array(d['Y'])
        for k, v in d['arms'].items():
            arms[k] = np.array(v)
    ua = np.array([m['ua'] for m in meta])
    ub = np.array([m['ub'] for m in meta])
    return arms, meta, Y, ua, ub


def verdicts(arms, ua, ub):
    """A-sharper verdict per arm: True / False, NaN-free; None = arm gives no order"""
    v = {'m14': (ua < ub).astype(float)}
    v['m14'][ua == ub] = np.nan
    for k, P in arms.items():
        v[k] = (P[:, 0] > P[:, 1]).astype(float)
    return v


def agree(v, Y, sel):
    s = sel & (Y != 2) & np.isfinite(v)
    return (v[s] == (Y[s] == 0)).mean() if s.any() else np.nan, int(s.sum())


def boot_diff(v1, v2, Y, sel, cks, nb=2000, seed=1):
    s = np.flatnonzero(sel & (Y != 2) & np.isfinite(v1) & np.isfinite(v2))
    if len(s) == 0:
        return None
    c1 = (v1[s] == (Y[s] == 0)).astype(float)
    c2 = (v2[s] == (Y[s] == 0)).astype(float)
    ug = sorted(set(cks[s]))
    gi = {g: np.flatnonzero(cks[s] == g) for g in ug}
    rng = np.random.default_rng(seed)
    d = []
    for _ in range(nb):
        pick = rng.integers(0, len(ug), len(ug))
        ii = np.concatenate([gi[ug[i]] for i in pick])
        d.append(c1[ii].mean() - c2[ii].mean())
    return c1.mean() - c2.mean(), np.percentile(d, 2.5), np.percentile(d, 97.5), len(s)


def calib(P, Y, sel, nbins=8):
    s = sel & (Y != 2)
    q = P[s, 0] / (P[s, 0] + P[s, 1] + 1e-12)
    t = (Y[s] == 0).astype(float)
    brier = float(np.mean((q - t) ** 2))
    ll = float(-np.mean(np.log(np.clip(np.where(t == 1, q, 1 - q), 1e-6, 1))))
    order = np.argsort(np.abs(q - 0.5))
    conf = np.maximum(q, 1 - q)
    corr = ((q > 0.5) == (t == 1)).astype(float)
    bins = np.array_split(np.argsort(conf), nbins)
    ece = sum(len(b) / len(q) * abs(conf[b].mean() - corr[b].mean()) for b in bins)
    rel = [(float(conf[b].mean()), float(corr[b].mean()), len(b)) for b in bins]
    # all rows: tie share
    tie_pred = float(P[sel, 2].mean())
    tie_obs = float((Y[sel] == 2).mean())
    abst = sel & (P[:, 2] > np.maximum(P[:, 0], P[:, 1]))
    ll3 = float(-np.mean(np.log(np.clip(P[sel][np.arange(sel.sum()), Y[sel]], 1e-6, 1))))
    return dict(
        brier=brier,
        ll=ll,
        ece=float(ece),
        rel=rel,
        tie_pred=tie_pred,
        tie_obs=tie_obs,
        n_abst=int(abst.sum()),
        tie_obs_in_abst=float((Y[abst] == 2).mean()) if abst.any() else None,
        ll3=ll3,
        n=int(sel.sum()),
    )


def main():
    arms, meta, Y, ua, ub = load(sys.argv[1:])
    sets = np.array([m['set'] for m in meta])
    cks = np.array([m['ck'] for m in meta])
    iso = np.array([m['iso'] for m in meta], float)
    V = verdicts(arms, ua, ub)
    names = list(V)
    groups = {s: sets == s for s in ('H', 'C', 'P', 'R')}
    groups['fit(H+C+P+R)'] = np.isin(sets, ['H', 'C', 'P', 'R'])
    groups['V1'] = sets == 'V1'
    groups['V2'] = sets == 'V2'
    groups['V(V1+V2)'] = np.isin(sets, ['V1', 'V2'])
    groups['all'] = np.ones(len(Y), bool)
    for b, lo, hi in BANDS:
        groups['ISO ' + b] = (iso >= lo) & (iso < hi)
        groups['fit ISO ' + b] = (iso >= lo) & (iso < hi) & groups['fit(H+C+P+R)']
    print('## pair agreement (decisive picks), n in brackets')
    print('| group | n | ' + ' | '.join(names) + ' |')
    print('|---|---|' + '---|' * len(names))
    for g, sel in groups.items():
        r = [agree(V[n], Y, sel) for n in names]
        print(f'| {g} | {r[0][1]} | ' + ' | '.join('-' if np.isnan(x[0]) else f'{100 * x[0]:.1f}' for x in r) + ' |')
    print('\n## paired burst bootstrap (percentage points, 95% CI, pairs both arms order)')
    for a in names:
        for b in names:
            if a >= b or 'm14' not in (a, b):
                if not (a != b and {a, b} == set(arms)):
                    continue
            if a == b:
                continue
        pass
    pairs_cmp = [('tabicl', 'm14'), ('np3', 'm14'), ('tabicl', 'np3')]
    for a, b in pairs_cmp:
        if a not in V or b not in V:
            continue
        print(f'\n{a} minus {b}')
        for g in ('fit(H+C+P+R)', 'H', 'C', 'P', 'R', 'V(V1+V2)', 'V1', 'V2', 'all') + tuple(
            'fit ISO ' + b_[0] for b_ in BANDS
        ):
            r = boot_diff(V[a], V[b], Y, groups[g], cks)
            if r:
                print(f'  {g:14s} {100 * r[0]:+5.1f} [{100 * r[1]:+5.1f}, {100 * r[2]:+5.1f}] n={r[3]}')
    print('\n## calibration (3-class arms)')
    for k, P in arms.items():
        for g in ('fit(H+C+P+R)', 'H', 'C', 'R', 'V(V1+V2)'):
            c = calib(P, Y, groups[g])
            print(
                f'{k:7s} {g:13s} n={c["n"]} brier={c["brier"]:.3f} ll={c["ll"]:.3f} ll3={c["ll3"]:.3f} ECE={100 * c["ece"]:.1f}% '
                f'tie_pred={100 * c["tie_pred"]:.1f}% tie_obs={100 * c["tie_obs"]:.1f}% abstain n={c["n_abst"]} '
                f'(observed tie share there {c["tie_obs_in_abst"]})'
            )
        c = calib(P, Y, groups['fit(H+C+P+R)'])
        print(f'  reliability (conf, acc, n) fit: ' + ' '.join(f'({a:.2f},{b:.2f},{n})' for a, b, n in c['rel']))
    print('\n## accuracy vs coverage (fit, decisive picks), keep top share by confidence q')
    for k, P in arms.items():
        s = groups['fit(H+C+P+R)'] & (Y != 2)
        q = P[s, 0] / (P[s, 0] + P[s, 1])
        conf = np.maximum(q, 1 - q)
        ok = (q > 0.5) == (Y[s] == 0)
        o = np.argsort(-conf)
        print(k, ' '.join(f'{int(100 * c)}%:{100 * ok[o[: int(c * len(o))]].mean():.1f}' for c in (1, 0.8, 0.6, 0.4)))
    # sweep
    d = json.load(open(sys.argv[-1]))
    if 'sweep_V' in d:
        te = np.array(d['sweep_te'])
        print('\n## context-size sweep on V (decisive picks; 3 draws of the context)')
        for cap, e in d['sweep_V'].items():
            ag = []
            for P in e['P']:
                P = np.array(P)
                v = (P[:, 0] > P[:, 1]).astype(float)
                ag.append(agree(v, Y[te], np.ones(len(te), bool))[0])
            print(
                f'  ctx rows {cap}: agreement {100 * np.mean(ag):.1f} (draws {", ".join(f"{100 * x:.1f}" for x in ag)}), fit {e["fit_s"]:.1f} s, predict {e["pred_ms_per_row"]:.1f} ms/row'
            )
        print('  m14 on the same V rows', 100 * agree(V['m14'][te], Y[te], np.ones(len(te), bool))[0])
    for k, t in d.get('timing', {}).items():
        print(k, t)


if __name__ == '__main__':
    main()
