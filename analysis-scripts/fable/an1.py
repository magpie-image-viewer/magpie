from load import *
import numpy as np

rng = np.random.default_rng(1)


def boot(v, n=4000):
    v = np.array([x for x in v if x is not None and not np.isnan(x)], float)
    if len(v) < 2:
        return (np.nan,) * 3
    m = [rng.choice(v, len(v)).mean() for _ in range(n)]
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def bootdiff(a, b, n=4000):
    a = np.array(a, float)
    b = np.array(b, float)
    d = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(n)]
    return b.mean() - a.mean(), np.percentile(d, 2.5), np.percentile(d, 97.5)


rows = load(['batch10', 'batch11', 'batch12'])
rows = [r for r in rows if r['code_fmt'] == '5']
tk = group(rows)
AD = lambda r: int(r['AFAccelDecelTracking'])


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


def on(r):
    return (fl(r, 'af_overlap') or 0) >= 0.25


print("=== ERRATIC: per-setting geometry and in-focus by DOF / absolute threshold ===")
per = collections.defaultdict(list)
for k, seq in tk.items():
    ad = AD(seq[0])
    sc = int(seq[0]['scen'])
    fly = [r for r in seq if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
    ok = [r for r in fly if on(r) and r['af_frozen'] != '1' and not np.isnan(fl(r, 'focus_err_dof'))]
    if len(ok) < 5:
        continue
    e = arr(ok, 'focus_err_mm')
    dof = np.nanmedian(arr(ok, 'dof_mm'))
    z = np.nanmedian(arr(ok, 'z_head_mm'))
    zh = arr(fly, 'z_head_mm')
    t = arr(fly, 't_ms') / 1000
    vz = np.gradient(zh, t) if len(fly) > 3 else np.array([np.nan])
    per[ad].append(
        dict(
            sc=sc,
            n=len(ok),
            dof=dof,
            z=z,
            if_dof=np.mean(np.abs(e) <= dof / 2),
            if15=np.mean(np.abs(e) <= 15),
            if12=np.mean(np.abs(e) <= 12),
            mae=np.mean(np.abs(e)),
            rms=np.sqrt(np.mean(e**2)),
            vz=np.nanmedian(np.abs(vz)),
            vz90=np.nanpercentile(np.abs(vz), 90),
            turn=np.nanmedian(arr(fly, 'screen_turn')),
            batch=k[0],
            fnum=fl(seq[0], 'fnum'),
        )
    )
for ad in (-2, 0, 2):
    v = per[ad]
    print(
        f"A/D {ad:+d}: n={len(v)}  z={np.median([x['z'] for x in v]):.0f}mm dof={np.median([x['dof'] for x in v]):.1f}  turn={np.median([x['turn'] for x in v]):.1f} "
        f"|vz| med={np.median([x['vz'] for x in v]):.0f} p90={np.median([x['vz90'] for x in v]):.0f} mm/s"
    )
    for m in ('if_dof', 'if15', 'if12', 'mae', 'rms'):
        mm, lo, hi = boot([x[m] for x in v])
        print(f"    {m:7s} {mm:6.2f} [{lo:.2f},{hi:.2f}]")
print(
    "\n+2 vs -2 in-focus (DOF):",
    "%.3f [%.3f,%.3f]" % bootdiff([x['if_dof'] for x in per[-2]], [x['if_dof'] for x in per[2]]),
)
print(
    "+2 vs -2 in-focus |e|<=15mm:",
    "%.3f [%.3f,%.3f]" % bootdiff([x['if15'] for x in per[-2]], [x['if15'] for x in per[2]]),
)
print("+2 vs -2 MAE mm:", "%.2f [%.2f,%.2f]" % bootdiff([x['mae'] for x in per[-2]], [x['mae'] for x in per[2]]))
# in-focus vs DOF across all takeoffs (pooled regression)
X = np.array([x['dof'] for ad in per for x in per[ad]])
Y = np.array([x['if_dof'] for ad in per for x in per[ad]])
b = np.polyfit(X, Y, 1)
print(f"\nPooled: in_focus vs DOF slope {b[0] * 10:.2f} per 10 mm DOF (r={np.corrcoef(X, Y)[0, 1]:.2f})")
# by DOF bin and A/D
print("in-focus by takeoff DOF bin:")
for lo, hi in ((20, 28), (28, 33), (33, 45)):
    s = []
    for ad in (-2, 0, 2):
        v = [x['if_dof'] for x in per[ad] if lo <= x['dof'] < hi]
        s.append(f"A/D{ad:+d} {np.mean(v) if v else np.nan:.2f}(n={len(v)})")
    print(f"  DOF {lo}-{hi}: " + '  '.join(s))
# power: per-takeoff SD
sd = np.std([x['if_dof'] for ad in per for x in per[ad]])
print(
    f"\nper-takeoff SD of in-focus share: {sd:.3f}; n per arm for 80% power on 10 pts diff: {2 * (1.96 + 0.84) ** 2 * sd**2 / 0.10**2:.0f}, on 5 pts: {2 * (1.96 + 0.84) ** 2 * sd**2 / 0.05**2:.0f}"
)
# by type
print("\nin-focus (DOF) by type and A/D")
for sc in (11, 12, 13, 14, 15, 16):
    print(
        f"  sc{sc}: "
        + '  '.join(
            f"A/D{ad:+d} {np.mean([x['if_dof'] for x in per[ad] if x['sc'] == sc]) if any(x['sc'] == sc for x in per[ad]) else np.nan:.2f}(n={sum(x['sc'] == sc for x in per[ad])})"
            for ad in (-2, 0, 2)
        )
    )
