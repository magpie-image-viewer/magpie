#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Low-ISO pair set: how many pairs resolve a 3-point arm difference?
"""Simulation check of the sizing in notes/eagle/2026-10-20-lowiso-pairset.md (section 2).

Observation model (all numbers from the owner's low-ISO field pairs V + R below ISO 1600, frozen-weight arm orders; see the
note): a frame pair of a burst is discordant for a candidate arm X with probability q_X (X orders it against the JPEG box J),
discordant for some candidate with probability q_any >= q_X. Only discordant pairs move the difference d = agree(X) - agree(J):
on a pair discordant for X exactly one of X and J agrees with the owner. The owner says cannot-tell with probability t_d on a
discordant pair, t_c on a concordant one. On X-discordant pairs of burst b, J is right with probability pi_b = sigmoid(logit(pi)
+ u_b), u_b ~ N(0, tau^2): bursts differ (the clustering a burst bootstrap must carry).

Population difference (all frame pairs of the set's items, decided ones): d = q_X (1 - t_d) (1 - 2 pi) / (1 - t), t the
overall tie share; for small t differences d ~= q_X (1 - 2 pi).

Design (the builder's select_field): per burst n_d = min(|D|, 8) pairs drawn from the discordant pairs D (any candidate),
n_r = max(2, ceil(n_d 3 / 7)) drawn at random from all pairs first; inclusion probabilities pi_pair known. Estimator: the
Horvitz-Thompson ratio  d_hat = sum_asked,decided w (a_X - a_J) / sum_asked,decided w,  w = 1 / pi_pair; burst bootstrap.

Derived (normal approximation, pi near 1/2): se(d_hat) ~= q_X sqrt(DE / n_X), n_X the decided X-discordant pairs asked, DE
the design effect of the burst clustering. A 95 % CI of half-width h needs n_X ~= (1.96 q_X / h)^2 DE; 80 % power against a
true |d| = 3 points needs n_X ~= ((1.96 + 0.84) q_X / 0.03)^2 DE. Unenriched (every pair at random), the same power needs
N ~= (2.8)^2 q_X DE / 0.03^2 decided pairs.

Run: python 2026-10-20-lp-sizing.py   (numpy only; prints the CI half-width and coverage for a few pool sizes)"""

import math

import numpy as np

Q_X = 0.056  # X-discordant share of all within-burst pairs (E_jx2; E 0.054, E_pj50 0.059)
Q_ANY = 0.075  # discordant for any candidate
T_D, T_C = 0.21, 0.13  # owner cannot-tell share on discordant / concordant pairs (5 of 24, 25 of 188)
TAU = 0.5  # sd of the burst effect on the logit of pi (assumption; gives a design effect of about 1.3-1.6)
CAP_DISC, RAND_SHARE, MIN_RAND = 8, 0.3, 1


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def burst_pairs(rng, k_mean):
    """registered frames of one burst (2..12, Poisson around k_mean) -> number of frame pairs"""
    k = int(np.clip(rng.poisson(k_mean), 2, 12))
    return k * (k - 1) // 2


def simulate(n_bursts, pi_j, k_mean, rng, draws=400):
    """one rated set: returns (true population d, d_hat, bootstrap 95 % CI, asked pairs, decided X-discordant asked)"""
    per = []
    num_pop, den_pop = 0.0, 0.0
    for _b in range(n_bursts):
        n = burst_pairs(rng, k_mean)
        u = rng.normal(0, TAU)
        pb = sigmoid(math.log(pi_j / (1 - pi_j)) + u)
        disc_any = rng.random(n) < Q_ANY
        disc_x = disc_any & (rng.random(n) < Q_X / Q_ANY)
        tie = np.where(disc_any, rng.random(n) < T_D, rng.random(n) < T_C)
        j_right = rng.random(n) < pb
        diff = np.where(disc_x, np.where(j_right, -1.0, 1.0), 0.0)  # a_X - a_J on the pair
        dec = ~tie
        num_pop += diff[dec].sum()
        den_pop += dec.sum()
        # the design: random first, then discordant (any candidate) not drawn yet
        D = np.flatnonzero(disc_any)
        n_d = min(len(D), CAP_DISC)
        n_r = min(n, max(MIN_RAND, math.ceil(n_d * RAND_SHARE / (1 - RAND_SHARE))))

        def draw(r):
            got = set(r.choice(n, size=n_r, replace=False).tolist())
            rest = [p for p in D if p not in got]
            if rest and n_d:
                got |= set(np.asarray(rest)[r.choice(len(rest), size=min(n_d, len(rest)), replace=False)].tolist())
            return got

        sel = draw(rng)
        hits = np.zeros(n)
        for _ in range(300):
            for p in draw(rng):
                hits[p] += 1
        pi_pair = np.maximum(hits / 300, 1e-3)
        idx = np.array(sorted(sel), int)
        m = dec[idx]
        per.append((diff[idx][m] / pi_pair[idx][m], 1.0 / pi_pair[idx][m], disc_x[idx][m].sum(), len(idx)))
    d_true = num_pop / den_pop

    def est(ix):
        num = sum(per[i][0].sum() for i in ix)
        den = sum(per[i][1].sum() for i in ix)
        return num / den if den > 0 else 0.0

    d_hat = est(range(n_bursts))
    bs = [est(rng.integers(0, n_bursts, n_bursts)) for _ in range(draws)]
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return d_true, d_hat, (lo, hi), sum(p[3] for p in per), sum(p[2] for p in per)


def main():
    rng = np.random.default_rng(20261020)
    print('derived: decided X-discordant pairs for 80 % power at |d| = 3 points (DE 1.5):')
    print(
        f'  enriched  n_X ~= {((2.8 * Q_X / 0.03) ** 2) * 1.5:.0f};  unenriched N ~= {(2.8**2) * Q_X * 1.5 / 0.03**2:.0f}'
    )
    for n_b, k_mean, lab in (
        (8, 4.0, 'local tranche (8 small bursts)'),
        (60, 4.0, '60 bursts'),
        (150, 4.0, '150 bursts'),
        (250, 3.7, 'offload pool, 250 bursts'),
    ):
        for pi_j in (0.5, 0.77):
            res = [simulate(n_b, pi_j, k_mean, rng) for _ in range(60)]
            hw = np.median([(r[2][1] - r[2][0]) / 2 for r in res]) * 100
            cover = np.mean([r[2][0] <= r[0] <= r[2][1] for r in res])
            excl0 = np.mean([r[2][1] < 0 for r in res])
            asked = np.median([r[3] for r in res])
            nx = np.median([r[4] for r in res])
            dtrue = np.mean([r[0] for r in res]) * 100
            print(
                f'{lab:32s} pi_J {pi_j:.2f}: true d {dtrue:+5.1f} pts, CI half-width {hw:4.1f} pts, coverage {cover:.2f}, '
                f'CI below 0 in {excl0:.2f}; asked {asked:.0f}, decided X-discordant {nx:.0f}'
            )


if __name__ == '__main__':
    main()
