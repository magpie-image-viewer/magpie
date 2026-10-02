"""Shared loaders / per-takeoff metrics for batch13 A/D analysis (bird-sim2, code_fmt 5)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, collections, numpy as np, warnings

warnings.filterwarnings('ignore')
CR3DIR = f'{PATHS.REPO}/cr3'
TYPES = {11: 'wander', 12: 'zigzag', 13: 'stop-go', 14: 'dart', 15: 'hover', 16: 'straight'}


def fl(r, k):
    v = r.get(k)
    try:
        return float(v) if v not in (None, '') else np.nan
    except ValueError:
        return np.nan


def load(batches):
    rows = []
    for b in batches:
        for r in csv.DictReader(open(f'{CR3DIR}/{b}/bird_frames.csv')):
            if r.get('status') != 'ok' or r.get('code_fmt') != '5':
                continue
            r['_b'] = b
            rows.append(r)
    return rows


def group(rows):
    tk = collections.defaultdict(list)
    for r in rows:
        tk[(r['_b'], r['takeoff'])].append(r)
    for v in tk.values():
        v.sort(key=lambda r: int(r['t_ms']))
    return tk


def on(r):
    return (fl(r, 'af_overlap') or 0) >= 0.25 if np.isfinite(fl(r, 'af_overlap')) else False


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


def fit_lag(t, zt, zf, m, taus=np.arange(-0.06, 0.1505, 0.001)):
    """Fit zf[m] = g*zt(t[m]-tau) + c; returns tau(ms), g, rms. zt must be finite on t."""
    best = None
    for tau in taus:
        x = np.interp(t[m] - tau, t, zt)
        A = np.c_[x, np.ones(len(x))]
        coef, *_ = np.linalg.lstsq(A, zf[m], rcond=None)
        s = np.sqrt(np.mean((A @ coef - zf[m]) ** 2))
        if best is None or s < best[2]:
            best = (tau * 1000, coef[0], s)
    return best


def fill(t, z):
    ok = np.isfinite(z)
    if ok.sum() < 3:
        return None
    return np.interp(t, t[ok], z[ok])


def reversals(t, zh, dof):
    d = 0
    ext = 0
    out = []
    for i in range(1, len(zh)):
        if d == 0:
            if abs(zh[i] - zh[0]) >= dof:
                d = 1 if zh[i] > zh[0] else -1
                ext = i
        elif d * (zh[i] - zh[ext]) > 0:
            ext = i
        elif d * (zh[ext] - zh[i]) >= dof:
            out.append((t[ext], -d))
            d = -d
            ext = i
    return out


def takeoff_metrics(seq):
    """Per-takeoff metrics (erratic mode). Returns dict and list of stop events."""
    r0 = seq[0]
    x = dict(
        ad=int(r0['AFAccelDecelTracking']),
        ts=int(r0['AFTrackingSensitivity']),
        sc=int(r0['scen']),
        fnum=r0['fnum'],
        hold=r0.get('hold_mode') == '1',
        mirror=r0.get('mirror'),
        file0=r0['file'],
        time0=min(r['time'] for r in seq),
        b=r0['_b'],
        tk=r0['takeoff'],
    )
    fly = [r for r in seq if int(r['t_ms']) >= 0 and r.get('bird_in') == '1']
    # capture order by camera time; drop stills whose screen time does not advance (mis-decoded / duplicate
    # t_ms, e.g. a frame caught mid-refresh), which would give infinite speeds in np.gradient
    fly.sort(key=lambda r: (r['time'], r['file']))
    keep, last = [], -1
    for r in fly:
        if int(r['t_ms']) > last:
            keep.append(r)
            last = int(r['t_ms'])
    x['ndrop'] = len(fly) - len(keep)
    fly = keep
    x['n'] = len(fly)
    if len(fly) < 8:
        return x, []
    t = arr(fly, 't_ms') / 1000
    zh = arr(fly, 'z_head_mm')
    zb = arr(fly, 'z_box_mm')
    zf = arr(fly, 'z_focus_mm')
    dofa = arr(fly, 'dof_mm')
    err = arr(fly, 'focus_err_mm')
    errd = arr(fly, 'focus_err_dof')
    onb = np.array([on(r) for r in fly])
    frz = np.array([r.get('af_frozen') == '1' for r in fly])
    good = onb & ~frz
    hv = np.array([r.get('hover') == '1' for r in fly])
    x['zhead'] = np.nanmedian(zh)
    x['dof'] = np.nanmedian(dofa)
    x['on'] = onb.mean()
    x['first'] = next((1000 * tt for tt, o in zip(t, onb) if not o), 4000.0)
    x['froze'] = float(frz.any())
    lg = arr(fly, 'af_lag_ms')
    lg = lg[(t >= 0.1) & np.isfinite(lg) & ~frz]
    x['boxlag'] = np.median(lg) if len(lg) else np.nan
    fe = np.isfinite(errd)
    x['if_all'] = np.mean(np.abs(errd[fe]) <= 1) if fe.sum() else np.nan
    g = good & np.isfinite(err)
    x['if_on'] = np.mean(np.abs(errd[g]) <= 1) if g.sum() else np.nan
    x['if15'] = np.mean(np.abs(err[g]) <= 15) if g.sum() else np.nan
    x['abserr'] = np.mean(np.abs(err[g])) if g.sum() else np.nan
    fb = (zf - zb)[g & np.isfinite(zb)]
    x['exc30'] = np.mean(np.abs(fb) > 30) if len(fb) else np.nan  # box on bird, lens >30 mm off the box
    x['exc30_any'] = float((np.abs(fb) > 30).sum() >= 3) if len(fb) else np.nan
    x['foc_box'] = np.nanmedian((zf - zb)[g]) if g.sum() else np.nan
    zhf = fill(t, zh)
    if zhf is None:
        return x, []
    vz = np.gradient(zhf, t)
    az = np.gradient(vz, t)
    # signed depth lag along travel, mm (focus - head, + = ahead of bird)
    mv = g & (np.abs(vz) > 50)
    e_al = np.sign(vz) * (zf - zhf)
    x['dlag_mm'] = np.nanmedian(e_al[mv]) if mv.sum() >= 3 else np.nan
    for lo, hi, nm in ((50, 200, 'dlag_v1'), (200, 400, 'dlag_v2'), (400, 1e9, 'dlag_v3')):
        mm = g & (np.abs(vz) >= lo) & (np.abs(vz) < hi) & np.isfinite(e_al)
        x[nm] = np.mean(e_al[mm]) if mm.sum() >= 2 else np.nan
        x[nm + '_n'] = int(mm.sum())
    # accel / decel error along travel
    mm = g & (np.abs(vz) > 100) & (np.abs(az) > 1500) & np.isfinite(e_al)
    x['e_acc'] = np.mean(e_al[mm & (vz * az > 0)]) if (mm & (vz * az > 0)).sum() else np.nan
    x['e_dec'] = np.mean(e_al[mm & (vz * az < 0)]) if (mm & (vz * az < 0)).sum() else np.nan
    x['vz_p90'] = np.percentile(np.abs(vz), 90)
    # lag / gain fits vs head and vs box
    m = good & np.isfinite(zf)
    if m.sum() >= 15 and np.ptp(zhf[m]) > 20:
        x['tau_h'], x['g_h'], x['rms_h'] = fit_lag(t, zhf, zf, m)
        zbf = fill(t, np.where(good, zb, np.nan))
        if zbf is not None:
            x['tau_b'], x['g_b'], x['rms_b'] = fit_lag(t, zbf, zf, m)
            # box vs head (box tracking lag in depth)
            mb = good & np.isfinite(zb)
            x['tau_bh'], x['g_bh'], _ = fit_lag(t, zhf, zb, mb)
        x['fitn'] = int(m.sum())
    # reversal recovery (mm along new direction)
    dof = x['dof']
    revs = reversals(t, zhf, dof)
    x['nrev'] = len(revs)
    for lo, hi, nm in ((-100, 0, 'rv_m'), (0, 100, 'rv0'), (100, 200, 'rv1'), (200, 300, 'rv2'), (300, 500, 'rv3')):
        vals = []
        for tr, nd in revs:
            tt = (t - tr) * 1000
            mm = (tt >= lo) & (tt < hi) & good & np.isfinite(zf)
            vals += list(nd * (zf - zhf)[mm])
        x[nm] = np.mean(vals) if vals else np.nan
    sett = []
    for j, (tr, nd) in enumerate(revs):
        end = min(tr + 0.6, revs[j + 1][0] if j + 1 < len(revs) else tr + 0.6)
        mm = (t >= tr) & (t < end) & good & np.isfinite(err)
        if mm.sum() >= 3:
            outs = (t[mm] - tr)[np.abs(err[mm]) > 15]
            sett.append(1000 * outs.max() + 33 if len(outs) else 0)
    x['rv_settle'] = np.mean(sett) if sett else np.nan
    # hover
    mh = hv & good & np.isfinite(err)
    x['hov_abserr'] = np.mean(np.abs(err[mh])) if mh.sum() else np.nan
    x['hov_if'] = np.mean(np.abs(errd[mh]) <= 1) if mh.sum() else np.nan
    # stop events
    stops = []
    if hv.any():
        idx = np.where(hv)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        for s in segs:
            if len(s) < 3:
                continue
            t0 = t[s[0]]
            pre = (t > t0 - 0.25) & (t < t0)
            if pre.sum() < 3:
                continue
            dz = zhf[s[0]] - zhf[pre][0]
            if abs(dz) < 15:
                continue
            d = np.sign(dz)
            vin = np.nanmax(np.abs(vz[pre]))
            dwell = 1000 * (t[s[-1]] - t0 + 0.033)
            e = d * (zf - zhf)
            tt = (t - t0) * 1000
            ev = dict(
                ad=x['ad'],
                sc=x['sc'],
                b=x['b'],
                tk=x['tk'],
                vin=vin,
                dwell=dwell,
                zhead=x['zhead'],
                dof=dof,
                time0=x['time0'],
                fnum=x['fnum'],
            )
            for lo, hi, nm in ((-100, 0, 'pre'), (0, 200, 's0'), (200, 400, 's1')):
                mm = (tt >= lo) & (tt < hi) & good & np.isfinite(e)
                ev[nm] = e[mm].mean() if mm.sum() else np.nan
                if nm == 's0':
                    ev['peak'] = e[mm].max() if mm.sum() else np.nan
                    ev['s0n'] = int(mm.sum())
            # settle within the dwell only (not truncated by departure): last still with |err|>7.5 mm / >15mm
            tend = min(dwell, 600)
            mm = (tt >= 0) & (tt < tend) & good & np.isfinite(err)
            if mm.sum() >= 3:
                for thr, nm in ((15, 'settle15'), (7.5, 'settle7')):
                    outs = tt[mm][np.abs(err[mm]) > thr]
                    ev[nm] = outs.max() + 33 if len(outs) else 0.0
                ev['settle_frac'] = np.mean(np.abs(err[mm]) > 7.5)
            # Fable-review settle definition (AF-FABLE-REVIEW 1.3): last still outside +-DOF/2 in 0-600 ms
            # (box on, not frozen), +33 ms; truncated by the departure, kept only for comparability
            mm = (tt >= 0) & (tt < 600) & good & np.isfinite(err)
            if mm.sum() >= 3:
                outs = tt[mm][np.abs(err[mm]) > dof / 2]
                ev['settle_fab'] = outs.max() + 33 if len(outs) else 0.0
            ev['onfrac'] = good[(tt >= 0) & (tt < 400)].mean() if ((tt >= 0) & (tt < 400)).sum() else np.nan
            stops.append(ev)
    return x, stops


rng = np.random.default_rng(13)


def bootm(v, n=4000):
    v = np.array(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return (np.nan,) * 3
    m = rng.choice(v, (n, len(v))).mean(1)
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def strat_diff(A, B, key, strata, n=4000):
    """Stratified (by strata fn) difference B-A, weights = combined stratum size. A,B lists of dicts.
    Bootstrap within strata. Returns est, lo, hi, n_a, n_b."""
    ss = sorted({strata(d) for d in A + B})

    def est(Ad, Bd):
        num = 0
        w = 0
        for s in ss:
            a = [d[key] for d in Ad[s] if np.isfinite(d.get(key, np.nan))]
            b = [d[key] for d in Bd[s] if np.isfinite(d.get(key, np.nan))]
            if a and b:
                ww = len(a) + len(b)
                num += ww * (np.mean(b) - np.mean(a))
                w += ww
        return num / w if w else np.nan

    Ad = {s: [d for d in A if strata(d) == s] for s in ss}
    Bd = {s: [d for d in B if strata(d) == s] for s in ss}
    e0 = est(Ad, Bd)
    # unconditional bootstrap: resample takeoffs within each arm (not within strata), so stratum sizes
    # vary as in a fresh experiment; tiny strata no longer make the CI too narrow
    bs = []
    for _ in range(n):
        Ar = [A[i] for i in rng.integers(0, len(A), len(A))]
        Br = [B[i] for i in rng.integers(0, len(B), len(B))]
        bs.append(
            est({s: [d for d in Ar if strata(d) == s] for s in ss}, {s: [d for d in Br if strata(d) == s] for s in ss})
        )
    bs = np.array(bs)
    bs = bs[np.isfinite(bs)]
    na = sum(np.isfinite(d.get(key, np.nan)) for d in A)
    nb = sum(np.isfinite(d.get(key, np.nan)) for d in B)
    return e0, np.percentile(bs, 2.5), np.percentile(bs, 97.5), na, nb


def strat_perm(A, B, key, strata, n=4000):
    """Two-sided permutation p for stratified mean difference; labels shuffled within strata."""
    D = [(strata(d), d[key], 1) for d in A if np.isfinite(d.get(key, np.nan))] + [
        (strata(d), d[key], 0) for d in B if np.isfinite(d.get(key, np.nan))
    ]
    ss = sorted({s for s, _, _ in D})
    groups = {s: (np.array([v for s2, v, _ in D if s2 == s]), np.array([l for s2, _, l in D if s2 == s])) for s in ss}

    def stat(lab):
        num = 0
        w = 0
        for s in ss:
            v, _ = groups[s]
            l = lab[s]
            if l.sum() and (1 - l).sum():
                num += len(v) * (v[l == 0].mean() - v[l == 1].mean())
                w += len(v)
        return num / w if w else np.nan

    obs = stat({s: groups[s][1] for s in ss})
    cnt = 0
    for _ in range(n):
        lab = {s: rng.permutation(groups[s][1]) for s in ss}
        if abs(stat(lab)) >= abs(obs) - 1e-12:
            cnt += 1
    return (cnt + 1) / (n + 1)
