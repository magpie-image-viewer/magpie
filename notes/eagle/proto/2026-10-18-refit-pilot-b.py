#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Checks and the absolute-level pilot for the weight refit.
"""Part B of the refit pilot (imports part A, 2026-10-18-refit-pilot.py). HUMAN labels only (the owner's picks; u = the
per-frame log2 blur disc from the owner's picks and the anchor pairs, R1 pair fit, frames_u.csv of 2026-10-14).

1. Reproduction: the F1 form evaluated at the shipped weights (no fit) against the stored logit_crop.
2. Owner consistency: repeated pairs answered differently (the ceiling of any score).
3. Set R by pair difficulty: agreement against |u_a - u_b| (log2 px) for the shipped Fusion, BL, Green Detail and the F4
   refit (leave one scene out).
4. Absolute level pilot on set R frames with a u: calibrate u ~ c0 + c1 s + c2 Ln (leave one burst out) for the shipped
   logit_crop and the F4 strength; report the pooled Spearman of predicted vs pair-fit u, and the sharp-level purity
   (share of frames called sharp with D < 3 px) at the reach of the shipped 0.82 cut.
"""

import csv
import importlib.util
import math
import os
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('pilot', os.path.join(HERE, '2026-10-18-refit-pilot.py'))
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

F4 = A.FORMS['F4 F1 + bl ungated + es']
F2 = A.FORMS['F2 compact (fa_tile75, es, x_rel, bl; Ln x each)']


def rank(x):
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    return r


def spearman(a, b):
    return float(np.corrcoef(rank(a), rank(b))[0, 1])


def strength(f, names, w):
    """per-frame linear strength w . f(frame) (absolute; burst-relative inputs keep their burst offset)"""
    ff = A.frame_feats(f)
    return float(sum(wi * A.fval(ff, n) for n, wi in zip(names, w)))


def fit_offset(X, off, y, lam, iters=60):
    """pairwise logistic with a fixed offset (the shipped base logit difference): s = sigmoid(off + X w), ridge lam |w|^2"""
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        s = 1 / (1 + np.exp(-np.clip(off + X @ w, -30, 30)))
        g = X.T @ (y - s) - 2 * lam * w
        H = (X * (s * (1 - s))[:, None]).T @ X + 2 * lam * np.eye(X.shape[1])
        st = np.linalg.solve(H, g)
        w += st
        if np.max(np.abs(st)) < 1e-9:
            break
    return w


def hybrid(dec, names, lam=1.0):
    """Burst-Relative Refit: score = g x shipped base logit + sum_k w_k (f_k - burst median f_k). In a pair the medians
    cancel, so the pair fit is a pairwise logistic on the feature differences plus the base-logit difference as one more
    column (g free; a fixed offset g = 1 diverged: the base differences reach +-20 logit and Newton without step control
    ran away). Returns (LOSO decision values, all-data weights with g last)"""
    X = A.diff_matrix(dec, names)
    off = np.nan_to_num(A.col_diff(dec, 'logit_base'))
    X = np.concatenate([X, off[:, None]], 1)
    y = np.array([r['y'] for r in dec], float)
    sc = np.array([r['scene'] for r in dec])
    out = np.zeros(len(dec))
    for s in np.unique(sc):
        tr, te = sc != s, sc == s
        sd = X[tr].std(0) + 1e-9
        w = A.fit_pairwise(X[tr] / sd, y[tr], lam)
        out[te] = (X[te] / sd) @ w
    sd = X.std(0) + 1e-9
    return out, A.fit_pairwise(X / sd, y, lam) / sd


def main():
    recs, _ = A.load()
    dec = [r for r in recs if r['y'] is not None]

    # 1. reproduction of the shipped logit by the F1 form at the shipped weights
    names = A.FORMS['F1 same form (5 z, 5 Ln x z, x_rel, gated bl)']
    w0 = np.array(A.shipped_w0(names))
    d = A.diff_matrix(dec, names) @ w0
    ref = A.col_diff(dec, 'logit_crop')
    ag_f, ag_s = A.agree(dec, d), A.agree(dec, ref)
    m = ~np.isnan(ag_f) & ~np.isnan(ag_s)
    print(
        f'1. F1 at shipped weights vs stored logit_crop: same verdict on {np.mean(ag_f[m] == ag_s[m]):.3f} of {m.sum()} pairs; '
        f'agreement {np.nanmean(ag_f):.3f} vs {np.nanmean(ag_s):.3f}'
    )

    # 2. owner consistency on repeated pairs (all judgements, undo applied, before the last-wins rule)
    for s in ('H', 'C', 'P', 'R'):
        rows = list(csv.DictReader(open(os.path.join(A.S, s, 'picks.csv'), newline='', encoding='utf-8')))
        seen, stack = defaultdict(list), defaultdict(list)
        for r in rows:
            if r['pick'] == 'undo':
                if stack[r['burst']]:
                    stack[r['burst']].pop()
                continue
            if r['pick'] in ('L', 'R') and not r['a'].startswith('anchor') and not r['b'].startswith('anchor'):
                stack[r['burst']].append(r)
        for k, st in stack.items():
            for r in st:
                win = r['a'] if r['pick'] == 'L' else r['b']
                seen[(k, frozenset((r['a'], r['b'])))].append(win)
        rep = [v for v in seen.values() if len(v) > 1]
        conf = sum(1 for v in rep if len(set(v)) > 1)
        print(f'2. {s}: {len(rep)} pairs answered more than once (L/R), {conf} with conflicting answers')

    # 3. set R by pair difficulty
    fu = {}
    p = os.path.join(os.path.dirname(A.S), 'r1-weights', 'frames_u.csv')
    for r in csv.DictReader(open(p)):
        fu[r['frame']] = (float(r['u_log2']), float(r['se_log2']), int(r['item']))
    R = [r for r in dec if r['set'] == 'R']
    print(f'3. set R: frames_u.csv has {len(fu)} frames')
    dR = A.loso(dec, F4, 1.0)  # leave one scene out over all sets, as in part A
    idx = [i for i, r in enumerate(dec) if r['set'] == 'R']
    # frame names are not stored in the frame dicts: match the records back to the score cache by their values
    import json

    cache = json.load(open(os.path.join(A.S, 'valR', 'scores.json')))
    key_of = {}
    for ck, e in cache.items():
        for n, f in zip(e['names'], e['frames']):
            key_of[(ck.split('|')[1], json.dumps(f, sort_keys=True))] = n
    du, keep = [], []
    for i in idx:
        r = dec[i]
        na = key_of.get((r['key'], json.dumps(r['fa'], sort_keys=True)))
        nb = key_of.get((r['key'], json.dumps(r['fb'], sort_keys=True)))
        if na in fu and nb in fu:
            du.append(abs(fu[na][0] - fu[nb][0]))
            keep.append(i)
    du, keep = np.array(du), np.array(keep)
    print(f'   R pairs with u on both frames: {len(keep)} of {len(idx)}')
    cols = {
        'Fusion (logit_crop)': A.agree(dec, A.col_diff(dec, 'logit_crop')),
        'Band Ladder (bl_rel)': A.agree(dec, A.col_diff(dec, 'bl_rel')),
        'Green Detail (gd_z)': A.agree(dec, A.col_diff(dec, 'gd_z')),
        'RAW Detail z2 (lum_z2_log10)': A.agree(dec, A.col_diff(dec, 'lum_z2_log10')),
        'F4 refit (LOSO)': A.agree(dec, dR),
    }
    edges = [0, 0.25, 0.5, 1.0, 2.0, 99]
    print('   |du| band (log2 px) | n | ' + ' | '.join(cols))
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = keep[(du >= lo) & (du < hi)]
        rs = [dec[i] for i in sel]
        cells = []
        for c, v in cols.items():
            b = A.boot(rs, v[sel])
            cells.append('-' if b is None else f'{100 * b[0]:.1f} [{100 * b[1]:.1f}, {100 * b[2]:.1f}]')
        print(f'   {lo}-{hi} | {len(sel)} | ' + ' | '.join(cells))

    # 3b. Burst-Relative Refit (hybrid) pair agreement per group, vs shipped
    dH, wH = hybrid(dec, F4, 1.0)
    print('3b. Burst-Relative Refit (F4 terms, burst-centred, on top of the shipped base logit), LOSO, lam 1')
    print('    weights: ' + ', '.join(f'{n} {x:+.3f}' for n, x in zip(F4 + ['g_base'], wH)))
    gB, wH = wH[-1], wH[:-1]
    vH = A.agree(dec, dH)
    refv = A.agree(dec, A.col_diff(dec, 'logit_crop'))
    for gname, m in A.groups(dec):
        rs = A.sub(dec, m)
        if len(rs) >= 20:
            print(f'    {gname:28s} {A.fmt(A.boot(rs, vH[m]))}   diff {A.fmt(A.boot(rs, vH[m], refv[m]), sign=True)}')

    # 4. absolute level pilot on R frames with a u (se < 1.0 log2)
    w4 = A.full_fit(dec, F4, 1.0)  # all-data weights (the LOBO calibration below refits only c0, c1, c2)
    fr = {}
    for ck, e in cache.items():
        key = ck.split('|')[1]
        for n, f in zip(e['names'], e['frames']):
            if n in fu and fu[n][1] < 1.0 and A.num(f.get('logit_crop')) is not None and n not in fr:
                ln = A.frame_feats(f)['Ln']
                fr[n] = dict(
                    u=fu[n][0],
                    item=fu[n][2],
                    key=key,
                    ln=ln,
                    s_ship=f['logit_crop'],
                    s_f4=strength(f, F4, w4),
                    p=f.get('p_crop'),
                    base=f.get('logit_base'),
                    rel=None,
                    ck=ck,
                    f=f,
                )
    names_ = sorted(fr)
    u = np.array([fr[n]['u'] for n in names_])
    it = np.array([fr[n]['item'] for n in names_])
    ln = np.array([fr[n]['ln'] for n in names_])
    print(f'4. absolute pilot: {len(u)} R frames with u (se < 1 log2), {len(set(it))} bursts')
    # hybrid per frame: base + w . (f - burst median f), the median over the frames of the same cache entry
    for n in names_:
        fr[n]['rel'] = strength(fr[n]['f'], F4, wH)
    med = {}
    for ck, e in cache.items():
        vals = [strength(f, F4, wH) for f in e['frames'] if A.num(f.get('logit_base')) is not None]
        med[ck] = float(np.median(vals)) if vals else 0.0
    s_h = np.array([gB * fr[n]['base'] + fr[n]['rel'] - med[fr[n]['ck']] for n in names_])
    # two-part score: the burst median of the shipped base logit sets the level, the centred refit term the spread;
    # both get their own calibration slope in u (columns 1 and 2 of the LOBO fit below)
    medb = {}
    for ck, e in cache.items():
        vals = [f['logit_base'] for f in e['frames'] if A.num(f.get('logit_base')) is not None]
        medb[ck] = float(np.median(vals)) if vals else 0.0
    two = np.stack(
        [np.array([medb[fr[n]['ck']] for n in names_]), np.array([fr[n]['rel'] - med[fr[n]['ck']] for n in names_])], 1
    )
    D = 2**u
    sharp = D < 3.0
    for lab, s in (
        ('shipped logit_crop', np.array([fr[n]['s_ship'] for n in names_])),
        ('F4 strength', np.array([fr[n]['s_f4'] for n in names_])),
        ('Burst-Relative Refit (base + centred F4)', s_h),
        ('two-part: burst-median base + centred F4 term', two),
        ('two-part control: burst-median base only', two[:, :1]),
    ):
        uh = np.zeros(len(u))
        S2 = s[:, None] if s.ndim == 1 else s
        for b in np.unique(it):  # leave one burst out calibration u ~ c0 + c1 s (+ c s2) + c2 Ln
            tr, te = it != b, it == b
            X = np.concatenate([np.ones((tr.sum(), 1)), S2[tr], ln[tr, None]], 1)
            c = np.linalg.lstsq(X, u[tr], rcond=None)[0]
            uh[te] = np.concatenate([np.ones((te.sum(), 1)), S2[te], ln[te, None]], 1) @ c
        rho = spearman(-uh, -u)
        # boot over bursts for rho
        rng = np.random.default_rng(3)
        bs = np.unique(it)
        rr = []
        for _ in range(1000):
            pick = rng.choice(bs, len(bs))
            sel = np.concatenate([np.where(it == b)[0] for b in pick])
            rr.append(spearman(uh[sel], u[sel]))
        print(
            f'   {lab}: LOBO Spearman(u_hat, u) {rho:.3f} [{np.percentile(rr, 2.5):.3f}, {np.percentile(rr, 97.5):.3f}]; '
            f'calibration rmse {np.sqrt(np.mean((uh - u) ** 2)):.2f} log2'
        )
        if lab.startswith('shipped'):
            pc = np.array([A.num(fr[n]['p']) or 0 for n in names_])
            call = pc >= 0.82
            print(
                f'     shipped cut p >= 0.82: {call.sum()} frames called sharp, purity (D < 3) {sharp[call].mean():.3f}, '
                f'reach {call[sharp].mean():.3f} of {sharp.sum()} D<3 frames'
            )
            n_call = call.sum()
        # strictness: same number of frames called sharp, ranked by u_hat
        o = np.argsort(uh)
        call2 = np.zeros(len(u), bool)
        call2[o[:n_call]] = True
        print(
            f'     same count by u_hat ({n_call}): purity {sharp[call2].mean():.3f}, reach {call2[sharp].mean():.3f}; '
            f'u_hat < log2 3: {np.sum(uh < math.log2(3))} called, purity {sharp[uh < math.log2(3)].mean():.3f}'
        )


if __name__ == '__main__':
    main()
