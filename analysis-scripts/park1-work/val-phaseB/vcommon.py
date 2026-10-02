"""Validator's own loader for the phase-B TS primary (FIELD-PARK1-ANALYSIS.md §4.1 / §8).

Written independently of park/phaseB/common.py. Reads only:
  * field/park1/frames.csv (EXIF per frame, af_field output) -> my own burst / run inventory;
  * park_blind/ratings_{bursts,frames}_R{1..4}.csv (stage 1, main raters by order range);
  * park_blind/stage2/{ASSIGNMENT,manifest_stage2,stage2_ratings_S1..4}.csv (stage 2);
  * park/blind_key.csv, park/blind_key_frames.csv, park/stage2_key.csv (keys; used only to map id -> order/B).
Never writes into park_blind/ or park_blind2/. Outputs keyed by blind ID go to val-phaseB/keyed/ (not rsynced).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import itertools, math, os
import numpy as np, pandas as pd

REPO = f'{PATHS.REPO}/'
W = f'{PATHS.RAWS}/park1-work/'
PB = W + 'park_blind/'
S2D = PB + 'stage2/'
KEY = W + 'park/'
V = W + 'val-phaseB/'
KEYED = V + 'keyed/'
os.makedirs(KEYED, exist_ok=True)
A, B = 'TS-2 AD+2', 'TS+2 AD+2'
MAIN = [(1, 62, 'R1'), (63, 124, 'R2'), (125, 185, 'R3'), (186, 238, 'R4')]
COC = 0.03


# ------------------------------------------------------------------ inventory from EXIF (my own)
def inventory():
    f = pd.read_csv(REPO + 'field/park1/frames.csv', low_memory=False)
    # parse capture time myself from the EXIF string (not af_field's ts)
    t = pd.to_datetime(f.time.str.slice(0, 22), format='%Y:%m:%d %H:%M:%S.%f')
    f['tsec'] = (t - t.min()).dt.total_seconds()
    f = f.sort_values(['tsec', 'dir', 'file'], kind='mergesort').reset_index(drop=True)
    f['Bm'] = (f.tsec.diff().fillna(99) > 1.0).cumsum() - 1
    f['j'] = f.groupby('Bm').cumcount()
    f['sett'] = ['TS%+d AD%+d' % (a, b) for a, b in zip(f.AFTrackingSensitivity, f.AFAccelDecelTracking)]
    f['ext14'] = f.LensModel.str.contains('1.4x')
    g = f.groupby('Bm')
    bur = pd.DataFrame(
        dict(
            n=g.size(),
            wat_off=g.WholeAreaTracking.agg(lambda v: (v == 'Off').sum()),
            nset=g.sett.nunique(),
            sett=g.sett.first(),
            ext=g.ext14.mean(),
            t_start=g.tsec.min(),
            first=g.file.first(),
            dir0=g.dir.first(),
            fd_med=g.fd_mm.median() / 1000,
        )
    ).reset_index()
    cand = bur[(bur.n >= 10) & (bur.wat_off == 0)].copy().sort_values('t_start')
    cand['run'] = (cand.sett != cand.sett.shift()).cumsum()
    return f, bur, cand


# ------------------------------------------------------------------ stage 1
def stage1():
    """per-burst main-rater table (238 rows) and main-rater frame rows."""
    key = pd.read_csv(KEY + 'blind_key.csv', dtype={'id': str})
    bs, fs = [], []
    for lo, hi, r in MAIN:
        b = pd.read_csv(PB + f'ratings_bursts_{r}.csv', dtype={'id': str, 't0': str})
        fr = pd.read_csv(PB + f'ratings_frames_{r}.csv', dtype={'id': str})
        b = b[(b.order >= lo) & (b.order <= hi)].copy()  # main range only
        b['r1'] = r
        fr = fr[fr.id.isin(b.id)].copy()
        fr['r1'] = r
        bs.append(b)
        fs.append(fr)
    b = pd.concat(bs, ignore_index=True)
    fr = pd.concat(fs, ignore_index=True)
    assert len(b) == 238 and b.order.is_unique and b.id.is_unique
    b = b.merge(
        key[['order', 'id', 'B', 'set', 'run', 'ext', 'fd_m', 'dof_mm', 'n']],
        on=['order', 'id'],
        how='left',
        validate='1:1',
    )
    assert b.B.notna().all()
    b['t0i'] = pd.to_numeric(b.t0, errors='coerce')
    return b, fr


# ------------------------------------------------------------------ stage 2
def stage2():
    asg = pd.read_csv(S2D + 'ASSIGNMENT.csv', dtype={'id': str})
    man = pd.read_csv(S2D + 'manifest_stage2.csv', dtype={'id': str})
    r = pd.concat(
        [pd.read_csv(S2D + f'stage2_ratings_S{s}.csv', dtype={'id': str}) for s in range(1, 5)], ignore_index=True
    )
    k2 = pd.read_csv(KEY + 'stage2_key.csv', dtype={'id': str})
    return r, asg, man, k2


# ------------------------------------------------------------------ statistics (own implementations)
def mdiff(y, g):
    y, g = np.asarray(y, float), np.asarray(g, bool)
    return y[g].mean() - y[~g].mean()


def perm_mc(y, g, n=200000, seed=11, strata=None):
    y, g = np.asarray(y, float), np.asarray(g, bool)
    rng = np.random.default_rng(seed)
    obs = mdiff(y, g)
    if strata is None:
        strata = np.zeros(len(y), int)
    strata = np.asarray(strata)
    groups = [np.where(strata == s)[0] for s in np.unique(strata)]
    # vectorised: for each stratum shuffle labels via argsort of random keys
    G = np.empty((n, len(y)), bool)
    for ix in groups:
        keys = rng.random((n, len(ix)))
        order = np.argsort(keys, axis=1)
        G[:, ix] = g[ix][order]
    n1 = G.sum(1)
    n0 = len(y) - n1
    d = (G * y).sum(1) / n1 - ((~G) * y).sum(1) / n0
    p = (np.sum(np.abs(d) >= abs(obs) - 1e-12) + 1) / (n + 1)
    return obs, p, d


def perm_exact(y, g):
    """exact two-sided permutation p over all C(N, n1) splits (difference in means)."""
    y, g = np.asarray(y, float), np.asarray(g, bool)
    N, n1 = len(y), int(g.sum())
    tot = y.sum()
    obs = mdiff(y, g)
    cnt = tot_c = 0
    # chunked enumeration of subset sums
    idx = np.fromiter(itertools.chain.from_iterable(itertools.combinations(range(N), n1)), dtype=np.int16)
    idx = idx.reshape(-1, n1)
    s1 = y[idx].sum(1)
    d = s1 / n1 - (tot - s1) / (N - n1)
    cnt = np.sum(np.abs(d) >= abs(obs) - 1e-12)
    return obs, cnt / len(d), len(d), d


def boot(y, g, n=50000, seed=12, clusters=None):
    y, g = np.asarray(y, float), np.asarray(g, bool)
    rng = np.random.default_rng(seed)
    if clusters is None:
        a, b = y[g], y[~g]
        ia = rng.integers(0, len(a), (n, len(a)))
        ib = rng.integers(0, len(b), (n, len(b)))
        d = a[ia].mean(1) - b[ib].mean(1)
    else:
        clusters = np.asarray(clusters)
        d = np.empty(n)
        c1 = [np.where((clusters == c) & g)[0] for c in np.unique(clusters[g])]
        c0 = [np.where((clusters == c) & ~g)[0] for c in np.unique(clusters[~g])]
        for k in range(n):
            s1 = np.concatenate([c1[i] for i in rng.integers(0, len(c1), len(c1))])
            s0 = np.concatenate([c0[i] for i in rng.integers(0, len(c0), len(c0))])
            d[k] = y[s1].mean() - y[s0].mean()
    return np.percentile(d, [2.5, 97.5]), d


def pooled_sd(y, g):
    y, g = np.asarray(y, float), np.asarray(g, bool)
    a, b = y[g], y[~g]
    return math.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))


def mde_normal(y, g, z=1.959964 + 0.841621):
    y, g = np.asarray(y, float), np.asarray(g, bool)
    return z * pooled_sd(y, g) * math.sqrt(1 / g.sum() + 1 / (~g).sum())


def mde_sim(y, g, deltas=np.arange(0.0, 0.81, 0.02), nsim=2000, nperm=2000, seed=13):
    """simulated power of the two-sided permutation test (alpha .05) when arm B is shifted by delta
    (bootstrap-resample residuals of the pooled centred data, clip to [0, 1]); returns delta at 80 % power."""
    y, g = np.asarray(y, float), np.asarray(g, bool)
    rng = np.random.default_rng(seed)
    res = np.concatenate([y[g] - y[g].mean(), y[~g] - y[~g].mean()])
    base = y.mean()
    n1, n0 = g.sum(), (~g).sum()
    out = []
    for dl in deltas:
        rej = 0
        for s in range(nsim):
            a = np.clip(base + dl / 2 + rng.choice(res, n1), 0, 1)
            b = np.clip(base - dl / 2 + rng.choice(res, n0), 0, 1)
            yy = np.concatenate([a, b])
            gg = np.r_[np.ones(n1, bool), np.zeros(n0, bool)]
            obs = a.mean() - b.mean()
            P = np.argsort(rng.random((nperm, len(yy))), 1)
            G = gg[P]
            d = (G * yy).sum(1) / n1 - ((~G) * yy).sum(1) / n0
            if (np.sum(np.abs(d) >= abs(obs) - 1e-12) + 1) / (nperm + 1) <= 0.05:
                rej += 1
        out.append((dl, rej / nsim))
        if rej / nsim >= 0.8:
            break
    return out


def exact_runs(yr, gr):
    yr, gr = np.asarray(yr, float), np.asarray(gr, bool)
    obs = mdiff(yr, gr)
    ds = []
    for c in itertools.combinations(range(len(yr)), int(gr.sum())):
        m = np.zeros(len(yr), bool)
        m[list(c)] = True
        ds.append(mdiff(yr, m))
    ds = np.array(ds)
    return obs, np.mean(np.abs(ds) >= abs(obs) - 1e-12), len(ds), ds


def ci(x):
    return '[%+.3f, %+.3f]' % (x[0], x[1])
