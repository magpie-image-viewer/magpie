from load import *
import numpy as np, warnings

warnings.filterwarnings('ignore')
rows = load(['batch10', 'batch11', 'batch12'])
rows = [r for r in rows if r['code_fmt'] == '5']
tk = group(rows)
AD = lambda r: int(r['AFAccelDecelTracking'])


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


V = []
A = []
lag = collections.defaultdict(list)
dec = []
nst = []
dur = []
nfr = []
for k, seq in tk.items():
    fly = [r for r in seq if int(r['t_ms']) >= 0 and r['bird_in'] == '1']
    if len(fly) < 10:
        continue
    nfr.append(len(fly))
    dur.append(int(fly[-1]['t_ms']))
    t = arr(fly, 't_ms') / 1000
    zh = arr(fly, 'z_head_mm')
    vz = np.gradient(zh, t)
    az = np.gradient(vz, t)
    V += list(np.abs(vz))
    A += list(np.abs(az))
    lag[AD(fly[0])] += [fl(r, 'af_lag_ms') for r in fly if int(r['t_ms']) >= 100 and not np.isnan(fl(r, 'af_lag_ms'))]
    hv = np.array([r['hover'] == '1' for r in fly])
    idx = np.where(hv)[0]
    segs = [s for s in np.split(idx, np.where(np.diff(idx) > 1)[0] + 1) if len(s) >= 2] if hv.any() else []
    nst.append(len(segs))
    for s in segs:
        i0 = s[0]
        # time from last |vz|>0.5*peak(before) to stop
        pre = np.arange(max(0, i0 - 10), i0)
        if len(pre) < 3:
            continue
        pk = np.nanmax(np.abs(vz[pre]))
        j = pre[np.abs(vz[pre]) > 0.5 * pk]
        if len(j):
            dec.append((t[i0] - t[j[-1]]) * 1000)
V = np.array(V)
A = np.array(A)
print("flight stills per takeoff median", np.median(nfr), "duration ms median", np.median(dur))
print(
    "|vz| percentiles 50/75/90/95:",
    np.nanpercentile(V, [50, 75, 90, 95]).round(),
    "share >300:",
    (V > 300).mean().round(2),
    ">450:",
    (V > 450).mean().round(2),
    ">600:",
    (V > 600).mean().round(2),
)
print("|az| percentiles 50/75/90:", np.nanpercentile(A, [50, 75, 90]).round())
print("stops per flight (hover stills):", collections.Counter(nst))
print("decel time (last still at >50% peak speed to stop) ms:", np.percentile(dec, [25, 50, 75]).round())
for ad in (-2, 0, 2):
    print(f"box lag A/D{ad:+d}: median {np.median(lag[ad]):.0f} ms, p75 {np.percentile(lag[ad], 75):.0f}")
