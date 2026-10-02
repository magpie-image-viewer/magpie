"""Claim 5 part 1: outlier classes O1-O5, O7 recomputed (own code), per batch and per setting."""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import BINS, head_revs

S = pd.read_pickle('S.pkl')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values).astype(float)
EDGES = np.array(BINS) * 1000
PAGE = dict(batch7=4, batch15=4, batch10=5, batch11=5, batch12=5, batch13=5, batch14=5)
ANALYST_LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)


def fitlag(g, L):
    X, Y = [], []
    for tk, h in g.groupby('tk'):
        z = h.zf.values
        e = h.fdm.values
        n = len(h)
        for k in range(n):
            if 0 <= k - L < n and np.isfinite(z[k]) and np.isfinite(e[k - L]):
                X.append(z[k])
                Y.append(e[k - L])
    return np.polyfit(X, Y, 1)


T = []
O1rows = []
for b, g in S.groupby('batch'):
    fits = {L: fitlag(g, L) for L in set([-2, ANALYST_LAG[b]])}
    for tk, h in g.groupby('tk', sort=False):
        h = h.reset_index(drop=True)
        n = len(h)
        Fall = h[h.fly]
        F = flight_keep(Fall)
        idx = F.index.values
        nonadv = len(Fall) - len(F)
        cam = h.cam_s.values
        tt = h.t_ms.values
        fl = h.fly.values
        jumps = sum(
            (tt[i] - tt[i - 1] > 120) and (cam[i] - cam[i - 1] < 0.050) and fl[i] and fl[i - 1] for i in range(1, n)
        )
        # O4 stills: non-advancing t_ms in camera order (flight) + stills after a jump
        o4 = nonadv + jumps
        fmt_bad = int((h.code_fmt != PAGE[b]).sum())
        rec = dict(
            tk=tk,
            batch=b,
            ad=h.AFAccelDecelTracking.iloc[0],
            ts=h.AFTrackingSensitivity.iloc[0],
            nfly=len(F),
            nonadv=nonadv,
            jumps=jumps,
            o4=o4,
            fmt_bad=fmt_bad,
        )
        rec['o7'] = (len(Fall) > 0 and (nonadv / max(1, len(Fall)) >= 0.10 or jumps >= 3)) or len(F) < 8 or fmt_bad > 0
        if len(F) >= 1:
            on = F.on.values
            fs = F.focus_state.values
            zf = F.zf.values
            zb = F.z_box_mm.values.astype(float)
            t = F.t_ms.values.astype(float)
            zh = F.z_head_mm.values.astype(float)
            for L, nm in ((-2, 'o1'), (ANALYST_LAG[b], 'o1_an')):
                ex = np.array([h.fdb[i - L] if 0 <= i - L < n else np.nan for i in idx])
                pb = np.where(
                    np.isfinite(zf), np.searchsorted(EDGES, np.polyval(fits[L], zf), side='right') - 1, np.nan
                )
                m = on & np.isfinite(pb) & np.isfinite(ex) & (np.abs(ex - pb) >= 2)
                rec[nm] = int(m.sum())
                if nm == 'o1':
                    for i in np.where(m)[0]:
                        O1rows.append(dict(batch=b, file=F.file.iloc[i], ex=ex[i], pb=pb[i], zf=zf[i]))
            rec['o2'] = int((on & (fs == 'edge')).sum())
            rec['o3'] = int((on & ~np.isin(fs, ['ok', 'edge'])).sum())
            rec['n_on'] = int(on.sum())
            hr = head_revs(t, zh) if len(F) >= 8 else []
            far = on & np.isfinite(zf) & (np.abs(zf - zb) >= 40)
            o5 = 0
            k = 0
            while k < len(F):
                if far[k]:
                    m_ = k
                    while m_ + 1 < len(F) and far[m_ + 1]:
                        m_ += 1
                    if m_ - k + 1 >= 3 and not any(0 <= t[k] - x <= 400 for x in hr):
                        o5 += m_ - k + 1
                    k = m_ + 1
                else:
                    k += 1
            rec['o5'] = o5
        T.append(rec)
T = pd.DataFrame(T)
T.to_pickle('outl_tk.pkl')
agg = T.groupby('batch').agg(
    tk=('tk', 'size'),
    o1=('o1', 'sum'),
    o1_an=('o1_an', 'sum'),
    o2=('o2', 'sum'),
    o2_tk=('o2', lambda x: (x > 0).sum()),
    o3=('o3', 'sum'),
    o4=('o4', 'sum'),
    o4_tk=('o4', lambda x: (x > 0).sum()),
    o5=('o5', 'sum'),
    o5_tk=('o5', lambda x: (x > 0).sum()),
    o7=('o7', 'sum'),
)
print(agg.to_string())
print('total', agg.sum().to_dict())
print('O7 takeoffs:', T[T.o7][['tk', 'nfly', 'nonadv', 'jumps', 'fmt_bad']].to_string(index=False))
print('O1 stills (lag -2 everywhere):', pd.DataFrame(O1rows).to_string(index=False))
T['x1'] = T.o7 | ((T.o1 + T.o2) / T.n_on.clip(lower=1) >= 0.20)
print('X1 takeoffs (own):', sorted(T[T.x1].tk))
print('\nper setting (takeoffs with any):')
for b, col in (('batch13', 'ad'), ('batch14', 'ad'), ('batch15', 'ts')):
    g = T[T.batch == b]
    for o in ('o2', 'o4', 'o5'):
        a = g[g[col] == -2]
        c = g[g[col] == 2]
        ka, kc = (a[o] > 0).sum(), (c[o] > 0).sum()
        print(
            f'   {b} {o}: -2 {ka}/{len(a)}  +2 {kc}/{len(c)}  Fisher p {fisher(ka, len(a) - ka, kc, len(c) - kc):.2f}'
        )
