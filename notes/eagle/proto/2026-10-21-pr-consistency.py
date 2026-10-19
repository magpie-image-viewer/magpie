#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). How consistent are the owner's pair picks inside a burst?
"""Reads the scratch copies of the owner's pair picks (HUMAN labels) of the completed sets H, C, P, R and measures, per set:

1. test-retest: the same frame pair answered twice or more (in force, and across a 'rerate' restart: the superseded rows are
   the owner's earlier answers to the same crop): same sharper frame, a flip, or decided against cannot-tell;
2. triads: frame triples whose three pairs all have a decided answer in force (the last answer of a pair): the share that is a
   cycle (a > b > c > a). Random answers give 1/4;
3. the Davidson + lapse model fitted per burst (frames and anchors as items, strengths free per burst), nu and eps pooled
   over all bursts by profile likelihood; the predicted tie share and the predicted test-retest flip rate are checked against
   the observed ones (a posterior-predictive check of the owner model the simulation uses);
4. the restarts the owner made ('rerate' rows) and the review verdicts, per set: the owner's complaint in numbers;
5. the per-burst strength vectors (frames only, posterior mean) of the bursts with dense answers (at least 3 answers per
   frame), saved for the simulation as truth templates.

Read rules (notes/2026-10-17-nn-training-data-handoff.md 3.1, field/pairs.py in_force): rerate drops earlier judgements, undo
drops the last judgement row, skip / unskip remove a frame; pipeline pr2-png is out; rows are grouped by burst key and judged
crop (a crop change makes a new comparison graph). Anchors of pr3 / pr4 rows are separate items ('@legacy'). Excluded by the
owner: C items b557 b558 b560 b576 b586; P items b61 b145 b435 b436 b36 b495 b3049.

Run: python 2026-10-21-pr-consistency.py <picks dir> <pair-sets dir> <out dir>
"""

import csv
import importlib.util
import itertools
import json
import math
import os
import sys
from collections import Counter, defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('prlib', os.path.join(HERE, '2026-10-21-pr-lib.py'))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

SETS = {'H': 'H.csv', 'C': 'C.csv', 'P': 'P.csv', 'R': 'R5.csv'}
MARKS = ('unratable', 'ratable', 'motion', 'review')
OUT_C = ('b557', 'b558', 'b560', 'b576', 'b586')
OUT_P = ('b61', 'b145', 'b435', 'b436', 'b36', 'b495', 'b3049')
LEGACY = ('pr3-png', 'pr4-png')
VAL = {'L': 1.0, 'R': 0.0, 'T': 0.5}


def _js(o):
    return o.item() if hasattr(o, 'item') else str(o)


def excluded_keys(sets_dir):
    """burst keys the owner excluded (C, P), from the set files: '<folder>/<first>+<n>'"""
    out = set()
    for fn, ids in (('card-2026-10-17-ssd.json', OUT_C), ('afpulse-2026-10-17-ssd.json', OUT_P)):
        d = json.load(open(os.path.join(sets_dir, fn)))
        for b in d['bursts']:
            if any(b['id'].endswith('-' + x) for x in ids):
                first = os.path.basename(b['frames'][0]['path'])
                out.add(f'{b["folder"]}/{first}+{len(b["frames"])}')
                out.add(f'{b["folder"]}/{first}')  # prefix match, the n may differ
    return out


def read_rows(path):
    return list(csv.DictReader(open(path, newline='')))


def replay(rows):
    """per burst key: (in-force judgement rows, all judgement rows with undo applied but rerate ignored (for test-retest
    across a restart), number of rerate rows, review verdicts)"""
    by = defaultdict(list)
    for r in rows:
        by[r['burst']].append(r)
    out = {}
    for key, rs in by.items():
        seq, allseq, gone = [], [], set()
        rer = 0
        rev = []
        for r in rs:
            p = r.get('pick')
            if p == 'review':
                rev.append(r.get('note', ''))
                continue
            if p in MARKS:
                continue
            if p == 'rerate':
                seq.clear()
                rer += 1
            elif p == 'skip':
                gone.add(r.get('a'))
            elif p == 'unskip':
                gone.discard(r.get('a'))
            elif p == 'undo':
                if seq:
                    seq.pop()
                if allseq:
                    allseq.pop()
            elif p in VAL and r.get('pipeline') != 'pr2-png':
                seq.append(r)
                allseq.append(r)
        keep = [r for r in seq if not gone & {r['a'], r['b']}]
        allk = [r for r in allseq if not gone & {r['a'], r['b']}]
        out[key] = (keep, allk, rer, rev)
    return out


def item_name(name, pipeline):
    if name.startswith('anchor:') and pipeline in LEGACY:
        return name + '@legacy'
    return name


def graphs(keep):
    """split the in-force rows of a burst by judged crop: list of (item names, comps (i, j, o), frame flags)"""
    by = defaultdict(list)
    for r in keep:
        by[(r.get('crop', ''), r.get('part', ''))].append(r)
    out = []
    for _k, rs in by.items():
        names = sorted({item_name(r[c], r['pipeline']) for r in rs for c in ('a', 'b')})
        idx = {nm: k for k, nm in enumerate(names)}
        comps = [
            (idx[item_name(r['a'], r['pipeline'])], idx[item_name(r['b'], r['pipeline'])], VAL[r['pick']]) for r in rs
        ]
        frame = np.array([not nm.startswith('anchor:') for nm in names])
        out.append((names, comps, frame))
    return out


def test_retest(allk):
    """over all judgement rows of a burst (rerate ignored): for every frame pair answered more than once, compare consecutive
    answers by frame -> Counter(same, flip, dec_tie, tie_tie), separately for frame-frame and frame-anchor pairs"""
    c = {'ff': Counter(), 'fa': Counter()}
    last = {}
    for r in allk:
        a, b = item_name(r['a'], r['pipeline']), item_name(r['b'], r['pipeline'])
        k = (r.get('crop', ''), min(a, b), max(a, b))
        win = {'L': a, 'R': b, 'T': None}[r['pick']]
        kind = 'fa' if (a.startswith('anchor:') or b.startswith('anchor:')) else 'ff'
        if k in last:
            w0 = last[k]
            if w0 is None and win is None:
                c[kind]['tie_tie'] += 1
            elif w0 is None or win is None:
                c[kind]['dec_tie'] += 1
            elif w0 == win:
                c[kind]['same'] += 1
            else:
                c[kind]['flip'] += 1
        last[k] = win
    return c


def triads(names, comps, frame):
    """decided answer in force per frame pair (last answer; a cannot-tell as last answer leaves no edge) -> (triads with all
    three edges, cycles)"""
    last = {}
    for i, j, o in comps:
        if frame[i] and frame[j]:
            last[(min(i, j), max(i, j))] = (i, j, o)
    win = {}
    for (a, b), (i, j, o) in last.items():
        if o == 0.5:
            continue
        w = i if o == 1.0 else j
        win[(a, b)] = w
    nodes = sorted({x for p in win for x in p})
    tri = cyc = 0
    for a, b, c in itertools.combinations(nodes, 3):
        if (a, b) in win and (a, c) in win and (b, c) in win:
            tri += 1
            # a cycle: every frame wins exactly once
            wins = Counter([win[(a, b)], win[(a, c)], win[(b, c)]])
            cyc += max(wins.values()) == 1
    return tri, cyc


def structure(comps, frame):
    """in one graph: (repeat outcomes Counter over consecutive answers of the same frame pair, triads, cycles)"""
    last = {}
    rep = Counter()
    for i, j, o in comps:
        if not (frame[i] and frame[j]):
            continue
        k = (min(i, j), max(i, j))
        w = None if o == 0.5 else (i if o == 1.0 else j)
        if k in last:
            w0 = last[k]
            rep[
                'tie_tie'
                if w0 is None and w is None
                else ('dec_tie' if (w0 is None) != (w is None) else ('same' if w0 == w else 'flip'))
            ] += 1
        last[k] = w
    tri, cyc = triads(None, comps, frame)
    return rep, tri, cyc


def ppc_structure(all_graphs, nu, eps, draws=100, seed=7):
    """posterior-predictive check of the owner model: for each graph, strengths drawn from the Laplace posterior (fit with this
    nu, eps), the same asked pairs answered again by the model; observed against simulated repeat flips and triad cycles"""
    rng = np.random.default_rng(seed)
    obs_rep, obs_tri, obs_cyc = Counter(), 0, 0
    sim_rep, sim_tri, sim_cyc = Counter(), 0, 0
    for _s, _k, names, comps, frame in all_graphs:
        rep, tri, cyc = structure(comps, frame)
        obs_rep += rep
        obs_tri += tri
        obs_cyc += cyc
        t, cov, _r = L.fit_lapse(len(names), comps, nu, eps)
        Lc = np.linalg.cholesky(cov + 1e-9 * np.eye(len(t)))
        I = np.array([c[0] for c in comps])
        J = np.array([c[1] for c in comps])
        for _ in range(draws):
            ts = t + Lc @ rng.standard_normal(len(t))
            P = L.outcome_probs(ts[I] - ts[J], nu, eps)
            u = rng.random(len(comps))[:, None]
            y = (u > np.cumsum(P, 1)).sum(1)
            sim = [(i, j, (1.0, 0.5, 0.0)[k]) for i, j, k in zip(I, J, y)]
            rep, tri, cyc = structure(sim, frame)
            sim_rep += rep
            sim_tri += tri
            sim_cyc += cyc
    dd = lambda c: c['same'] + c['flip']
    return dict(
        obs_repeats=dict(obs_rep),
        obs_flip_of_decided=obs_rep['flip'] / max(dd(obs_rep), 1),
        sim_flip_of_decided=sim_rep['flip'] / max(dd(sim_rep), 1),
        obs_dec_tie_share=obs_rep['dec_tie'] / max(sum(obs_rep.values()), 1),
        sim_dec_tie_share=sim_rep['dec_tie'] / max(sum(sim_rep.values()), 1),
        obs_cycle_share=obs_cyc / max(obs_tri, 1),
        sim_cycle_share=sim_cyc / max(sim_tri, 1),
        obs_triads=obs_tri,
    )


def main(pdir, sdir, odir):
    os.makedirs(odir, exist_ok=True)
    excl = excluded_keys(sdir)
    report = {}
    all_graphs = []  # (set, key, names, comps, frame)
    for s, fn in SETS.items():
        rows = read_rows(os.path.join(pdir, fn))
        rp = replay(rows)
        tr = {'ff': Counter(), 'fa': Counter()}
        tri = cyc = 0
        nrer = Counter()
        revs = Counter()
        n_bursts = n_judg = n_ties = n_ff = 0
        for key, (keep, allk, rer, rev) in rp.items():
            if key in excl or key.split('+')[0] in excl:
                continue
            if not keep:
                continue
            n_bursts += 1
            nrer[min(rer, 3)] += 1
            for v in rev:
                revs['ok=1' if v.startswith('ok=1') else ('ok=0' if v.startswith('ok=0') else 'other')] += 1
            c = test_retest(allk)
            for kk in tr:
                tr[kk] += c[kk]
            for names, comps, frame in graphs(keep):
                a, b = triads(names, comps, frame)
                tri += a
                cyc += b
                n_judg += len(comps)
                n_ties += sum(o == 0.5 for _i, _j, o in comps)
                n_ff += sum(frame[i] and frame[j] for i, j, _o in comps)
                all_graphs.append((s, key, names, comps, frame))
        report[s] = dict(
            bursts=n_bursts,
            judgements=n_judg,
            frame_frame=n_ff,
            ties=n_ties,
            tie_share=n_ties / max(n_judg, 1),
            retest_ff=dict(tr['ff']),
            retest_fa=dict(tr['fa']),
            triads=tri,
            cycles=cyc,
            cycle_share=cyc / tri if tri else None,
            rerate_rows_per_burst=dict(nrer),
            reviews=dict(revs),
        )
    # ---- pooled owner model: nu and eps by profile likelihood (MAP strengths per graph) -----------------------------------
    grid_nu = (0.4, 0.6, 0.8, 1.0, 1.3, 1.7)
    grid_eps = (0.0, 0.02, 0.04, 0.06, 0.08, 0.12)
    ll = np.zeros((len(grid_nu), len(grid_eps)))
    for a, nu in enumerate(grid_nu):
        for b, eps in enumerate(grid_eps):
            tot = 0.0
            for _s, _k, names, comps, _f in all_graphs:
                t, cov, _r = L.fit_lapse(len(names), comps, nu, eps)
                # Laplace evidence: loglik + log prior + 1/2 log det(cov) (the per-graph strengths integrated out)
                lp = -0.5 * np.sum(t**2) / L.PRIOR_SD**2 - len(t) * math.log(L.PRIOR_SD)
                sign, ld = np.linalg.slogdet(cov)
                tot += L.loglik(t, comps, nu, eps) + lp + 0.5 * ld
            ll[a, b] = tot
    a, b = np.unravel_index(np.argmax(ll), ll.shape)
    nu, eps = grid_nu[a], grid_eps[b]
    report['owner_model'] = dict(
        nu=nu,
        eps=eps,
        grid_nu=grid_nu,
        grid_eps=grid_eps,
        laplace_evidence=[[round(float(x), 1) for x in r] for r in ll],
    )
    # ---- posterior-predictive checks under the chosen model -----------------------------------------------------------
    pred_tie = obs_tie = 0.0
    nj = 0
    templates = []
    for s, key, names, comps, frame in all_graphs:
        t, cov, r = L.fit_lapse(len(names), comps, nu, eps)
        I = np.array([c[0] for c in comps])
        J = np.array([c[1] for c in comps])
        P = L.outcome_probs(t[I] - t[J], nu, eps)
        pred_tie += P[:, 1].sum()
        obs_tie += sum(o == 0.5 for _i, _j, o in comps)
        nj += len(comps)
        nfr = int(frame.sum())
        nff = sum(frame[i] and frame[j] for i, j, _o in comps)
        cnt = np.zeros(len(names))
        for i, j, _o in comps:
            cnt[i] += 1
            cnt[j] += 1
        if nfr >= 4 and np.all(cnt[frame] >= 3) and nff >= nfr:
            templates.append(
                dict(set=s, n=nfr, t=[float(x) for x in t[frame]], sd=[float(x) for x in np.sqrt(np.diag(cov))[frame]])
            )
    report['ppc'] = dict(pred_tie_share=pred_tie / nj, obs_tie_share=obs_tie / nj, judgements=nj)
    report['ppc_structure'] = {}
    for e2 in sorted({eps, 0.03, 0.06}):
        report['ppc_structure'][f'eps={e2}'] = ppc_structure(all_graphs, nu, e2)
    # predicted test-retest flip share for a decided-decided repeat on the pairs that were repeated is model-dependent; the
    # simple check: for the fitted |d| of frame-frame pairs with two decided answers, P(flip) = 2 pw pl / (pw + pl)^2
    report['templates'] = dict(
        count=len(templates),
        sizes=dict(Counter(x['n'] for x in templates)),
        by_set=dict(Counter(x['set'] for x in templates)),
    )
    spreads = [float(np.std(x['t'])) for x in templates]
    gaps = []
    for x in templates:
        v = np.sort(x['t'])[::-1]
        gaps += list(-np.diff(v))
    report['templates']['strength_sd_median'] = float(np.median(spreads)) if spreads else None
    report['templates']['adjacent_gap_quartiles'] = (
        [float(q) for q in np.percentile(gaps, [25, 50, 75])] if gaps else None
    )
    json.dump(templates, open(os.path.join(odir, 'templates.json'), 'w'))
    json.dump(report, open(os.path.join(odir, 'consistency.json'), 'w'), indent=1, default=_js)
    print(json.dumps(report, indent=1, default=_js))


if __name__ == '__main__':
    main(*sys.argv[1:4])
