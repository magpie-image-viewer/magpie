from load import *
import numpy as np, warnings

warnings.filterwarnings('ignore')
rng = np.random.default_rng(3)
rows = load(['batch7'])
rows = [r for r in rows if r['setting'].startswith('Case Manual TS 0 AD')]
tk = group(rows)
AD = lambda r: int(r['AFAccelDecelTracking'])


def arr(seq, k):
    return np.array([fl(r, k) for r in seq])


def on(r):
    return (fl(r, 'af_overlap') or 0) >= 0.25


def bootm(v, n=3000):
    v = np.array(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return np.nan, np.nan, np.nan
    m = [rng.choice(v, len(v)).mean() for _ in range(n)]
    return v.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


G = collections.defaultdict(lambda: collections.defaultdict(list))
for k, seq in tk.items():
    ad = AD(seq[0])
    sc = int(seq[0]['scen'])
    R = G[ad]
    fl_ = [r for r in seq if not np.isnan(fl(r, 'z_focus_mm'))]
    t = arr(fl_, 't_ms')
    zh = arr(fl_, 'z_head_mm')
    zf = arr(fl_, 'z_focus_mm')
    zb = arr(fl_, 'z_box_mm')
    e = zf - zh
    onb = np.array([on(r) and r['af_frozen'] != '1' for r in fl_])
    fro = np.array([r['af_frozen'] == '1' for r in fl_])
    R['fnum'].append(fl(seq[0], 'fnum'))
    R['sc'].append(sc)
    for lo, hi, n in ((-400, 0, 'pre'), (0, 100, 'w0'), (100, 200, 'w1'), (200, 300, 'w2'), (300, 400, 'w3')):
        m = (t >= lo) & (t < hi) & onb
        if m.sum():
            R['e_' + n].append(e[m].mean())
            R['eb_' + n].append((zf - zb)[m].mean())
        m2 = (t >= lo) & (t < hi)
        if m2.sum():
            R['fro_' + n].append(fro[m2].mean())
    # first still where |zf - zf_perch| > 10 mm (lens starts moving); head starts moving in depth at?
    pre = (t < 0) & (t > -400)
    if pre.sum() >= 3:
        z0 = np.median(zf[pre])
        zh0 = np.median(zh[pre])
        mv = np.where((t >= 0) & (np.abs(zf - z0) > 10))[0]
        mh = np.where((t >= 0) & (np.abs(zh - zh0) > 10))[0]
        if len(mv) and len(mh):
            R['lens_start'].append(t[mv[0]])
            R['head_start'].append(t[mh[0]])
            R['start_delay'].append(t[mv[0]] - t[mh[0]])
    # lens peak speed 0-300ms
    m = (t >= 0) & (t < 300)
    if m.sum() > 3:
        vf = np.gradient(zf[m], t[m] / 1000)
        R['vf_max'].append(np.nanmax(np.abs(vf)))
        vh = np.gradient(zh[m], t[m] / 1000)
        R['vh_max'].append(np.nanmax(np.abs(vh)))
    R['lag'].append(np.nanmedian(arr([r for r in fl_ if 100 <= int(r['t_ms']) < 300], 'focus_lag_ms')))
for ad in (-2, 0, 2):
    R = G[ad]
    print(
        f"A/D{ad:+d} n={len(R['sc'])} fnum={collections.Counter(R['fnum'])} sc={sorted(collections.Counter(R['sc']).items())}"
    )
    for k in (
        'e_pre',
        'e_w0',
        'e_w1',
        'e_w2',
        'e_w3',
        'eb_w1',
        'eb_w2',
        'fro_w1',
        'fro_w2',
        'fro_w3',
        'lens_start',
        'head_start',
        'start_delay',
        'vf_max',
        'vh_max',
        'lag',
    ):
        m, lo, hi = bootm(R[k])
        print(f"   {k:12s} {m:7.1f} [{lo:6.1f},{hi:6.1f}] n={len(R[k])}")
