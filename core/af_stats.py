# SPDX-License-Identifier: GPL-3.0-or-later
"""Statistics helpers shared by the settings-comparison tools (af_depth, af_stall,
af_twig, af_reversal).

Pure numpy / standard library; no scipy. Every resampling function takes an
explicit numpy Generator (``rng``) so that a caller controls the random stream.
The call order matters: the batch reports were produced with one generator per
script (seed 13 for batch 13, 14 for batch 14, 15 for batch 15), and the tools
consume it in the same order as the original scripts did, so their intervals
and permutation p-values reproduce the reports exactly.

Contents
  wilson, newcombe          binomial CI and the CI of a difference of two proportions
  fisher_exact              two-sided Fisher exact test on a 2x2 table
  exact_strat, exact_or_ci  exact conditional test / CI of a common odds ratio over strata
  mh_rd                     Mantel-Haenszel risk difference with the Sato variance
  strat_boot_rd             bootstrap CI of the MH-weighted stratified risk difference
  holm                      Holm-adjusted p-values
  bootm                     mean with a percentile bootstrap CI
  strat_diff, strat_perm    type-stratified difference of per-takeoff means (dict records):
                            unconditional bootstrap CI and within-stratum permutation p
  perm_strat, strat_diff_arr  the same idea on arrays, MH-weighted (batch 15 style)

Usage (library only):
  import sys; sys.path.insert(0, 'core'); import af_stats
"""

import math

import numpy as np


# ---------- proportions ----------
def wilson(k, n, z=1.96):
    """Wilson score interval for k successes out of n."""
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def newcombe(k1, n1, k2, n2):
    """Newcombe (hybrid Wilson) 95 % CI for p2 - p1."""
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    p1, p2 = k1 / n1, k2 / n2
    d = p2 - p1
    return d - math.sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2), d + math.sqrt((u2 - p2) ** 2 + (p1 - l1) ** 2)


def fisher_exact(table):
    """Two-sided Fisher exact test on [[a, b], [c, d]]; returns (None, p) like the
    validator's helper (the first slot is where scipy returns the odds ratio)."""
    (a, b), (c, d) = table
    n = a + b + c + d
    r1 = a + b
    c1 = a + c

    def P(x):
        return math.comb(c1, x) * math.comb(n - c1, r1 - x) / math.comb(n, r1)

    p0 = P(a)
    return None, sum(P(x) for x in range(max(0, r1 - (n - c1)), min(r1, c1) + 1) if P(x) <= p0 * (1 + 1e-9))


# ---------- exact stratified test (conditional on all margins, common odds ratio) ----------
def _hyper_pmf(a_range, n1, n0, m1):
    N = n1 + n0
    den = math.comb(N, m1)
    return {a: math.comb(n1, a) * math.comb(n0, m1 - a) / den for a in a_range}


def exact_strat(tables):
    """tables: list of (x1, n1, x0, n0) per stratum (successes / size in group 1
    and group 0). Returns a dict with S (observed successes in group 1), p_two
    (sum of P <= P_obs, as R's mantelhaen.test(exact=TRUE)), p_ge, p_le, the
    mid-p two-sided value, the null distribution and its mean ES."""
    dist = {0: 1.0}
    s_obs = 0
    for x1, n1, x0, n0 in tables:
        m1 = x1 + x0
        lo, hi = max(0, m1 - n0), min(n1, m1)
        pmf = _hyper_pmf(range(lo, hi + 1), n1, n0, m1)
        nd = {}
        for s, p in dist.items():
            for a, q in pmf.items():
                nd[s + a] = nd.get(s + a, 0) + p * q
        dist = nd
        s_obs += x1
    p_obs = dist[s_obs]
    two = sum(p for p in dist.values() if p <= p_obs * (1 + 1e-7))
    ge = sum(p for s, p in dist.items() if s >= s_obs)
    le = sum(p for s, p in dist.items() if s <= s_obs)
    mid_two = min(1.0, 2 * min(ge - 0.5 * p_obs, le - 0.5 * p_obs))
    return dict(
        S=s_obs,
        p_two=min(1.0, two),
        p_ge=ge,
        p_le=le,
        p_mid_two=mid_two,
        dist=dist,
        ES=sum(s * p for s, p in dist.items()),
    )


def exact_or_ci(tables, alpha=0.05):
    """Conditional MLE and exact CI of the common odds ratio (group 1 vs group 0),
    by inverting the one-sided exact tests."""
    supports = []
    for x1, n1, x0, n0 in tables:
        m1 = x1 + x0
        lo, hi = max(0, m1 - n0), min(n1, m1)
        supports.append((lo, hi, {a: math.comb(n1, a) * math.comb(n0, m1 - a) for a in range(lo, hi + 1)}))
    s_obs = sum(t[0] for t in tables)

    def dist(psi):
        dd = {0: 1.0}
        for lo, hi, w in supports:
            nd = {}
            z = sum(c * psi**a for a, c in w.items())
            for s, p in dd.items():
                for a, c in w.items():
                    nd[s + a] = nd.get(s + a, 0) + p * c * psi**a / z
            dd = nd
        return dd

    def upper_tail(psi):
        return sum(p for s, p in dist(psi).items() if s >= s_obs)

    def lower_tail(psi):
        return sum(p for s, p in dist(psi).items() if s <= s_obs)

    def solve(fn, target, lo=1e-4, hi=1e4):
        a, b = math.log(lo), math.log(hi)
        for _ in range(100):
            m = (a + b) / 2
            if (fn(math.exp(m)) - target) > 0:
                b = m
            else:
                a = m
        return math.exp((a + b) / 2)

    smin = sum(t[0] for t in supports)
    smax = sum(t[1] for t in supports)
    lo_ci = 0.0 if s_obs == smin else solve(upper_tail, alpha / 2)
    hi_ci = math.inf if s_obs == smax else solve(lambda p: -lower_tail(p), -alpha / 2)
    if s_obs in (smin, smax):
        mle = 0.0 if s_obs == smin else math.inf
    else:
        mle = solve(lambda p: sum(s * q for s, q in dist(p).items()), s_obs)
    return mle, lo_ci, hi_ci


def mh_rd(tables):
    """Mantel-Haenszel risk difference (group 1 - group 0) with the Sato (1989)
    variance; returns (rd, lo, hi) with a 95 % Wald CI."""
    num = den = 0.0
    P = Q = 0.0
    for x1, n1, x0, n0 in tables:
        N = n1 + n0
        if n1 == 0 or n0 == 0:
            continue
        w = n1 * n0 / N
        num += (x1 * n0 - x0 * n1) / N
        den += w
        P += (n1**2 * x0 - n0**2 * x1 + n1 * n0 * (n0 - n1) / 2) / N**2
        Q += (x1 * (n0 - x0) + x0 * (n1 - x1)) / (2 * N)
    rd = num / den
    var = (rd * P + Q) / den**2
    se = math.sqrt(max(var, 0))
    return rd, rd - 1.96 * se, rd + 1.96 * se


def strat_boot_rd(cells, rng, B=20000):
    """Bootstrap CI of the stratified risk difference. cells: {stratum: (y1, y0)}
    with 0/1 arrays for group 1 and group 0. Takeoffs are resampled within
    stratum x group; the estimate is the MH-weighted (n1 n0 / N) mean of the
    per-stratum differences. Returns (estimate, lo, hi)."""
    ss = sorted(cells)
    est = []
    for b in range(B + 1):
        num = den = 0.0
        for s in ss:
            a, c = cells[s]
            if a is None or c is None or not len(a) or not len(c):
                continue
            if b:
                a = rng.choice(a, len(a))
                c = rng.choice(c, len(c))
            w = len(a) * len(c) / (len(a) + len(c))
            num += w * (a.mean() - c.mean())
            den += w
        est.append(num / den)
    est = np.array(est)
    return est[0], np.percentile(est[1:], 2.5), np.percentile(est[1:], 97.5)


def holm(ps):
    """Holm-adjusted p-values, in the input order."""
    ps = np.asarray(ps, float)
    o = np.argsort(ps)
    m = len(ps)
    adj = np.empty(m)
    run = 0
    for r, i in enumerate(o):
        run = max(run, (m - r) * ps[i])
        adj[i] = min(1, run)
    return adj


# ---------- per-takeoff means ----------
def bootm(v, rng, n=4000):
    """Mean of the finite values of v with a percentile bootstrap 95 % CI."""
    v = np.array(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return (np.nan,) * 3
    m = rng.choice(v, (n, len(v))).mean(1)
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def strat_diff(A, B, key, strata, rng, n=4000):
    """Stratified difference of means B - A over lists of per-takeoff dicts.

    Weights = combined stratum size (only strata with both arms count). The CI
    is an unconditional bootstrap: takeoffs are resampled within each arm, not
    within strata, so stratum sizes vary as in a fresh experiment (the
    within-stratum bootstrap gave too-narrow CIs with 2-7 takeoffs per stratum).
    Returns (estimate, lo, hi, n_a, n_b)."""
    ss = sorted({strata(d) for d in A + B})

    def est(Ad, Bd):
        num = 0
        w = 0
        for s in ss:
            a = [d[key] for d in Ad[s] if np.isfinite(d.get(key, np.nan))]
            b = [d[key] for d in Bd[s] if np.isfinite(d.get(key, np.nan))]
            if a and b:
                ww = len(a) + len(b)
                num += ww * (np.mean(b) - np.mean(a))
                w += ww
        return num / w if w else np.nan

    Ad = {s: [d for d in A if strata(d) == s] for s in ss}
    Bd = {s: [d for d in B if strata(d) == s] for s in ss}
    e0 = est(Ad, Bd)
    bs = []
    for _ in range(n):
        Ar = [A[i] for i in rng.integers(0, len(A), len(A))]
        Br = [B[i] for i in rng.integers(0, len(B), len(B))]
        bs.append(
            est({s: [d for d in Ar if strata(d) == s] for s in ss}, {s: [d for d in Br if strata(d) == s] for s in ss})
        )
    bs = np.array(bs)
    bs = bs[np.isfinite(bs)]
    na = sum(np.isfinite(d.get(key, np.nan)) for d in A)
    nb = sum(np.isfinite(d.get(key, np.nan)) for d in B)
    return e0, np.percentile(bs, 2.5), np.percentile(bs, 97.5), na, nb


def strat_perm(A, B, key, strata, rng, n=4000):
    """Two-sided permutation p for the stratified mean difference (labels
    shuffled within strata); (count + 1) / (n + 1)."""
    D = [(strata(d), d[key], 1) for d in A if np.isfinite(d.get(key, np.nan))] + [
        (strata(d), d[key], 0) for d in B if np.isfinite(d.get(key, np.nan))
    ]
    ss = sorted({s for s, _, _ in D})
    groups = {s: (np.array([v for s2, v, _ in D if s2 == s]), np.array([l for s2, _, l in D if s2 == s])) for s in ss}

    def stat(lab):
        num = 0
        w = 0
        for s in ss:
            v, _ = groups[s]
            l = lab[s]
            if l.sum() and (1 - l).sum():
                num += len(v) * (v[l == 0].mean() - v[l == 1].mean())
                w += len(v)
        return num / w if w else np.nan

    obs = stat({s: groups[s][1] for s in ss})
    cnt = 0
    for _ in range(n):
        lab = {s: rng.permutation(groups[s][1]) for s in ss}
        if abs(stat(lab)) >= abs(obs) - 1e-12:
            cnt += 1
    return (cnt + 1) / (n + 1)


def strat_diff_arr(values, groups, strata, g1):
    """MH-weighted (n1 n0 / N) mean of per-stratum differences, group g1 minus the rest."""
    num = den = 0.0
    for s in np.unique(strata):
        m = strata == s
        a = values[m & (groups == g1)]
        c = values[m & (groups != g1)]
        a = a[~np.isnan(a)]
        c = c[~np.isnan(c)]
        if len(a) and len(c):
            w = len(a) * len(c) / (len(a) + len(c))
            num += w * (a.mean() - c.mean())
            den += w
    return num / den if den else np.nan


def perm_strat(values, groups, strata, stat, rng, B=20000):
    """Permutation p (two-sided, |stat|), group labels shuffled within strata.
    Returns (observed statistic, p)."""
    values, groups, strata = map(np.asarray, (values, groups, strata))
    obs = stat(values, groups, strata)
    idx = [np.where(strata == s)[0] for s in np.unique(strata)]
    cnt = 0
    for _ in range(B):
        gp = groups.copy()
        for ix in idx:
            gp[ix] = rng.permutation(groups[ix])
        if abs(stat(values, gp, strata)) >= abs(obs) - 1e-12:
            cnt += 1
    return obs, (cnt + 1) / (B + 1)
