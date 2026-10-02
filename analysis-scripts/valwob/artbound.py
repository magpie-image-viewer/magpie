"""Artefact-share bound for F1 steps: share of steps with a (lag-2) EXIF bin change, F1 vs ordinary continuing steps,
matched on batch x step size x head-depth tercile (EXIF bins widen with distance); also by depth tercile."""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import BINS

S = pd.read_pickle('S.pkl')
FL = pd.read_pickle('fl.pkl')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values).astype(float)
seqs = {tk: h.reset_index(drop=True) for tk, h in S.groupby('tk', sort=False)}
st = []
for tk, h in FL[FL.batch.isin(SIM2)].groupby('tk'):
    hh = seqs[tk]
    F = flight_keep(hh[hh.fly])
    idx = F.index.values
    z = h.z.values
    ep = h.ep.values
    zh = h.z_head_mm.values
    for k in range(1, len(h)):
        d = z[k] - z[k - 1]
        if not np.isfinite(d) or abs(d) < 10:
            continue
        i0, i1 = idx[k - 1], idx[k]
        if i1 + 2 >= len(hh):
            continue
        de = hh.fdb[i1 + 2] - hh.fdb[i0 + 2]
        nxt = z[k + 1] - z[k] if k + 1 < len(h) else np.nan
        st.append(
            dict(
                tk=tk,
                batch=h.batch.iloc[0],
                d=abs(d),
                zh=zh[k],
                moved=de != 0,
                f1=('F1' in ep[k]) and ('F1' in ep[k - 1]),
                cont=(not ep[k]) and (not ep[k - 1]) and np.isfinite(nxt) and np.sign(nxt) == np.sign(d),
            )
        )
st = pd.DataFrame(st)
st['sb'] = pd.cut(st.d, [10, 15, 20, 30, 1000], right=False)
st['zt'] = st.groupby('batch').zh.transform(lambda x: pd.qcut(x, 3, labels=['near', 'mid', 'far']))


def ratio(df, keys=('batch', 'sb', 'zt')):
    o = df[df.cont].groupby(list(keys), observed=True).moved.mean()
    f = df[df.f1]
    exp = np.array([o.get(tuple(r), np.nan) for r in f[list(keys)].values])
    return f.moved.mean() / np.nanmean(exp)


r0, lo, hi = boot_tk(st, ratio, n=1000)
print(
    f'F1/ordinary EXIF-moved ratio matched on batch x size x depth tercile: {r0:.2f} [{lo:.2f}, {hi:.2f}] -> artefact share <= {max(0, 1 - lo):.2f}'
)
for zt in ('near', 'mid', 'far'):
    q = st[st.zt == zt]
    r0, lo, hi = boot_tk(q, lambda d: ratio(d, ('batch', 'sb')), n=500)
    print(
        f'   {zt}: F1 steps {q.f1.sum()}, moved {q[q.f1].moved.mean():.2f}; ordinary moved {q[q.cont].moved.mean():.2f}; ratio {r0:.2f} [{lo:.2f}, {hi:.2f}]'
    )
