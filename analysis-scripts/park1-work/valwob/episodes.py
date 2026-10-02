"""Validator's own wobble episode detector (from the prereg text, not the analyst's code).
Flight = t_ms >= 0, bird_in, drop rule. Usable = box on (overlap >= .25, not frozen, single) and strip 'ok'.
F1: >= 3 consecutive steps between consecutive usable flight stills, alternating sign, each >= THR mm.
F2: 3-median of usable z_focus; extremum = strict local max/min over +-2 with >= 12 mm drop on both sides within +-6;
    explained if the 3-median head has a same-sign extremum (>= 8 mm) within +-5, box-driven if the 3-median box
    depth has one (>= 12 mm) within +-3; episode = >= 2 unexplained reversals within 500 ms.
EXIF bin index aligned with lag LAG (EXIF of still k+2 <-> strip of still k by default).
Outputs ep.pkl (episodes), fl.pkl (flight still table with sequence index)."""

import sys

sys.path.insert(0, '.')
from vlib import *

BINS = sorted(pd.read_pickle('S.pkl').fd_lo.dropna().unique())


def extrema(z, prom, win):
    out = []
    n = len(z)
    for i in range(n):
        if not np.isfinite(z[i]):
            continue
        L = z[max(0, i - win) : i]
        Rr = z[i + 1 : i + 1 + win]
        L = L[np.isfinite(L)]
        Rr = Rr[np.isfinite(Rr)]
        if len(L) < 2 or len(Rr) < 2:
            continue
        nb = z[max(0, i - 2) : i + 3]
        nb = nb[np.isfinite(nb)]
        for s in (1, -1):
            if s * z[i] >= (s * nb).max() and s * z[i] - (s * L).min() >= prom and s * z[i] - (s * Rr).min() >= prom:
                if out and out[-1][1] == s and out[-1][0] >= i - 1:
                    continue
                out.append((i, s))
    return out


def med3(x):
    x = np.asarray(x, float)
    y = np.full(len(x), np.nan)
    for i in range(1, len(x) - 1):
        w = x[i - 1 : i + 2]
        if np.isfinite(w).all():
            y[i] = np.median(w)
    return y


def head_revs(t, zh, prom=40, win=300):
    out = []
    for i in range(len(t)):
        for s in (1, -1):
            v = s * zh
            lo = (t >= t[i] - win) & (t < t[i])
            hi = (t > t[i]) & (t <= t[i] + win)
            if lo.sum() < 4 or hi.sum() < 4 or not np.isfinite(v[i]):
                continue
            if (
                v[i] <= np.nanmin(v[lo])
                and v[i] <= np.nanmin(v[hi])
                and np.nanmax(v[lo]) - v[i] >= prom
                and np.nanmax(v[hi]) - v[i] >= prom
            ):
                out.append(t[i])
    return out


def build(S, thr=10, zcol='zf', lag=-2, lag_by_batch=None):
    S = S.copy()
    S['fdb'] = np.searchsorted(BINS, S.fd_lo.values)  # bin index
    EP, FL = [], []
    for tk, h in S.groupby('tk', sort=False):
        b = h.batch.iloc[0]
        L = lag_by_batch[b] if lag_by_batch else lag
        h = h.reset_index(drop=True)
        n = len(h)
        fb = h.fdb.values.astype(float)
        fm = h.fdm.values
        exb = np.full(n, np.nan)
        exm = np.full(n, np.nan)
        for k in range(n):
            if 0 <= k - L < n:
                exb[k] = fb[k - L]
                exm[k] = fm[k - L]
        h['exb'] = exb
        h['exm'] = exm
        F = flight_keep(h[h.fly])
        if len(F) < 8:
            continue
        F = F.copy()
        F['j'] = np.arange(len(F))
        use = F.on.values & np.isfinite(F[zcol].values)
        z = np.where(use, F[zcol].values, np.nan)
        t = F.t_ms.values.astype(float)
        zh = F.z_head_mm.values.astype(float)
        zb = np.where(F.on.values, F.z_box_mm.values, np.nan).astype(float)
        hr = head_revs(t, zh)
        F['use'] = use
        F['z'] = z
        F['after_rev'] = [any(0 <= tt - x <= 400 for x in hr) for tt in t]
        F['ep'] = ''
        # F1
        d = np.diff(z)
        runs = []
        st = None
        cnt = 0
        for k in range(len(d)):
            ok = np.isfinite(d[k]) and abs(d[k]) >= thr
            if ok and cnt > 0 and np.sign(d[k]) != np.sign(d[k - 1]):
                cnt += 1
            else:
                if cnt >= 3:
                    runs.append((st, st + cnt))  # stills st .. st+cnt
                cnt, st = (1, k) if ok else (0, None)
        if cnt >= 3:
            runs.append((st, st + cnt))
        for a, c in runs:
            EP.append(
                dict(
                    tk=tk,
                    batch=b,
                    kind='F1',
                    a=a,
                    c=c,
                    t0=t[a],
                    t1=t[c],
                    file0=F.file.iloc[a],
                    file1=F.file.iloc[c],
                    amp=np.nanmax(np.abs(np.diff(z[a : c + 1]))),
                    nsteps=c - a,
                )
            )
            F.iloc[a : c + 1, F.columns.get_loc('ep')] = F.ep.iloc[a : c + 1] + 'F1'
        # F2
        zs, hs, bs = med3(z), med3(zh), med3(zb)
        lx = extrema(zs, 12, 6)
        hx = extrema(hs, 8, 6)
        bx = extrema(bs, 12, 6)
        un = [
            (i, s)
            for i, s in lx
            if not any(abs(i - j) <= 5 and s2 == s for j, s2 in hx)
            and not any(abs(i - j) <= 3 and s2 == s for j, s2 in bx)
        ]
        k = 0
        while k < len(un):
            m = k
            while m + 1 < len(un) and t[un[m + 1][0]] - t[un[k][0]] <= 500:
                m += 1
            if m > k:
                a, c = un[k][0], un[m][0]
                EP.append(
                    dict(
                        tk=tk,
                        batch=b,
                        kind='F2',
                        a=a,
                        c=c,
                        t0=t[a],
                        t1=t[c],
                        file0=F.file.iloc[a],
                        file1=F.file.iloc[c],
                        amp=np.nanmax(zs[max(0, a - 2) : c + 3]) - np.nanmin(zs[max(0, a - 2) : c + 3]),
                        nsteps=m - k + 1,
                    )
                )
                F.iloc[a : c + 1, F.columns.get_loc('ep')] = F.ep.iloc[a : c + 1] + 'F2'
                k = m + 1
            else:
                k += 1
        F['n_lx'] = len(lx)
        F['n_hx'] = len(hx)
        FL.append(F)
    return pd.DataFrame(EP), pd.concat(FL, ignore_index=True)


if __name__ == '__main__':
    S = pd.read_pickle('S.pkl')
    E, FL = build(S)
    E.to_pickle('ep.pkl')
    FL.to_pickle('fl.pkl')
    print('episodes', len(E))
    print(E.groupby(['batch', 'kind']).size().unstack(fill_value=0).to_string())
    # box-on seconds and takeoffs with any episode
    on_s = FL.groupby('batch').on.sum() / 30.0
    tkany = E.groupby('batch').tk.nunique()
    ntk = FL.groupby('batch').tk.nunique()
    print(
        pd.DataFrame(
            dict(
                on_s=on_s.round(1),
                tk=ntk,
                tk_any=tkany,
                F1_per_s=(E[E.kind == 'F1'].groupby('batch').size() / on_s).round(3),
                F2_per_s=(E[E.kind == 'F2'].groupby('batch').size() / on_s).round(3),
            )
        ).to_string()
    )
    s2 = FL.batch.isin(SIM2)
    e2 = E.batch.isin(SIM2)
    print(
        'bird-sim2: takeoffs',
        FL[s2].tk.nunique(),
        'with any episode',
        E[e2].tk.nunique(),
        'F1',
        (E[e2].kind == 'F1').sum(),
        'F2',
        (E[e2].kind == 'F2').sum(),
        'box-on s',
        round(FL[s2].on.sum() / 30, 1),
        'per s',
        round(e2.sum() / (FL[s2].on.sum() / 30), 3),
    )
