"""Independent per-takeoff metrics (validator). Options: dedupe mode, edge handling."""

from load import *
from datetime import datetime


def ct(r):
    return datetime.strptime(r['time'][:22], '%Y:%m:%d %H:%M:%S.%f').timestamp()


def A(seq, k):
    return np.array([f(r[k]) for r in seq])


def prep(s, mode='drop', edge=False):
    fly = [r for r in s if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
    if mode == 'drop':  # drop any still whose t_ms is <= previous kept (analyst-equivalent)
        k = []
        last = -1
        for r in fly:
            if int(r['t_ms']) > last:
                k.append(r)
                last = int(r['t_ms'])
        fly = k
        t = A(fly, 't_ms') / 1000
    elif mode == 'cam':  # keep all, camera-clock time axis anchored at first flight still
        c = np.array([ct(r) for r in fly])
        t = A(fly, 't_ms')[0] / 1000 + (c - c[0]) if fly else np.array([])
    elif mode == 'dropall':  # drop both members of any non-advancing pair
        tt = [int(r['t_ms']) for r in fly]
        bad = set()
        for i in range(1, len(tt)):
            if tt[i] <= tt[i - 1]:
                bad |= {i, i - 1}
        fly = [r for i, r in enumerate(fly) if i not in bad]
        t = A(fly, 't_ms') / 1000
    return fly, t


def vel(t, z, h=2):
    n = len(z)
    v = np.full(n, np.nan)
    for i in range(n):
        a = max(0, i - h)
        b = min(n - 1, i + h)
        if t[b] > t[a]:
            v[i] = (z[b] - z[a]) / (t[b] - t[a])
    return v


def lagfit(t, zr, zf, m):
    best = None
    for tau in np.arange(-0.06, 0.1505, 0.002):
        x = np.interp(t[m] - tau, t, zr)
        X = np.c_[x, np.ones_like(x)]
        c, *_ = np.linalg.lstsq(X, zf[m], rcond=None)
        s = np.mean((X @ c - zf[m]) ** 2)
        if best is None or s < best[2]:
            best = (tau * 1000, c[0], s)
    return best


def metrics(s, mode='drop', edge=False):
    r0 = s[0]
    fly, t = prep(s, mode, edge)
    x = dict(
        b=r0['_b'],
        tk=r0['takeoff'],
        ad=int(r0['AFAccelDecelTracking']),
        ts=int(r0['AFTrackingSensitivity']),
        sc=int(r0['scen']),
        fnum=float(r0['fnum']),
        case=r0['ServoAFCharacteristics'],
        file0=r0['file'],
        time0=r0['time'],
        n=len(fly),
    )
    if len(fly) < 8:
        return x, []
    zh = A(fly, 'z_head_mm')
    zb = A(fly, 'z_box_mm')
    zf = A(fly, 'z_focus_mm')
    err = A(fly, 'focus_err_mm')
    ed = A(fly, 'focus_err_dof')
    dof = A(fly, 'dof_mm')
    fs = np.array([r['focus_state'] for r in fly])
    ov = A(fly, 'af_overlap')
    frz = np.array([r['af_frozen'] == '1' for r in fly])
    fok = (fs == 'ok') | (edge & (fs == 'edge'))
    zf = np.where(fok, zf, np.nan)
    err = np.where(fok, err, np.nan)
    ed = np.where(fok, ed, np.nan)
    on = (np.nan_to_num(ov) >= 0.25) & ~frz
    x['zh'] = np.nanmedian(zh)
    x['dof'] = np.nanmedian(dof)
    x['on'] = np.mean(np.nan_to_num(ov) >= 0.25)
    x['edge'] = np.mean(fs == 'edge')
    x['frozen'] = float(frz.any())
    g = on & np.isfinite(err)
    x['if_on'] = np.mean(np.abs(ed[g]) <= 1) if g.sum() else np.nan
    x['abserr'] = np.mean(np.abs(err[g])) if g.sum() else np.nan
    ok = np.isfinite(zh)
    if ok.sum() < 5:
        return x, []
    zhi = np.interp(t, t[ok], zh[ok])
    v = vel(t, zhi)
    ea = np.sign(v) * (zf - zhi)
    m = g & (np.abs(v) >= 200) & (np.abs(v) < 400)
    x['al2'] = np.mean(ea[m]) if m.sum() >= 2 else np.nan
    m = g & (np.abs(v) >= 50)
    x['al_all'] = np.mean(ea[m]) if m.sum() >= 3 else np.nan
    m = g & np.isfinite(zf)
    if m.sum() >= 15 and np.ptp(zhi[m]) > 20:
        x['tau'], x['gain'], _ = lagfit(t, zhi, zf, m)
    # stops
    hv = np.array([r['hover'] == '1' for r in fly])
    ev = []
    if hv.any():
        idx = np.where(hv)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        for sg in segs:
            if len(sg) < 3:
                continue
            t0 = t[sg[0]]
            pre = (t >= t0 - 0.2) & (t < t0)
            if pre.sum() < 3:
                continue
            j = np.where(pre)[0][0]
            dz = zhi[sg[0]] - zhi[j]
            if abs(dz) < 15:
                continue
            d = np.sign(dz)
            tt = (t - t0) * 1000
            dwell = (t[sg[-1]] - t0) * 1000 + 33
            p1 = (t >= t0 - 0.1) & (t < t0)
            k = np.where(p1)[0]
            vin = abs(zhi[sg[0]] - zhi[k[0]]) / (t0 - t[k[0]]) if len(k) else np.nan
            e = d * (zf - zhi)
            E = dict(
                b=x['b'],
                tk=x['tk'],
                ad=x['ad'],
                sc=x['sc'],
                vin=vin,
                dwell=dwell,
                zh=x['zh'],
                dof=x['dof'],
                fnum=x['fnum'],
                time0=x['time0'],
            )
            for lo, hi, nm in ((-100, 0, 'pre'), (0, 200, 's0'), (200, 400, 's1')):
                mm = (tt >= lo) & (tt < hi) & g & np.isfinite(e)
                E[nm] = np.mean(e[mm]) if mm.sum() else np.nan
            E['exc'] = E['s0'] - E['pre']
            # settle: first time after which |err|<=thr for rest of dwell (<=600 ms); nan if dwell too short
            tend = min(dwell, 600)
            mm = (tt >= 0) & (tt < tend) & g & np.isfinite(err)
            if mm.sum() >= 3:
                for thr, nm in ((7.5, 'set7'), (15, 'set15')):
                    out = tt[mm][np.abs(err[mm]) > thr]
                    E[nm] = (out.max() + 33) if len(out) else 0.0
                E['cens7'] = float(E['set7'] >= tend - 1)
            ev.append(E)
    return x, ev


def all_metrics(batches, **kw):
    X = []
    EV = []
    for b in batches:
        for k, s in takeoffs(load(b)).items():
            if not s:
                continue
            x, e = metrics(s, **kw)
            X.append(x)
            EV += e
    return X, EV
