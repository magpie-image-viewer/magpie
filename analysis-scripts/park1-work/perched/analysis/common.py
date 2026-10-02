"""Perched baseline (FIELD-PARK1-PERCHED.md §6): shared loader and statistics.

Reads only: park_blind2/ (pass-A and pass-B ratings), perched/key_*.csv (the key), and for C1 park_blind/ + park/
through park/phaseB/common.py. Never writes into park_blind*/.

Definitions (FIELD-PARK1-PERCHED.md §1.5 as amended in §1.7):
  judged        = rating sharp or soft; cant_judge rows drop out of every share.
  E1 main rows  = pass-A rows of frames with a subject box (box_state head / body), A5.
  E1 all rows   = every pass-A row + pass-B rescue rows (controls never enter an endpoint).
  box-off rows  = pass-A rows of `none` frames + pass-B rescue rows (none frames or subject-box frames), §1.7 E3.
  p_b           = sharp / judged per burst, bursts with >= 2 judged images (min_j).
                  Calibration bursts (all four Q raters): p_b = mean over raters of the rater's share (raters with >= 1
                  judged); the >= 2 rule is applied to the mean of the raters' judged counts ('mean_n'; 'each' = only
                  raters with >= 2 judged enter the mean). A pass-B rescue of a calibration image is rated by one rater;
                  its row joins every pass-A rater's set for that burst.
  image s_i     = mean of the judging raters' sharp indicators (1 rater except in calibration bursts); pooled shares
                  are the mean of s_i over judged images.
  rater session = pass-A order 1 of every Q rater was rated by a first agent session; orders 2+ and all of pass B by a
                  second session under the same code (coordinator, 2026-09-25).
Statistics: unit = burst; bootstrap 10,000 resamples (percentile), bursts or runs as declared; permutations 20,000.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import itertools, os, re, sys
import numpy as np, pandas as pd

W = f'{PATHS.RAWS}/park1-work/'
P2 = W + 'park_blind2/'
PER = W + 'perched/'
OUT = PER + 'analysis/'
KEYED = PER + 'analysis_keyed/'  # anything with blind IDs next to bursts/settings: never copied to the repo
RATERS = ['Q1', 'Q2', 'Q3', 'Q4']
TSm, TSp = 'TS-2 AD+2', 'TS+2 AD+2'
NB, NP = 10000, 20000
AMBIG = set(
    __import__('json').load(open(KEYED + 'rules_ids.json'))['AMBIG']
)  # rules.py rule 1 (UXJHE, VNNRU, LLRWR, ENKQC)
FB1 = re.compile(r'from behind|rear view|rear three-quarter|3/4 rear|back to camera|above-behind', re.I)
FB2 = re.compile(
    FB1.pattern + r'|turned away|facing away|angled away|tilted up away|away and down|no eye|'
    r'eye not visible|eye barely visible',
    re.I,
)
BANDS4 = [0, 8, 16, 40, 1e9]
BAND4_LAB = ['<8', '8-16', '16-40', '>40']
CLUT = {'clear': 0, 'some': 1, 'dense': 2}


def read_ratings():
    R = []
    for ps, pat in (('A', 'perched_ratings_{}.csv'), ('B', 'passB_ratings_{}.csv')):
        for r in RATERS:
            q = pd.read_csv(P2 + pat.format(r), dtype=str).fillna('')
            for c in q.columns:
                q[c] = q[c].str.strip()
            q['ps'] = ps
            R.append(q)
    R = pd.concat(R, ignore_index=True)
    R['order'] = R.order.astype(int)
    return R


def load():
    """long table L (one row per rater x image, pass A and pass B) with key and covariates; kb (key per burst)."""
    kb = pd.read_csv(PER + 'key_bursts.csv', dtype={'id': str})
    ki = pd.read_csv(PER + 'key_images.csv', dtype={'id': str})
    kp = pd.read_csv(PER + 'key_passB.csv', dtype={'id': str})
    kb['cal'] = kb.calibration.astype(int)
    kb['lrater'] = np.where(kb.cal == 1, 'all', kb.rater)
    kb['band'] = pd.cut(kb.fd_m, BANDS4, right=False, labels=BAND4_LAB).astype(str)
    kb['logd'] = np.log(kb.fd_m)
    kb['clut'] = kb.clutter.map(CLUT)
    R = read_ratings()
    A = R[R.ps == 'A'].copy()
    A['image'] = A.image.astype(int)
    # box_state = the material's rule (build.py: 'head' if |w - h| <= 2 % of the larger side); box_sq = Canon's head/eye
    # box is exactly square (w == h), per the box validation (coordinator note 2026-09-25): 13 near-square body boxes
    # (462-1492 px) are 'head' in the material and 'body' in box_sq
    wh = ki.af_boxes.astype(str).str.split(',', expand=True).apply(pd.to_numeric, errors='coerce')
    ki = ki.assign(
        box_sq=np.where(ki.box_state == 'none', 'none', np.where((wh[2] - wh[0]) == (wh[3] - wh[1]), 'head', 'body'))
    )
    A = A.merge(
        ki[['id', 'image', 'frame', 'box_state', 'box_sq', 'crop_rule']], on=['id', 'image'], how='left', validate='m:1'
    )
    A['kind'] = 'A'
    A['img'] = 'A' + A.image.astype(str)
    Bq = R[R.ps == 'B'].copy()
    Bq = Bq.merge(
        kp[['id', 'image', 'kind', 'src_image', 'frame', 'box_state', 'zone', 'reason', 'passA']].rename(
            columns={'reason': 'reasonA'}
        ),
        on=['id', 'image'],
        how='left',
        validate='1:1',
    )
    Bq = Bq.merge(
        ki[['id', 'image', 'box_sq']].rename(columns={'image': 'src_image'}),
        on=['id', 'src_image'],
        how='left',
        validate='m:1',
    )
    Bq['img'] = 'B' + Bq.image.astype(str)
    Bq['crop_rule'] = 'passB'
    L = pd.concat([A, Bq], ignore_index=True)
    assert L.box_state.notna().all() and L.kind.notna().all() and L.box_sq.notna().all()
    L = L.merge(
        kb[
            [
                'id',
                'B',
                'set',
                'run',
                'block',
                'fd_m',
                'dof_mm',
                'ext',
                'species',
                'tone',
                'scene',
                'clutter',
                'clut',
                'band',
                'logd',
                'cal',
                'lrater',
            ]
        ],
        on='id',
        how='left',
        validate='m:1',
    )
    L['judged'] = L.rating.isin(['sharp', 'soft'])
    L['sharp'] = (L.rating == 'sharp').astype(float)
    L['soft'] = (L.rating == 'soft').astype(float)
    L['cs'] = ((L.rating == 'soft') & (L.clutter_sharp == 'yes')).astype(float)
    L['session'] = np.where((L.ps == 'A') & (L.order == 1), 1, 2)
    L['ambig'] = L.id.isin(AMBIG)
    L['fb1'] = L.judged & L.notes.str.contains(FB1)
    L['fb2'] = L.judged & L.notes.str.contains(FB2)
    L['e1'] = (L.ps == 'A') & L.box_state.isin(['head', 'body'])
    L['all'] = (L.ps == 'A') | (L.kind == 'rescue')
    L['off'] = ((L.ps == 'A') & (L.box_state == 'none')) | (L.kind == 'rescue')
    return L, kb


def as_cant(L, col):
    """rows flagged in `col` become cant_judge / from_behind (sensitivity S-fb)."""
    L = L.copy()
    m = L[col]
    L.loc[m, 'rating'] = 'cant_judge'
    L.loc[m, 'reason'] = 'from_behind'
    L.loc[m, 'judged'] = False
    L.loc[m, ['sharp', 'soft', 'cs']] = 0.0
    return L


def burst_p(L, kb, min_j=2, cal_rule='mean_n', val='sharp', den='judged', keep_all=False):
    """per-burst share of `val` over `den` rows (den 'judged' or 'soft'); rows of L must already be filtered."""
    out = []
    for aid, g in L.groupby('id'):
        cal = int(g.cal.iloc[0])
        dm = g.judged if den == 'judged' else (g.rating == 'soft')
        if not cal:
            nj = int(dm.sum())
            ns = float(g.loc[dm, val].sum())
            p = ns / nj if nj else np.nan
            ok = nj >= min_j
            nr = 1
        else:
            gA, gB = g[g.ps == 'A'], g[g.ps == 'B']
            slots = [pd.concat([gA[gA.rater == r], gB]) for r in sorted(gA.rater.unique())] or [gB]
            nj_r, p_r = [], []
            for s in slots:
                d = s.judged if den == 'judged' else (s.rating == 'soft')
                nj_r.append(int(d.sum()))
                p_r.append(float(s.loc[d, val].sum()) / d.sum() if d.sum() else np.nan)
            nj_r, p_r = np.array(nj_r, float), np.array(p_r, float)
            if cal_rule == 'each':
                m = nj_r >= min_j
                ok = m.any()
                p = np.nanmean(p_r[m]) if ok else np.nan
                nj = nj_r[m].mean() if ok else 0
            else:
                nj = nj_r.mean()
                p = np.nanmean(p_r) if np.isfinite(p_r).any() else np.nan
                ok = nj >= min_j and np.isfinite(p)
            ns = np.nan
            nr = len(slots)
        if ok or keep_all:
            out.append(dict(id=aid, p=p, n_judged=nj, n_raters=nr, ok=ok))
    o = pd.DataFrame(out, columns=['id', 'p', 'n_judged', 'n_raters', 'ok'])
    return o.merge(
        kb[
            [
                'id',
                'B',
                'set',
                'run',
                'block',
                'fd_m',
                'dof_mm',
                'logd',
                'band',
                'ext',
                'species',
                'tone',
                'scene',
                'clutter',
                'clut',
                'cal',
                'lrater',
            ]
        ],
        on='id',
        how='left',
    )


def image_s(L):
    """image-level table over judged rows: s = mean sharp indicator of the judging raters (cs = clutter-sharp soft)."""
    J = L[L.judged]
    return (
        J.groupby(['id', 'img'])
        .agg(
            s=('sharp', 'mean'),
            cs=('cs', 'mean'),
            soft=('soft', 'mean'),
            n_r=('rater', 'nunique'),
            B=('B', 'first'),
            run=('run', 'first'),
            box_state=('box_state', 'first'),
            box_sq=('box_sq', 'first'),
            kind=('kind', 'first'),
            clutter=('clutter', 'first'),
        )
        .reset_index()
    )


# ---------------------------------------------------------------- statistics
def boot_mean(y, n=NB, seed=11):
    y = np.asarray(y, float)
    rng = np.random.default_rng(seed)
    return np.percentile(y[rng.integers(0, len(y), (n, len(y)))].mean(1), [2.5, 97.5])


def boot_cluster_mean(y, cl, n=NB, seed=12):
    """resample clusters (runs) with replacement, keep all their units, mean over units."""
    y, cl = np.asarray(y, float), np.asarray(cl)
    u = np.unique(cl)
    idx = [np.where(cl == c)[0] for c in u]
    sums = np.array([y[i].sum() for i in idx])
    cnt = np.array([len(i) for i in idx])
    rng = np.random.default_rng(seed)
    k = rng.integers(0, len(u), (n, len(u)))
    return np.percentile(sums[k].sum(1) / cnt[k].sum(1), [2.5, 97.5])


def boot_ratio(num, den, n=NB, seed=13):
    """pooled share sum(num)/sum(den) with a bootstrap over clusters (arrays are per cluster)."""
    num, den = np.asarray(num, float), np.asarray(den, float)
    rng = np.random.default_rng(seed)
    k = rng.integers(0, len(num), (n, len(num)))
    with np.errstate(invalid='ignore'):
        r = num[k].sum(1) / den[k].sum(1)
    return np.nanpercentile(r, [2.5, 97.5])


def pooled_by_burst(S, col='s'):
    """per-burst sums for pooled image-level shares: returns (num, den, B)."""
    g = S.groupby('B')
    return g[col].sum().values, g.size().values.astype(float), g.size().index.values


def boot_pooled_diff(Sx, Sy, col='s', n=NB, seed=14, paired=False):
    """pooled share(x) - pooled share(y), bootstrap over bursts: independent groups (default) or, if paired, bursts
    resampled from the union (a burst contributes to both sides)."""
    rng = np.random.default_rng(seed)
    if paired:
        U = np.union1d(Sx.B.unique(), Sy.B.unique())
        ax = Sx.groupby('B')[col].agg(['sum', 'size']).reindex(U, fill_value=0).values
        ay = Sy.groupby('B')[col].agg(['sum', 'size']).reindex(U, fill_value=0).values
        k = rng.integers(0, len(U), (n, len(U)))
        with np.errstate(invalid='ignore'):
            d = ax[k, 0].sum(1) / ax[k, 1].sum(1) - ay[k, 0].sum(1) / ay[k, 1].sum(1)
    else:
        ax = Sx.groupby('B')[col].agg(['sum', 'size']).values
        ay = Sy.groupby('B')[col].agg(['sum', 'size']).values
        kx = rng.integers(0, len(ax), (n, len(ax)))
        ky = rng.integers(0, len(ay), (n, len(ay)))
        d = ax[kx, 0].sum(1) / ax[kx, 1].sum(1) - ay[ky, 0].sum(1) / ay[ky, 1].sum(1)
    return np.nanpercentile(d, [2.5, 97.5])


def diff(y, g):
    return y[g == 1].mean() - y[g == 0].mean()


def strat_diff(y, g, st):
    """stratum-weighted difference (weights = bursts in stratum) over strata holding both groups."""
    y, g, st = np.asarray(y, float), np.asarray(g, int), np.asarray(st)
    num = den = 0.0
    for s in np.unique(st):
        m = st == s
        if (g[m] == 1).any() and (g[m] == 0).any():
            w = m.sum()
            num += w * (y[m & (g == 1)].mean() - y[m & (g == 0)].mean())
            den += w
    return (num / den if den else np.nan), int(den)


def perm(y, g, st=None, stat='diff', n=NP, seed=21):
    """two-sided permutation p; labels permuted within strata st. stat 'diff' (plain) or 'strat' (stratum-weighted)."""
    y, g = np.asarray(y, float), np.asarray(g, int)
    st = np.zeros(len(y), int) if st is None else np.asarray(st)
    f = (lambda gg: diff(y, gg)) if stat == 'diff' else (lambda gg: strat_diff(y, gg, st)[0])
    obs = f(g)
    rng = np.random.default_rng(seed)
    idx = [np.where(st == s)[0] for s in np.unique(st)]
    null = np.empty(n)
    for k in range(n):
        gg = g.copy()
        for ix in idx:
            gg[ix] = rng.permutation(g[ix])
        null[k] = f(gg)
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (n + 1), null


def rank(x):
    return pd.Series(np.asarray(x, float)).rank(method='average').values


def spearman(x, y):
    rx, ry = rank(x), rank(y)
    if rx.std() == 0 or ry.std() == 0:
        return np.nan
    return np.corrcoef(rx, ry)[0, 1]


def wspearman(x, y, st, min_n=3):
    """weighted mean (weights = n) of within-stratum Spearman correlations (strata with >= min_n and variation)."""
    x, y, st = np.asarray(x, float), np.asarray(y, float), np.asarray(st)
    num = den = 0.0
    for s in np.unique(st):
        m = st == s
        if m.sum() >= min_n:
            r = spearman(x[m], y[m])
            if np.isfinite(r):
                num += m.sum() * r
                den += m.sum()
    return num / den if den else np.nan


def perm_spearman(x, y, st=None, weighted=False, n=NP, seed=22):
    """two-sided permutation p for Spearman(x, y); y permuted within strata; statistic overall or within-stratum."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    st = np.zeros(len(y), int) if st is None else np.asarray(st)
    f = (lambda yy: wspearman(x, yy, st)) if weighted else (lambda yy: spearman(x, yy))
    obs = f(y)
    rng = np.random.default_rng(seed)
    idx = [np.where(st == s)[0] for s in np.unique(st)]
    null = np.empty(n)
    for k in range(n):
        yy = y.copy()
        for ix in idx:
            yy[ix] = rng.permutation(y[ix])
        null[k] = f(yy)
    null = null[np.isfinite(null)]
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (len(null) + 1)


def boot_spearman(x, y, cl=None, n=NB, seed=23):
    x, y = np.asarray(x, float), np.asarray(y, float)
    rng = np.random.default_rng(seed)
    out = []
    if cl is None:
        for _ in range(n):
            i = rng.integers(0, len(x), len(x))
            out.append(spearman(x[i], y[i]))
    else:
        cl = np.asarray(cl)
        u = np.unique(cl)
        idx = [np.where(cl == c)[0] for c in u]
        for _ in range(n):
            i = np.concatenate([idx[j] for j in rng.integers(0, len(u), len(u))])
            out.append(spearman(x[i], y[i]))
    return np.nanpercentile(out, [2.5, 97.5])


def exact_run_perm(yr, gr):
    yr, gr = np.asarray(yr, float), np.asarray(gr, int)
    obs = diff(yr, gr)
    n1 = gr.sum()
    null = []
    for c in itertools.combinations(range(len(yr)), n1):
        gg = np.zeros(len(yr), int)
        gg[list(c)] = 1
        null.append(diff(yr, gg))
    null = np.array(null)
    return obs, np.sum(np.abs(null) >= abs(obs) - 1e-12) / len(null), len(null)


def boot_diff(y, g, cl=None, n=NB, seed=24):
    """CI of mean(y|g=1) - mean(y|g=0): bursts within group, or clusters (runs) within group."""
    y, g = np.asarray(y, float), np.asarray(g, int)
    rng = np.random.default_rng(seed)
    out = np.empty(n)
    if cl is None:
        i0, i1 = np.where(g == 0)[0], np.where(g == 1)[0]
        for k in range(n):
            out[k] = y[rng.choice(i1, len(i1))].mean() - y[rng.choice(i0, len(i0))].mean()
    else:
        cl = np.asarray(cl)
        c0 = [np.where(cl == c)[0] for c in np.unique(cl[g == 0])]
        c1 = [np.where(cl == c)[0] for c in np.unique(cl[g == 1])]
        for k in range(n):
            s1 = np.concatenate([c1[i] for i in rng.integers(0, len(c1), len(c1))])
            s0 = np.concatenate([c0[i] for i in rng.integers(0, len(c0), len(c0))])
            out[k] = y[s1].mean() - y[s0].mean()
    return np.percentile(out, [2.5, 97.5])


def boot_strat_diff_runs(y, g, st, run, n=NB, seed=25):
    """CI of the stratum-weighted difference, resampling runs (all their bursts) with replacement."""
    y, g, st, run = map(np.asarray, (y, g, st, run))
    u = np.unique(run)
    idx = [np.where(run == c)[0] for c in u]
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        i = np.concatenate([idx[j] for j in rng.integers(0, len(u), len(u))])
        out.append(strat_diff(y[i].astype(float), g[i].astype(int), st[i])[0])
    return np.nanpercentile(out, [2.5, 97.5])


def holm(ps):
    ps = np.asarray(ps, float)
    o = np.argsort(ps)
    m = len(ps)
    adj = np.empty(m)
    run = 0
    for r, i in enumerate(o):
        run = max(run, min(1.0, (m - r) * ps[i]))
        adj[i] = run
    return adj


def mde(sd, n1, n0, deff=1.0):
    return (1.959964 + 0.841621) * sd * np.sqrt(deff * (1 / n1 + 1 / n0))


def icc(y, cl):
    d = pd.DataFrame(dict(y=np.asarray(y, float), c=np.asarray(cl)))
    k = d.groupby('c').size()
    n, a = len(d), len(k)
    m0 = (n - (k**2).sum() / n) / (a - 1)
    msb = (k * (d.groupby('c').y.mean() - d.y.mean()) ** 2).sum() / (a - 1)
    msw = ((d.y - d.groupby('c').y.transform('mean')) ** 2).sum() / (n - a)
    return (msb - msw) / (msb + (m0 - 1) * msw), k.mean(), m0


def fleiss(tab):
    tab = np.asarray(tab, float)
    n = tab.sum(1)[0]
    assert (tab.sum(1) == n).all()
    p = tab.sum(0) / tab.sum()
    P = ((tab**2).sum(1) - n) / (n * (n - 1))
    Pe = (p**2).sum()
    return (P.mean() - Pe) / (1 - Pe) if Pe < 1 else np.nan


def cohen(a, b, cats):
    a, b = np.asarray(a), np.asarray(b)
    po = (a == b).mean()
    pe = sum((a == c).mean() * (b == c).mean() for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else np.nan


def ci(c, d=3):
    return f'[{c[0]:+.{d}f}, {c[1]:+.{d}f}]'


def ci0(c, d=3):
    return f'[{c[0]:.{d}f}, {c[1]:.{d}f}]'
