#!/usr/bin/env python3
# THROWAWAY spike code (sparrow, 2026-10-19), not imported by the runtime. Spike: the Fusion Score without Green Detail and Burst Octaves.
"""What does the score lose when Green Detail (gd_z, term xrel) and Burst Octaves (bl_rel, terms bl and Lx_bl) leave it? Three arms on
the owner's pair picks (HUMAN labels; copies of the picks, never the live ratings file):
  A  the shipped merged13 (field/merged.py as it stands)
  B  merged13 with the xrel, bl, Lx_bl stage-A weights set to 0, no refit
  C  stage A refit on the 8 remaining terms and stage B refit, with the procedures of notes/eagle/proto: stage A =
     2026-10-18-merged12-fit.py (pairwise logistic, ridge lambda 1 on sd-standardised differences, leave one scene out, all decided
     pairs of H, C, P, R, Ln from rb_sn as in that fit); stage B = 2026-10-18-blackstrip-eval.py V4 'B refit' ([1, Ln(sn_ref), C,
     med z_fa_tile75, med z_x_E] on the R frames with a pair-fit u, se < 1, leave one burst out)
Held-out rows: A_ho (the 11-term fit) and C_ho refit without the scene of each pair (stage A leave one scene out; stage B on the
R bursts but the pair's own). Everything is scored with the runtime functions (merged.burst_explain, Empty Target withheld as
pairscore._fusion_terms), the judged-crop inputs cached by the `score` step.

usage (env: source magpie-data/agent-env.sh; run under taskset):
  spike_nogdbo.py score --out DIR --picks DIR_OF_{H,C,P,R}/picks.csv --root SET=DIR ...   (writes DIR/scores.json with the inputs)
  spike_nogdbo.py eval  --out DIR --picks PICKS --frames-u frames_u.csv --ugeo ugeo.json --park NAME=frames.csv ... (writes eval.json, eval.txt)"""

import argparse
import csv
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
import validate as V  # noqa: E402  (analysis-scripts/pairval/validate.py)

SETS = ('H', 'C', 'P', 'R')
DROP = ('xrel', 'bl', 'Lx_bl')  # the stage-A terms of Green Detail and Burst Octaves


def stash_inputs(pairscore):
    """wrap pairscore._fusion_terms so that every scored frame keeps the exact dict merged.burst_explain gets (key `_in`)"""
    from field import bandladder

    orig = pairscore._fusion_terms

    def wrapped(out, ok, feats):
        orig(out, ok, feats)
        for k, ft in enumerate(feats):
            if ft is not None and ok[k]:
                out[k]['_in'] = dict(ft, gd_z=out[k]['gd_z'], bl_rel=out[k]['bl_rel'] if bandladder.enabled() else None)

    pairscore._fusion_terms = wrapped


def cmd_score(a):
    from field import pairscore

    stash_inputs(pairscore)
    sets = {s: V.read_picks(os.path.join(a.picks, s, 'picks.csv'), s) for s in SETS}
    for s in SETS:
        print(s, len(sets[s]), 'bursts', flush=True)
    os.makedirs(a.out, exist_ok=True)
    V.score_all(sets, list(a.root), os.path.join(a.out, 'scores.json'))


# ---------------------------------------------------------------------------------------------------------------------
# eval
# ---------------------------------------------------------------------------------------------------------------------
def load_eagle(out, picks):
    """eagle's fit module (notes/eagle/proto/2026-10-18-refit-pilot.py) with the scratch set up for it: REFIT_SCRATCH = out,
    val/scores.json the score cache, {H,C,P,R}/picks.csv the pick copies. The one shim: merged.MAIN has no 'terms' key since merged12
    (frame_feats reads it for the three box z-scores); it is filled from MAIN['z']"""
    import shutil

    from field import merged

    merged.MAIN['terms'] = tuple((k, 0.0, 0.0, med, mu, sd) for k, med, mu, sd in merged.MAIN['z'])
    os.makedirs(os.path.join(out, 'val'), exist_ok=True)
    link = os.path.join(out, 'val', 'scores.json')
    if not os.path.islink(link):
        os.symlink(os.path.join(out, 'scores.json'), link)
    for s in SETS:
        os.makedirs(os.path.join(out, s), exist_ok=True)
        shutil.copy(os.path.join(picks, s, 'picks.csv'), os.path.join(out, s, 'picks.csv'))
    os.environ['REFIT_SCRATCH'] = out
    path = os.path.join(REPO, 'notes', 'eagle', 'proto', '2026-10-18-refit-pilot.py')
    spec = importlib.util.spec_from_file_location('pilot', path)
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    return A


def set_model(a_w, b_c):
    """put stage A (11 weights) and stage B (b0, b_Ln, b_C, b_zt, b_zx) into merged (the runtime reads the module globals)"""
    from field import merged

    merged.STAGE_A = np.asarray(a_w, float)
    merged.STAGE_B = (b_c[0], b_c[1], b_c[2], 0.0, b_c[3], b_c[4], 0.0)


def burst_scores(e):
    """S per frame of a cached burst under the model set in merged, as pairscore._fusion_terms: frames with a reading on the crop,
    Empty Target withheld; None where there is no score"""
    from field import merged

    out = [None] * len(e['frames'])
    idx = [k for k, f in enumerate(e['frames']) if f.get('_in') is not None and not f.get('tg_state')]
    if idx:
        for k, r in zip(idx, merged.burst_explain([e['frames'][k]['_in'] for k in idx])):
            out[k] = r['score']
    return out


def stage_b_rows(cache, fu, w_a, item_of):
    """the stage-B design rows of the R frames with a pair-fit u (se < 1): [(burst ck, (1, Ln, C, med z_fa_tile75, med z_x_E), u)]
    with the stage-A weights w_a (blackstrip-eval.py uhat_burst: every main-model frame of the burst, no Empty Target)"""
    from field import merged

    rows = []
    for ck, e in cache.items():
        if not ck.startswith('R|'):
            continue
        it = item_of.get(ck)
        idx = [k for k, f in enumerate(e['frames']) if f.get('_in') is not None and merged.which(f['_in']) == 'main']
        if not idx:
            continue
        P, L, _Z, _les = merged.phi_matrix([e['frames'][k]['_in'] for k in idx])
        D, med = merged.centre(P)
        C = D @ w_a
        for j, k in enumerate(idx):
            n = e['names'][k]
            if (it, n) in fu and fu[(it, n)][1] < 1.0:
                rows.append((ck, np.array([1.0, L[j], C[j], med[1], med[2]]), fu[(it, n)][0]))
    return rows


def fit_b(rows):
    """least squares of u on the design rows: the coefficients (b0, b_Ln, b_C, b_zt, b_zx)"""
    X, u = np.array([x[1] for x in rows]), np.array([x[2] for x in rows])
    return np.linalg.lstsq(X, u, rcond=None)[0]


def spearman(a, b):
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def lobo(rows):
    """leave-one-burst-out u_hat of the rows, u, and the residual rms"""
    bk = np.array([x[0] for x in rows])
    X, u = np.array([x[1] for x in rows]), np.array([x[2] for x in rows])
    uh = np.zeros(len(u))
    for b in np.unique(bk):
        tr = bk != b
        uh[~tr] = X[~tr] @ np.linalg.lstsq(X[tr], u[tr], rcond=None)[0]
    return uh, u, float(np.sqrt(np.mean((uh - u) ** 2)))


def item_map(cache, rate_set):
    """R burst ck -> item number (1-based, the order of the rate-2026-10 set), by folder and first frame (frames_u.csv repeats
    file names across cards, so the item is part of its key)"""
    with open(rate_set, encoding='utf-8') as f:
        bursts = json.load(f)['bursts']
    out = {}
    for ck in cache:
        if not ck.startswith('R|'):
            continue
        folder, rest = ck.split('|')[1].split('/')
        first = rest.split('+')[0]
        for i, b in enumerate(bursts):
            names = [os.path.basename(x['path']) for x in b['frames']]
            fold = os.path.basename(os.path.dirname(b['frames'][0]['path']))
            if first in names and folder in (fold, b['folder']):
                out[ck] = i + 1
                break
    return out


def pair_recs(sets, cache, scene_of):
    """one record per decided pair of the validate harness: set, burst ck, frame indices, y (1: a sharper), iso, scene"""
    recs = []
    for sname, groups in sets.items():
        for (key, crop), g in groups.items():
            ck = f'{sname}|{key}|{crop}'
            e = cache.get(ck)
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            sc = scene_of(sname, key)[0]
            for a, b, pick, _kind in g['rows'].values():
                if pick == 'T':
                    continue
                recs.append(
                    dict(set=sname, burst=ck, a=idx[a], b=idx[b], y=1 if pick == 'L' else 0, iso=e['iso'], scene=sc)
                )
    return recs


def verdicts(recs, S):
    """per record 1 agree / 0 disagree / nan no verdict from the scores S[ck] (list per frame)"""
    v = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        sa, sb = S[r['burst']][r['a']], S[r['burst']][r['b']]
        if sa is None or sb is None or sa == sb:
            continue
        v[i] = float((sa > sb) == bool(r['y']))
    return v


def ci(recs, v, ref=None, draws=2000, seed=1):
    """burst bootstrap of mean(v) over the rows with a verdict (or of mean(v - ref) on the rows where both have one): (pt, lo, hi, n, bursts)"""
    m = ~np.isnan(v) if ref is None else (~np.isnan(v) & ~np.isnan(ref))
    if m.sum() == 0:
        return None
    x = v[m] if ref is None else v[m] - ref[m]
    bk = np.array([r['burst'] for r in recs])[m]
    u, inv = np.unique(bk, return_inverse=True)
    k = np.bincount(inv, weights=x, minlength=len(u))
    n = np.bincount(inv, minlength=len(u)).astype(float)
    ix = np.random.default_rng(seed).integers(0, len(u), size=(draws, len(u)))
    q = np.percentile(k[ix].sum(1) / np.maximum(n[ix].sum(1), 1), [2.5, 97.5])
    return float(x.mean()), float(q[0]), float(q[1]), int(m.sum()), len(u)


def fmt(c, sign=False):
    if c is None:
        return '-'
    f = (lambda x: f'{100 * x:+.1f}') if sign else (lambda x: f'{100 * x:.1f}')
    return f'{f(c[0])} [{f(c[1])}, {f(c[2])}] n={c[3]}/{c[4]}b'


def cross_stack(cache, ug, S, iso_lo, iso_hi, margin=0.5, min_pairs=20):
    """agreement of the scores S[arm][ck] with u_geo over the pairs of frames of different stacks with |du_geo| >= margin (eagle's
    xburst.py): ({arm: vector over the cross pairs, 1/0/nan}, stack index of each pair side, stack count, frames) or None"""
    rows = []
    for ck, g in ug.items():
        e = cache.get(ck)
        if not e or g['n_pairs'] < min_pairs or e.get('iso') is None or not (iso_lo <= e['iso'] < iso_hi):
            continue
        for k, n in enumerate(e['names']):
            if n in g['u'] and all(S[a][ck][k] is not None for a in S):
                rows.append((ck, g['u'][n], {a: S[a][ck][k] for a in S}))
    stacks = sorted({r[0] for r in rows})
    if len(stacks) < 2:
        return None
    si = {s: i for i, s in enumerate(stacks)}
    st = np.array([si[r[0]] for r in rows])
    u = np.array([r[1] for r in rows])
    I, J = np.triu_indices(len(rows), 1)
    keep = (st[I] != st[J]) & (np.abs(u[I] - u[J]) >= margin)
    I, J = I[keep], J[keep]
    sharp = u[I] < u[J]
    res = {}
    for a in S:
        d = np.array([r[2][a] for r in rows])
        d = d[I] - d[J]
        res[a] = np.where(d == 0, np.nan, ((d > 0) == sharp).astype(float))
    return res, st[I], st[J], len(stacks), len(rows)


def cross_ci(res, si, sj, ns, ref=None, draws=2000, seed=7):
    """stack bootstrap (a pair weighs the product of its two stacks' draw counts, as xburst.py) of the agreement; with ref the paired
    difference on the pairs where both have a verdict: (pt, lo, hi, pairs)"""
    v = res if ref is None else res - ref
    m = ~np.isnan(v)
    v = np.where(m, v, 0.0)
    rng = np.random.default_rng(seed)

    def stat(w):
        ww = w[si] * w[sj] * m
        return (ww * v).sum() / ww.sum() if ww.sum() else np.nan

    b = np.array([stat(np.bincount(rng.integers(0, ns, ns), minlength=ns).astype(float)) for _ in range(draws)])
    return stat(np.ones(ns)), np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5), int(m.sum())


def run(a):
    import pandas as pd

    from field import merged, rawgate

    out = a.out
    cache = json.load(open(os.path.join(out, 'scores.json')))
    A = load_eagle(out, a.picks)
    ship_a, ship_b = np.array(merged.STAGE_A), np.array([merged.STAGE_B[i] for i in (0, 1, 2, 4, 5)])
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    fit_recs, miss = A.load()  # eagle's read rules: the rows of the stage-A fit
    dec = [r for r in fit_recs if r['y'] is not None]
    say(
        f'## fit rows: {len(dec)} decided pairs (eagle A.load; bursts missing from the cache: {miss}); per set',
        {s: sum(r['set'] == s for r in dec) for s in SETS},
    )
    sets = {s: V.read_picks(os.path.join(a.picks, s, 'picks.csv'), s) for s in SETS}
    recs = pair_recs(sets, cache, A.scene_of)
    say(
        f'## eval pairs (validate.read_picks): {len(recs)}; per set',
        {s: sum(r['set'] == s for r in recs) for s in SETS},
    )
    fu = {}
    for r in csv.DictReader(open(a.frames_u)):
        fu[(int(r['item']), r['frame'])] = (float(r['u_log2']), float(r['se_log2']))
    item_of = item_map(cache, a.rate_set)
    say(f'R bursts mapped to an item: {len(item_of)} of {sum(k.startswith("R|") for k in cache)}')

    names11 = list(merged.PHI)
    names8 = [n for n in names11 if n not in DROP]

    def expand(names, w):
        full = np.zeros(11)
        for n, x in zip(names, w):
            full[names11.index(n)] = x
        return full

    w11 = expand(names11, A.full_fit(dec, names11, 1.0))
    w8 = expand(names8, A.full_fit(dec, names8, 1.0))
    wB = ship_a.copy()
    wB[[names11.index(n) for n in DROP]] = 0.0
    say('\n## stage A weights (raw units, ridge lambda 1, all decided pairs)')
    say('| term | shipped | refit 11 (check) | arm B (zeroed) | arm C (refit 8) |')
    say('|---|---|---|---|---|')
    for j, n in enumerate(names11):
        say(f'| {n} | {ship_a[j]:+.4f} | {w11[j]:+.4f} | {wB[j]:+.4f} | {w8[j]:+.4f} |')

    cbs = {}
    for lab, w in (('shipped stage A', ship_a), ('refit 11', w11), ('arm C', w8)):
        rows = stage_b_rows(cache, fu, w, item_of)
        c = fit_b(rows)
        uh, u, s = lobo(rows)
        cbs[lab] = c
        say(
            f'stage B refit on [{lab}]: rows {len(rows)}, bursts {len({x[0] for x in rows})}; b0 {c[0]:+.4f} b_Ln {c[1]:+.4f} b_C {c[2]:+.4f} '
            f'b_zt {c[3]:+.4f} b_zx {c[4]:+.4f}; LOBO rms {s:.4f} (k {math.pi / (math.sqrt(3) * s):.3f}), Spearman {spearman(uh, u):.3f}'
        )
    say('shipped stage B (reference):', ' '.join(f'{x:+.4f}' for x in ship_b))
    cB_C = cbs['arm C']

    def scores(w_a, b_c):
        set_model(w_a, b_c)
        return {ck: burst_scores(e) for ck, e in cache.items()}

    S = {'A': scores(ship_a, ship_b), 'B': scores(wB, ship_b), 'C': scores(w8, cB_C)}
    dev = [
        abs(s - f['s_crop'])
        for ck, e in cache.items()
        for s, f in zip(S['A'][ck], e['frames'])
        if s is not None and f.get('s_crop') is not None
    ]
    mism = sum(
        1
        for ck, e in cache.items()
        for s, f in zip(S['A'][ck], e['frames'])
        if (s is None) != (f.get('s_crop') is None)
    )
    say(f'\narm A reproduces the cached s_crop: max |d| {max(dev):.2e} over {len(dev)} frames; None mismatches {mism}')

    # held-out arms: stage A leave one scene out, stage B refit without the R burst of the scene (an R scene is one burst)
    scenes = sorted({r['scene'] for r in recs})
    X11, X8 = A.diff_matrix(dec, names11), A.diff_matrix(dec, names8)
    y = np.array([r['y'] for r in dec], float)
    sc_fit = np.array([r['scene'] for r in dec])
    scene_of_ck = {ck: A.scene_of(ck.split('|')[0], ck.split('|')[1])[0] for ck in cache}
    S['A_ho'], S['C_ho'] = {}, {}
    for s in scenes:
        tr = sc_fit != s
        for lab, X, names in (('A_ho', X11, names11), ('C_ho', X8, names8)):
            sd = X[tr].std(0) + 1e-9
            w = expand(names, A.fit_pairwise(X[tr] / sd, y[tr], 1.0) / sd)
            rest = {ck: cache[ck] for ck in cache if ck.startswith('R|') and scene_of_ck[ck] != s}
            set_model(w, fit_b(stage_b_rows(rest, fu, w, item_of)))
            for ck, e in cache.items():
                if scene_of_ck[ck] == s:
                    S[lab][ck] = burst_scores(e)
    for lab in ('A_ho', 'C_ho'):
        for ck in cache:
            S[lab].setdefault(ck, [None] * len(cache[ck]['frames']))

    V_ = {k: verdicts(recs, S[k]) for k in S}
    iso = np.array([r['iso'] if r['iso'] is not None else -1 for r in recs])
    isset = {s: np.array([r['set'] == s for r in recs]) for s in SETS}
    say('\n## in-burst pair agreement %, burst bootstrap 95 % CI (n = pairs with a verdict / bursts)')
    say(
        'A shipped (in-sample), B = A with the GD/BO weights zeroed, C = refit without GD/BO (in-sample); A_ho, C_ho = the same fits held out (leave one scene out)'
    )
    groups = [('all sets', np.ones(len(recs), bool))] + [(s, isset[s]) for s in SETS]
    groups += [('ISO <= 3200', (iso >= 0) & (iso <= 3200)), ('ISO > 3200', iso > 3200)]
    for s in SETS:
        groups += [
            (f'{s}, ISO <= 3200', isset[s] & (iso >= 0) & (iso <= 3200)),
            (f'{s}, ISO > 3200', isset[s] & (iso > 3200)),
        ]
    for g, m in groups:
        rs = [r for r, k in zip(recs, m) if k]
        if not rs:
            continue
        say(f'### {g}')
        for k in V_:
            say(f'  {k:5s} {fmt(ci(rs, V_[k][m], draws=a.draws))}')
        for lab, x, z in (('B-A', 'B', 'A'), ('C-A', 'C', 'A'), ('C_ho-A_ho', 'C_ho', 'A_ho')):
            say(f'  delta {lab:10s} {fmt(ci(rs, V_[x][m], V_[z][m], a.draws), True)}')

    ug = json.load(open(a.ugeo))
    say(
        '\n## cross-stack agreement with u_geo (HUMAN-derived), frames of different stacks with |du_geo| >= 0.5, stack bootstrap, in-sample arms'
    )
    for lab, lo, hi in (('all ISO', 0, 10**9), ('ISO <= 3200', 0, 3201), ('ISO > 3200', 3201, 10**9)):
        r = cross_stack(cache, ug, {k: S[k] for k in ('A', 'B', 'C')}, lo, hi)
        if r is None:
            say(f'### {lab}: fewer than two stacks')
            continue
        res, si, sj, ns, nf = r
        say(f'### {lab}: {ns} stacks, {nf} frames, {len(si)} cross pairs')
        for k in res:
            c = cross_ci(res[k], si, sj, ns, draws=a.draws)
            say(f'  {k}  {100 * c[0]:.1f} [{100 * c[1]:.1f}, {100 * c[2]:.1f}] n={c[3]}')
        for k in ('B', 'C'):
            c = cross_ci(res[k], si, sj, ns, ref=res['A'], draws=a.draws)
            say(f'  delta {k}-A {100 * c[0]:+.1f} [{100 * c[1]:+.1f}, {100 * c[2]:+.1f}] n={c[3]}')

    say(
        '\n## park sets (AF box, runtime tables): level shares %, sharp / likely / soft / verysoft, and the burst anchor u_one'
    )
    arms = {'A': (ship_a, ship_b), 'B': (wB, ship_b), 'C': (w8, cB_C)}
    for spec in a.park:
        name, path = spec.split('=', 1)
        f = pd.read_csv(path, low_memory=False)
        ok = np.isfinite(f['mg_uhat'].to_numpy(float))
        bk = rawgate.burst_keys(f)
        rp = f.to_dict('records')
        cnt = {k: {} for k in arms}
        anchor = {k: [] for k in arms}
        best = {k: [] for k in arms}
        for b in np.unique(bk[ok]):
            idx = list(np.flatnonzero((bk == b) & ok))
            fs = [rawgate.merged_inputs(rp[i])[0] for i in idx]
            for k, (wa, bc) in arms.items():
                set_model(wa, bc)
                rs = merged.burst_explain(fs)
                uh = np.array([r['uhat'] if r['uhat'] is not None else np.nan for r in rs])
                if not np.isfinite(uh).any():
                    continue
                j = int(np.nanargmin(uh))
                anchor[k].append(rs[j]['u_abs'])
                best[k].append(j)
                for i, r in zip(idx, rs):
                    for band in ('all', 'le3200' if rp[i]['iso'] <= 3200 else 'gt3200'):
                        cnt[k].setdefault(band, {}).setdefault(r['level'], 0)
                        cnt[k][band][r['level']] += 1
        say(f'### {name}: {int(ok.sum())} frames, {len(anchor["A"])} bursts')
        for band, lab in (('all', 'all ISO'), ('le3200', 'ISO <= 3200'), ('gt3200', 'ISO > 3200')):
            for k in arms:
                c = cnt[k].get(band, {})
                tot = sum(c.values())
                say(
                    f'  {lab:12s} arm {k}: n={tot}  '
                    + ' / '.join(f'{100 * c.get(l, 0) / max(tot, 1):.1f}' for l in merged.LEVELS)
                )
        ua, ub, uc = (np.array(anchor[k]) for k in 'ABC')
        say(
            f'  u_one of the burst: B-A max |d| {np.abs(ub - ua).max():.2e}; C-A median {np.median(uc - ua):+.4f}, max |d| {np.abs(uc - ua).max():.4f} '
            f'(log2 px); best frame differs A/B {int(np.sum(np.array(best["A"]) != np.array(best["B"])))}, A/C {int(np.sum(np.array(best["A"]) != np.array(best["C"])))} of {len(ua)} bursts'
        )
    with open(os.path.join(out, 'eval.txt'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('score', 'eval'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--picks')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--frames-u')
    ap.add_argument('--rate-set')
    ap.add_argument('--ugeo')
    ap.add_argument('--park', action='append', default=[])
    ap.add_argument('--draws', type=int, default=2000)
    args = ap.parse_args()
    if args.cmd == 'score':
        cmd_score(args)
    else:
        run(args)
