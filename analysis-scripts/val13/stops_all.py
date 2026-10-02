from met import *

# stop kinematics per session: speed profile before hover flag, using my vel on filled z_head
out = collections.defaultdict(list)
for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    for k, s in takeoffs(load(b)).items():
        fly, t = prep(s, 'drop')
        if len(fly) < 8:
            continue
        ad = int(fly[0]['AFAccelDecelTracking'])
        zh = A(fly, 'z_head_mm')
        ok = np.isfinite(zh)
        if ok.sum() < 5:
            continue
        zhi = np.interp(t, t[ok], zh[ok])
        v = vel(t, zhi, 1)
        hv = np.array([r['hover'] == '1' for r in fly])
        if not hv.any():
            continue
        idx = np.where(hv)[0]
        segs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
        for sg in segs:
            if len(sg) < 3:
                continue
            t0 = t[sg[0]]

            def sp(lo, hi):
                m = (t >= t0 + lo) & (t < t0 + hi)
                return np.nanmax(np.abs(v[m])) if m.sum() else np.nan

            j = np.where((t >= t0 - 0.25) & (t < t0))[0]
            if len(j) < 3 or abs(zhi[sg[0]] - zhi[j[0]]) < 15:
                continue
            vmax = sp(-0.3, 0)
            v100 = sp(-0.1, 0)
            vafter = sp(0, 0.1)
            # deceleration: speed 150-300ms before vs last 66 ms
            out[(b, ad)].append((vmax, v100, vafter, sp(-0.3, -0.15), sp(-0.066, 0)))
print(
    'session A/D  n   max|vz| 300ms  max|vz| last100  max|vz| -300..-150  max|vz| last66  max|vz| after 0-100 (mm/s, medians)'
)
for k, L in sorted(out.items()):
    L = np.array(L)
    print(k, len(L), *[round(np.nanmedian(L[:, i])) for i in (0, 1, 3, 4, 2)])
