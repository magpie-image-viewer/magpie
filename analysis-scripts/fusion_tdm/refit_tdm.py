#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-23 -- Fusion Score refit with the Detail SNR (tdm, tdf) weighted for high noise, on ALL the owner's answers
(notes/eagle/2026-10-23-fusion-tdm-refit.md). Not runtime code.

Labels (human, the owner's own; owner decision 2026-10-21: verdict orders, hand-moved frames and picks are all ground truth):
  focusdb v3 + disagreement keepers: one SEQUENCE per burst, sharpest first = the owner's last verdict order of the burst (the v3
      verdicts and the keeper verdicts of the disagreement set read as one stream in time, the last row wins); a burst with picks
      only gets its decided picks (field.pairs.in_force) as pairs. Picks before a verdict of the same burst are superseded by it
      (the later answer wins); their agreement with the verdict is printed.
  H, C: the decided picks (validate.read_picks rules) as pairs; the owner's rank inside the crop for top-k groups comes from a
      Bradley-Terry fit of those picks (ridge 0.1).
Every pair of a sequence (i before j) is one label "i sharper". Row weight 1 / sqrt(pairs of the burst) (merged14's rule): a burst of
n pairs weighs sqrt(n), so a 49-frame burst (1176 pairs) counts 34 times a single pick, not 1176 times. Accuracy is reported with
the same weights (headline) and unweighted.

Model: s(frame) = w . x, x = [burst-centred 12 stage-A terms (merged.centre), Ln, ramp], ramp = centred max(0, Ln - L0) * tdm (0 in
the shipped model). Shipped merged14n: w0 = [-b_C STAGE_A, -b_Ln, 0]. Candidates (all with the Ln weight fixed at alpha w0_Ln, alpha
the logistic scale of w0 on the training pairs; free weights ridge toward alpha w0 in standardised units, lambda and L0 by an inner
4-fold CV by burst):
  A   the 12 stage-A weights free
  B   tdf, Lx_tdf, tdm, Lx_tdm free, the rest fixed
  C   the ramp weight free (L0 from a grid), the rest fixed
  D   B + C
Evaluation: (1) 5 folds by burst over all sources; (2) leave one source group out: train focusdb -> test H + C, train H + C -> test
focusdb. Paired difference against merged14n with a burst bootstrap (2000 draws).

usage: python refit_tdm.py --fvb <scratch>/fvb --hc <scratch>/hc --set v3.json --disagree disagree.json --picks focusdb-picks.csv
       --verdicts focusdb-verdicts.csv --dverdicts disagree-verdicts.csv --hpicks H=H2.csv --hpicks C=C.csv"""

import argparse
import collections
import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'fusion_vs_bo'))

import fvb_lib as FL  # noqa: E402
from field import merged, pairs  # noqa: E402

V3_EXCLUDE = (168, 169, 170, 171, 182, 200, 202, 203)  # metal-rod items (owner 2026-10-21)
KEEPERS = (1, 2, 3, 4, 6, 15, 19, 20, 21, 22, 23)  # disagreement-set keepers (owner 2026-10-21)
CUTS = (1.7, 2.7, 4.8)  # focusdb noise-band cuts on sn_ref
NT = 14  # 12 stage-A terms, Ln, ramp
W0 = np.concatenate([-merged.STAGE_B[2] * merged.STAGE_A, [-merged.STAGE_B[1]], [0.0]])
DETAIL = [merged.PHI.index(n) for n in ('tdf', 'Lx_tdf', 'tdm', 'Lx_tdm')]
CANDS = {'A': list(range(12)), 'B': DETAIL, 'C': [13], 'D': DETAIL + [13]}
L0_GRID = (0.0, 0.36, 0.8, 1.19)  # Ln at sn_ref 2.1 (s0), 2.7 (n3/n4 cut), 3.66, 4.8 (n4/n5 cut)
LAM_GRID = (0.1, 1.0, 10.0, 100.0)


def noise_band(sn):
    if sn is None:
        return None
    return 'n' + str(2 + sum(sn >= c for c in CUTS)) if sn >= 1.0 else 'n1'


def iso_band(iso):
    if not iso:
        return 'iso?'
    return 'iso<1600' if iso < 1600 else ('iso1600-5000' if iso < 6400 else 'iso>=6400')


# ------------------------------------------------------------------ items: frames (raw phi, Ln, tdm) and labelled pairs


def make_item(src, burst, band, iso, names, phi, ln, f_ship):
    return dict(
        src=src,
        burst=burst,
        band=band,
        iso=iso_band(iso),
        names=names,
        phi=np.asarray(phi, float),
        ln=np.asarray(ln, float),
        f_ship=f_ship,
        pairs=[],
        rank={},
        choice=None,
    )


def design(it, l0):
    """(n, NT) design: centred 12 terms, Ln, centred ramp max(0, Ln - l0) * tdm"""
    P = it['phi']
    ramp = np.maximum(0.0, it['ln'] - l0) * P[:, merged.PHI.index('tdm')]
    D, _ = merged.centre(np.column_stack([P, ramp]))
    return np.column_stack([D[:, :12], it['ln'], D[:, 12]])


def bt_rank(n, prs):
    """Bradley-Terry scores (ridge 0.1) of n frames from pairs (i sharper j) -> rank dict index -> 0-based rank of the frames in a
    pair"""
    idx = sorted({k for p in prs for k in p})
    m = {k: q for q, k in enumerate(idx)}
    b = np.zeros(len(idx))
    for _ in range(200):
        g = 0.1 * b.copy()
        H = 0.1 * np.eye(len(idx))
        for i, j in prs:
            p = 1 / (1 + np.exp(-(b[m[i]] - b[m[j]])))
            g[m[i]] -= 1 - p
            g[m[j]] += 1 - p
            w = p * (1 - p)
            H[m[i], m[i]] += w
            H[m[j], m[j]] += w
            H[m[i], m[j]] -= w
            H[m[j], m[i]] -= w
        st = np.linalg.solve(H, g)
        b -= st
        if np.abs(st).max() < 1e-8:
            break
    o = np.argsort(-b, kind='mergesort')
    return {idx[q]: r for r, q in enumerate(o)}


def load_focusdb(a):
    sitems = json.load(open(a.set))['bursts']
    excl = {sitems[k - 1]['id'] for k in V3_EXCLUDE}
    ditems = json.load(open(a.disagree))['bursts']
    keep = {ditems[k - 1]['id'] for k in KEEPERS}
    dropped = collections.Counter()

    def key(it):
        p = it['frames'][0]['path'].replace('\\', '/').split('/')
        return f'{p[-2]}/{p[-1]}+{len(it["frames"])}'

    key_of = {it['id']: key(it) for it in sitems}
    rows = []
    for fn, filt in ((a.verdicts, None), (a.dverdicts, keep)):
        for r in pairs.read_verdicts(fn):
            if filt is not None and r.get('item') not in filt:
                dropped['disagree non-keeper verdict rows'] += 1
                continue
            if r.get('item') in excl:
                dropped['metal-rod verdict rows'] += 1
                continue
            if r.get('choice') in pairs.VERDICTS:
                rows.append(r)
    rows.sort(key=lambda r: r['time'])
    verdict, nv = {}, collections.Counter()
    for r in rows:
        nv[r['burst']] += 1
        verdict[r['burst']] = dict(
            choice=r['choice'],
            order=(r.get('order') or '').split(),
            moved=(r.get('moved') or '').split(),
            time=r['time'],
        )
    prow = collections.defaultdict(list)
    with open(a.picks, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            prow[r['burst']].append(r)
    items, stats = [], collections.Counter()
    for it in FL.load(a.fvb):
        if it['id'] in excl:
            continue
        k = key_of[it['id']]
        fr = it['frames']
        names = [f['name'] for f in fr]
        idx = {n: q for q, n in enumerate(names)}
        x = make_item(
            'fdb',
            it['burst'],
            it['band'],
            it['iso'],
            names,
            [f['phi'] for f in fr],
            [f['Ln'] for f in fr],
            np.array([f['Fnr'] for f in fr]),
        )
        pk = {}
        for r in pairs.in_force(prow.get(k, [])):
            if r.get('pick') in ('L', 'R') and r.get('a') in idx and r.get('b') in idx:
                pk[frozenset((r['a'], r['b']))] = (r['a'], r['b']) if r['pick'] == 'L' else (r['b'], r['a'])
        v = verdict.get(k)
        if v:
            order = [n for n in v['order'] if n in idx]
            x['choice'] = v['choice']
            x['moved'] = len(v['moved'])
            x['nverd'] = nv[k]
            x['rank'] = {idx[n]: r for r, n in enumerate(order)}
            x['pairs'] = [(idx[order[p]], idx[order[q]]) for p in range(len(order)) for q in range(p + 1, len(order))]
            pos = {n: r for r, n in enumerate(order)}
            for w, l_ in pk.values():
                stats['picks superseded by a verdict'] += 1
                stats['  of them agreeing with it'] += pos[w] < pos[l_]
        elif pk:
            x['pairs'] = [(idx[w], idx[l_]) for w, l_ in pk.values()]
            x['rank'] = bt_rank(len(names), x['pairs'])
        if x['pairs']:
            items.append(x)
    return items, dropped, stats


def load_hc(a):
    import validate as V

    items = []
    for s in a.hpicks:
        sname, path = s.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            fn = os.path.join(a.hc, f'{sname}|{key}|{crop}'.replace('/', '_').replace('|', '__') + '.json')
            if not os.path.isfile(fn):
                continue
            e = json.load(open(fn))
            fr = [f for f in e['frames'] if f.get('feats') and merged.which(f['feats']) == 'main']
            if len(fr) < 2:
                continue
            P, Lv, _, _ = merged.phi_matrix([f['feats'] for f in fr])
            names = [f['name'] for f in fr]
            sn = [f['feats'].get('sn_ref') for f in fr if f['feats'].get('sn_ref')]
            x = make_item(
                sname,
                f'{sname}:{key}',
                noise_band(float(np.median(sn))) if sn else None,
                e.get('iso'),
                names,
                P,
                Lv,
                np.array([f['scores'].get('logit_crop_nr') or np.nan for f in fr], float),
            )
            x['withheld'] = np.array([bool(f['scores'].get('tg_state')) for f in fr])  # Empty Target: no logit_crop
            x['f_crop'] = np.array([f['scores'].get('logit_crop') or np.nan for f in fr], float)
            idx = {n: q for q, n in enumerate(names)}
            for xa, ya, pick, _kind in g['rows'].values():
                if pick in ('L', 'R') and xa in idx and ya in idx:
                    x['pairs'].append((idx[xa], idx[ya]) if pick == 'L' else (idx[ya], idx[xa]))
            if x['pairs']:
                x['rank'] = bt_rank(len(names), x['pairs'])
                items.append(x)
    return items


# ------------------------------------------------------------------ fit


def rows_of(items, l0):
    D, wt, bid = [], [], []
    for b, it in enumerate(items):
        X = design(it, l0)
        w = 1.0 / np.sqrt(len(it['pairs']))
        for i, j in it['pairs']:
            D.append(X[i] - X[j])
            wt.append(w)
            bid.append(b)
    return np.array(D), np.array(wt)


def fit(items, free, lam, l0):
    """ridge pair-logistic: free weights fitted toward alpha w0 (standardised units), the others fixed at alpha w0 -> w (NT,)"""
    D, wt = rows_of(items, l0)
    wt = wt / wt.sum() * len(items)  # each burst about weight 1 on average: lambda is per burst
    D, y, wt = np.vstack([D, -D]), np.concatenate([np.ones(len(D)), np.zeros(len(D))]), np.concatenate([wt, wt]) / 2
    f0 = D @ W0
    a = 1.0
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(a * f0, -30, 30)))
        g, h = (wt * (p - y) * f0).sum(), (wt * p * (1 - p) * f0 * f0).sum() + 1e-12
        a -= g / h
    w = a * W0.copy()
    fixed = [k for k in range(NT) if k not in free]
    off = D[:, fixed] @ w[fixed]
    sd = D[:, free].std(axis=0)
    sd[sd == 0] = 1.0
    Z = D[:, free] / sd
    b0 = w[free] * sd
    b = b0.copy()
    for _ in range(100):
        p = 1 / (1 + np.exp(-np.clip(Z @ b + off, -30, 30)))
        g = Z.T @ (wt * (p - y)) + lam * (b - b0)
        H = (Z * (wt * p * (1 - p))[:, None]).T @ Z + lam * np.eye(len(free))
        st = np.linalg.solve(H, g)
        b -= st
        if np.max(np.abs(st)) < 1e-9:
            break
    w[free] = b / sd
    return w, a


def acc_items(items, w, l0):
    """weighted and unweighted hit counts per item"""
    out = []
    for it in items:
        s = design(it, l0) @ w
        h = [1.0 if s[i] > s[j] else (0.5 if s[i] == s[j] else 0.0) for i, j in it['pairs']]
        out.append(np.array(h))
    return out


def choose(items, free, seed, uses_l0):
    """lambda (and L0) by inner 4-fold CV by burst, weighted pooled accuracy; ties go to the larger lambda"""
    ub = sorted({it['burst'] for it in items})
    rng = np.random.default_rng(seed)
    rng.shuffle(ub)
    fo = {b: k % 4 for k, b in enumerate(ub)}
    best = None
    for l0 in L0_GRID if uses_l0 else (L0_GRID[0],):
        for lam in sorted(LAM_GRID, reverse=True):
            hit = tot = 0.0
            for k in range(4):
                tr = [it for it in items if fo[it['burst']] != k]
                te = [it for it in items if fo[it['burst']] == k]
                w, _ = fit(tr, free, lam, l0)
                for it, h in zip(te, acc_items(te, w, l0)):
                    ww = 1 / np.sqrt(len(h))
                    hit += ww * h.sum()
                    tot += ww * len(h)
            acc = hit / tot
            if best is None or acc > best[0] + 1e-12:
                best = (acc, lam, l0)
    return best[1], best[2]


# ------------------------------------------------------------------ evaluation tables


def groups_of(it, i, j):
    g = ['all', it['band'] or 'n?', it['iso'], 'set ' + it['src']]
    ri, rj = it['rank'].get(i), it['rank'].get(j)
    if ri is not None and rj is not None:
        if max(ri, rj) <= 1:
            g.append('top1v2')
        if max(ri, rj) <= 2:
            g.append('top3')
    return g


def table(items, hits, title, draws=2000):
    """hits: {model: list of per-item arrays}; prints weighted pooled accuracy, diff vs F0 with burst bootstrap; returns
    {group: {model: (acc, lo, hi)}}"""
    models = list(hits)
    bursts = sorted({it['burst'] for it in items})
    bix = {b: k for k, b in enumerate(bursts)}
    G = collections.OrderedDict()
    for q, it in enumerate(items):
        w = 1 / np.sqrt(len(it['pairs']))
        for p, (i, j) in enumerate(it['pairs']):
            for g in groups_of(it, i, j):
                G.setdefault(g, []).append((bix[it['burst']], w, q, p))
    rng = np.random.default_rng(0)
    dr = [rng.integers(0, len(bursts), len(bursts)) for _ in range(draws)]
    order = [
        'all',
        'n1',
        'n2',
        'n3',
        'n4',
        'n5',
        'iso<1600',
        'iso1600-5000',
        'iso>=6400',
        'set fdb',
        'set H',
        'set C',
        'top1v2',
        'top3',
    ]
    print(f'\n== {title}')
    res = {}
    for g in order:
        if g not in G:
            continue
        R = G[g]
        M = np.zeros((len(bursts), len(models), 2))  # weighted hits, weights
        U = np.zeros((len(models), 2))
        for b, w, q, p in R:
            for k, m in enumerate(models):
                h = hits[m][q][p]
                M[b, k, 0] += w * h
                M[b, k, 1] += w
                U[k, 0] += h
                U[k, 1] += 1
        tot = M.sum(0)
        acc = tot[:, 0] / tot[:, 1]
        nb = int((M[:, 0, 1] > 0).sum())
        cells, res[g] = [], {}
        for k, m in enumerate(models):
            if k == 0:
                cells.append(f'F0 {100 * acc[0]:.1f} (unw {100 * U[0, 0] / U[0, 1]:.1f})')
                continue
            bs = []
            for d in dr:
                t = M[d].sum(0)
                if t[0, 1] > 0:
                    bs.append(t[k, 0] / t[k, 1] - t[0, 0] / t[0, 1])
            lo, hi = np.percentile(bs, [2.5, 97.5])
            res[g][m] = (acc[k] - acc[0], lo, hi)
            cells.append(
                f'{m} {100 * (acc[k] - acc[0]):+.1f} [{100 * lo:+.1f},{100 * hi:+.1f}] (unw {100 * (U[k, 0] / U[k, 1] - U[0, 0] / U[0, 1]):+.1f})'
            )
        print(f'  {g:>13} pairs {len(R):6d} bursts {nb:3d}: ' + '; '.join(cells))
    return res


def verdict_rule(res, m):
    """adopt rule: all gain CI > 0, no band loses > 1 point, top3 loses <= 1 point"""
    r = res['all'][m]
    ok = r[1] > 0
    worst = min(res[g][m][0] for g in ('n1', 'n2', 'n3', 'n4', 'n5') if g in res)
    t3 = res['top3'][m][0] if 'top3' in res else 0.0
    return ok and worst >= -0.01 and t3 >= -0.01, r, worst, t3


def run(train, test, cands, title, seed=0, folds=None):
    """fit each candidate on train (lambda / L0 by inner CV) and score test; with folds: cross-fitted over the union"""
    hits = {'F0': acc_items(test, W0, 0.0)}
    weights = {}
    for c in cands:
        if folds is None:
            lam, l0 = choose(train, CANDS[c], seed, 13 in CANDS[c])
            w, al = fit(train, CANDS[c], lam, l0)
            hits[c] = acc_items(test, w, l0)
            weights[c] = [(w, al, lam, l0)]
        else:
            hh = [None] * len(test)
            weights[c] = []
            for k in range(folds[1]):
                tr = [it for it in test if folds[0][it['burst']] != k]
                te = [q for q, it in enumerate(test) if folds[0][it['burst']] == k]
                lam, l0 = choose(tr, CANDS[c], seed + 1 + k, 13 in CANDS[c])
                w, al = fit(tr, CANDS[c], lam, l0)
                weights[c].append((w, al, lam, l0))
                for q, h in zip(te, acc_items([test[q] for q in te], w, l0)):
                    hh[q] = h
            hits[c] = hh
    res = table(test, hits, title)
    for c in cands:
        okk, r, worst, t3 = verdict_rule(res, c)
        lams = [(x[2], x[3]) for x in weights[c]]
        print(
            f'  rule {c}: {"PASS" if okk else "fail"}  all {100 * r[0]:+.1f} [{100 * r[1]:+.1f},{100 * r[2]:+.1f}], worst band '
            f'{100 * worst:+.1f}, top3 {100 * t3:+.1f}; (lambda, L0) {lams}'
        )
    return res, weights


def print_weights(w, al, l0, name):
    sa = w / (al * -merged.STAGE_B[2])
    print(f'\n{name}: STAGE_A-equivalent (raw units), alpha {al:.3f}, L0 {l0}')
    for k, nm in enumerate(merged.PHI):
        if abs(sa[k] - merged.STAGE_A[k]) > 1e-9:
            print(f'  {nm:>15} {merged.STAGE_A[k]:+.6f} -> {sa[k]:+.6f}')
    if abs(sa[13]) > 0:
        print(f'  {"ramp_tdm":>15} {0.0:+.6f} -> {sa[13]:+.6f}  (term max(0, Ln - {l0}) * tdm)')
    print('  vector', ', '.join(f'{v:.6g}' for v in sa[:12]), '| ramp', f'{sa[13]:.6g}')


def main():
    ap = argparse.ArgumentParser()
    for k in ('fvb', 'hc', 'set', 'disagree', 'picks', 'verdicts', 'dverdicts'):
        ap.add_argument('--' + k, required=True)
    ap.add_argument('--hpicks', action='append', required=True)
    ap.add_argument('--cands', default='ABCD')
    a = ap.parse_args()

    fdb, dropped, st = load_focusdb(a)
    hc = load_hc(a)
    print('dropped', dict(dropped), '| pick/verdict', dict(st))
    allit = fdb + hc
    # sanity: the shipped design reproduces the extracted in-burst Fusion order
    agree = tot = 0
    for it in allit:
        s, f = design(it, 0.0) @ W0, it['f_ship']
        for i, j in it['pairs']:
            if np.isfinite(f[i]) and np.isfinite(f[j]) and f[i] != f[j]:
                tot += 1
                agree += (s[i] > s[j]) == (f[i] > f[j])
    print(f'check: design @ W0 orders {agree}/{tot} labelled pairs as logit_crop_nr')
    print('\nbursts and pairs by source / band / iso (pairs | bursts | weighted sum sqrt(pairs))')
    for key in ('src', 'band', 'iso', 'choice'):
        c = collections.defaultdict(lambda: [0, set(), 0.0])
        for it in allit:
            v = c[str(it.get(key))]
            v[0] += len(it['pairs'])
            v[1].add(it['burst'])
            v[2] += np.sqrt(len(it['pairs']))
        print(f'  {key}: ' + '; '.join(f'{k} {v[0]} | {len(v[1])} | {v[2]:.0f}' for k, v in sorted(c.items())))
    multi = [(it['burst'], it['nverd']) for it in fdb if it.get('nverd', 0) > 1]
    print('bursts with more than one verdict row (last wins):', len(multi))
    # egregious check: verdict orders the shipped score and BO and tdm all contradict (pair agreement < 25 %)
    cands = list(a.cands)
    ub = sorted({it['burst'] for it in allit})
    rng = np.random.default_rng(0)
    rng.shuffle(ub)
    fo = {b: k % 5 for k, b in enumerate(ub)}
    _res5, w5 = run(None, allit, cands, '5 folds by burst, all sources (held out)', folds=(fo, 5))
    run(fdb, hc, cands, 'leave-set-out: train focusdb -> test H + C')
    run(hc, fdb, cands, 'leave-set-out: train H + C -> test focusdb')
    side = [it for it in allit if it.get('choice') != 'fu']
    fo2 = {b: fo[b] for b in {it['burst'] for it in side}}
    run(
        None,
        side,
        cands,
        'side table: fu verdict orders left out (circularity guard for the Fusion family)',
        folds=(fo2, 5),
    )
    for c in cands:
        lam, l0 = choose(allit, CANDS[c], 0, 13 in CANDS[c])
        w, al = fit(allit, CANDS[c], lam, l0)
        print_weights(w, al, l0, f'candidate {c} on all data (lambda {lam})')
        ws = np.array([x[0] / (x[1] * -merged.STAGE_B[2]) for x in w5[c]])
        print(
            '  fold mean +- sd of the free weights:',
            ', '.join(
                f'{(merged.PHI + ("Ln", "ramp"))[k]} {ws[:, k].mean():+.3f}+-{ws[:, k].std():.3f}' for k in CANDS[c]
            ),
        )


if __name__ == '__main__':
    main()
