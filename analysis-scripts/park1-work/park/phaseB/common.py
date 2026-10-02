"""Phase B (FIELD-PARK1-ANALYSIS.md §8): shared loader and statistics for the TS primary, unblinded.

Reads only (never writes) park_blind/ (stage-1 + stage-2 ratings, manifests) and the analyst keys in park/.
Definitions follow the pre-declaration in FIELD-PARK1-ANALYSIS.md §4.1 items 1-6:
  * stage-1 values (takeoff, takeoff_type, t0, af_on_bird_pre, bird_judgeable, scene, clutter, box_on_bird) come from
    each burst's stage-1 MAIN rater (R1 orders 1-62, R2 63-124, R3 125-185, R4 186-238);
  * outcome per (burst, stage-2 rater) = sharp / (sharp + soft) over stage-2 'frame' images with t0 <= frame <= t0+14
    (REF images and frames t0-2, t0-1 never enter; cant_judge and frames not in stage 2 are dropped);
  * calibration bursts (rated by S1-S4): burst share = mean of the raters' shares; n_judged = mean of the raters'
    judged counts (the >= 5 rule is applied to that mean; see §8 for the choice and its sensitivity).
  * first 2 takeoffs of the session: the first 2 bursts in time order whose main rater said takeoff = yes.
Statistics: unit = takeoff (burst); permutation of setting labels over bursts (optionally within strata); bootstrap
over bursts (percentile) for CIs; run-level versions aggregate bursts to runs first.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import itertools, os
import numpy as np, pandas as pd

W = f'{PATHS.RAWS}/park1-work/'
PB = W + 'park_blind/'
S2 = PB + 'stage2/'
KEY = W + 'park/'
OUT = W + 'park/phaseB/'
KEYED = W + 'park/phaseB_keyed/'  # outputs that carry blind IDs next to settings: never copied to the repo
A, Bs = 'TS-2 AD+2', 'TS+2 AD+2'  # arm A = TS -2, arm B = TS +2 (difference reported as B - A = TS+2 - TS-2)
RANGES = {'R1': (1, 62), 'R2': (63, 124), 'R3': (125, 185), 'R4': (186, 238)}
BLOCK = {
    **{r: 1 for r in range(1, 5)},
    **{r: 2 for r in range(5, 11)},
    **{r: 3 for r in range(11, 15)},
    **{r: 4 for r in range(15, 20)},
}
SECOND_SESSION = {('S1', 29), ('S2', 24), ('S2', 25), ('S2', 26), ('S2', 27), ('S2', 28)}  # (rater, order)


def stage1():
    """per-burst stage-1 main-rater values joined with the key; per-frame stage-1 main-rater rows."""
    key = pd.read_csv(KEY + 'blind_key.csv', dtype={'id': str})
    b, f = [], []
    for r in range(1, 5):
        x = pd.read_csv(PB + f'ratings_bursts_R{r}.csv', dtype={'id': str})
        x['s1rater'] = f'R{r}'
        b.append(x)
        y = pd.read_csv(PB + f'ratings_frames_R{r}.csv', dtype={'id': str})
        y['s1rater'] = f'R{r}'
        f.append(y)
    b, f = pd.concat(b, ignore_index=True), pd.concat(f, ignore_index=True)
    for r, (lo, hi) in RANGES.items():
        assert b[b.s1rater == r].order.between(lo, hi).all()
    b = b.merge(
        key[['order', 'id', 'B', 'set', 'run', 'start', 'ext', 'fd_m', 'dof_mm', 'n', 'fl', 'fnum', 'iso', 'area']],
        on=['order', 'id'],
        how='left',
        validate='1:1',
    )
    assert b.B.notna().all() and len(b) == 238
    b['block'] = b.run.map(BLOCK)
    b = b.sort_values('B').reset_index(drop=True)
    tk = b[b.takeoff == 'yes'].B.tolist()
    b['first2'] = b.B.isin(tk[:2])
    f = f.merge(b[['id', 's1rater']], on=['id', 's1rater'])  # main-rater frame rows only
    return b, f


def stage2():
    """long table of stage-2 ratings (one row per rater x image), with assignment info."""
    asg = pd.read_csv(S2 + 'ASSIGNMENT.csv', dtype={'id': str})
    r = pd.concat(
        [pd.read_csv(S2 + f'stage2_ratings_S{s}.csv', dtype={'id': str}) for s in range(1, 5)], ignore_index=True
    )
    r = r.merge(asg[['rater', 'order', 'id', 'calibration']], on=['rater', 'order', 'id'], how='left', validate='m:1')
    assert r.calibration.notna().all()
    r['second'] = [(a, o) in SECOND_SESSION for a, o in zip(r.rater, r.order)]
    k2 = pd.read_csv(KEY + 'stage2_key.csv', dtype={'id': str})
    return r, asg, k2


def burst_table(
    min_judged=5,
    drop_second=False,
    takeoff_ok=('yes',),
    first2='session',
    cal_rule='mean_n',
    sets=(A, Bs),
    frame_filter=None,
):
    """one row per burst in the analysis sample with outcome 'share', n_judged, covariates.
    first2: 'session' (declared: first 2 takeoffs of the session) | 'eligible' (first 2 eligible) | 'none'.
    cal_rule: 'mean_n' (burst in if the raters' mean judged count >= min_judged, share = mean of raters' shares over
      raters with >= 1 judged) | 'each' (only raters with >= min_judged enter the mean; burst in if >= 1 such rater).
    frame_filter: optional function(rows of stage-2 long table) -> boolean mask of frames to keep (post hoc checks)."""
    b, _ = stage1()
    r, asg, k2 = stage2()
    s = b[b.set.isin(sets) & b.takeoff.isin(takeoff_ok) & b.t0.notna() & (b.af_on_bird_pre == 'yes')].copy()
    s['t0'] = s.t0.astype(int)
    if first2 == 'session':
        s = s[~s.first2]
    elif first2 == 'eligible':
        s = s.sort_values('B').iloc[2:]
    x = r[r.kind == 'frame'].merge(s[['id', 't0']], on='id')
    x = x[(x.frame >= x.t0) & (x.frame <= x.t0 + 14)]
    if drop_second:
        x = x[~x.second]
    if frame_filter is not None:
        x = x[frame_filter(x)]
    x = x.assign(sharp=(x.rating == 'sharp').astype(int), judged=x.rating.isin(['sharp', 'soft']).astype(int))
    pr = (
        x.groupby(['id', 'rater'])
        .agg(
            n_sharp=('sharp', 'sum'),
            n_judged=('judged', 'sum'),
            n_img=('frame', 'size'),
            calibration=('calibration', 'first'),
        )
        .reset_index()
    )
    pr['share'] = pr.n_sharp / pr.n_judged.replace(0, np.nan)
    rows = []
    for i, g in pr.groupby('id'):
        cal = int(g.calibration.iloc[0])
        if cal:
            if cal_rule == 'each':
                q = g[g.n_judged >= min_judged]
                if not len(q):
                    continue
                share, nj = q.share.mean(), q.n_judged.mean()
            else:
                nj = g.n_judged.mean()
                if nj < min_judged or g.share.notna().sum() == 0:
                    continue
                share = g.share.mean()
            rows.append(
                dict(
                    id=i,
                    share=share,
                    n_judged=nj,
                    n_img=g.n_img.mean(),
                    rater='all',
                    n_raters=len(g),
                    cal=1,
                    rater_list=';'.join(sorted(g.rater)),
                )
            )
        else:
            g = g.iloc[0]
            if g.n_judged < min_judged:
                continue
            rows.append(
                dict(
                    id=i,
                    share=g.share,
                    n_judged=g.n_judged,
                    n_img=g.n_img,
                    rater=g.rater,
                    n_raters=1,
                    cal=0,
                    rater_list=g.rater,
                )
            )
    o = pd.DataFrame(rows)
    if not len(o):
        return o, pr, s
    o = o.merge(s, on='id', how='left')
    o['arm'] = (o.set == Bs).astype(int)
    return o.sort_values('B').reset_index(drop=True), pr, s


# ---------------------------------------------------------------- statistics
def diff(y, g):
    return y[g == 1].mean() - y[g == 0].mean()


def perm_test(y, g, strata=None, n=20000, seed=1):
    """two-sided permutation p for mean(y|g=1) - mean(y|g=0); labels permuted within strata if given."""
    y, g = np.asarray(y, float), np.asarray(g, int)
    rng = np.random.default_rng(seed)
    obs = diff(y, g)
    if strata is None:
        strata = np.zeros(len(y), int)
    strata = np.asarray(strata)
    idx = [np.where(strata == s)[0] for s in np.unique(strata)]
    cnt = 0
    null = np.empty(n)
    for k in range(n):
        gg = g.copy()
        for ix in idx:
            gg[ix] = rng.permutation(g[ix])
        null[k] = diff(y, gg)
    p = (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (n + 1)
    return obs, p, null


def strat_diff(y, g, strata):
    """stratum-weighted difference (weights = n in stratum) over strata holding both arms; returns (d, n used)."""
    y, g, strata = np.asarray(y, float), np.asarray(g, int), np.asarray(strata)
    num = den = 0
    for s in np.unique(strata):
        m = strata == s
        if (g[m] == 1).any() and (g[m] == 0).any():
            w = m.sum()
            num += w * (y[m & (g == 1)].mean() - y[m & (g == 0)].mean())
            den += w
    return (num / den if den else np.nan), den


def strat_perm(y, g, strata, n=20000, seed=2):
    """permutation within strata, statistic = stratum-weighted difference (only strata with both arms count)."""
    y, g, strata = np.asarray(y, float), np.asarray(g, int), np.asarray(strata)
    obs, nused = strat_diff(y, g, strata)
    rng = np.random.default_rng(seed)
    idx = [np.where(strata == s)[0] for s in np.unique(strata)]
    null = np.empty(n)
    for k in range(n):
        gg = g.copy()
        for ix in idx:
            gg[ix] = rng.permutation(g[ix])
        null[k] = strat_diff(y, gg, strata)[0]
    p = (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (n + 1)
    return obs, p, nused, null


def boot_ci(y, g, n=20000, seed=3, strata=None, clusters=None):
    """percentile CI of the difference; resampling bursts within arm (or clusters within arm if given)."""
    y, g = np.asarray(y, float), np.asarray(g, int)
    rng = np.random.default_rng(seed)
    out = np.empty(n)
    if clusters is None:
        i0, i1 = np.where(g == 0)[0], np.where(g == 1)[0]
        for k in range(n):
            out[k] = y[rng.choice(i1, len(i1))].mean() - y[rng.choice(i0, len(i0))].mean()
    else:
        clusters = np.asarray(clusters)
        c0 = [np.where(clusters == c)[0] for c in np.unique(clusters[g == 0])]
        c1 = [np.where(clusters == c)[0] for c in np.unique(clusters[g == 1])]
        for k in range(n):
            s1 = np.concatenate([c1[i] for i in rng.integers(0, len(c1), len(c1))])
            s0 = np.concatenate([c0[i] for i in rng.integers(0, len(c0), len(c0))])
            out[k] = y[s1].mean() - y[s0].mean()
    return np.percentile(out, [2.5, 97.5])


def exact_run_perm(yr, gr):
    """exact two-sided permutation over runs: every split of the runs into arms of the observed sizes."""
    yr, gr = np.asarray(yr, float), np.asarray(gr, int)
    obs = diff(yr, gr)
    n1 = gr.sum()
    null = []
    for c in itertools.combinations(range(len(yr)), n1):
        gg = np.zeros(len(yr), int)
        gg[list(c)] = 1
        null.append(diff(yr, gg))
    null = np.array(null)
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12)) / len(null), len(null)


def mde(y, g, alpha_z=1.959964, power_z=0.841621, deff=1.0):
    """normal-approximation MDE (two-sided alpha 0.05, 80 % power) with pooled SD; deff = design effect."""
    y, g = np.asarray(y, float), np.asarray(g, int)
    n1, n0 = (g == 1).sum(), (g == 0).sum()
    sd = np.sqrt(((n1 - 1) * y[g == 1].var(ddof=1) + (n0 - 1) * y[g == 0].var(ddof=1)) / (n1 + n0 - 2))
    return (alpha_z + power_z) * sd * np.sqrt(deff * (1 / n1 + 1 / n0)), sd


def perm_mde(null, power_z=0.841621):
    """MDE from the permutation null: 97.5th pct of |null| + 0.84 SD(null) (80 % power, shift model)."""
    return np.percentile(np.abs(null), 95) + power_z * null.std()


def icc_runs(y, run):
    """one-way ANOVA ICC of y by run (can be negative -> clipped at 0) and the mean cluster size."""
    d = pd.DataFrame(dict(y=y, run=run))
    k = d.groupby('run').size()
    n, a = len(d), len(k)
    m0 = (n - (k**2).sum() / n) / (a - 1)
    msb = (k * (d.groupby('run').y.mean() - d.y.mean()) ** 2).sum() / (a - 1)
    msw = ((d.y - d.groupby('run').y.transform('mean')) ** 2).sum() / (n - a)
    icc = (msb - msw) / (msb + (m0 - 1) * msw)
    return max(icc, 0.0), icc, k.mean()


def fleiss(tab):
    """Fleiss kappa; tab = items x categories count matrix with equal raters per item."""
    tab = np.asarray(tab, float)
    n = tab.sum(1)[0]
    assert (tab.sum(1) == n).all()
    p = tab.sum(0) / tab.sum()
    P = ((tab**2).sum(1) - n) / (n * (n - 1))
    Pe = (p**2).sum()
    return (P.mean() - Pe) / (1 - Pe) if Pe < 1 else np.nan


def fmt_ci(ci):
    return f'[{ci[0]:+.3f}, {ci[1]:+.3f}]'
