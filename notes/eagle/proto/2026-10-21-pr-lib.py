#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Pair ranking of whole bursts: model, fit, information gain, samplers.
"""Reference implementation for notes/eagle/2026-10-21-pair-ranking-design.md.

Observation model (one burst, frames 0..n-1)
  Every frame k has a latent strength t_k (log-odds units; larger = sharper). The owner is shown frames i and j and answers
  "i sharper" (outcome 1), "j sharper" (0) or "cannot tell" (0.5). With d = t_i - t_j:
      Davidson (1970) with ties:  P(i) = 1 / (1 + e^-d + nu e^-d/2),  P(j) = P(i; -d),  P(tie) = nu / (e^d/2 + e^-d/2 + nu)
  plus a lapse: with probability eps the owner clicks a side at random (half i, half j, never "cannot tell"), whatever d is.
      p(y | d) = (1 - eps) Davidson(y | d) + eps q(y),  q = (1/2, 0, 1/2) over (i, tie, j)
  nu sets how often close frames get "cannot tell" (P(tie | d = 0) = nu / (2 + nu)); eps is the rate of answers that no
  strength difference explains (the owner's slips, misclicks).

Posterior (Laplace)
  Prior t ~ N(0, PRIOR_SD^2 I). The MAP is found by Newton steps on the penalised log-likelihood; with a lapse the likelihood is
  not log-concave, so it is maximised by EM: E-step responsibility r_k that answer k came from the Davidson part, M-step a
  weighted Davidson fit (log-concave, exact Hessian as field/pairs.py fit_bt). The covariance is the inverse of the negative
  Hessian of the weighted Davidson part at the MAP (Laplace).

Expected information gain of asking (i, j) (Hybrid-MST eq. 4-7, Li et al. 2018, extended to three outcomes and the lapse)
  Under the posterior d ~ N(m, s^2), m = mu_i - mu_j, s^2 = S_ii + S_jj - 2 S_ij. The outcome depends on t only through d, so
      EIG(i, j) = I(y; t) = I(y; d) = H( E_d p(y|d) ) - E_d H( p(y|d) )      (nats)
  evaluated with Gauss-Hermite quadrature (probabilists' nodes) in d. EIG is large when m is small (close frames) or s is
  large (frames the answers barely touch), and goes to 0 when |m| >> s (the answer is implied).

Units: strengths in log-odds (natural log) of the Davidson model; EIG in nats.
"""

import math

import numpy as np

PRIOR_SD = 5.0  # prior sd of a strength, log-odds (as field/pairs.py PRIOR_SD)
NU = 1.0  # Davidson tie parameter (field/pairs.py NU; refitted in 2026-10-21-pr-consistency.py)
EPS = 0.0  # lapse rate (refitted in 2026-10-21-pr-consistency.py)
GH_X, GH_W = np.polynomial.hermite_e.hermegauss(24)  # nodes and weights for E over N(0, 1): sum(w f(x)) / sqrt(2 pi)
GH_W = GH_W / math.sqrt(2 * math.pi)


# ----------------------------------------------------------------------------------------------------------------------
# outcome model
# ----------------------------------------------------------------------------------------------------------------------
def davidson(d, nu=NU):
    """P(i sharper), P(cannot tell), P(j sharper) for strength difference d = t_i - t_j (array or float) -> 3 arrays"""
    d = np.asarray(d, float)
    e = np.exp(-np.abs(d) / 2)  # stable for large |d|: divide numerator and denominator by e^{|d|/2}
    big = 1.0 / (1.0 + e * e + nu * e)  # P(the frame with the larger strength wins)
    small = e * e * big  # P(the other one wins)
    tie = nu * e * big
    pi = np.where(d >= 0, big, small)
    pj = np.where(d >= 0, small, big)
    return pi, tie, pj


def outcome_probs(d, nu=NU, eps=EPS):
    """p(y | d) with the lapse, columns (i, tie, j) -> array (..., 3)"""
    pi, pt, pj = davidson(d, nu)
    return np.stack([(1 - eps) * pi + eps / 2, (1 - eps) * pt, (1 - eps) * pj + eps / 2], -1)


def outcome_index(o):
    """outcome 1 / 0.5 / 0 -> column 0 / 1 / 2"""
    return 0 if o == 1 else (1 if o == 0.5 else 2)


# ----------------------------------------------------------------------------------------------------------------------
# fit
# ----------------------------------------------------------------------------------------------------------------------
def fit_davidson(n, comps, nu=NU, weights=None, prior_sd=PRIOR_SD, iters=60, t0=None):
    """weighted Davidson MAP. comps: list of (i, j, outcome). weights: per comparison (default 1). Newton steps with the
    exact Hessian, vectorised (the same maths as field/pairs.py fit_bt, which has weight 1 everywhere).
    Returns (t, cov), cov the inverse of the negative Hessian at the MAP"""
    t = np.zeros(n) if t0 is None else np.array(t0, float)
    if not comps:
        return t, np.eye(n) * prior_sd**2
    I = np.array([c[0] for c in comps])
    J = np.array([c[1] for c in comps])
    O = np.array([c[2] for c in comps], float)
    w = np.ones(len(comps)) if weights is None else np.asarray(weights, float)
    # the sufficient statistic of the Davidson model per comparison: the score of i is 1, 1/2 or 0 (a tie is half a win)
    for _ in range(iters):
        d = t[I] - t[J]
        pi, pt, pj = davidson(d, nu)
        ei = pi + 0.5 * pt  # expected score of i
        var = pi + 0.25 * pt - ei**2  # variance of the score: the Fisher information of d
        gd = w * (O - ei)  # d loglik / d d
        g = -t / prior_sd**2
        np.add.at(g, I, gd)
        np.add.at(g, J, -gd)
        H = -np.eye(n) / prior_sd**2
        hv = w * var
        np.add.at(H, (I, I), -hv)
        np.add.at(H, (J, J), -hv)
        np.add.at(H, (I, J), hv)
        np.add.at(H, (J, I), hv)
        step = np.linalg.solve(H, -g)
        # damp very long steps (separable data early on): the prior keeps the optimum finite, the damping keeps Newton stable
        mx = np.max(np.abs(step))
        if mx > 3.0:
            step *= 3.0 / mx
        t = t + step
        if mx < 1e-7:
            break
    return t, np.linalg.inv(-H)


def fit_lapse(n, comps, nu=NU, eps=EPS, prior_sd=PRIOR_SD, em_iters=30):
    """MAP of the strengths under Davidson + lapse, by EM. Returns (t, cov, r): r the per-comparison responsibility of the
    Davidson part (1 = fully explained by the strengths; near 0 = treated as a slip)"""
    if eps <= 0 or not comps:
        t, cov = fit_davidson(n, comps, nu, prior_sd=prior_sd)
        return t, cov, np.ones(len(comps))
    t, cov = fit_davidson(n, comps, nu, prior_sd=prior_sd)
    I = np.array([c[0] for c in comps])
    J = np.array([c[1] for c in comps])
    col = np.array([outcome_index(c[2]) for c in comps])
    q = np.array([0.5, 0.0, 0.5])[col]
    r = np.ones(len(comps))
    for _ in range(em_iters):
        pD = outcome_probs(t[I] - t[J], nu, 0.0)[np.arange(len(comps)), col]
        r_new = (1 - eps) * pD / ((1 - eps) * pD + eps * q)
        t, cov = fit_davidson(n, comps, nu, weights=r_new, prior_sd=prior_sd, t0=t)
        if np.max(np.abs(r_new - r)) < 1e-6:
            r = r_new
            break
        r = r_new
    return t, cov, r


def loglik(t, comps, nu=NU, eps=EPS):
    """log-likelihood of the answers under strengths t (no prior)"""
    if not comps:
        return 0.0
    I = np.array([c[0] for c in comps])
    J = np.array([c[1] for c in comps])
    col = np.array([outcome_index(c[2]) for c in comps])
    p = outcome_probs(t[I] - t[J], nu, eps)[np.arange(len(comps)), col]
    return float(np.sum(np.log(np.maximum(p, 1e-300))))


# ----------------------------------------------------------------------------------------------------------------------
# posterior summaries
# ----------------------------------------------------------------------------------------------------------------------
def pair_moments(t, cov):
    """mean and sd of d_ij = t_i - t_j for all pairs -> (M, S) arrays (n, n)"""
    M = t[:, None] - t[None, :]
    dv = np.diag(cov)
    V = dv[:, None] + dv[None, :] - 2 * cov
    return M, np.sqrt(np.maximum(V, 1e-12))


def norm_cdf(x):
    x = np.asarray(x, float)
    return 0.5 * (1 + np.vectorize(math.erf)(x / math.sqrt(2)))


def p_order(t, cov):
    """P(t_i > t_j) under the Laplace posterior, all pairs -> array (n, n)"""
    M, S = pair_moments(t, cov)
    return norm_cdf(M / S)


def visible_gap(nu=NU, p=0.8):
    """the strength gap at which the owner picks the sharper frame with probability p (Davidson, no lapse): pairs closer
    than this are ones the owner mostly cannot see or gets wrong"""
    lo, hi = 0.0, 30.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if float(davidson(mid, nu)[0]) < p:
            lo = mid
        else:
            hi = mid
    return hi


def expected_visible_errors(t, cov, vg):
    """expected number of frame pairs whose true gap is at least vg (visible to the owner) and that the current order (the
    posterior means) puts the wrong way round: sum over pairs of P(d <= -vg) for m > 0 (P(d >= vg) for m < 0)"""
    M, S = pair_moments(t, cov)
    iu = np.triu_indices(len(t), 1)
    m, s = np.abs(M[iu]), S[iu]
    return float(np.sum(norm_cdf((-vg - m) / s)))


def eig_pairs(t, cov, nu=NU, eps=EPS):
    """expected information gain I(y; d_ij) of every pair, nats -> array (n, n), symmetric, 0 on the diagonal"""
    M, S = pair_moments(t, cov)
    d = M[..., None] + S[..., None] * GH_X  # (n, n, Q) quadrature points of d
    P = outcome_probs(d, nu, eps)  # (n, n, Q, 3)
    Pbar = np.einsum('ijqk,q->ijk', P, GH_W)  # marginal outcome probabilities
    H_marg = -np.sum(Pbar * np.log(np.maximum(Pbar, 1e-300)), -1)
    H_cond = -np.einsum('ijq,q->ij', np.sum(P * np.log(np.maximum(P, 1e-300)), -1), GH_W)
    E = np.maximum(H_marg - H_cond, 0.0)
    np.fill_diagonal(E, 0.0)
    return E


def kendall_tau_b(x, y):
    """Kendall tau-b of two score vectors (ties allowed in either) -> float"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    iu = np.triu_indices(len(x), 1)
    sx = np.sign(x[:, None] - x[None, :])[iu]
    sy = np.sign(y[:, None] - y[None, :])[iu]
    num = np.sum(sx * sy)
    den = math.sqrt(np.sum(sx != 0) * np.sum(sy != 0))
    return float(num / den) if den > 0 else 0.0


# ----------------------------------------------------------------------------------------------------------------------
# the proposed sampler: coverage path, then the largest information gain, no re-asks, stop on a settled order
# ----------------------------------------------------------------------------------------------------------------------
P_IMPLY = 0.95  # a pair whose order the posterior gives with at least this probability is never asked (implied)
P_RESOLVED = 0.90  # an adjacent pair of the current order is resolved at this posterior probability
EVM_MAX = 0.5  # the order is settled when the expected number of visible pairs in the wrong order is below this
EIG_MIN = 0.02  # nats: no pair left worth an answer below this (about 3 % of the 0.69 nats of a fair coin)
CAP_A, CAP_B = (
    1.0,
    0.0,
)  # budget per burst: CAP_A * n * log2(n) + CAP_B * n answers at most (never below the coverage + 1)


class RankSampler:
    """one burst ranked by the owner. Frames 0..n-1. Call next_pair() for the pair to show, answer(i, j, o) with the owner's
    answer (o = 1 i sharper, 0 j sharper, 0.5 cannot tell). next_pair() returns None when the burst is done. order() is the
    inferred order, sharpest first, with the posterior probability of each adjacent step.

    Phase 1 (coverage): a random spanning path over the frames (a seeded shuffle, frame k against frame k+1 of the shuffle):
    n - 1 answers, every frame in at least one pair and the comparison graph connected. The shuffle is random, never a model
    order, so no score pre-orders the burst.
    Phase 2 (information): the pair with the largest EIG among the pairs never asked and not implied (P_IMPLY). With
    repeat_share > 0 a share of the picks re-asks the asked pair of the largest EIG once (a consistency check).
    Stop (stop='adj', the chosen rule): every adjacent pair of the current order is resolved (P_RESOLVED) or was answered
    directly; or no pair has EIG_MIN; or the budget (n log2 n) is spent. Variants tested in the simulation: 'evm' (the expected
    number of visible pairs in the wrong order below EVM_MAX), 'either' (adj or evm: stops too early on 3-5 frames), 'both'."""

    def __init__(
        self,
        n,
        seed=0,
        nu=NU,
        eps=EPS,
        cap_a=CAP_A,
        cap_b=CAP_B,
        coverage='path',
        p_imply=P_IMPLY,
        p_res=P_RESOLVED,
        eig_min=EIG_MIN,
        stop='adj',
        evm_max=EVM_MAX,
        repeat_share=0.0,
    ):
        self.n = n
        self.nu, self.eps = nu, eps
        self.p_imply, self.p_res, self.eig_min = p_imply, p_res, eig_min
        self.stop, self.evm_max, self.vg = stop, evm_max, visible_gap(nu)
        self.repeat_share = repeat_share
        self.rng = np.random.default_rng(seed)
        perm = self.rng.permutation(n)
        if coverage == 'path':
            self.cover = [(int(perm[k]), int(perm[k + 1])) for k in range(n - 1)]
        elif coverage == 'match':  # a random matching: n/2 pairs, every frame once (one leftover joins the last pair)
            self.cover = [(int(perm[k]), int(perm[k + 1])) for k in range(0, n - 1, 2)]
            if n % 2:
                self.cover.append((int(perm[-2]), int(perm[-1])))
        else:
            self.cover = []
        self.cap = max(len(self.cover) + 1, int(math.ceil(cap_a * n * math.log2(max(n, 2)) + cap_b * n)))
        self.comps = []
        self.n_asked = {}
        self._fit = None

    # -- state ---------------------------------------------------------------------------------------------------------
    @property
    def asked(self):
        return self.n_asked

    def answer(self, i, j, o):
        self.comps.append((i, j, o))
        k = (min(i, j), max(i, j))
        self.n_asked[k] = self.n_asked.get(k, 0) + 1
        self._fit = None

    def fit(self):
        if self._fit is None:
            t, cov, _r = fit_lapse(self.n, self.comps, self.nu, self.eps)
            self._fit = (t, cov)
        return self._fit

    def order(self):
        """frames sharpest first, and for each adjacent step the posterior P(upper sharper than lower)"""
        t, cov = self.fit()
        o = list(np.argsort(-t, kind='stable'))
        P = p_order(t, cov)
        return o, [float(P[o[k], o[k + 1]]) for k in range(len(o) - 1)]

    # -- choice --------------------------------------------------------------------------------------------------------
    def candidates(self):
        """EIG of every pair still allowed (never asked, not implied) -> list of (eig, i, j)"""
        t, cov = self.fit()
        E = eig_pairs(t, cov, self.nu, self.eps)
        P = p_order(t, cov)
        out = []
        for i in range(self.n):
            for j in range(i + 1, self.n):
                if (i, j) in self.n_asked:
                    continue
                if max(P[i, j], P[j, i]) >= self.p_imply:
                    continue
                out.append((float(E[i, j]), i, j))
        return out

    def repeat_candidates(self):
        """EIG of the pairs asked exactly once (a repeat is allowed once) -> list of (eig, i, j)"""
        t, cov = self.fit()
        E = eig_pairs(t, cov, self.nu, self.eps)
        return [(float(E[i, j]), i, j) for (i, j), c in self.n_asked.items() if c == 1]

    def adjacent_open(self):
        """adjacent pairs of the current order that are neither resolved nor answered directly"""
        o, p = self.order()
        return [
            (o[k], o[k + 1])
            for k in range(len(p))
            if p[k] < self.p_res and (min(o[k], o[k + 1]), max(o[k], o[k + 1])) not in self.n_asked
        ]

    def evm(self):
        """the expected number of visible pairs (true gap >= the visible gap) the current order has the wrong way round"""
        t, cov = self.fit()
        return expected_visible_errors(t, cov, self.vg)

    def settled(self):
        adj = not self.adjacent_open()
        if self.stop == 'adj':
            return adj
        evm = self.evm() < self.evm_max
        if self.stop == 'evm':
            return evm
        if self.stop == 'both':
            return adj and evm
        return adj or evm

    def done(self):
        if len(self.comps) < len(self.cover):
            return False
        if len(self.comps) >= self.cap or self.settled():
            return True
        c = self.candidates()
        return not c or max(c)[0] < self.eig_min

    def next_pair(self):
        """(i, j) to show, or None when the burst is done"""
        k = len(self.comps)
        if k < len(self.cover):
            return self.cover[k]
        if self.done():
            return None
        if self.repeat_share > 0 and self.rng.random() < self.repeat_share:
            r = self.repeat_candidates()
            if r:
                _e, i, j = max(r)
                return i, j
        _e, i, j = max(self.candidates())
        return i, j


if __name__ == '__main__':
    # tiny self-test: a 10-frame burst with known strengths, an owner who answers by the model; the sampler recovers the order
    rng = np.random.default_rng(1)
    truth = np.sort(rng.normal(0, 2.0, 10))[::-1]
    s = RankSampler(10, seed=3, nu=1.0, eps=0.05)
    while (p := s.next_pair()) is not None:
        i, j = p
        y = rng.choice(3, p=outcome_probs(truth[i] - truth[j], 1.0, 0.05))
        s.answer(i, j, (1.0, 0.5, 0.0)[y])
    t, _ = s.fit()
    print('answers', len(s.comps), 'tau-b', round(kendall_tau_b(t, truth), 3), 'order', s.order()[0])
    # check: EIG by quadrature against a Monte Carlo estimate for one pair (m 0.5, s 1.2)
    m, sd = 0.5, 1.2
    dd = rng.normal(m, sd, 400000)
    P = outcome_probs(dd, 1.0, 0.05)
    pb = P.mean(0)
    mc = -np.sum(pb * np.log(pb)) + np.mean(np.sum(P * np.log(P), -1))
    tt = np.array([m, 0.0])
    cv = np.array([[sd**2, 0.0], [0.0, 1e-12]])
    print('EIG quadrature', round(float(eig_pairs(tt, cv, 1.0, 0.05)[0, 1]), 5), 'Monte Carlo', round(float(mc), 5))
