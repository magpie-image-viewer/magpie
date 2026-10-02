"""Wobble episodes and outlier flags per still / takeoff, definitions as in prereg.txt.
python3 wobble.py [cen]   ('cen' = use the centroid strip estimator instead of af_bird's argmax)
-> wob_<est>_tk.pkl (per takeoff), wob_<est>_ep.pkl (episodes), wob_<est>_still.pkl (per still flags), text summary"""

import sys
from lib import *

EST = sys.argv[1] if len(sys.argv) > 1 else 'af'
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
PAGE = dict(batch7=4, batch15=4, batch10=5, batch11=5, batch12=5, batch13=5, batch14=5)


def compress(seq):
    out = []
    for x in seq:
        if np.isfinite(x) and (not out or x != out[-1]):
            out.append(x)
    return out


def has_rev(seq):
    c = compress(seq)
    return any((c[i] - c[i - 1]) * (c[i + 1] - c[i]) < 0 for i in range(1, len(c) - 1))


def exif_class(ex, pr, a, b):
    """EXIF (aligned) and strip-predicted bin sequences over stills a-1 .. b+1."""
    lo, hi = max(0, a - 1), min(len(ex), b + 2)
    e, p = ex[lo:hi], pr[lo:hi]
    ce = compress(e)
    cls = 'CONFIRMED' if has_rev(e) else ('PARTIAL' if len(ce) > 1 else ('FLAT' if len(ce) == 1 else 'NA'))
    return cls, has_rev(p), len(compress(p)) > 1


def extrema(z, prom, win):
    """indices of local extrema of z (NaN-aware) with >= prom on both sides within +-win; -> list of (i, +1 max / -1 min)"""
    out = []
    n = len(z)
    for i in range(n):
        if not np.isfinite(z[i]):
            continue
        L = z[max(0, i - win) : i]
        Rr = z[i + 1 : i + 1 + win]
        L, Rr = L[np.isfinite(L)], Rr[np.isfinite(Rr)]
        if len(L) < 2 or len(Rr) < 2:
            continue
        nb = z[max(0, i - 2) : i + 3]
        nb = nb[np.isfinite(nb)]
        for s in (1, -1):
            if s * z[i] >= (s * nb).max() and s * z[i] - (s * L).min() >= prom and s * z[i] - (s * Rr).min() >= prom:
                if not out or out[-1][0] < i - 1 or out[-1][1] != s:
                    out.append((i, s))
    return out


def med3(x):
    return pd.Series(x).rolling(3, center=True, min_periods=3).median().values


def head_reversals(t, zh, prom=40, win=300):
    """rev.py-style depth reversals of the head (t in ms): -> list of t_turn"""
    out = []
    for i in range(2, len(t) - 2):
        for s in (1, -1):
            v = s * zh
            lo = (t >= t[i] - win) & (t < t[i])
            hi = (t > t[i]) & (t <= t[i] + win)
            if lo.sum() < 4 or hi.sum() < 4:
                continue
            if (
                v[i] <= v[lo].min()
                and v[i] <= v[hi].min()
                and v[lo].max() - v[i] >= prom
                and v[hi].max() - v[i] >= prom
            ):
                out.append(t[i])
    return out


def main():
    S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
    S = S.sort_values(['batch', 'tk', 'ts', 'file']).reset_index(drop=True)
    if EST == 'af':
        S['zf'] = S.zf_ok
    else:
        S['zf'] = np.where(S['st_' + EST] == 'ok', S['z_' + EST], np.nan)
    # strip-predicted EXIF bin for this estimator (per-batch fit)
    from stills import EDGES

    S['pred_bin'] = np.nan
    for b, g in S.groupby('batch'):
        m = np.isfinite(g.zf) & g.fd_mid.notna()
        c = np.polyfit(g.zf[m], g.fd_mid[m], 1)
        S.loc[g.index, 'pred_bin'] = np.where(
            np.isfinite(g.zf), np.searchsorted(EDGES, np.polyval(c, g.zf) / 1000) - 1, np.nan
        )
    TK, EP, ST = [], [], []
    for tk, h in S.groupby('tk', sort=False):
        b = h.batch.iloc[0]
        L = LAG[b]
        h = h.reset_index(drop=True)
        n = len(h)
        # EXIF aligned to the strip: strip still j <-> EXIF still j - L
        fb = h.fd_bin.values.astype(float)
        ex = np.full(n, np.nan)
        for j in range(n):
            if 0 <= j - L < n:
                ex[j] = fb[j - L]
        h['ex_al'] = ex
        rec = dict(
            tk=tk,
            batch=b,
            file0=h.file.iloc[0],
            t0=h.ts.iloc[0],
            ad=h.ad.iloc[0],
            tsens=h.tsens.iloc[0],
            scen=int(h.scen.mode().iloc[0]),
            fnum=h.fnum.iloc[0],
            zh=h.z_head_mm.median(),
            dof=h.dof_mm.median(),
            turn=h.screen_turn.median(),
            n=n,
        )
        # ---- perched
        P = h[h.phase == 'perch']
        zp = P.zf.values
        rec['p_n'] = int(np.isfinite(zp).sum())
        if rec['p_n'] >= 5:
            zz = zp[np.isfinite(zp)]
            d = np.diff(zz)
            rec['p_sd'] = zz.std(ddof=1)
            rec['p_maxstep'] = np.abs(d).max()
            rec['p_range'] = np.ptp(zz)
            rec['p_rev'] = int(
                sum((d[i] * d[i + 1] < 0) and abs(d[i]) >= 10 and abs(d[i + 1]) >= 10 for i in range(len(d) - 1))
            )
            rec['p_exif_rev'] = has_rev(P.ex_al.values)
            rec['p_exif_nchg'] = len(compress(P.ex_al.values)) - 1
            rec['p_pred_rev'] = has_rev(P.pred_bin.values)
            rec['p_headrange'] = np.ptp(P.z_head_mm.dropna().values) if P.z_head_mm.notna().sum() else np.nan
        # ---- flight, validator drop rule
        F = h[h.phase == 'fly']
        keep = []
        last = -1
        for idx, r in F.iterrows():
            if r.t_ms > last:
                keep.append(idx)
                last = r.t_ms
        nonadv = len(F) - len(keep)
        cam = h.ts.astype('int64').values / 1e6
        tt = h.t_ms.values
        jumps = int(
            sum(
                (tt[i] - tt[i - 1] > 120)
                and (cam[i] - cam[i - 1] < 50)
                and h.phase.iloc[i] == 'fly'
                and h.phase.iloc[i - 1] == 'fly'
                for i in range(1, n)
            )
        )
        F = h.loc[keep]
        rec.update(f_n=len(F), f_nonadv=nonadv, f_jumps=jumps, fmt_bad=int((h.code_fmt != PAGE[b]).sum()))
        rec['garbage'] = (
            bool((len(F) + nonadv) and (nonadv / max(1, len(F) + nonadv) >= 0.10 or jumps >= 3))
            or len(F) < 8
            or rec['fmt_bad'] > 0
        )
        if len(F) < 8:
            TK.append(rec)
            continue
        on = F.on.values
        z = np.where(on, F.zf.values, np.nan)
        zh = F.z_head_mm.values.astype(float)
        zb = np.where(on, F.z_box_mm.values, np.nan).astype(float)
        t = F.t_ms.values.astype(float)
        exf = F.ex_al.values
        prf = F.pred_bin.values
        rel = F.af_box_rel.values
        rec['f_on'] = on.mean()
        rec['f_use'] = np.isfinite(z).sum()
        # box switches head <-> body among consecutive box-on stills
        sw = [
            i
            for i in range(1, len(F))
            if on[i]
            and on[i - 1]
            and np.isfinite(rel[i])
            and np.isfinite(rel[i - 1])
            and (rel[i] < 0.8) != (rel[i - 1] < 0.8)
        ]
        rec['box_sw'] = len(sw)
        # head depth reversals (rev.py definition)
        hr = head_reversals(t, zh)
        rec['head_rev'] = len(hr)
        # ---- F1 fast zig-zag
        d = np.diff(z)
        i = 0
        runs = []
        cur = 0
        st = 0
        for k in range(len(d)):
            ok = np.isfinite(d[k]) and abs(d[k]) >= 10
            if ok and cur > 0 and np.sign(d[k]) != np.sign(d[k - 1]):
                cur += 1
            elif ok:
                if cur >= 3:
                    runs.append((st, k - 1))
                cur, st = 1, k
            else:
                if cur >= 3:
                    runs.append((st, k - 1))
                cur = 0
        if cur >= 3:
            runs.append((st, len(d) - 1))
        for a, c in runs:  # steps a..c -> stills a..c+1
            cls, prev_, prchg = exif_class(exf, prf, a, c + 1)
            win = slice(a, c + 2)
            zbw = zb[win]
            db = np.diff(zbw)
            dz = np.diff(z[win])
            same = np.nanmean(np.sign(db) == np.sign(dz)) if np.isfinite(db).any() else np.nan
            swin = any(a <= s <= c + 1 for s in sw)
            EP.append(
                dict(
                    tk=tk,
                    batch=b,
                    kind='F1',
                    i0=a,
                    i1=c + 1,
                    file0=F.file.iloc[a],
                    file1=F.file.iloc[c + 1],
                    t0=t[a],
                    t1=t[c + 1],
                    nsteps=c - a + 1,
                    amp=np.nanmax(np.abs(dz)),
                    exif=cls,
                    pred_rev=prev_,
                    box_follow=same,
                    box_switch=swin,
                    zb_amp=np.nanmax(np.abs(db)) if np.isfinite(db).any() else np.nan,
                    after_rev=any(0 <= t[a] - x <= 400 for x in hr),
                    ad=rec['ad'],
                    tsens=rec['tsens'],
                    scen=rec['scen'],
                    u=np.nanmedian(F.focus_u.values[win]),
                    zf=np.nanmedian(z[win]),
                    p_width=np.nanmedian(F.p_width.values[win]),
                    p_2nd=np.nanmax(F.p_2nd.values[win]),
                    files=';'.join(F.file.values[win]),
                )
            )
        rec['F1'] = len(runs)
        # ---- F2 slow hunting
        zs, hs, bs = med3(z), med3(zh), med3(zb)
        lx = extrema(zs, 12, 6)
        hx = extrema(hs, 8, 6)
        bx = extrema(bs, 12, 6)
        unexp = []
        for i_, s in lx:
            expl = any(abs(i_ - j) <= 5 and s2 == s for j, s2 in hx)
            boxd = any(abs(i_ - j) <= 3 and s2 == s for j, s2 in bx)
            if not expl and not boxd:
                unexp.append((i_, s))
            ST.append(
                dict(
                    tk=tk,
                    batch=b,
                    file=F.file.iloc[i_],
                    i=i_,
                    t=t[i_],
                    kind='lensrev',
                    s=s,
                    explained=expl,
                    boxdriven=boxd,
                    after_rev=any(0 <= t[i_] - x <= 400 for x in hr),
                )
            )
        rec['lens_rev'] = len(lx)
        rec['lens_rev_unexp'] = len(unexp)
        hunts = []
        k = 0
        while k < len(unexp):
            m = k
            while m + 1 < len(unexp) and t[unexp[m + 1][0]] - t[unexp[k][0]] <= 500:
                m += 1
            if m > k:
                hunts.append((unexp[k][0], unexp[m][0], m - k + 1))
                k = m + 1
            else:
                k += 1
        for a, c, nr in hunts:
            cls, prev_, prchg = exif_class(exf, prf, a, c)
            win = slice(max(0, a - 2), c + 3)
            EP.append(
                dict(
                    tk=tk,
                    batch=b,
                    kind='F2',
                    i0=a,
                    i1=c,
                    file0=F.file.iloc[a],
                    file1=F.file.iloc[c],
                    t0=t[a],
                    t1=t[c],
                    nsteps=nr,
                    amp=np.nanmax(zs[win]) - np.nanmin(zs[win]),
                    exif=cls,
                    pred_rev=prev_,
                    box_switch=any(a - 2 <= s <= c + 2 for s in sw),
                    after_rev=any(0 <= t[a] - x <= 400 for x in hr),
                    ad=rec['ad'],
                    tsens=rec['tsens'],
                    scen=rec['scen'],
                    u=np.nanmedian(F.focus_u.values[win]),
                    zf=np.nanmedian(z[win]),
                    p_width=np.nanmedian(F.p_width.values[win]),
                    p_2nd=np.nanmax(F.p_2nd.values[win]),
                    files=';'.join(F.file.values[win]),
                )
            )
        rec['F2'] = len(hunts)
        # ---- outliers per still (flight, box on)
        fs = F.focus_state.values
        o1 = on & np.isfinite(z) & np.isfinite(exf) & (np.abs(exf - prf) >= 2)
        o2 = on & (fs == 'edge')
        o3 = on & ~np.isin(fs, ['ok', 'edge'])
        dzb = np.abs(np.where(on, F.zf.values, np.nan) - zb)
        far = np.nan_to_num(dzb) >= 40
        o5 = np.zeros(len(F), bool)
        k = 0
        while k < len(F):
            if far[k]:
                m = k
                while m + 1 < len(F) and far[m + 1]:
                    m += 1
                if m - k + 1 >= 3 and not any(0 <= t[k] - x <= 400 for x in hr):
                    o5[k : m + 1] = True
                k = m + 1
            else:
                k += 1
        rec.update(
            o1=int(o1.sum()),
            o2=int(o2.sum()),
            o3=int(o3.sum()),
            o5=int(o5.sum()),
            o5_run=bool(o5.any()),
            frozen=int((F.af_frozen == 1).sum()),
            n_on=int(on.sum()),
        )
        for j in np.where(o1 | o2 | o3 | o5)[0]:
            ST.append(
                dict(
                    tk=tk,
                    batch=b,
                    file=F.file.iloc[j],
                    i=j,
                    t=t[j],
                    kind='outlier',
                    o1=bool(o1[j]),
                    o2=bool(o2[j]),
                    o3=bool(o3[j]),
                    o5=bool(o5[j]),
                    zf=F.zf.iloc[j],
                    zb=zb[j],
                    zh=zh[j],
                    ex=exf[j],
                    pr=prf[j],
                )
            )
        TK.append(rec)
    T = pd.DataFrame(TK)
    E = pd.DataFrame(EP)
    X = pd.DataFrame(ST)
    T['x1'] = T.garbage | (((T.o1 + T.o2) / T.n_on.clip(lower=1)) >= 0.20)
    T.to_pickle(f'{W}/wob_{EST}_tk.pkl')
    E.to_pickle(f'{W}/wob_{EST}_ep.pkl')
    X.to_pickle(f'{W}/wob_{EST}_still.pkl')
    return T, E, X


if __name__ == '__main__':
    T, E, X = main()
    pd.set_option('display.width', 220)
    pd.set_option('display.max_columns', 40)
    print(f'estimator: {EST}; takeoffs {len(T)}; episodes {len(E)}')
    print('\n== Perched (t_ms<0), takeoffs with >=5 strip-ok perched stills')
    P = T[T.p_n >= 5]
    print(
        P.groupby('batch')
        .agg(
            tk=('tk', 'size'),
            sd_med=('p_sd', 'median'),
            sd_q90=('p_sd', lambda x: x.quantile(0.9)),
            maxstep_med=('p_maxstep', 'median'),
            maxstep_max=('p_maxstep', 'max'),
            wob=('p_rev', lambda x: (x >= 2).sum()),
            rev1=('p_rev', lambda x: (x == 1).sum()),
            exif_rev=('p_exif_rev', 'sum'),
            pred_rev=('p_pred_rev', 'sum'),
            exif_chg=('p_exif_nchg', lambda x: (x > 0).sum()),
        )
        .round(1)
        .to_string()
    )
    print('\n== Flight episodes by batch and kind: n, takeoffs, EXIF class, box switch, after head reversal')
    if len(E):
        g = E.groupby(['batch', 'kind'])
        print(
            pd.concat(
                [
                    g.size().rename('n'),
                    g.tk.nunique().rename('tk'),
                    g.exif.value_counts().unstack(fill_value=0),
                    g.pred_rev.sum().rename('pred_rev'),
                    g.box_switch.sum().rename('box_sw'),
                    g.after_rev.sum().rename('after_rev'),
                    g.amp.median().rename('amp_med'),
                ],
                axis=1,
            ).to_string()
        )
    print('\n== Per batch takeoff counts')
    print(
        T.groupby('batch')
        .agg(
            tk=('tk', 'size'),
            F1_tk=('F1', lambda x: (x > 0).sum()),
            F2_tk=('F2', lambda x: (x > 0).sum()),
            lensrev=('lens_rev', 'sum'),
            unexp=('lens_rev_unexp', 'sum'),
            headrev=('head_rev', 'sum'),
            box_sw=('box_sw', 'sum'),
            garbage=('garbage', 'sum'),
            x1=('x1', 'sum'),
            o1=('o1', 'sum'),
            o2=('o2', 'sum'),
            o3=('o3', 'sum'),
            o5_tk=('o5_run', 'sum'),
            n_on=('n_on', 'sum'),
        )
        .to_string()
    )
