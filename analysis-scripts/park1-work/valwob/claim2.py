"""Claim 2 tests: is the flight wobble lens motion or strip quantisation?
(a) F1 on perched strip-ok box-on stills (lens steady -> strip noise floor) as a rate per second
(b) threshold sweep 8..20 mm
(c) EXIF: step gain inside F1 by lag (period-2 parity test) and by step size; sign agreement
(d) EXIF episode classification at lag -2 vs misaligned lags; calibration windows
(e) F1/F2 overlap (double counting)"""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import build, BINS

S = pd.read_pickle('S.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values)

print('(a) F1 detector run on perched sequences (t_ms<0, box on, strip ok, camera order)')
rows = []
for tk, h in S[S.perch].groupby('tk'):
    z = np.where(h.on.values, h.zf.values, np.nan)
    d = np.diff(z)
    cnt = 0
    runs = 0
    for k in range(len(d)):
        ok = np.isfinite(d[k]) and abs(d[k]) >= 10
        if ok and cnt > 0 and np.sign(d[k]) != np.sign(d[k - 1]):
            cnt += 1
        else:
            runs += cnt >= 3
            cnt = 1 if ok else 0
    runs += cnt >= 3
    rows.append(
        dict(
            tk=tk,
            batch=h.batch.iloc[0],
            n_use=np.isfinite(z).sum(),
            n=len(h),
            f1=runs,
            big=(np.abs(d[np.isfinite(d)]) >= 10).sum(),
            nstep=np.isfinite(d).sum(),
        )
    )
P = pd.DataFrame(rows)
g = P.groupby(P.batch.isin(SIM2).map({True: 'bird-sim2', False: 'old page'}))
print(
    g.agg(
        tk=('tk', 'size'),
        use_s=('n_use', lambda x: x.sum() / 30),
        f1=('f1', 'sum'),
        big=('big', 'sum'),
        nstep=('nstep', 'sum'),
    )
    .assign(big_share=lambda d: d.big / d.nstep, f1_per_s=lambda d: d.f1 / d.use_s)
    .round(4)
    .to_string()
)
fl2 = FL[FL.batch.isin(SIM2) & FL.use]
d = []
for tk, h in fl2.groupby('tk'):
    j = h.j.values
    z = h.z.values
    for k in range(1, len(h)):
        if j[k] == j[k - 1] + 1:
            d.append(z[k] - z[k - 1])
d = np.array(d)
print(
    f'   flight bird-sim2: steps between consecutive usable stills {len(d)}, share >= 10 mm {np.mean(np.abs(d) >= 10):.3f}'
)
print(
    '   share of perched stills strip-ok & box on:',
    round(S[S.perch].pipe(lambda x: (x.on & x.zf.notna()).mean()), 3),
    '; perched stills per takeoff median',
    S[S.perch].groupby('tk').size().median(),
    '(= ms',
    S[S.perch].groupby('tk').size().median() * 33,
    ')',
)

print('\n(b) F1/F2 episode counts (bird-sim2) vs step threshold')
for thr in (8, 10, 12, 15, 20):
    Et, _ = build(S[S.batch.isin(SIM2)], thr=thr)
    print(f'   thr {thr:2d} mm: F1 {(Et.kind == "F1").sum():4d}, F2 {(Et.kind == "F2").sum():3d}')

print(
    '\n(c) EXIF step gain for F1 steps vs lag (EXIF of still k-L <-> strip still k); period-2 zig-zag => sign flips at odd offsets'
)
ep1 = E[(E.kind == 'F1') & E.batch.isin(SIM2)]
ordinary = []


def steps_for(lag, which):
    out = []
    for tk, h in S.groupby('tk', sort=False):
        pass
    return out


# build per takeoff flight arrays with raw EXIF (unaligned) so any lag can be applied
seqs = {}
for tk, h in S.groupby('tk', sort=False):
    h = h.reset_index(drop=True)
    F = flight_keep(h[h.fly])
    seqs[tk] = (h, F.index.values)


def gain_rows(lag, sel):
    X, Y, T = [], [], []
    for tk, (h, idx) in seqs.items():
        if tk not in sel:
            continue
        for a, c in sel[tk]:
            for k in range(a, c):
                i0, i1 = idx[k], idx[k + 1]
                z0, z1 = h.zf[i0], h.zf[i1]
                if not (i0 - lag < len(h) and i1 - lag < len(h) and i0 - lag >= 0):
                    continue
                e0, e1 = h.fdm[i0 - lag], h.fdm[i1 - lag]
                if np.isfinite([z0, z1, e0, e1]).all():
                    X.append(z1 - z0)
                    Y.append(e1 - e0)
                    T.append(tk)
    return np.array(X), np.array(Y), np.array(T)


selF1 = {}
for r in ep1.itertuples():
    selF1.setdefault(r.tk, []).append((r.a, r.c))
# ordinary steps: all consecutive usable flight steps >= 10 mm not in any episode, next step same sign
selOrd = {}
for tk, h in FL[FL.batch.isin(SIM2)].groupby('tk'):
    z = h.z.values
    ep = h.ep.values
    for k in range(1, len(h) - 1):
        if ep[k] or ep[k - 1] or ep[k + 1]:
            continue
        d0, d1 = z[k] - z[k - 1], z[k + 1] - z[k]
        if np.isfinite(d0) and np.isfinite(d1) and abs(d0) >= 10 and np.sign(d0) == np.sign(d1):
            selOrd.setdefault(tk, []).append((k - 1, k))


def boot_gain(X, Y, T, n=1000, seed=4):
    rng = np.random.default_rng(seed)
    u = np.unique(T)
    by = {t: np.where(T == t)[0] for t in u}
    bs = []
    for _ in range(n):
        ii = np.concatenate([by[t] for t in rng.choice(u, len(u))])
        bs.append(np.polyfit(X[ii], Y[ii], 1)[0])
    return np.polyfit(X, Y, 1)[0], np.quantile(bs, 0.025), np.quantile(bs, 0.975)


for nm, sel in (('F1 steps', selF1), ('ordinary continuing steps', selOrd)):
    line = []
    for lag in (-5, -4, -3, -2, -1, 0, 1):
        X, Y, T = gain_rows(lag, sel)
        line.append(f'{lag:+d}:{np.polyfit(X, Y, 1)[0]:+.2f}')
    print(f'   {nm:26} n={len(X)} gains by lag ' + ' '.join(line))
X, Y, T = gain_rows(-2, selF1)
print('   F1 steps at lag -2, by |step|:')
for lo, hi in ((10, 15), (15, 20), (20, 30), (30, 500)):
    m = (np.abs(X) >= lo) & (np.abs(X) < hi)
    g_, l_, h_ = boot_gain(X[m], Y[m], T[m])
    agree = np.mean(np.sign(Y[m][Y[m] != 0]) == np.sign(X[m][Y[m] != 0]))
    print(
        f'     {lo:3d}-{hi:<3d} mm: steps {m.sum():4d} tk {len(np.unique(T[m])):3d} gain {g_:+.2f} [{l_:+.2f}, {h_:+.2f}]; EXIF moved in {np.mean(Y[m] != 0):.2f} of steps, same sign {agree:.2f}'
    )
Xo, Yo, To = gain_rows(-2, selOrd)
print('   ordinary steps at lag -2, by |step|:')
for lo, hi in ((10, 15), (15, 20), (20, 30), (30, 500)):
    m = (np.abs(Xo) >= lo) & (np.abs(Xo) < hi)
    g_, l_, h_ = boot_gain(Xo[m], Yo[m], To[m])
    agree = np.mean(np.sign(Yo[m][Yo[m] != 0]) == np.sign(Xo[m][Yo[m] != 0]))
    print(
        f'     {lo:3d}-{hi:<3d} mm: steps {m.sum():4d} gain {g_:+.2f} [{l_:+.2f}, {h_:+.2f}]; EXIF moved in {np.mean(Yo[m] != 0):.2f}, same sign {agree:.2f}'
    )
np.save('f1steps.npy', np.c_[X, Y])
