#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Pair samplers for whole-burst ranking, simulated against an owner model.
"""Simulation for notes/eagle/2026-10-21-pair-ranking-design.md, section 7.

Truth: synthetic bursts of n frames whose strengths are drawn from the 47 dense real bursts (templates.json of
2026-10-21-pr-consistency.py: the posterior-mean strengths of bursts with at least 3 answers per frame, HUMAN picks of sets
H, C, R). n not above the template size: a random subset of its frames; larger n: frames drawn with replacement plus N(0, 0.3)
jitter so no two are equal. SPREAD scales every strength (sensitivity: 0.5 and 2).

Owner: Davidson with ties, nu = 0.6, lapse eps = 0 (the pooled fit on the owner's picks; the model reproduces the owner's
triad cycle share, 5.2 % simulated against 4.8 % observed, and is slightly noisier than the owner on repeats). Sensitivity
eps = 0.05.

Samplers (all start blind: no machine score orders anything, except the two "current" baselines, which use a machine score
m_k = t_k + N(0, (0.6 sd(t))^2), a stand-in for Burst Octaves / the seed reading):
  gap6     the current Gap Pairs (GAP_CAP 6: three range pairs by the machine order, then the sharp-end pairs SHARP_PAIRS among
           its top three; a pair the answers imply by transitivity is replaced); final order: the Davidson fit, the machine
           score breaks the order of frames with no answer (a stand-in for the review order).
  classic  the current classic pairing without anchors (approximated): largest p(1 - p) on the point fit, MAX_PAIR 1, 5 %
           repeats (REPEAT_MAX 2), K_MIN 4, BUDGET 10 per frame, GAP_MIN 0.3; stop after 10 answers in a row that leave the
           fitted order unchanged (the runtime counts unchanged px grades, which needs anchors) or when every frame is done.
  sort     merge sort from a random order (no pre-ordering); cannot-tell keeps the left one first. Final order: the sort.
  rank     the proposed RankSampler (pr-lib): random spanning path, then the largest EIG among pairs never asked and not
           implied (P >= 0.95), stop when every adjacent pair of the order is resolved (P >= 0.9) or answered, EIG < 0.02,
           or the cap. In the main run (PR_SIM unset) 'rank' is the draft stop 'either' (adj or EVM < 0.5) with cap n log2 n
           and 'adj' the adjacent stop with cap n log2 n + n; PR_SIM=final runs the chosen rule (adj, cap n log2 n).
  rank-m   the same with a random matching (n/2 pairs) instead of the path.
  rank-0   the same with no coverage phase (EIG from the first answer; a frame may end with no pair).

Metrics per burst: answers, re-asks (answers on a pair asked before), Kendall tau-b of the final order against the truth, the
share of the visible pairs (the owner picks the sharper frame with P >= 0.8) the final order gets right, keeper ok (the final
top frame is the true best or invisible from it), frames never shown.

Run: python 2026-10-21-pr-sim.py <templates.json> <out.json> [reps scale]"""

import importlib.util
import json
import math
import os
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('prlib', os.path.join(HERE, '2026-10-21-pr-lib.py'))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

NU, EPS = 0.6, 0.0
SIZES = (3, 4, 5, 6, 8, 12, 20, 30, 45, 60)
SHARP_PAIRS = ((0, 1), (1, 2), (0, 2), (0, 3), (1, 3), (2, 3), (0, 4))


def visible_gap(nu):
    """the strength gap at which the owner picks the sharper frame with probability 0.8"""
    lo, hi = 0.0, 20.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if L.davidson(mid, nu)[0] < 0.8:
            lo = mid
        else:
            hi = mid
    return hi


class Owner:
    def __init__(self, truth, nu, eps, rng):
        self.t, self.nu, self.eps, self.rng = truth, nu, eps, rng
        self.asked = {}

    def __call__(self, i, j):
        k = (min(i, j), max(i, j))
        self.asked[k] = self.asked.get(k, 0) + 1
        p = L.outcome_probs(self.t[i] - self.t[j], self.nu, self.eps)
        return (1.0, 0.5, 0.0)[int(self.rng.choice(3, p=p))]


# ---------------------------------------------------------------------------------------------------------------------
# samplers: each returns (final scores, answers list)
# ---------------------------------------------------------------------------------------------------------------------
def known_closure(n, comps):
    r = np.zeros((n, n), bool)
    for i, j, o in comps:
        if o == 1.0:
            r[i, j] = True
        elif o == 0.0:
            r[j, i] = True
    for k in range(n):
        r |= np.outer(r[:, k], r[k, :])
    return r


def run_gap6(n, owner, mach, nu, eps):
    ids = list(np.argsort(-mach))
    comps = []
    asked = set()

    def free(i, j, known):
        return i != j and not known[i, j] and not known[j, i] and (min(i, j), max(i, j)) not in asked

    while len(comps) < 6:
        known = known_closure(n, comps)
        rest = sorted(
            ((ids[a], ids[b]) for a in range(n) for b in range(a + 1, n)), key=lambda p: mach[p[1]] - mach[p[0]]
        )
        rest = [p for p in rest if free(*p, known)]
        pick = None
        if len(comps) < 3:
            m = n
            for p in [(ids[0], ids[-1]), (ids[0], ids[m // 2]), (ids[m // 2], ids[-1])] + rest:
                if free(*p, known):
                    pick = p
                    break
        else:
            for a, b in SHARP_PAIRS:
                if b < n and free(ids[a], ids[b], known):
                    pick = (ids[a], ids[b])
                    break
            if pick is None and rest:
                pick = rest[0]
        if pick is None:
            break
        i, j = pick
        comps.append((i, j, owner(i, j)))
        asked.add((min(i, j), max(i, j)))
    t, _cov = L.fit_davidson(n, comps, nu)
    seen = np.zeros(n, bool)
    for i, j, _o in comps:
        seen[i] = seen[j] = True
    # frames with no answer: placed by the machine score inside the fitted scale (a stand-in for the review order)
    z = (mach - mach.mean()) / (mach.std() + 1e-9)
    score = np.where(seen, t, 0.0) + 1e-3 * z
    return score, comps


def run_classic(n, owner, mach, nu, eps, rng):
    K_MIN, BUDGET, GAP_MIN, REPEAT_SHARE, REPEAT_MAX, STREAK = 4, 10, 0.3, 0.05, 2, 10
    comps = []
    pair_n = {}
    cnt = np.zeros(n, int)
    streak = 0
    last = None
    seed = 3.1 * (mach - mach.mean()) / (mach.std() + 1e-9)
    t = np.zeros(n)
    while True:
        live = [i for i in range(n) if cnt[i] < BUDGET]
        if not live or streak >= STREAK or len(comps) > 6 * n:
            break
        pick = None
        if comps and rng.random() < REPEAT_SHARE:
            cand = [
                (i, j) for i, j, _o in comps if pair_n[(min(i, j), max(i, j))] < REPEAT_MAX and (i in live or j in live)
            ]
            if cand:
                pick = cand[int(rng.integers(len(cand)))]
        if pick is None:
            tt = np.where(cnt >= 2, t, seed)
            need = [i for i in live if cnt[i] < K_MIN]
            best = None
            for i in range(n):
                for j in range(i + 1, n):
                    if i not in live and j not in live:
                        continue
                    if pair_n.get((i, j), 0) >= 1:
                        continue
                    if cnt[i] >= K_MIN and cnt[j] >= K_MIN and abs(tt[i] - tt[j]) < GAP_MIN:
                        continue
                    p = 1 / (1 + math.exp(-(tt[i] - tt[j])))
                    info = p * (1 - p)
                    if need and i not in need and j not in need:
                        info *= 0.3
                    info += 1e-3 * rng.random()
                    if best is None or info > best[0]:
                        best = (info, i, j)
            if best is None:
                break
            pick = best[1:]
        i, j = pick
        comps.append((i, j, owner(i, j)))
        k = (min(i, j), max(i, j))
        pair_n[k] = pair_n.get(k, 0) + 1
        cnt[i] += 1
        cnt[j] += 1
        t, _cov = L.fit_davidson(n, comps, nu)
        order = tuple(np.argsort(-t, kind='stable'))
        streak = streak + 1 if (order == last and min(cnt) >= K_MIN) else 0
        last = order
    return t, comps


def run_sort(n, owner, rng):
    comps = []

    def less(i, j):  # True when i goes first (sharper or cannot tell)
        o = owner(i, j)
        comps.append((i, j, o))
        return o >= 0.5

    def msort(a):
        if len(a) <= 1:
            return a
        m = len(a) // 2
        x, y = msort(a[:m]), msort(a[m:])
        out = []
        while x and y:
            out.append(x.pop(0) if less(x[0], y[0]) else y.pop(0))
        return out + x + y

    order = msort(list(rng.permutation(n)))
    score = np.zeros(n)
    for r, k in enumerate(order):
        score[k] = -r
    return score, comps


def run_rank(n, owner, seed, nu, eps, coverage='path', fit_eps=None, **kw):
    s = L.RankSampler(n, seed=seed, nu=nu, eps=eps if fit_eps is None else fit_eps, coverage=coverage, **kw)
    while (p := s.next_pair()) is not None:
        i, j = p
        s.answer(i, j, owner(i, j))
    t, _cov = s.fit()
    return t, s.comps


# ---------------------------------------------------------------------------------------------------------------------
def draw_truth(templates, n, spread, rng):
    tp = templates[int(rng.integers(len(templates)))]
    v = np.array(tp['t'])
    if n <= len(v):
        t = rng.choice(v, n, replace=False)
    else:
        t = rng.choice(v, n, replace=True) + rng.normal(0, 0.3, n)
    return spread * (t - t.mean())


def one(args):
    method, n, rep, spread, eps_owner, templates = args
    rng = np.random.default_rng([n, rep, int(spread * 10), int(eps_owner * 100)])
    truth = draw_truth(templates, n, spread, rng)
    mach = truth + rng.normal(0, 0.6 * (truth.std() + 1e-9), n)
    orng = np.random.default_rng(
        [n, rep, 99, int(spread * 10), int(eps_owner * 100), zlib.crc32(method.encode()) % 1000]
    )
    owner = Owner(truth, NU, eps_owner, orng)
    if method == 'gap6':
        score, comps = run_gap6(n, owner, mach, NU, EPS)
    elif method == 'classic':
        score, comps = run_classic(n, owner, mach, NU, EPS, np.random.default_rng([n, rep, 5]))
    elif method == 'sort':
        score, comps = run_sort(n, owner, np.random.default_rng([n, rep, 6]))
    elif method == 'rank' and os.environ.get('PR_SIM') == 'final':
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path')
    elif method == 'rank':
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', stop='either')
    elif method == 'rank-m':
        score, comps = run_rank(n, owner, rep, NU, EPS, 'match')
    elif method == 'rank-0':
        score, comps = run_rank(n, owner, rep, NU, EPS, 'none')
    elif method == 'rank-e':  # the fit assumes a 3 % lapse
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', fit_eps=0.03)
    elif method == 'rank-r':  # 5 % of the picks re-ask an asked pair (consistency checks)
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', repeat_share=0.05)
    elif method == 'rank-eq':  # budget equal to a sort's: n log2 n - n
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', cap_a=1.0, cap_b=-1.0)
    elif method == 'rank-nu1':  # the fit uses the runtime NU 1.0 while the owner has 0.6
        score, comps = run_rank(n, owner, rep, 1.0, EPS, 'path')
    elif method.startswith('evm'):  # stop by the expected visible errors, threshold in the name: evm0.5, evm1
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', stop='evm', evm_max=float(method[3:]), cap_b=1.0)
    elif method.startswith('both'):
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', stop='both', evm_max=float(method[4:]), cap_b=1.0)
    elif method == 'adj':  # the first draft: adjacent stop only, cap n log2 n + n
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', stop='adj', cap_b=1.0)
    elif method.startswith('cap'):  # adjacent stop with a smaller cap: cap<a> = a n log2 n + 0 n
        score, comps = run_rank(n, owner, rep, NU, EPS, 'path', cap_a=float(method[3:]), cap_b=0.0)
    else:
        raise ValueError(method)
    vg = visible_gap(NU)
    iu = np.triu_indices(n, 1)
    dt = (truth[:, None] - truth[None, :])[iu]
    ds = (score[:, None] - score[None, :])[iu]
    vis = np.abs(dt) >= vg
    vis_ok = float(np.mean(np.sign(ds[vis]) == np.sign(dt[vis]))) if vis.any() else float('nan')
    top = int(np.argmax(score))
    keeper = bool(truth.max() - truth[top] < vg)
    seen = np.zeros(n, bool)
    for i, j, _o in comps:
        seen[i] = seen[j] = True
    reask = len(comps) - len({(min(i, j), max(i, j)) for i, j, _o in comps})
    vis_err = int(np.sum(vis & (np.sign(ds) != np.sign(dt))))
    # labels for an agreement estimator: the pairs the Davidson fit of the answers decides (P >= 0.9), and their accuracy
    tf, cf, _r = L.fit_lapse(n, comps, NU, 0.0)
    P = L.p_order(tf, cf)[iu]
    dec = np.maximum(P, 1 - P) >= 0.9
    dec_acc = float(np.mean(np.sign(P[dec] - 0.5) == np.sign(dt[dec]))) if dec.any() else float('nan')
    return dict(
        dec_share=float(dec.mean()),
        dec_acc=dec_acc,
        vis_err=vis_err,
        method=method,
        n=n,
        spread=spread,
        eps=eps_owner,
        answers=len(comps),
        reask=reask,
        tau=L.kendall_tau_b(score, truth),
        vis_ok=vis_ok,
        n_vis=int(vis.sum()),
        keeper=keeper,
        unseen=int((~seen).sum()),
    )


def main_final(tpath, out, scale=1.0):
    templates = json.load(open(tpath))
    jobs = []
    for n in SIZES:
        reps = int(scale * (200 if n <= 12 else (80 if n <= 30 else 30)))
        for r in range(reps):
            jobs.append(('rank', n, r, 1.0, EPS, templates))
    for n in (8, 20):
        reps = int(scale * (150 if n <= 12 else 60))
        for sp, ep in ((0.5, 0.0), (2.0, 0.0), (1.0, 0.05)):
            for r in range(reps):
                jobs.append(('rank', n, r, sp, ep, templates))
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    json.dump(res, open(out, 'w'))
    summarise(res)


def main_variants(tpath, out, scale=1.0):
    templates = json.load(open(tpath))
    jobs = []
    for n in (5, 8, 12, 20, 30, 60):
        reps = int(scale * (200 if n <= 12 else (80 if n <= 30 else 30)))
        for m in ('rank', 'evm0.5', 'evm1', 'evm2', 'both1', 'cap0.75', 'sort'):
            for r in range(reps):
                jobs.append((m, n, r, 1.0, EPS, templates))
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    json.dump(res, open(out, 'w'))
    summarise(res)


def main(tpath, out, scale=1.0):
    templates = json.load(open(tpath))
    jobs = []
    methods = ('gap6', 'classic', 'sort', 'rank', 'rank-eq', 'adj', 'rank-0', 'rank-e', 'rank-r', 'rank-nu1')
    for n in SIZES:
        reps = int(scale * (200 if n <= 12 else (80 if n <= 30 else 30)))
        for m in methods:
            if m in ('classic',) and n > 30:
                continue
            if m in ('rank-0', 'rank-e', 'rank-r', 'rank-nu1', 'adj') and n > 30:
                continue
            for r in range(reps):
                jobs.append((m, n, r, 1.0, EPS, templates))
    # sensitivity: spread x0.5 and x2, owner lapse 5 %, at n = 8 and 20
    for n in (8, 20):
        reps = int(scale * (150 if n <= 12 else 60))
        for m in ('gap6', 'sort', 'rank', 'rank-e'):
            for sp, ep in ((0.5, 0.0), (2.0, 0.0), (1.0, 0.05)):
                for r in range(reps):
                    jobs.append((m, n, r, sp, ep, templates))
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    json.dump(res, open(out, 'w'))
    summarise(res)


def summarise(res):
    from collections import defaultdict

    g = defaultdict(list)
    for r in res:
        g[(r['spread'], r['eps'], r['n'], r['method'])].append(r)
    print('spread eps  n  method   bursts answers(mean, p90)  reask  tau   vis_ok keeper unseen vis_err dec dec_acc')
    for k in sorted(g):
        v = g[k]
        a = np.array([x['answers'] for x in v])
        print(
            f'{k[0]:4.1f} {k[1]:4.2f} {k[2]:3d} {k[3]:8s} {len(v):4d}  {a.mean():6.1f} {np.percentile(a, 90):6.0f}   '
            f'{np.mean([x["reask"] for x in v]):5.2f} {np.mean([x["tau"] for x in v]):5.3f} '
            f'{np.nanmean([x["vis_ok"] for x in v]):6.3f} {np.mean([x["keeper"] for x in v]):5.3f} '
            f'{np.mean([x["unseen"] for x in v]):5.2f} {np.mean([x["vis_err"] for x in v]):5.2f} '
            f'{np.mean([x["dec_share"] for x in v]):5.2f} {np.nanmean([x["dec_acc"] for x in v]):5.3f}'
        )


if __name__ == '__main__':
    fn = {'variants': main_variants, 'final': main_final}.get(os.environ.get('PR_SIM', ''), main)
    fn(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1.0)
