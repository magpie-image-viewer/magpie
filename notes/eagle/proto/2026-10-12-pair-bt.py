# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only.
"""Pairwise sharpness judgements -> a px scale: Bradley-Terry with ties, known-blur anchors, adaptive pairing, and a
simulation of how many judgements give a useful precision.

Items of one burst: the frames' registered crops of the same part (unknown blur) and ANCHORS: the crop of the burst's
sharpest frame (by the machine reading) blurred by known discs (Blur Scale px, noise re-added and equalised). Anchors sit
in the same comparison graph, so their known log2 D maps the Bradley-Terry strengths to px without any cross-content
comparison.

Model (Bradley-Terry, Davidson ties)
  P(i judged sharper than j) = e^{t_i} / (e^{t_i} + e^{t_j} + nu sqrt(e^{t_i} e^{t_j}))
  P(tie, 'can't tell')       = nu sqrt(e^{t_i} e^{t_j}) / (same denominator)
  t: strengths (higher = sharper), fixed by a weak Gaussian prior t ~ N(0, 3^2) (keeps separated items finite).
  Fit: Newton steps on the penalised log-likelihood (numpy, n < 100 items: a dense Hessian is fine).
Scale: t = c0 - c1 log2(D_eff) on the anchors (weighted least squares with the strengths' variances), then
  log2 D_eff(item) = (c0 - t_item) / c1, with a delta-method se.

Pairing (adaptive): each round picks the unjudged pair with the largest expected information p (1 - p) under the current
fit, with at most 2 judgements per pair, every item compared at least K_MIN times, about 20 % anchor pairs, and 5 %
repeats of earlier pairs (the user's own consistency check).

Self test: a simulated observer with a logistic psychometric function in log2 D_eff (75 % correct at a step of W log2
units, guessed W 0.35; ties when |p - 0.5| < 0.1), a 20-frame burst with true D_eff from 1.6 to 7 px, 6 anchors.
Prints the median |error| of log2 D_eff and the burst rank correlation against the number of judgements."""

import math

import numpy as np

PRIOR_SD = 3.0


def fit_bt(n, comps, nu=0.5, iters=50):
    """comps: list of (i, j, outcome) with outcome 1 (i sharper), 0 (j sharper), 0.5 (tie). -> t (n,), cov (n, n)"""
    t = np.zeros(n)
    for _ in range(iters):
        g = -t / PRIOR_SD**2
        H = -np.eye(n) / PRIOR_SD**2
        for i, j, o in comps:
            a, b = math.exp(t[i]), math.exp(t[j])
            s = nu * math.sqrt(a * b)
            den = a + b + s
            pi, pj, pt = a / den, b / den, s / den
            # d log den / d t_i = (a + s / 2) / den
            dli = (a + 0.5 * s) / den
            dlj = (b + 0.5 * s) / den
            if o == 1:
                gi, gj = 1 - dli, -dlj
            elif o == 0:
                gi, gj = -dli, 1 - dlj
            else:
                gi, gj = 0.5 - dli, 0.5 - dlj
            g[i] += gi
            g[j] += gj
            # Hessian of -log den (outcome-independent): -(Var of the 'score' under the model)
            ei, ej = pi + 0.5 * pt, pj + 0.5 * pt
            vii = pi + 0.25 * pt - ei**2
            vjj = pj + 0.25 * pt - ej**2
            vij = 0.25 * pt - ei * ej
            H[i, i] -= vii
            H[j, j] -= vjj
            H[i, j] -= vij
            H[j, i] -= vij
        step = np.linalg.solve(H, -g)
        t += step
        if np.max(np.abs(step)) < 1e-8:
            break
    cov = np.linalg.inv(-H)
    return t, cov


def anchor_scale(t, cov, anchors):
    """anchors: dict item -> log2 D_eff. Weighted fit t = c0 - c1 log2 D. -> (c0, c1)"""
    idx = list(anchors)
    x = np.array([anchors[i] for i in idx])
    y = t[idx]
    w = 1.0 / np.maximum(np.diag(cov)[idx], 1e-6)
    A = np.stack([np.ones_like(x), -x], 1)
    c = np.linalg.solve(A.T @ (A * w[:, None]), A.T @ (w * y))
    return float(c[0]), float(c[1])


def next_pair(n, t, counts, judged, pair_n, anchors, rng, k_min=4, anchor_share=0.2, repeat_share=0.05):
    """the next pair to show (i, j), adaptive"""
    if judged and rng.random() < repeat_share:
        return judged[rng.integers(len(judged))][:2]
    need = [i for i in range(n) if counts[i] < k_min and i not in anchors]
    cand = []
    for i in range(n):
        for j in range(i + 1, n):
            if (i in anchors) and (j in anchors):
                continue
            if pair_n.get((i, j), 0) >= 2:
                continue
            want_anchor = rng.random() < anchor_share
            if want_anchor and not ((i in anchors) or (j in anchors)):
                continue
            p = 1 / (1 + math.exp(-(t[i] - t[j])))
            info = p * (1 - p)
            if need and i not in need and j not in need:
                info *= 0.3
            cand.append((info + 1e-3 * rng.random(), i, j))
    cand.sort(reverse=True)
    _, i, j = cand[0]
    return (i, j) if rng.random() < 0.5 else (j, i)


def simulate(n_judgements, W=0.35, seed=0, n_frames=20, verbose=False):
    rng = np.random.default_rng(seed)
    true = np.log2(rng.uniform(1.6, 7.0, n_frames))
    anc_D = np.log2(np.array([1.5, 2.1, 3.0, 4.2, 6.0, 8.5]))  # D_eff of the anchor crops (frame floor 1.5 included)
    logD = np.concatenate([true, anc_D])
    n = len(logD)
    anchors = {n_frames + k: float(anc_D[k]) for k in range(len(anc_D))}
    beta = math.log(3) / W  # logistic slope per log2 unit: 75 % at a step of W
    comps, counts, t, pair_n = [], np.zeros(n, int), np.zeros(n), {}
    for k in range(n_judgements):
        i, j = next_pair(n, t, counts, comps, pair_n, anchors, rng)
        pair_n[(min(i, j), max(i, j))] = pair_n.get((min(i, j), max(i, j)), 0) + 1
        p = 1 / (1 + math.exp(-beta * (logD[j] - logD[i])))  # i sharper when its D is smaller
        if abs(p - 0.5) < 0.1 and rng.random() < 0.3:
            o = 0.5
        else:
            o = 1.0 if rng.random() < p else 0.0
        comps.append((i, j, o))
        counts[i] += 1
        counts[j] += 1
        if k % 5 == 4:
            t, _ = fit_bt(n, comps, iters=10)
    t, cov = fit_bt(n, comps)
    c0, c1 = anchor_scale(t, cov, anchors)
    est = (c0 - t[:n_frames]) / max(c1, 1e-6)
    err = np.abs(est - true)
    rho = np.corrcoef(np.argsort(np.argsort(est)), np.argsort(np.argsort(true)))[0, 1]
    # grade agreement against the Blur Scale at airy 1.5: limits sqrt(L^2 + 1.5^2)
    lim = np.log2(np.hypot([1.5, 3.0, 6.0], 1.5))
    g_true, g_est = np.searchsorted(lim, true), np.searchsorted(lim, est)
    return float(np.median(err)), float(rho), float(np.mean(g_true == g_est))


def self_test():
    print('BT + anchors, simulated observer (75 % at a step of W log2 units), 20 frames + 6 anchors, 8 runs each')
    for W in (0.25, 0.35, 0.5):
        for nj in (60, 120, 200, 300):
            r = np.array([simulate(nj, W, seed) for seed in range(8)])
            print(
                f'  W {W:.2f} judgements {nj:3d} ({nj / 20:4.1f} per frame): median |err log2 D| {np.median(r[:, 0]):.3f} '
                f'(x{2 ** np.median(r[:, 0]):.2f}), rank rho {np.median(r[:, 1]):.3f}, grade agreement {np.mean(r[:, 2]):.2f}',
                flush=True,
            )


if __name__ == '__main__':
    self_test()
