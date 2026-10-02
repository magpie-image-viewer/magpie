"""Secondary per-takeoff metrics and +2 - -2 contrasts, batch 14.
Contrast = mean(+2) - mean(-2) over takeoffs; CI = bootstrap over takeoffs within arm (4000);
p_path = label permutation within pathRep strata; paired = per-path mean difference (30 paths), bootstrap over paths;
OLS = metric ~ AD + z_head + session; robustness: session 1 / session 2, distance-matched (|z_head - 895| <= 45 mm).
usage: python3 secondary14.py [edge]   ('edge' = strip 'edge' stills kept as readings, sensitivity)"""

import pickle, collections
from lib14 import *

EDGE = len(sys.argv) > 1 and sys.argv[1] == 'edge'
O = {o['tk']: o for o in pickle.load(open(f'{SP}/stall_batch14.pkl', 'rb')) if not o['qc_bad'] and o['nfly'] >= 8}
T, I = get()
rng = np.random.default_rng(141)
for x in I:
    if x['tk'] not in O:
        continue
    o = O[x['tk']]
    s = T[x['key']]
    fly, t = prep(s, 'drop')
    zh = A(fly, 'z_head_mm')
    zb = A(fly, 'z_box_mm')
    zf = A(fly, 'z_focus_mm')
    ov = np.nan_to_num(A(fly, 'af_overlap'))
    fz = np.array([r['af_frozen'] == '1' for r in fly])
    fs = np.array([r['focus_state'] for r in fly])
    fok = (fs == 'ok') | (EDGE & (fs == 'edge'))
    zf = np.where(fok, zf, np.nan)
    on = (ov >= 0.25) & ~fz
    ok_ = np.isfinite(zh)
    zhi = np.interp(t, t[ok_], zh[ok_])
    v = vel(t, zhi)
    acc = vel(t, v)
    e = np.sign(v) * (zf - zhi)
    g = on & np.isfinite(zf) & (np.abs(v) >= 50)
    o['al_acc'] = np.nanmean(e[g & (np.sign(v) * acc > 0)]) if (g & (np.sign(v) * acc > 0)).sum() >= 3 else np.nan
    o['al_dec'] = np.nanmean(e[g & (np.sign(v) * acc < 0)]) if (g & (np.sign(v) * acc < 0)).sum() >= 3 else np.nan
    m = g & (np.abs(v) >= 400)
    o['al4'] = np.nanmean(e[m]) if m.sum() >= 2 else np.nan
    m = g & (np.abs(v) >= 200) & (np.abs(v) < 400)
    o['al2x'] = np.nanmean(e[m]) if m.sum() >= 2 else np.nan
    m = g
    o['al_allx'] = np.nanmean(e[m]) if m.sum() >= 3 else np.nan
    gg = on & np.isfinite(zf)
    o['absx'] = np.nanmean(np.abs(zf - zhi)[gg]) if gg.sum() else np.nan
    dof = A(fly, 'dof_mm')
    o['ifx'] = np.nanmean((np.abs(zf - zhi) <= dof / 2)[gg]) if gg.sum() else np.nan
    o['p90'] = np.nanpercentile(-e[g], 90) if g.sum() >= 5 else np.nan  # 90th pct of 'behind' error
    okb = np.isfinite(zb) & on
    if okb.sum() >= 5:
        zbi = np.interp(t, t[okb], zb[okb])
        mm = gg & okb
        if mm.sum() >= 15 and np.ptp(zbi[mm]) > 20:
            o['tau_fb'], o['gain_fb'], _ = lagfit(t, zbi, zf, mm)  # lens loop: focus vs box
        mm = okb
        if mm.sum() >= 15 and np.ptp(zhi[mm]) > 20:
            o['tau_bh'], o['gain_bh'], _ = lagfit(t, zhi, zbi, mm)  # box loop: box vs head
        o['f_minus_b'] = np.nanmean((zf - zbi)[gg & okb]) if (gg & okb).sum() else np.nan
    if gg.sum() >= 15 and np.ptp(zhi[gg]) > 20:
        o['tau_x'], o['gain_x'], _ = lagfit(t, zhi, zf, gg)
    lags = [f(r['af_lag_ms']) for r, tt in zip(fly, t) if tt >= 0.1 and r['af_lag_ms']]
    o['boxlag'] = np.nanmedian(lags) if lags else np.nan
D = list(O.values())
ad = np.array([o['ad'] for o in D])
zh = np.array([o['zh'] for o in D])
ses = np.array([o['sess'] for o in D])
path = np.array([o['pathrep'] for o in D])


def contrast(y, mask=None):
    mask = np.ones(len(y), bool) if mask is None else mask
    mk = mask & np.isfinite(y)
    a, b = y[mk & (ad == -2)], y[mk & (ad == 2)]
    if len(a) < 3 or len(b) < 3:
        return None
    d = b.mean() - a.mean()
    bs = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(4000)]
    return (
        a.mean(),
        b.mean(),
        d,
        np.percentile(bs, 2.5),
        np.percentile(bs, 97.5),
        np.percentile(bs, 5),
        np.percentile(bs, 95),
        len(a),
        len(b),
    )


def perm_path(y, n=5000):
    mk = np.isfinite(y)
    yy, aa, pp = y[mk], ad[mk], path[mk]
    st = lambda l: yy[l == 2].mean() - yy[l == -2].mean()
    o_ = st(aa)
    idx = [np.where(pp == p)[0] for p in set(pp)]
    c = 0
    for _ in range(n):
        l = aa.copy()
        for ii in idx:
            l[ii] = rng.permutation(l[ii])
        c += abs(st(l)) >= abs(o_) - 1e-12
    return c / n


def paired(y):
    dif = []
    for p in range(30):
        a = y[(path == p) & (ad == -2) & np.isfinite(y)]
        b = y[(path == p) & (ad == 2) & np.isfinite(y)]
        if len(a) and len(b):
            dif.append(b.mean() - a.mean())
    dif = np.array(dif)
    bs = [rng.choice(dif, len(dif)).mean() for _ in range(4000)]
    return dif.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5), len(dif)


def ols(y):
    mk = np.isfinite(y)
    X = np.c_[np.ones(mk.sum()), (ad[mk] == 2).astype(float), zh[mk] - 895, ses[mk]]
    c, *_ = np.linalg.lstsq(X, y[mk], rcond=None)
    bs = []
    ii = np.where(mk)[0]
    for _ in range(2000):
        j = rng.choice(ii, len(ii))
        Xb = np.c_[np.ones(len(j)), (ad[j] == 2).astype(float), zh[j] - 895, ses[j]]
        bs.append(np.linalg.lstsq(Xb, y[j], rcond=None)[0][1])
    return c[1], np.percentile(bs, 2.5), np.percentile(bs, 97.5)


MET = [
    ('on_share', 'Box on bird (share of flight stills)', 100),
    ('first_loss', 'First loss (ms, 4000=never)', 1),
    ('frozen', 'Froze (share of takeoffs)', 100),
    ('freeze_t', 'Freeze onset (ms)', 1),
    ('boxlag', 'Box lag (ms)', 1),
    ('ifx', 'In focus, box on (%)', 100),
    ('absx', 'Mean |err|, box on (mm)', 1),
    ('al_allx', 'Along travel, |v|>50 (mm)', 1),
    ('al2x', 'Along travel, 200-400 mm/s (mm)', 1),
    ('al4', 'Along travel, >400 mm/s (mm)', 1),
    ('al_acc', 'Along travel, accelerating (mm)', 1),
    ('al_dec', 'Along travel, decelerating (mm)', 1),
    ('p90', '90th pct behind error (mm)', 1),
    ('frac_behind40', 'Share of box-on stills >=40 mm behind (%)', 100),
    ('tau_x', 'Lag tau, focus vs head (ms)', 1),
    ('gain_x', 'Gain, focus vs head', 1),
    ('tau_fb', 'Lag tau, focus vs box (ms)', 1),
    ('gain_fb', 'Gain, focus vs box', 1),
    ('tau_bh', 'Lag tau, box vs head (ms)', 1),
    ('f_minus_b', 'Focus - box (mm)', 1),
    ('P_len', 'Longest behind-40 run (stills)', 1),
]
print('EDGE stills kept' if EDGE else 'strip ok-only (primary)')
print(
    f"{'metric':44s} {'-2':>7} {'+2':>7} {'diff':>7} {'95% CI':>17} {'90% CI':>17}  p_path  paired(30 paths)        OLS(+zh,sess)        S1 diff   S2 diff  dist-matched"
)
matched = np.abs(zh - 895) <= 45
for k, nm, sc in MET:
    y = np.array([float(o.get(k, np.nan)) if o.get(k) is not None else np.nan for o in D]) * sc
    r = contrast(y)
    if r is None:
        print(nm, 'n/a')
        continue
    pp = perm_path(y)
    pr = paired(y)
    ol = ols(y)
    r1 = contrast(y, ses == 0)
    r2 = contrast(y, ses == 1)
    rm = contrast(y, matched)
    print(
        f"{nm:44s} {r[0]:7.1f} {r[1]:7.1f} {r[2]:+7.1f} [{r[3]:+6.1f},{r[4]:+6.1f}] [{r[5]:+6.1f},{r[6]:+6.1f}]  {pp:.3f}  {pr[0]:+6.1f} [{pr[1]:+6.1f},{pr[2]:+6.1f}]  {ol[0]:+6.1f} [{ol[1]:+6.1f},{ol[2]:+6.1f}]  {r1[2] if r1 else np.nan:+6.1f}  {r2[2] if r2 else np.nan:+6.1f}  {rm[2] if rm else np.nan:+6.1f} (n {rm[7] if rm else 0}/{rm[8] if rm else 0})"
    )
print('\nper-arm geometry: median of per-takeoff median z_head / DOF / turn')
for a in (-2, 2):
    L = [o for o in D if o['ad'] == a]
    print(
        f"  AD {a:+d}: n {len(L)}  z_head {np.median([o['zh'] for o in L]):.0f} mm (IQR {np.percentile([o['zh'] for o in L], 25):.0f}-{np.percentile([o['zh'] for o in L], 75):.0f})  DOF {np.median([o['dof'] for o in L]):.1f} mm  vmax {np.median([o['vmax'] for o in L]):.0f} mm/s  z range {np.median([o['zh_range'] for o in L]):.0f} mm  flight stills {np.median([o['nfly'] for o in L]):.0f}"
    )
    for s_ in (0, 1):
        M = [o for o in L if o['sess'] == s_]
        print(
            f"      session {s_ + 1}: n {len(M)} z_head {np.median([o['zh'] for o in M]):.0f} DOF {np.median([o['dof'] for o in M]):.1f}"
        )
pickle.dump(D, open(f"{SP}/sec14{'_edge' if EDGE else ''}.pkl", 'wb'))
