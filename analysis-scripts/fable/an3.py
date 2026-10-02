from load import *
import numpy as np, warnings

warnings.filterwarnings('ignore')
rng = np.random.default_rng(2)
rows = load(['batch10', 'batch11', 'batch12'])
rows = [r for r in rows if r['code_fmt'] == '5']
tk = group(rows)
AD = lambda r: int(r['AFAccelDecelTracking'])


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


def on(r):
    return (fl(r, 'af_overlap') or 0) >= 0.25


def bootm(v, n=4000):
    v = np.array(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return np.nan, np.nan, np.nan
    m = [rng.choice(v, len(v)).mean() for _ in range(n)]
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def bootd(a, b, n=4000):
    a = np.array(a, float)
    b = np.array(b, float)
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    d = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(n)]
    return b.mean() - a.mean(), np.percentile(d, 2.5), np.percentile(d, 97.5)


G = collections.defaultdict(lambda: collections.defaultdict(list))
for k, seq in tk.items():
    ad = AD(seq[0])
    grp = (ad, k[0])
    fly = [r for r in seq if int(r['t_ms']) >= 0 and r['bird_in'] == '1' and not np.isnan(fl(r, 'z_focus_mm'))]
    perch = [r for r in seq if -600 <= int(r['t_ms']) < -60 and not np.isnan(fl(r, 'z_focus_mm'))]
    for g in (grp, (ad, 'all')):
        if len(perch) >= 5:
            zf = arr(perch, 'z_focus_mm')
            G[g]['perch_sd'].append(np.std(zf))
            G[g]['perch_err'].append(np.median(arr(perch, 'focus_err_mm')))
            G[g]['perch_n'].append(len(perch))
    if len(fly) < 10:
        continue
    t = arr(fly, 't_ms') / 1000
    zh = arr(fly, 'z_head_mm')
    zf = arr(fly, 'z_focus_mm')
    dof = np.nanmedian(arr(fly, 'dof_mm'))
    onb = np.array([on(r) and r['af_frozen'] != '1' for r in fly])
    hv = np.array([r['hover'] == '1' for r in fly])
    m = onb & np.isfinite(zh)
    if m.sum() >= 15:
        best = None
        for tau in np.arange(-0.05, 0.151, 0.001):
            zs = np.interp(t[m] - tau, t, zh)
            s = np.sqrt(np.mean((zf[m] - zs) ** 2))
            if best is None or s < best[1]:
                best = (tau, s)
        for g in (grp, (ad, 'all')):
            G[g]['lag'].append(best[0] * 1000)
            G[g]['resid'].append(best[1])
    vz = np.gradient(zh, t)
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
            d = np.sign(zh[s[0]] - zh[pre][0])
            vin = np.nanmax(np.abs(vz[pre]))
            if abs(zh[s[0]] - zh[pre][0]) < 15:
                continue  # stop reached without much depth motion: skip
            e = d * (zf - zh)
            tt = (t - t0) * 1000
            w0 = (tt >= 0) & (tt < 200) & onb
            w1 = (tt >= 200) & (tt < 400) & onb
            wpre = (tt >= -100) & (tt < 0) & onb
            for g in (grp, (ad, 'all')):
                if w0.sum():
                    G[g]['stop0'].append(e[w0].mean())
                    G[g]['stop0_max'].append(e[w0].max())
                    G[g]['stop_vin'].append(vin)
                if w1.sum():
                    G[g]['stop1'].append(e[w1].mean())
                if wpre.sum():
                    G[g]['stoppre'].append(e[wpre].mean())
                # time for focus to come within dof/2 of head and stay
                after = (tt >= 0) & (tt < 600) & onb
                if after.sum() >= 3:
                    outs = tt[after][np.abs(e[after]) > dof / 2]
                    G[g]['stop_settle'].append(outs.max() + 33 if len(outs) else 0)


def rep(g, lab):
    R = G[g]
    out = [lab]
    for k, f in (
        ('lag', '%.1f'),
        ('resid', '%.1f'),
        ('perch_sd', '%.1f'),
        ('perch_err', '%.1f'),
        ('stoppre', '%.1f'),
        ('stop0', '%.1f'),
        ('stop0_max', '%.1f'),
        ('stop1', '%.1f'),
        ('stop_settle', '%.0f'),
        ('stop_vin', '%.0f'),
    ):
        m, lo, hi = bootm(R[k])
        out.append(f"{k}={f % m}[{f % lo},{f % hi}](n={len(R[k])})")
    print(' '.join(out))


print("=== per A/D (all sessions), per-takeoff / per-stop bootstrap ===")
for ad in (-2, 0, 2):
    rep((ad, 'all'), f"A/D{ad:+d}")
print("=== per session ===")
for g in sorted(k for k in G if k[1] != 'all'):
    rep(g, f"A/D{g[0]:+d} {g[1]}")
print("\n=== contrasts +2 vs -2 (all) ===")
for k in ('lag', 'stop0', 'stop0_max', 'stop1', 'stop_settle', 'perch_sd'):
    print(f"  {k}: %+.2f [%+.2f, %+.2f]" % bootd(G[(-2, 'all')][k], G[(2, 'all')][k]))
print("=== within batch11: +2 vs 0 ===")
for k in ('lag', 'stop0', 'stop0_max', 'stop1', 'stop_settle'):
    print(f"  {k}: %+.2f [%+.2f, %+.2f]" % bootd(G[(0, 'batch11')][k], G[(2, 'batch11')][k]))
# stop overshoot vs approach speed: regress stop0 on vin, per A/D
print("\n=== stop0 vs approach depth speed ===")
for ad in (-2, 0, 2):
    R = G[(ad, 'all')]
    x = np.array(R['stop_vin'])
    y = np.array(R['stop0'])
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() > 4:
        b = np.polyfit(x[ok], y[ok], 1)
        print(
            f"  A/D{ad:+d}: slope {b[0] * 100:.2f} mm per 100 mm/s, intercept {b[1]:.1f}, r={np.corrcoef(x[ok], y[ok])[0, 1]:.2f}; vin med {np.median(x[ok]):.0f} mm/s"
        )
