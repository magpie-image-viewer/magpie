#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-19). Expected CI of the low-ISO pair set on its ACTUAL design (tranche 1 + 2).
"""The sizing simulation of 2026-10-20-lp-sizing.py, run on the real selection table instead of simulated bursts.

Input: the label-free selection table next to the set file (one row per frame pair of every item: asked, stratum, inclusion
probability pi, the frozen-weight discordance flags disc_<arm>). No owner answer is read: the answers are simulated.

Observation model (as the sizing note, section 2): the owner says cannot-tell with probability T_D on a pair discordant for
any candidate, T_C otherwise; on a pair discordant for arm X the JPEG box J is right with probability
pi_b = sigmoid(logit(PI_J) + u_b), u_b ~ N(0, TAU^2) per item (the burst clustering). On a concordant pair a_X - a_J = 0.

Estimator (pre-registered primary): Horvitz-Thompson ratio over the asked, decided field pairs,
d_hat = sum w (a_X - a_J) / sum w, w = 1 / pi; 95 % CI by item (burst) bootstrap. Reported per arm: the median CI half-width
(points) over REPS simulated answer sets, its coverage of the finite-population d of the same simulated answers, and the
Bonferroni 98.3 % half-width the replace rule uses.

Run: python 2026-10-19-lp-t2-ci.py SELECTION.csv [--tranche 2]   (numpy and csv only)
"""

import csv
import math
import sys

import numpy as np

T_D, T_C = 0.21, 0.13  # owner cannot-tell on discordant / concordant pairs (sizing note: 5 of 24, 25 of 188)
TAU = 0.5  # sd of the burst effect on the logit (assumption of the sizing note)
ARMS = ('E', 'E_jx2', 'E_pj50')
REPS, BOOT = 200, 400


def load(path, tranches):
    items = {}
    with open(path, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if str(r.get('tranche') or 1) not in tranches or r['item'].endswith('-sweep'):
                continue  # sweep items are analysed apart (not in the primary estimate)
            items.setdefault(r['item'], []).append(r)
    out = []
    for rows in items.values():
        disc = {a: np.array([int(r[f'disc_{a}']) for r in rows], bool) for a in ARMS}
        out.append(
            dict(
                asked=np.array([int(r['asked']) for r in rows], bool),
                pi=np.maximum(np.array([float(r['pi']) for r in rows]), 1e-3),
                any=np.any([disc[a] for a in ARMS], axis=0),
                disc=disc,
            )
        )
    return out


def one_rep(items, arm, pi_j, rng):
    """simulated answers -> (finite-population d over all pairs, per-item (num, den) of the HT ratio on the asked pairs)"""
    num_pop = den_pop = 0.0
    per = []
    lg = math.log(pi_j / (1 - pi_j))
    for it in items:
        n = len(it['pi'])
        pb = 1.0 / (1.0 + math.exp(-(lg + rng.normal(0, TAU))))
        tie = np.where(it['any'], rng.random(n) < T_D, rng.random(n) < T_C)
        diff = np.where(it['disc'][arm], np.where(rng.random(n) < pb, -1.0, 1.0), 0.0)
        dec = ~tie
        num_pop += diff[dec].sum()
        den_pop += dec.sum()
        m = it['asked'] & dec
        w = 1.0 / it['pi'][m]
        per.append(((w * diff[m]).sum(), w.sum()))
    return num_pop / max(den_pop, 1), np.array(per)


def ci(per, rng, q):
    k = len(per)
    bs = []
    for _ in range(BOOT):
        s = per[rng.integers(0, k, k)].sum(axis=0)
        bs.append(s[0] / s[1] if s[1] > 0 else 0.0)
    return np.percentile(bs, [q, 100 - q])


def main():
    path = sys.argv[1]
    tranches = {'1', '2'} if '--tranche' not in sys.argv else {sys.argv[sys.argv.index('--tranche') + 1]}
    items = load(path, tranches)
    n_ask = int(sum(it['asked'].sum() for it in items))
    print(f'{len(items)} field items, {n_ask} asked pairs, tranches {sorted(tranches)}')
    for arm in ARMS:
        nx = int(sum((it['asked'] & it['disc'][arm]).sum() for it in items))
        print(f'  {arm}: asked X-discordant pairs {nx} (about {nx * (1 - T_D):.0f} decided)')
    rng = np.random.default_rng(20261019)
    for arm in ARMS:
        for pi_j in (0.5, 0.77):
            hw, hw98, cov = [], [], []
            for _ in range(REPS):
                d_true, per = one_rep(items, arm, pi_j, rng)
                lo, hi = ci(per, rng, 2.5)
                lo98, hi98 = ci(per, rng, 100 * 0.05 / 3 / 2)
                hw.append((hi - lo) / 2)
                hw98.append((hi98 - lo98) / 2)
                cov.append(lo <= d_true <= hi)
            print(
                f'{arm:7s} pi_J {pi_j:.2f}: 95 % CI half-width {100 * np.median(hw):.2f} pts '
                f'(98.3 %: {100 * np.median(hw98):.2f}), coverage {np.mean(cov):.2f}'
            )


if __name__ == '__main__':
    main()
