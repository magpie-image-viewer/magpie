#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Low-ISO pre-registered set: HT estimator on listed pairs against the
# full-order estimator of whole-burst ranking, on the real design with simulated owner answers.
"""For notes/eagle/2026-10-21-pair-ranking-design.md, section 6. No owner answer is read: the low-ISO picks stay closed.

Inputs (label-free): the t2 set file (items, frames, listed pairs) and its selection table (every frame pair of every item that
the arms score, with the arm differences dC_X = C_X(a) - C_X(b), the inclusion probability pi of the listed draw, asked flag and
stratum). Machine output only; burst and pair choice are agent selection.

Simulated truth per item: strengths t_k = K * (zbar_k + SIG * xi_k), zbar_k the mean over the arms J, E, E_jx2, E_pj50 of the
within-item standardised C_X (so no arm is favoured by construction), xi_k ~ N(0, 1). K and SIG set the owner's agreement with J
near the observed 80 % on decided answers (5au: J 80.2 on 182 decided low-ISO pairs). Owner: Davidson nu 0.6, no lapse.

Designs:
  HT    the pre-registered one: every listed field pair answered once; primary estimator d_X = sum w (a_X - a_J) / sum w over the
        decided answered pairs, w = 1 / pi (Horvitz-Thompson ratio).
  RANK  every field item ranked by RankSampler (random path, EIG, stop 'either', cap n log2 n), nothing listed first;
        estimator over all scored pairs of the item: label = the side the posterior gives P >= 0.9, other pairs undecided
        (dropped, as a cannot-tell); d_X = mean over decided pairs of (a_X - a_J).
  BOTH  the listed pairs first (as asked now), then the ranking on top; both estimators from the same answers (HT from the
        listed answers, full-order from all answers).
CI: item (burst) bootstrap, 1000 draws, 95 % half-width. Also reported: the truth-sign difference over all pairs (what an
infinitely careful owner would say), the mean of each estimator over replications (its estimand on this truth model).

Run: python 2026-10-21-pr-lowiso-ci.py <set.json> <selection.csv> <out.json> [reps]"""

import csv
import importlib.util
import json
import math
import os
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('prlib', os.path.join(HERE, '2026-10-21-pr-lib.py'))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

NU = 0.6
ARMS = ('J', 'E', 'E_jx2', 'E_pj50')
K, SIG = (
    2.0,
    0.5,
)  # truth scale and noise share: J agrees with the simulated owner on about 0.8 of the decided random-stratum answers


def load(set_path, sel_path):
    d = json.load(open(set_path))
    rows = list(csv.DictReader(open(sel_path, newline='')))
    items = {}
    for b in d['bursts']:
        if b['kind'] != 'lowiso-field':
            continue
        names = [os.path.basename(f['path']) for f in b['frames']]
        items[b['id']] = dict(names=names, pairs=[])
    for r in rows:
        if r['item'] not in items:
            continue
        it = items[r['item']]
        a, b = it['names'].index(r['a']), it['names'].index(r['b'])
        it['pairs'].append(
            dict(
                a=a,
                b=b,
                asked=r['asked'] == '1' and r['stratum'] != 'sweep',
                stratum=r['stratum'],
                pi=float(r['pi'] or 1),
                d={x: float(r['dC_' + x]) for x in ARMS},
            )
        )
    # per-frame C of each arm by least squares from the pair differences (anchor: mean 0 over the frames the arm scores)
    for it in items.values():
        n = len(it['names'])
        it['C'] = {}
        for x in ARMS:
            A = np.zeros((len(it['pairs']) + 1, n))
            y = np.zeros(len(it['pairs']) + 1)
            for k, p in enumerate(it['pairs']):
                A[k, p['a']], A[k, p['b']], y[k] = 1, -1, p['d'][x]
            A[-1, :] = 1
            c, *_ = np.linalg.lstsq(A, y, rcond=None)
            it['C'][x] = c
    return items


def truth_for(it, rng):
    n = len(it['names'])
    z = np.zeros(n)
    for x in ARMS:
        c = it['C'][x]
        z += (c - c.mean()) / (c.std() + 1e-9)
    z /= len(ARMS)
    return K * (z + SIG * rng.standard_normal(n))


def answer(t, i, j, rng):
    p = L.outcome_probs(t[i] - t[j], NU, 0.0)
    return (1.0, 0.5, 0.0)[int(rng.choice(3, p=p))]


def arm_agree(p, label_sign):
    """per arm: 1 when the arm orders the pair as the label (label_sign +1: a sharper), else 0"""
    return {x: float(np.sign(p['d'][x]) == label_sign) for x in ARMS}


def boot_ci(per_item, rng, B=1000):
    """per_item: list of (sum w (a_X - a_J), sum w) per item for one arm -> (estimate, 95 % half-width)"""
    v = np.array(per_item)
    est = v[:, 0].sum() / max(v[:, 1].sum(), 1e-12)
    bs = []
    for _ in range(B):
        k = rng.integers(len(v), size=len(v))
        bs.append(v[k, 0].sum() / max(v[k, 1].sum(), 1e-12))
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return float(est), float((hi - lo) / 2)


def one_rep(args):
    items, rep = args
    rng = np.random.default_rng([2026, 10, 21, rep])
    out = {}
    acc = {
        'HT': defaultdict(list),
        'RANK': defaultdict(list),
        'BOTH_HT': defaultdict(list),
        'BOTH_FULL': defaultdict(list),
    }
    truth_acc = defaultdict(list)
    n_ans = defaultdict(int)
    jagree = []
    for iid, it in items.items():
        n = len(it['names'])
        t = truth_for(it, rng)
        # truth-sign difference over all scored pairs
        for x in ARMS[1:]:
            s = sum(
                arm_agree(p, np.sign(t[p['a']] - t[p['b']]))[x] - arm_agree(p, np.sign(t[p['a']] - t[p['b']]))['J']
                for p in it['pairs']
            )
            truth_acc[x].append((s, len(it['pairs'])))
        # --- HT: listed pairs answered once
        listed = [p for p in it['pairs'] if p['asked']]
        ans = {}
        for p in listed:
            ans[(p['a'], p['b'])] = answer(t, p['a'], p['b'], rng)
        n_ans['HT'] += len(listed)
        for x in ARMS[1:]:
            s = w = 0.0
            for p in listed:
                o = ans[(p['a'], p['b'])]
                if o == 0.5:
                    continue
                g = arm_agree(p, 1.0 if o == 1.0 else -1.0)
                s += (g[x] - g['J']) / p['pi']
                w += 1 / p['pi']
            acc['HT'][x].append((s, w))
            acc['BOTH_HT'][x].append((s, w))
        for p in listed:
            o = ans[(p['a'], p['b'])]
            if o != 0.5 and p['stratum'] == 'random':
                jagree.append(arm_agree(p, 1.0 if o == 1.0 else -1.0)['J'])
        # --- RANK alone and BOTH (listed first, then the ranking)
        for design in ('RANK', 'BOTH_FULL'):
            s_ = L.RankSampler(n, seed=rep * 1000 + hash_id(iid), nu=NU, eps=0.0)
            if design == 'BOTH_FULL':
                for p in listed:
                    s_.answer(p['a'], p['b'], ans[(p['a'], p['b'])])
                s_.cover = [c for c in s_.cover if (min(c), max(c)) not in s_.n_asked]
                s_.cover = [None] * len(s_.comps) + s_.cover  # the listed answers stand first in the answer count
            while (q := s_.next_pair()) is not None:
                i, j = q
                s_.answer(i, j, answer(t, i, j, rng))
            n_ans[design] += len(s_.comps)
            tf, cf = s_.fit()
            P = L.p_order(tf, cf)
            for x in ARMS[1:]:
                s = w = 0.0
                for p in it['pairs']:
                    pa = P[p['a'], p['b']]
                    if max(pa, 1 - pa) < 0.9:
                        continue
                    g = arm_agree(p, 1.0 if pa > 0.5 else -1.0)
                    s += g[x] - g['J']
                    w += 1
                acc[design][x].append((s, w))
    brng = np.random.default_rng([rep, 7])
    for design, dd in acc.items():
        out[design] = {x: boot_ci(dd[x], brng) for x in ARMS[1:]}
    out['TRUTH'] = {x: sum(a for a, _ in truth_acc[x]) / sum(b for _, b in truth_acc[x]) for x in ARMS[1:]}
    out['answers'] = dict(n_ans)
    out['J_agree_listed'] = float(np.mean(jagree))
    return out


def hash_id(s):
    import zlib

    return zlib.crc32(s.encode()) % 1000


def main(set_path, sel_path, out, reps=40):
    items = load(set_path, sel_path)
    print(
        'field items',
        len(items),
        'frames',
        sum(len(i['names']) for i in items.values()),
        'scored pairs',
        sum(len(i['pairs']) for i in items.values()),
        'listed',
        sum(p['asked'] for i in items.values() for p in i['pairs']),
    )
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one_rep, [(items, r) for r in range(int(reps))]))
    json.dump(res, open(out, 'w'))
    print(
        'answers per design (mean over reps):', {k: np.mean([r['answers'][k] for r in res]) for k in res[0]['answers']}
    )
    print(
        'J agreement on decided answers of the random stratum:', round(np.mean([r['J_agree_listed'] for r in res]), 3)
    )
    for x in ARMS[1:]:
        tr = np.array([r['TRUTH'][x] for r in res]) * 100
        print(f'arm {x}: truth-sign d {tr.mean():+.2f} (sd over reps {tr.std():.2f}) points')
        for design in ('HT', 'RANK', 'BOTH_HT', 'BOTH_FULL'):
            e = np.array([r[design][x][0] for r in res]) * 100
            h = np.array([r[design][x][1] for r in res]) * 100
            cover = np.mean([abs(r[design][x][0] - r['TRUTH'][x]) <= r[design][x][1] for r in res])
            print(
                f'   {design:9s} mean {e.mean():+.2f}  sd over reps {e.std():.2f}  CI half-width {h.mean():.2f}  '
                f'covers truth-sign d {cover:.2f}  corr with truth-sign d {np.corrcoef(e, tr)[0, 1]:+.2f}'
            )


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]) if len(sys.argv) > 4 else 40)
