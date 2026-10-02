"""Claim 1: perched stills. SD, reversals, the two zig-zags, EXIF bin reversals while perched (lag -2) and whether they are
bin-edge dithering (strip-predicted fd within a few mm of a bin edge)."""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import BINS

S = pd.read_pickle('S.pkl')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values).astype(float)
EDG = np.array(sorted(set(S.fd_lo.dropna()) | set(S.fd_hi.dropna()))) * 1000
fit = {}
for b, g in S.groupby('batch'):
    X, Y = [], []
    for tk, h in g.groupby('tk'):
        z = h.zf.values
        e = h.fdm.values
        X += list(z[:-2])
        Y += list(e[2:])
    X, Y = np.array(X), np.array(Y)
    m = np.isfinite(X) & np.isfinite(Y)
    fit[b] = np.polyfit(X[m], Y[m], 1)


def comp(s):
    o = []
    for x in s:
        if np.isfinite(x) and (not o or x != o[-1]):
            o.append(x)
    return o


rows = []
for tk, h in S.groupby('tk', sort=False):
    h = h.reset_index(drop=True)
    b = h.batch.iloc[0]
    P = h.index[h.perch.values]
    if len(P) == 0:
        continue
    z = h.zf.values[P]
    zz = z[np.isfinite(z)]
    if len(zz) < 5:
        continue
    d = np.diff(zz)
    rev = sum(d[i] * d[i + 1] < 0 and abs(d[i]) >= 10 and abs(d[i + 1]) >= 10 for i in range(len(d) - 1))
    ex = [h.fdb[i + 2] if i + 2 < len(h) else np.nan for i in P]  # lag -2: EXIF of still i+2 <-> strip of still i
    ex0 = list(h.fdb.values[P])
    c = comp(ex)
    c0 = comp(ex0)
    exrev = any((c[i] - c[i - 1]) * (c[i + 1] - c[i]) < 0 for i in range(1, len(c) - 1))
    exrev0 = any((c0[i] - c0[i - 1]) * (c0[i + 1] - c0[i]) < 0 for i in range(1, len(c0) - 1))
    pf = np.polyval(fit[b], np.nanmedian(zz))
    edge_mm = np.min(np.abs(EDG - pf))
    rows.append(
        dict(
            tk=tk,
            batch=b,
            n=len(zz),
            sd=zz.std(ddof=1),
            rng=np.ptp(zz),
            rev=rev,
            exrev=exrev,
            exrev0=exrev0,
            nchg=len(c) - 1,
            edge_mm=edge_mm,
            zh_sd=np.nanstd(h.z_head_mm.values[P], ddof=1),
            err_sd=np.nanstd(h.zf.values[P] - h.z_head_mm.values[P], ddof=1),
            file0=h.file.iloc[P[0]],
            ad=h.AFAccelDecelTracking.iloc[0],
            ts=h.AFTrackingSensitivity.iloc[0],
        )
    )
P = pd.DataFrame(rows)
print(
    P.groupby('batch')
    .agg(
        tk=('tk', 'size'),
        sd_med=('sd', 'median'),
        sd_q90=('sd', lambda x: x.quantile(0.9)),
        err_sd_med=('err_sd', 'median'),
        zh_sd_med=('zh_sd', 'median'),
        wob=('rev', lambda x: (x >= 2).sum()),
        exif_rev_lag2=('exrev', 'sum'),
        exif_rev_lag0=('exrev0', 'sum'),
        n_med=('n', 'median'),
    )
    .round(2)
    .to_string()
)
print('total sequences', len(P), '; zig-zags', (P.rev >= 2).sum())
print(P[P.rev >= 2][['tk', 'file0', 'n', 'sd', 'rev', 'exrev', 'nchg', 'ad', 'ts']].to_string(index=False))
q = P[P.exrev]
print(
    f'\nperched EXIF bin reversals (lag -2): {len(q)} sequences; strip range in them median {q.rng.median():.0f} mm; '
    f'strip-predicted distance to the nearest bin edge: median {q.edge_mm.median():.1f} mm vs {P[~P.exrev].edge_mm.median():.1f} mm in the others'
)
print(
    '   share of reversing sequences with the predicted fd within 5 mm of an edge:',
    round((q.edge_mm <= 5).mean(), 2),
    'vs others',
    round((P[~P.exrev].edge_mm <= 5).mean(), 2),
)
print(q[['tk', 'file0', 'n', 'sd', 'rng', 'nchg', 'edge_mm']].round(1).to_string(index=False))

print('\nperched SD / range by sequence length (all batches)')
P['nb'] = pd.cut(P.n, [4, 7, 14, 60])
print(
    P.groupby('nb', observed=True)
    .agg(
        seq=('tk', 'size'),
        sd_med=('sd', 'median'),
        err_sd_med=('err_sd', 'median'),
        rng_med=('rng', 'median'),
        rng_max=('rng', 'max'),
        exif_rev=('exrev', 'mean'),
    )
    .round(2)
    .to_string()
)
print(
    P[P.n >= 15]
    .sort_values('rng', ascending=False)
    .head(8)[['tk', 'file0', 'n', 'sd', 'err_sd', 'rng', 'nchg', 'exrev']]
    .round(1)
    .to_string(index=False)
)
