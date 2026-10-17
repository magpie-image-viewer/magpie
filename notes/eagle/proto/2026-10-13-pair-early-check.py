# PROTOTYPE, not runtime code.
# Early check of the Pair Rating judgements (the user's own picks, HUMAN): repeats, ties, anchor psychometric curve,
# per-burst fits and their agreement with the earlier human grades, the model tags and es_rel.
#
# Inputs (read only): <magpie-data>/_scratch/pair-check/picks.csv (copied by the user), pair-sets/rate-2026-10.json,
# analysis-scripts/testsets/noise_bands.json (near_miss user_grade = HUMAN v2 grades; tag = af_field model verdict).
# Usage: .venv/bin/python notes/eagle/proto/2026-10-13-pair-early-check.py <magpie-data dir>
#
# Units: D = disc diameter, sensor px. x = log2 D. t = Bradley-Terry strength (logits); t = -c1 x on the anchor line.
# Observer model (Davidson ties): P(i) = e^ti / (e^ti + e^tj + nu e^((ti+tj)/2)), P(tie) = nu e^((ti+tj)/2) / same.
# Conditional on "no tie", P(i over j) = logistic(ti - tj), so the 75 % step is W75 = ln 3 / c1 (log2 units).
import csv
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import pairs  # noqa: E402  (fit_bt, anchor_scale, log2d_of, grade_probs: the runtime's own fit)

DATA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(REPO), 'magpie-data')
ANCHOR_D = pairs.ANCHOR_D


def load_picks(path):
    """replay the append-only picks.csv: an 'undo' row drops the last judgement of its burst. Returns the kept rows and the
    counts of excluded rows"""
    rows = list(csv.DictReader(open(path)))
    kept = defaultdict(list)
    excluded = Counter()
    for r in rows:
        if r['pick'] == 'review':  # the Gap Pairs review row is no judgement
            continue
        if r['pipeline'] == 'pr2-png':  # the per-crop stretch bug: excluded, counted
            excluded['pr2-png'] += 1
            continue
        if r['pick'] == 'undo':
            if kept[r['burst']]:
                kept[r['burst']].pop()
            excluded['undo (and the pick it removes)'] += 2
            continue
        kept[r['burst']].append(r)
    return kept, excluded


def is_anchor(name):
    return name.startswith('anchor:')


def anchor_d(name):
    return float(name.split(':')[1])


def outcome(r):
    """1: a sharper, 0: b sharper, 0.5 tie (the page shows a on the left)"""
    return {'L': 1.0, 'R': 0.0, 'T': 0.5}[r['pick']]


# ---------------------------------------------------------------------------------------------------------------------
# Q1: repeats and ties
# ---------------------------------------------------------------------------------------------------------------------
def repeats(kept):
    """pairs judged twice: same verdict (counting a tie as a verdict), flip (opposite items), tie vs pick"""
    res = Counter()
    lst = []
    for bk, rs in kept.items():
        by = defaultdict(list)
        for r in rs:
            key = tuple(sorted((r['a'], r['b'])))
            # verdict in the pair's own orientation: the name of the item picked, or 'T'
            v = 'T' if r['pick'] == 'T' else (r['a'] if r['pick'] == 'L' else r['b'])
            by[key].append(v)
        for key, vs in by.items():
            if len(vs) < 2:
                continue
            for k in range(1, len(vs)):
                a, b = vs[0], vs[k]
                kind = 'same' if a == b else ('tie-vs-pick' if 'T' in (a, b) else 'flip')
                res[kind] += 1
                lst.append((bk, key, vs))
    return res, lst


def tie_rates(kept, refs):
    """tie share by pair type: frame-frame, frame-anchor (not the reference), reference-anchor by anchor D"""
    t = defaultdict(lambda: [0, 0])
    for bk, rs in kept.items():
        for r in rs:
            a, b = r['a'], r['b']
            if is_anchor(a) and is_anchor(b):
                kind = 'anchor-anchor'
            elif is_anchor(a) or is_anchor(b):
                fr = b if is_anchor(a) else a
                d = anchor_d(a if is_anchor(a) else b)
                kind = f'ref-anchor {d:g}' if fr == refs[bk] else f'frame-anchor {d:g}'
            else:
                kind = 'frame-frame'
            t[kind][0] += r['pick'] == 'T'
            t[kind][1] += 1
    return t


# ---------------------------------------------------------------------------------------------------------------------
# Q2: psychometric curve from the anchors. Each burst: frames free, anchors on x_a = log2 hypot(D_a, D0), the reference's
# own (unknown) disc D0 a nuisance per burst; one c1 and one nu over all bursts. Profile likelihood on a grid.
# ---------------------------------------------------------------------------------------------------------------------
def davidson_ll(ti, tj, o, nu):
    """log-likelihood of one judgement (arrays)"""
    ei, ej = np.exp(ti), np.exp(tj)
    s = nu * np.sqrt(ei * ej)
    den = ei + ej + s
    p = np.where(o == 1.0, ei, np.where(o == 0.0, ej, s)) / den
    return np.log(np.maximum(p, 1e-300))


def fit_frames(comps, nf, fixed, nu, iters=60):
    """Newton on the frame strengths (prior N(0, 3^2) around the reference's strength); fixed: dict item -> strength of the
    anchors (and the reference). Returns the strengths of all items and the log-likelihood"""
    n = nf + len(ANCHOR_D)
    t = np.zeros(n)
    for k, v in fixed.items():
        t[k] = v
    free = [k for k in range(nf) if k not in fixed]
    t0 = max(fixed.values())  # the reference: the strongest fixed item (D0 < hypot(D_a, D0))
    for k in free:
        t[k] = t0
    I = np.array([c[0] for c in comps])
    J = np.array([c[1] for c in comps])
    O = np.array([c[2] for c in comps])
    for _ in range(iters):
        ei, ej = np.exp(t[I]), np.exp(t[J])
        s = nu * np.sqrt(ei * ej)
        den = ei + ej + s
        pi, pj, pt = ei / den, ej / den, s / den
        dli, dlj = (ei + 0.5 * s) / den, (ej + 0.5 * s) / den
        gi = np.where(O == 1, 1 - dli, np.where(O == 0, -dli, 0.5 - dli))
        gj = np.where(O == 1, -dlj, np.where(O == 0, 1 - dlj, 0.5 - dlj))
        ei2, ej2 = pi + 0.5 * pt, pj + 0.5 * pt
        vii, vjj, vij = pi + 0.25 * pt - ei2**2, pj + 0.25 * pt - ej2**2, 0.25 * pt - ei2 * ej2
        g = np.zeros(n)
        H = np.zeros((n, n))
        np.add.at(g, I, gi)
        np.add.at(g, J, gj)
        np.add.at(H, (I, I), -vii)
        np.add.at(H, (J, J), -vjj)
        np.add.at(H, (I, J), -vij)
        np.add.at(H, (J, I), -vij)
        g[free] -= (t[free] - t0) / 9.0
        Hf = H[np.ix_(free, free)] - np.eye(len(free)) / 9.0
        step = np.linalg.solve(Hf, -g[free])
        t[free] += np.clip(step, -3, 3)
        if np.max(np.abs(step)) < 1e-7:
            break
    ll = float(davidson_ll(t[I], t[J], O, nu).sum())
    return t, ll


def burst_comps(rs, names):
    items = list(names) + [f'anchor:{d:g}' for d in ANCHOR_D]
    idx = {x: k for k, x in enumerate(items)}
    return [(idx[r['a']], idx[r['b']], outcome(r)) for r in rs], items


def anchor_strengths(nf, c1, D0, ref):
    """anchors at -c1 log2 hypot(D_a, D0); the reference at -c1 log2 D0 (it is the anchors' base with no added blur)"""
    fx = {nf + k: -c1 * math.log2(math.hypot(d, D0)) for k, d in enumerate(ANCHOR_D)}
    fx[ref] = -c1 * math.log2(D0)
    return fx


def profile(bursts, c1_grid, d0_grid, nu_grid):
    """bursts: list of (comps, nf, ref). Max over D0 per burst and over frames; grid over c1 and nu.
    Returns ll[c1, nu] and the best D0 per burst at each grid point"""
    out = np.full((len(c1_grid), len(nu_grid)), -np.inf)
    best_d0 = {}
    for a, c1 in enumerate(c1_grid):
        for b, nu in enumerate(nu_grid):
            tot = 0.0
            d0s = []
            for comps, nf, ref in bursts:
                lls = [fit_frames(comps, nf, anchor_strengths(nf, c1, D0, ref), nu)[1] for D0 in d0_grid]
                k = int(np.argmax(lls))
                tot += lls[k]
                d0s.append(d0_grid[k])
            out[a, b] = tot
            best_d0[(a, b)] = d0s
    return out, best_d0


def main():
    kept, excl = load_picks(os.path.join(DATA, '_scratch/pair-check/picks.csv'))
    rs_all = [r for v in kept.values() for r in v]
    print('excluded:', dict(excl), ' kept judgements:', len(rs_all))
    print('kept per burst:', {k: len(v) for k, v in kept.items()}, Counter(r['pipeline'] for r in rs_all))
    ms = np.array([float(r['ms']) for r in rs_all])
    print(
        'response time ms: median %.0f, IQR %.0f-%.0f, share > 20 s %.2f'
        % (np.median(ms), *np.percentile(ms, [25, 75]), np.mean(ms > 20000))
    )

    # frames, reference of each burst (reg 0,0 and the set's es_rel maximum; folder bursts: reg 0,0 and the first frame)
    sets = {b['id']: b for b in json.load(open(os.path.join(DATA, 'pair-sets/rate-2026-10.json')))['bursts']}
    nb = json.load(open(os.path.join(REPO, 'analysis-scripts/testsets/noise_bands.json')))['near_miss']['bursts']
    grades = {
        os.path.basename(f['path']): (f.get('user_grade'), f.get('tag'), f.get('es_rel'))
        for b in nb
        for f in b['frames']
    }
    names_of, refs = {}, {}
    for bk, rs in kept.items():
        first, n = bk.split('/')[1].split('+')
        n = int(n)
        num = int(first[4:8])
        names_of[bk] = [f'R52_{num + k:04d}.CR3' for k in range(n)]
        sb = next((s for s in sets.values() if s['first'] == first), None)
        if sb:
            es = [f.get('es_rel') or 0 for f in sb['frames']]
            refs[bk] = os.path.basename(sb['frames'][int(np.argmax(es))]['path'])
        else:
            refs[bk] = first
    print('references:', refs)

    # Q1
    rep, lst = repeats(kept)
    print('\nQ1 repeats:', dict(rep))
    for bk, key, vs in lst:
        print('   ', bk.split('/')[1], key, vs)
    tr = tie_rates(kept, refs)
    tot_t = sum(v[0] for v in tr.values())
    tot_n = sum(v[1] for v in tr.values())
    print('ties overall %d / %d = %.2f' % (tot_t, tot_n, tot_t / tot_n))
    for k in sorted(tr):
        print('   %-18s ties %d / %d' % (k, *tr[k]))

    # Q2: model-free table: reference against anchor D, share picking the reference / tie / anchor
    print('\nQ2 reference vs anchor (model-free): D_a: ref / tie / anchor')
    tab = defaultdict(Counter)
    for bk, rs in kept.items():
        for r in rs:
            a, b = r['a'], r['b']
            if refs[bk] in (a, b) and (is_anchor(a) or is_anchor(b)):
                d = anchor_d(a if is_anchor(a) else b)
                w = (
                    'T'
                    if r['pick'] == 'T'
                    else ('ref' if (r['a'] if r['pick'] == 'L' else r['b']) == refs[bk] else 'anc')
                )
                tab[d][w] += 1
    for d in sorted(tab):
        print('   %4.1f  %d / %d / %d' % (d, tab[d]['ref'], tab[d]['T'], tab[d]['anc']))
    print('   frame (not ref) vs anchor: frame / tie / anchor')
    tab2 = defaultdict(Counter)
    for bk, rs in kept.items():
        for r in rs:
            a, b = r['a'], r['b']
            if refs[bk] not in (a, b) and (is_anchor(a) != is_anchor(b)):
                d = anchor_d(a if is_anchor(a) else b)
                w = 'T' if r['pick'] == 'T' else ('anc' if is_anchor(r['a'] if r['pick'] == 'L' else r['b']) else 'fr')
                tab2[d][w] += 1
    for d in sorted(tab2):
        print('   %4.1f  %d / %d / %d' % (d, tab2[d]['fr'], tab2[d]['T'], tab2[d]['anc']))

    bursts = []
    for bk, rs in kept.items():
        comps, items = burst_comps(rs, names_of[bk])
        bursts.append((comps, len(names_of[bk]), items.index(refs[bk])))
    c1_grid = np.array([0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0])
    d0_grid = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]
    nu_grid = [0.25, 0.5, 0.75, 1.0, 1.5]
    ll, bd = profile(bursts, c1_grid, d0_grid, nu_grid)
    a, b = np.unravel_index(np.argmax(ll), ll.shape)
    prof = ll.max(1)
    inside = c1_grid[prof >= prof.max() - 1.92]
    print(
        '\nQ2 joint fit (all bursts): c1 %.2f logit / log2 (profile 95 %% range %.2f-%.2f), nu %.2f, D0 per burst %s'
        % (c1_grid[a], inside.min(), inside.max(), nu_grid[b], bd[(a, b)])
    )
    print(
        '   W75 = ln3 / c1 = %.2f log2 (range %.2f-%.2f); assumed 0.35 (c1 3.14)'
        % (math.log(3) / c1_grid[a], math.log(3) / inside.max(), math.log(3) / inside.min())
    )
    print('   profile ll by c1:', ' '.join('%.2f:%.1f' % (c, v - prof.max()) for c, v in zip(c1_grid, prof)))
    for k, (comps, nf, ref) in enumerate(bursts):
        bl, bd1 = profile([bursts[k]], c1_grid, d0_grid, nu_grid)
        pa = bl.max(1)
        ins = c1_grid[pa >= pa.max() - 1.92]
        print(
            '   burst %s alone: c1 %.2f (range %.2f-%.2f)'
            % (list(kept)[k].split('/')[1], c1_grid[np.argmax(pa)], ins.min(), ins.max())
        )

    # Q3: the runtime fit per burst (fit_bt + anchor_scale, D_BASE 0), with a judgement bootstrap (200 draws)
    print('\nQ3 per burst (runtime fit; px relative to the reference, D_BASE 0)')
    rng = np.random.default_rng(1)
    for bk, rs in kept.items():
        comps, items = burst_comps(rs, names_of[bk])
        nf = len(names_of[bk])
        n = len(items)
        anchors = {nf + k: math.log2(d) for k, d in enumerate(ANCHOR_D)}

        def solve(cs):
            t, cov = pairs.fit_bt(n, cs)
            cnt = Counter([c[0] for c in cs] + [c[1] for c in cs])
            anc = {i: x for i, x in anchors.items() if cnt[i] > 0}
            if len(anc) < 3:
                return t, None
            c0, c1, cc = pairs.anchor_scale(t, cov, anc)
            if c1 <= 0.3:
                return t, (c0, c1, None, None)
            u, se = pairs.log2d_of(t[:nf], cov[:nf, :nf], c0, c1, cc)
            return t, (c0, c1, u, se)

        t, sc = solve(comps)
        boots = []
        for _ in range(200):
            cs = [comps[i] for i in rng.integers(len(comps), size=len(comps))]
            _t, s2 = solve(cs)
            if s2 and s2[2] is not None:
                boots.append(2 ** np.clip(s2[2], -4, 6))
        boots = np.array(boots) if boots else None
        cnt = Counter([c[0] for c in comps] + [c[1] for c in comps])
        half = solve(comps[: len(comps) // 2])[1]
        print(
            ' ',
            bk,
            'judgements',
            len(comps),
            'c1 %.2f' % sc[1] if sc else 'no scale',
            ' boot ok %d/200' % (0 if boots is None else len(boots)),
        )
        for k in range(nf):
            nm = items[k]
            if cnt[k] == 0:
                continue
            g = grades.get(nm, (None, None, None))
            px = 2 ** sc[2][k] if sc and sc[2] is not None else float('nan')
            band = np.percentile(boots[:, k], [10, 90]) if boots is not None and len(boots) > 20 else (np.nan, np.nan)
            pxh = 2 ** half[2][k] if half and half[2] is not None else float('nan')
            gp = pairs.grade_probs(sc[2][k], sc[3][k]) if sc and sc[2] is not None else None
            print(
                '    %s%s n %2d  t %+.2f  px %5.2f [80%% boot %5.2f-%5.2f] first-half %5.2f  P(grade) %s  user %s tag %s es %s'
                % (
                    nm,
                    '*' if nm == refs[bk] else ' ',
                    cnt[k],
                    t[k],
                    px,
                    band[0],
                    band[1],
                    pxh,
                    '/'.join('%.2f' % p for p in gp) if gp else '-',
                    g[0],
                    g[1],
                    g[2],
                )
            )
        print('    anchors t:', ' '.join('%g:%+.2f(n%d)' % (d, t[nf + k], cnt[nf + k]) for k, d in enumerate(ANCHOR_D)))


if __name__ == '__main__':
    main()
