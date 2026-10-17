#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Region-Balanced Band Ladder (RB72) against the zone Band Ladder (bl1).
"""HUMAN pair picks (sets H and C2 = C rerated + P), data of the 2026-10-17 beat-BL study (resfilm/notes/eagle/beatbl_common.py:
scene rules, exclusions, the bl1 zone reading rebuilt bit for bit; rb72.npy the RB score of the same 1290 frames).
Per group, ISO band, scene and agent content tag: accuracy of BL alone, RB alone, paired RB - BL (scene bootstrap 2000), and
a two-weight BL + RB pairwise logistic, leave one scene out, paired against RB alone."""

import os, sys
import numpy as np

sys.path.insert(
    0, os.environ.get('MAGPIE_RESFILM_EAGLE', '<resfilm>/notes/eagle')
)  # the resfilm checkout's eagle prototypes
import beatbl_common as bc  # noqa: E402

D = bc.Data(sets=('H', 'C2'))
rb = np.load(os.path.join(bc.bf.CACHE, 'rb72.npy'))
bl = D.bl
assert len(rb) == D.n
P = D.P
y = P['y']
TAG_H = {'H0': 'texture', 'H1': 'texture', 'H2': 'busy-depth', 'H3': 'flat-lowcontrast', 'H4': 'lines', 'H5': 'lines'}


def ctag(sid):
    n = int(sid.split('b')[-1])
    for lo, hi, t in (
        (118, 123, 'outline-sky'),
        (223, 229, 'bird-twigs'),
        (329, 334, 'lines'),
        (352, 358, 'texture'),
        (371, 375, 'feathers'),
        (460, 469, 'bird-twigs'),
        (557, 588, 'bird-twigs'),
        (595, 596, 'outline-sky'),
        (618, 621, 'bird-twigs'),
    ):
        if lo <= n < hi:
            return t
    return 'field-bird' if sid.startswith('afp') else 'unknown'


sid_pair = np.array([D.F['sid'][fa] for fa in P['fa']])
tags = np.array([TAG_H.get(sc, '') or ctag(s) for sc, s in zip(P['scene'], sid_pair)])


def corr(score, rows):
    return D.correct(score)[rows]


def boot(rows, v, ref=None, draws=2000, seed=2):
    sc = P['scene'][rows]
    x = v if ref is None else v - ref
    u, inv = np.unique(sc, return_inverse=True)
    if len(u) < 3:
        u, inv = np.unique(np.array([str(s) for s in P['series'][rows]]), return_inverse=True)
    k = np.bincount(inv, weights=x, minlength=len(u))
    n = np.bincount(inv, minlength=len(u)).astype(float)
    ix = np.random.default_rng(seed).integers(0, len(u), (draws, len(u)))
    q = np.percentile(k[ix].sum(1) / n[ix].sum(1), [2.5, 97.5])
    return (
        f'{100 * x.mean():+.1f} [{100 * q[0]:+.1f}, {100 * q[1]:+.1f}]' if ref is not None else f'{100 * x.mean():.1f}'
    )


def fit(X, yy, lam=1.0):
    w = np.zeros(X.shape[1])
    for _ in range(50):
        s = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (yy - s) - 2 * lam * w
        H = (X * (s * (1 - s))[:, None]).T @ X + 2 * lam * np.eye(X.shape[1])
        st = np.linalg.solve(H, g)
        w += st
        if np.abs(st).max() < 1e-10:
            break
    return w


# mixture BL + RB, leave one scene out
Xd = np.stack([bl[P['fa']] - bl[P['fb']], rb[P['fa']] - rb[P['fb']]], 1)
Xd = np.nan_to_num(Xd)
mix = np.zeros(len(y))
for s in np.unique(P['scene']):
    tr, te = P['scene'] != s, P['scene'] == s
    sd = Xd[tr].std(0) + 1e-9
    w = fit(Xd[tr] / sd, y[tr])
    mix[te] = (Xd[te] / sd) @ w
cm = np.where(mix > 0, y, np.where(mix < 0, 1 - y, 0.5))
sdall = Xd.std(0)
wall = fit(Xd / sdall, y) / sdall
print(f'all-data mixture weights (raw units): w_BL {wall[0]:+.3f}, w_RB {wall[1]:+.3f}; {len(y)} decided pairs')
cb, cr = D.correct(bl), D.correct(rb)
groups = [('all', np.ones(len(y), bool))] + [(g, P['group'] == g) for g in sorted(set(P['group']))]
groups += [(f'ISO {b}', P['band'] == b) for b in ('<1600', '1600-5000', '>=6400')]
groups += [(f'tag {t}', tags == t) for t in sorted(set(tags))]
groups += [(f'scene {s}', P['scene'] == s) for s in sorted(set(P['scene']))]
print('| group | pairs | BL % | RB % | RB - BL [95 % CI] | BL+RB mix % | mix - RB [95 % CI] |')
print('|---|---|---|---|---|---|---|')
for g, m in groups:
    r = np.where(m)[0]
    if len(r) < 10:
        continue
    print(
        f'| {g} | {len(r)} | {boot(r, cb[r])} | {boot(r, cr[r])} | {boot(r, cr[r], cb[r])} | {boot(r, cm[r])} | {boot(r, cm[r], cr[r])} |'
    )
