"""Per-takeoff wobble metrics and contrasts by setting (takeoff = unit).
Metrics (flight, box on, strip ok unless noted):
  hf      robust SD of the 2nd-difference residual of z_focus (mm) = fast jitter incl. strip noise
  hf_ex   same on the lag-aligned EXIF bin mid (mm) (strip-independent, coarse)
  ac1     lag-1 autocorrelation of the focus-error steps d(z_focus - z_head) (white noise alone gives -0.5)
  f1_rate F1 zig-zag episodes per box-on second; f2_rate F2 hunting episodes per box-on second
  exrev   EXIF bin reversals (a -> b -> a within <= 4 stills) per box-on second (strip-independent)
  prrev   the same reversals predicted from the strip bins
  sw_rate head <-> body box switches per box-on second
  p_sd    perched SD of z_focus (mm)
Contrasts: A/D within batch13 (interleaved) and batch14 (blocks), A/D across batches 10-12 (sessions confounded),
TS within batch15 (alternating) and batch7 (sequential, twigs). Difference of means, bootstrap CI over takeoffs,
permutation p stratified by flight type (and block for batch14).
python3 wobrates.py [af|cen] > wobrates_<est>.txt"""

import sys
from lib import *

EST = sys.argv[1] if len(sys.argv) > 1 else 'af'
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
S = S.sort_values(['batch', 'tk', 'ts', 'file']).reset_index(drop=True)
S['zf'] = S.zf_ok if EST == 'af' else np.where(S['st_' + EST] == 'ok', S['z_' + EST], np.nan)
T = pd.read_pickle(f'{W}/wob_{EST}_tk.pkl').set_index('tk')


def rsd(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return 1.4826 * np.median(np.abs(x - np.median(x))) if len(x) >= 5 else np.nan


def revs(seq, maxlen=4):
    """count a -> b -> a patterns in a bin sequence where the excursion lasts <= maxlen stills"""
    n = 0
    s = np.asarray(seq, float)
    i = 1
    while i < len(s):
        if np.isfinite(s[i]) and np.isfinite(s[i - 1]) and s[i] != s[i - 1]:
            a = s[i - 1]
            j = i
            while j < len(s) and j - i < maxlen and np.isfinite(s[j]) and s[j] == s[i]:
                j += 1
            if j < len(s) and np.isfinite(s[j]) and s[j] == a and j - i <= maxlen:
                n += 1
                i = j
                continue
        i += 1
    return n


rows = []
for tk, h in S.groupby('tk', sort=False):
    b = h.batch.iloc[0]
    L = LAG[b]
    h = h.reset_index(drop=True)
    n = len(h)
    fm = h.fd_mid.values
    fb = h.fd_bin.values.astype(float)
    ex = np.full(n, np.nan)
    eb = np.full(n, np.nan)
    for j in range(n):
        if 0 <= j - L < n:
            ex[j] = fm[j - L]
            eb[j] = fb[j - L]
    h['ex'] = ex
    h['eb'] = eb
    F = h[h.phase == 'fly']
    keep = []
    last = -1
    for idx, t in zip(F.index, F.t_ms.values):
        if t > last:
            keep.append(idx)
            last = t
    F = F.loc[keep]
    if len(F) < 8:
        continue
    on = F.on.values
    z = np.where(on, F.zf, np.nan)
    zh = F.z_head_mm.values.astype(float)
    r2 = z[1:-1] - (z[:-2] + z[2:]) / 2
    e = z - zh
    de = np.diff(e)
    m = np.isfinite(de[:-1]) & np.isfinite(de[1:])
    ac1 = np.corrcoef(de[:-1][m], de[1:][m])[0, 1] if m.sum() >= 10 else np.nan
    xe = np.where(on, F.ex, np.nan)
    r2e = xe[1:-1] - (xe[:-2] + xe[2:]) / 2
    eb_on = np.where(on, F.eb, np.nan)
    from stills import EDGES

    ok = np.isfinite(z)
    sec = on.sum() / 30.0
    rows.append(
        dict(
            tk=tk,
            hf=rsd(r2),
            hf_sd=np.nanstd(r2),
            hf_ex=np.nanstd(r2e),
            ac1=ac1,
            exrev=revs(eb_on) / max(sec, 0.1),
            sec=sec,
        )
    )
M = pd.DataFrame(rows).set_index('tk')
X = T.join(M, how='inner')
X['f1_rate'] = X.F1 / X.sec.clip(lower=0.1)
X['f2_rate'] = X.F2 / X.sec.clip(lower=0.1)
X['sw_rate'] = X.box_sw / X.sec.clip(lower=0.1)
X['any_f1'] = (X.F1 > 0).astype(float)
X['any_f2'] = (X.F2 > 0).astype(float)
X.to_pickle(f'{W}/wobrates_{EST}.pkl')
MET = ['hf', 'hf_ex', 'ac1', 'f1_rate', 'any_f1', 'f2_rate', 'any_f2', 'exrev', 'sw_rate', 'p_sd']


def contrast(A, B, key, strat, n=4000, seed=11):
    """B - A: diff of means, bootstrap over takeoffs within arm, permutation within strata."""
    a = A[key].dropna()
    bb = B[key].dropna()
    if len(a) < 3 or len(bb) < 3:
        return np.nan, np.nan, np.nan, np.nan, len(a), len(bb)
    rng = np.random.default_rng(seed)
    d0 = bb.mean() - a.mean()
    bs = [rng.choice(bb.values, len(bb)).mean() - rng.choice(a.values, len(a)).mean() for _ in range(n)]
    C = pd.concat([A[[key, strat]].assign(g=0), B[[key, strat]].assign(g=1)]).dropna()
    v = C[key].values
    g0 = C.g.values
    groups = [np.where(C[strat].values == s)[0] for s in np.unique(C[strat].values)]
    cnt = 0
    for _ in range(n):
        g = g0.copy()
        for ix in groups:
            g[ix] = rng.permutation(g0[ix])
        d = v[g == 1].mean() - v[g == 0].mean()
        cnt += abs(d) >= abs(d0) - 1e-12
    return d0, np.quantile(bs, 0.025), np.quantile(bs, 0.975), (cnt + 1) / (n + 1), len(a), len(bb)


if __name__ == '__main__':
    pd.set_option('display.width', 220)
    print(f'estimator {EST}. Per-batch per-setting means over takeoffs (flight metrics need >= 8 flight stills)')
    X['setting'] = 'TS' + X.tsens.astype(int).map('{:+d}'.format) + ' AD' + X.ad.astype(int).map('{:+d}'.format)
    print(
        X.groupby(['batch', 'setting'])[['sec'] + MET]
        .agg(['mean'])
        .round(3)
        .droplevel(1, axis=1)
        .assign(n=X.groupby(['batch', 'setting']).size())
        .to_string()
    )
    # block ids for batch14: runs of the same A/D in time order
    X['block'] = 0
    for b, g in X.groupby('batch'):
        g = g.sort_values('t0')
        blk = (g.ad != g.ad.shift()).cumsum()
        X.loc[g.index, 'block'] = blk
    X['strat'] = X.scen.astype(str)
    X['strat_blk'] = X.scen.astype(str) + '_' + X.block.astype(str)
    print('\nContrasts (B - A), mean diff [95% bootstrap CI], permutation p stratified by flight type')
    cons = [
        ('batch13', 'ad', -2, 2, 'strat'),
        ('batch13', 'ad', -2, 0, 'strat'),
        ('batch14', 'ad', -2, 2, 'strat'),
        ('batch15', 'tsens', -2, 2, 'strat'),
        ('batch7', 'tsens', -2, 2, 'strat'),
        ('batch7', 'ad', -2, 2, 'strat'),
    ]
    out = []
    for b, col, va, vb, st in cons:
        g = X[X.batch == b]
        if col == 'ad' and b == 'batch7':
            g = g[g.tsens == 0]
        if col == 'tsens' and b == 'batch7':
            g = g[g.ad == 0]
        A = g[g[col] == va]
        B = g[g[col] == vb]
        for k in MET:
            d, lo, hi, p, na, nb = contrast(A, B, k, st)
            out.append(
                dict(
                    batch=b,
                    contrast=f'{col} {va:+d} -> {vb:+d}',
                    metric=k,
                    nA=na,
                    nB=nb,
                    A=A[k].mean(),
                    B=B[k].mean(),
                    diff=d,
                    lo=lo,
                    hi=hi,
                    p=p,
                )
            )
    # A/D across batches 10-12 (sessions confounded with distance)
    g = X[X.batch.isin(['batch10', 'batch11', 'batch12'])]
    for va, vb in ((-2, 2), (0, 2)):
        A = g[g.ad == va]
        B = g[g.ad == vb]
        for k in MET:
            d, lo, hi, p, na, nb = contrast(A, B, k, 'strat')
            out.append(
                dict(
                    batch='b10-12',
                    contrast=f'ad {va:+d} -> {vb:+d} (x-session)',
                    metric=k,
                    nA=na,
                    nB=nb,
                    A=A[k].mean(),
                    B=B[k].mean(),
                    diff=d,
                    lo=lo,
                    hi=hi,
                    p=p,
                )
            )
    O = pd.DataFrame(out)
    print(O.round(3).to_string(index=False))
    m = O.p.notna().sum()
    print(f'\n{m} tests; Bonferroni 0.05/{m} = {0.05 / m:.4f}; smallest p = {O.p.min():.4f}')
    O.to_csv(f'{W}/wobrates_{EST}_contrasts.csv', index=False)
