"""Batch 15 helpers (TS -2 vs TS +2 twig replication, old bird-sim.html, M JPEGs).

Loader, time-ordered takeoff table, twig-crossing extraction and the exact stratified
(conditional, common-odds-ratio) test used for the pre-declared primary test.

Definitions (primary, stated to the user before shooting):
  flight stills  t_ms >= 0 and bird_in == 1, sorted by t_ms
  crossing       maximal run of flight stills with occl > 0 (thr)
  on (strict)    af_mode == 'single' and af_overlap >= 0.25 and af_frozen != 1
  eligible       run does not start at the first flight still, the preceding flight still is 'on',
                 and a clear flight still follows the run (same rule as af_compare.twig_crossings)
  held           'on' at the first clear flight still after the run
  primary unit   first eligible crossing per takeoff; warm-up = first 4 flights of the session excluded
The af_compare variant ('loose') uses af_overlap >= 0.25 only, for both 'pre' and 'held'.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd, itertools, math

BASE = PATHS.REPO
SP = __import__('os').path.dirname(__import__('os').path.abspath(__file__))  # inputs / outputs next to the scripts
SSD = PATHS.DATA
TYPE = {1: 'slow', 2: 'medium', 3: 'fast', 4: 'looks-away', 5: 'fast+turn'}


def load(batch='batch15'):
    d = pd.read_csv(f'{BASE}/cr3/{batch}/bird_frames.csv', low_memory=False)
    d = d[d.status == 'ok'].copy()
    d['ts'] = pd.to_datetime(d.time.str[:22], format='%Y:%m:%d %H:%M:%S.%f')
    d['TS'] = d.setting.str.extract(r'TS (-?\d)')[0].astype(float)
    d['AD'] = d.setting.str.extract(r'AD (-?\d)')[0].astype(float)
    d['batch'] = batch
    d['af_frozen'] = d['af_frozen'].fillna(0)
    d['af_overlap'] = d['af_overlap'].fillna(0)
    d['occl'] = d['occl'].fillna(0)
    d['on_s'] = (d.af_mode == 'single') & (d.af_overlap >= 0.25) & (d.af_frozen != 1)
    d['on_l'] = d.af_overlap >= 0.25
    d['head'] = d.on_s & (d.af_box_rel < 0.8)  # head/eye-sized box on the bird (HEAD_BOX = 0.8)
    return d


def takeoff_table(d):
    """one row per takeoff, in capture-time order; flight = 1-based order in the session"""
    g = d.groupby('takeoff')
    t = pd.DataFrame(
        dict(
            TS=g.TS.first(),
            AD=g.AD.first(),
            scen=g.scen.first(),
            rep=g.rep.first(),
            nrep=g.rep.nunique(),
            nscen=g.scen.nunique(),
            n=g.size(),
            t0=g.ts.min(),
            t1=g.ts.max(),
            f0=g.file.min(),
            f1=g.file.max(),
            zh=g.z_head_mm.median(),
            dof=g.dof_mm.median(),
            turn=g.screen_turn.median(),
            asp=g.aspect.median(),
            speed=g.speed.max(),
            mirror=g.mirror.first(),
            fnum=g.fnum.first(),
            nocc=g.occl.apply(lambda x: int((x > 0).sum())),
            npre=g.t_ms.apply(lambda x: int((x < 0).sum())),
            tmax=g.t_ms.max(),
        )
    )
    t = t.sort_values('t0').reset_index()
    t['flight'] = np.arange(1, len(t) + 1)
    t['tmin'] = (t.t0 - t.t0.iloc[0]).dt.total_seconds() / 60
    # runs of consecutive flights at the same TS ("blocks" as actually shot)
    run = (t.TS != t.TS.shift()).cumsum()
    t['run'] = run
    t['runlen'] = t.groupby('run').flight.transform('size')
    t['type'] = t.scen.map(TYPE)
    return t


def flight(seq):
    s = seq[(seq.t_ms >= 0) & (seq.bird_in == 1)].sort_values('t_ms')
    return s


def crossings(seq, thr=0.0, on='on_s'):
    """all twig crossings of one takeoff (flight stills only), with eligibility and outcome"""
    s = flight(seq)
    occ = s.occl.values > thr
    onv = s[on].values
    t = s.t_ms.values
    out = []
    i, n = 0, len(s)
    k = 0
    while i < n:
        if not occ[i]:
            i += 1
            continue
        j = i
        while j < n and occ[j]:
            j += 1
        rec = dict(
            k=k,
            i=i,
            j=j,
            t_start=int(t[i]),
            t_last=int(t[j - 1]),
            t_clear=int(t[j]) if j < n else np.nan,
            n_occ=j - i,
            max_occl=float(s.occl.values[i:j].max()),
            mean_occl=float(s.occl.values[i:j].mean()),
            pre_on=bool(i > 0 and onv[i - 1]),
            has_clear=j < n,
            during_on=float(onv[i:j].mean()),
            held=bool(onv[j]) if j < n else np.nan,
            file_pre=s.file.values[i - 1] if i > 0 else None,
            file_clear=s.file.values[j] if j < n else None,
        )
        rec['eligible'] = rec['pre_on'] and rec['has_clear']
        out.append(rec)
        k += 1
        i = j
    return out


def first_eligible(seq, thr=0.0, on='on_s'):
    for c in crossings(seq, thr, on):
        if c['eligible']:
            return c
    return None


# ---------- exact stratified test (conditional on all margins, common odds ratio) ----------
def _hyper_pmf(a_range, n1, n0, m1):
    """P(A = a) for A = successes in group 1 given margins (n1, n0 group sizes, m1 total successes)"""
    N = n1 + n0
    den = math.comb(N, m1)
    return {a: math.comb(n1, a) * math.comb(n0, m1 - a) / den for a in a_range}


def exact_strat(tables):
    """tables: list of (x1, n1, x0, n0) per stratum. Returns S_obs, two-sided p (sum of P <= P_obs, as R's
    mantelhaen.test(exact=TRUE)), one-sided p (S >= obs, S <= obs), mid-p two-sided, and the null distribution."""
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
    """conditional MLE and exact CI of the common odds ratio (group 1 vs group 0) by inverting the one-sided tests"""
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

    def upper_tail(psi):  # P(S >= s_obs; psi)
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
    lo_ci = 0.0 if s_obs == smin else solve(upper_tail, alpha / 2)  # upper_tail increasing in psi
    hi_ci = math.inf if s_obs == smax else solve(lambda p: -lower_tail(p), -alpha / 2)
    # conditional MLE: E[S; psi] = s_obs
    if s_obs in (smin, smax):
        mle = 0.0 if s_obs == smin else math.inf
    else:
        mle = solve(lambda p: sum(s * q for s, q in dist(p).items()), s_obs)
    return mle, lo_ci, hi_ci


def mh_rd(tables):
    """Mantel-Haenszel risk difference (group 1 - group 0) with the Sato (1989) variance, 95% Wald CI"""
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


def strat_boot_rd(df, y='held', g='TS', g1=-2, strata='scen', B=20000, seed=15, weights='mh'):
    """bootstrap CI of the stratified RD: resample takeoffs within stratum x group; RD = MH-weighted mean of
    per-stratum differences"""
    rng = np.random.default_rng(seed)
    cells = {}
    for (s, gg), sub in df.groupby([strata, g]):
        cells[(s, gg == g1)] = sub[y].values.astype(float)
    ss = sorted({k[0] for k in cells})
    est = []
    for b in range(B + 1):
        num = den = 0.0
        for s in ss:
            a, c = cells.get((s, True)), cells.get((s, False))
            if a is None or c is None:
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
    """Holm-adjusted p-values, same order as input"""
    ps = np.asarray(ps, float)
    o = np.argsort(ps)
    m = len(ps)
    adj = np.empty(m)
    run = 0
    for r, i in enumerate(o):
        run = max(run, (m - r) * ps[i])
        adj[i] = min(1, run)
    return adj


def perm_strat(values, groups, strata, stat, B=20000, seed=15):
    """permutation p (two-sided, |stat|) shuffling group labels within strata"""
    rng = np.random.default_rng(seed)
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


def strat_diff(values, groups, strata, g1=-2):
    """MH-weighted (n1 n0 / N) mean of per-stratum differences, group g1 minus the rest"""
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
