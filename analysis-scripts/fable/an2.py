from load import *
import numpy as np, warnings

warnings.filterwarnings('ignore')
rows = load(['batch10', 'batch11', 'batch12'])
rows = [r for r in rows if r['code_fmt'] == '5']
tk = group(rows)
AD = lambda r: int(r['AFAccelDecelTracking'])


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


def on(r):
    return (fl(r, 'af_overlap') or 0) >= 0.25


res = collections.defaultdict(lambda: collections.defaultdict(list))
for k, seq in tk.items():
    ad = AD(seq[0])
    sc = int(seq[0]['scen'])
    R = res[ad]
    fly = [r for r in seq if int(r['t_ms']) >= 0 and r['bird_in'] == '1' and not np.isnan(fl(r, 'z_focus_mm'))]
    perch = [r for r in seq if -1500 <= int(r['t_ms']) < -100 and not np.isnan(fl(r, 'z_focus_mm'))]
    if len(perch) >= 5:
        zf = arr(perch, 'z_focus_mm')
        R['perch_sd'].append(np.std(zf))
        R['perch_p2p'].append(np.ptp(zf))
        R['perch_err'].append(np.median(arr(perch, 'focus_err_mm')))
    if len(fly) < 10:
        continue
    t = arr(fly, 't_ms') / 1000
    zh = arr(fly, 'z_head_mm')
    zb = arr(fly, 'z_box_mm')
    zf = arr(fly, 'z_focus_mm')
    onb = np.array([on(r) and r['af_frozen'] != '1' for r in fly])
    hv = np.array([r['hover'] == '1' for r in fly])
    dof = np.nanmedian(arr(fly, 'dof_mm'))
    # head depth velocity / acceleration by central differences on the true head track
    vz = np.gradient(zh, t)
    az = np.gradient(vz, t)
    vf = np.gradient(zf, t)
    # lens speed
    R['vf_p95'].append(np.nanpercentile(np.abs(vf), 95))
    R['vf_max'].append(np.nanmax(np.abs(vf)))
    R['vz_p95'].append(np.nanpercentile(np.abs(vz), 95))
    R['az_p90'].append(np.nanpercentile(np.abs(az), 90))
    # cross-corr lag of z_focus behind z_head on the on-bird stills: shift zh by tau via interpolation
    m = onb & np.isfinite(zf) & np.isfinite(zh)
    if m.sum() >= 15:
        best = None
        for tau in np.arange(-0.05, 0.151, 0.005):
            zs = np.interp(t[m] - tau, t, zh)
            e = zf[m] - zs
            s = np.sqrt(np.mean(e**2))
            if best is None or s < best[1]:
                best = (tau, s)
        R['lag_head'].append(best[0] * 1000)
        R['resid_head'].append(best[1])
        best = None
        for tau in np.arange(-0.05, 0.151, 0.005):
            zbf = (
                np.where(np.isfinite(zb), zb, np.interp(t, t[np.isfinite(zb)], zb[np.isfinite(zb)]))
                if np.isfinite(zb).sum() > 2
                else zb
            )
            zs = np.interp(t[m] - tau, t, zbf)
            e = zf[m] - zs
            s = np.sqrt(np.nanmean(e**2))
            if best is None or s < best[1]:
                best = (tau, s)
        R['lag_box'].append(best[0] * 1000)
        R['resid_box'].append(best[1])
        # gain: regress vf on vz (lagged by 33ms) on on-bird stills
        vzl = np.interp(t[m] - 0.033, t, vz)
        ok = np.isfinite(vzl) & np.isfinite(vf[m])
        if ok.sum() > 5:
            A = np.c_[vzl[ok], np.ones(ok.sum())]
            g = np.linalg.lstsq(A, vf[m][ok], rcond=None)[0][0]
            R['gain'].append(g)
        # jitter: hf residual of zf after 3-pt smoothing
        zs3 = np.convolve(zf[m], np.ones(3) / 3, 'same')
        R['jitter'].append(np.std((zf[m] - zs3)[1:-1]))
    # error vs |az| bins (on bird): sign along travel
    e_along = np.sign(vz) * (zf - zh)
    for lo, hi, name in ((0, 1500, 'a<1.5k'), (1500, 4000, 'a1.5-4k'), (4000, 1e9, 'a>4k')):
        mm = m & (np.abs(az) >= lo) & (np.abs(az) < hi) & (np.abs(vz) > 50)
        if mm.sum():
            R['e_' + name] += list(e_along[mm])
    # "accelerating" vs "decelerating" along depth (vz*az sign)
    mm = m & (np.abs(vz) > 100) & (np.abs(az) > 1500)
    acc = mm & (vz * az > 0)
    dec = mm & (vz * az < 0)
    R['e_accel'] += list(e_along[acc])
    R['e_decel'] += list(e_along[dec])
    # hover/stop: err while hovering, first 100ms vs later
    if hv.any():
        # segments
        idx = np.where(hv)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        for s in segs:
            if len(s) < 3:
                continue
            t0 = t[s[0]]
            # direction of approach before the stop
            pre = (t > t0 - 0.2) & (t < t0)
            if pre.sum() < 2:
                continue
            d = np.sign(zh[s[0]] - zh[pre][0])
            e = d * (zf[s] - zh[s])
            tt = (t[s] - t0) * 1000
            for lo, hi, name in ((0, 100, 'h0'), (100, 200, 'h1'), (200, 400, 'h2'), (400, 700, 'h3')):
                mm = (tt >= lo) & (tt < hi) & onb[s]
                if mm.sum():
                    R['hov_' + name] += list(e[mm])
            R['hov_n'].append(1)
            # over/undershoot after 100ms: fraction where err>+dof/2 (ran past) vs <-dof/2 (short)
            mm = (tt >= 100) & (tt < 300) & onb[s]
            if mm.sum():
                R['hov_over'] += list(e[mm] > dof / 2)
                R['hov_short'] += list(e[mm] < -dof / 2)
    # reversals in mm along new direction, replicate but in mm; and count
    # simple: extremes of zh with hysteresis dof
    d = 0
    ext = 0
    revs = []
    for i in range(1, len(zh)):
        if d == 0:
            if abs(zh[i] - zh[0]) >= dof:
                d = 1 if zh[i] > zh[0] else -1
                ext = i
        elif d * (zh[i] - zh[ext]) > 0:
            ext = i
        elif d * (zh[ext] - zh[i]) >= dof:
            revs.append((t[ext], -d))
            d = -d
            ext = i
    R['nrev'].append(len(revs))
    for tr, nd in revs:
        tt = (t - tr) * 1000
        e = nd * (zf - zh)
        for lo, hi, name in (
            (-100, 0, 'rm'),
            (0, 100, 'r0'),
            (100, 200, 'r1'),
            (200, 300, 'r2'),
            (300, 500, 'r3'),
            (500, 700, 'r4'),
        ):
            mm = (tt >= lo) & (tt < hi) & onb
            if mm.sum():
                R['rev_' + name] += list(e[mm])
        # peak focus reversal time: time after tr when zf reverses direction
        mm = (tt > -100) & (tt < 600)
        if mm.sum() > 5:
            zfi = zf[mm]
            ti = tt[mm]
            # smoothed
            zs = np.convolve(zfi, np.ones(3) / 3, 'same')
            # extreme in old direction
            j = np.argmax(-nd * zs[1:-1]) + 1
            R['rev_focus_turn_ms'].append(ti[j])
        # depth speed before the turn
        mm = (tt > -150) & (tt < 0)
        if mm.sum():
            R['rev_vz_before'].append(np.nanmedian(np.abs(vz[mm])))


def s(v, f='%.1f'):
    v = np.array(v, float)
    v = v[np.isfinite(v)]
    return (f % np.median(v)) + ' (n=%d)' % len(v) if len(v) else '-'


def s2(v):
    v = np.array(v, float)
    v = v[np.isfinite(v)]
    return 'med %+.1f mean %+.1f sd %.1f n=%d' % (np.median(v), np.mean(v), np.std(v), len(v)) if len(v) else '-'


for ad in (-2, 0, 2):
    R = res[ad]
    print(f"\n===== A/D {ad:+d} =====")
    print(" perched: sd zf", s(R['perch_sd']), " p2p", s(R['perch_p2p']), " err", s(R['perch_err']))
    print(
        " lens speed p95",
        s(R['vf_p95'], '%.0f'),
        " max",
        s(R['vf_max'], '%.0f'),
        " | head vz p95",
        s(R['vz_p95'], '%.0f'),
        " |az| p90",
        s(R['az_p90'], '%.0f'),
    )
    print(
        " lag zf behind head",
        s(R['lag_head']),
        "ms resid",
        s(R['resid_head']),
        " | behind box",
        s(R['lag_box']),
        "ms resid",
        s(R['resid_box']),
    )
    print(" velocity gain vf/vz", s(R['gain'], '%.2f'), " hf jitter", s(R['jitter']))
    for n in ('a<1.5k', 'a1.5-4k', 'a>4k'):
        print(f" err along travel |az| {n}:", s2(R['e_' + n]))
    print(" err accelerating:", s2(R['e_accel']), " | decelerating:", s2(R['e_decel']))
    print(" hover segs", len(R['hov_n']), ' '.join(f"{n}:{s2(R['hov_' + n])}" for n in ('h0', 'h1', 'h2', 'h3')))
    print(" hover 100-300 overshoot frac", s(R['hov_over'], '%.2f'), "short frac", s(R['hov_short'], '%.2f'))
    print(
        " reversals",
        sum(R['nrev']),
        "vz before",
        s(R['rev_vz_before'], '%.0f'),
        "focus turn at",
        s(R['rev_focus_turn_ms'], '%.0f'),
        'ms',
    )
    for n in ('rm', 'r0', 'r1', 'r2', 'r3', 'r4'):
        print(f"   rev {n}:", s2(R['rev_' + n]))
