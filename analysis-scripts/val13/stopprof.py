from met import *

bins = [(-300, -200), (-200, -133), (-133, -66), (-66, 0), (0, 66), (66, 133), (133, 200), (200, 300)]
P = collections.defaultdict(list)
for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    for k, s in takeoffs(load(b)).items():
        fly, t = prep(s)
        if len(fly) < 8:
            continue
        ad = int(fly[0]['AFAccelDecelTracking'])
        zh = A(fly, 'z_head_mm')
        zf = A(fly, 'z_focus_mm')
        ok = np.isfinite(zh)
        ov = np.nan_to_num(A(fly, 'af_overlap'))
        fz = np.array([r['af_frozen'] == '1' for r in fly])
        fs = np.array([r['focus_state'] for r in fly])
        g = (ov >= 0.25) & ~fz & (fs == 'ok')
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
            j = np.where((t >= t0 - 0.25) & (t < t0))[0]
            if len(j) < 3 or abs(zhi[sg[0]] - zhi[j[0]]) < 15:
                continue
            d = np.sign(zhi[sg[0]] - zhi[j[0]])
            tt = (t - t0) * 1000
            row = []
            for lo, hi in bins:
                m = (tt >= lo) & (tt < hi)
                row.append(np.nanmean(d * v[m]) if m.sum() else np.nan)
            for lo, hi in bins:
                m = (tt >= lo) & (tt < hi) & g & np.isfinite(zf)
                row.append(np.nanmean(d * (zf - zhi)[m]) if m.sum() else np.nan)
            P[(b, ad)].append(row)
print(
    'rows: session A/D n | depth speed along arrival (mm/s) per bin | focus err along arrival (mm) per bin; bins', bins
)
for k, L in sorted(P.items()):
    L = np.array(L)
    m = np.nanmean(L, 0)
    print(k, len(L), '| v:', ' '.join(f'{x:5.0f}' for x in m[:8]), '| e:', ' '.join(f'{x:5.1f}' for x in m[8:]))
