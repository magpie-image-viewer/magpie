import sys, itertools

sys.path.insert(0, '.')
from core import *
from st import *

d = takeoffs(merge={'47': '45'})
T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].set_index('takeoff')
T['y'] = T.P.fillna(False).astype(bool)
rows = {}
for tk, s in d.groupby('takeoff'):
    if tk == '11':
        continue
    fl = flight(s.sort_values(['ts', 'file']))
    t = fl.t_ms.values / 1000
    zh = fl.z_head_mm.values
    ok = np.isfinite(zh)
    zhi = np.interp(t, t[ok], zh[ok])
    v = vel2(t, zhi)
    zf = fl.z_focus_mm.values
    e = np.sign(v) * (zf - zhi)
    ov = fl.af_overlap.fillna(0).values
    fz = fl.af_frozen.values == 1
    on = (ov >= 0.25) & ~fz
    okS = fl.focus_state.values == 'ok'
    off = ov < 0.25
    fl1 = t[off][0] * 1000 if off.any() else 4000
    two = np.where(off[:-1] & off[1:])[0]
    fl2 = t[two[0]] * 1000 if len(two) else 4000
    g = on & okS
    m = g & (np.abs(v) >= 200) & (np.abs(v) < 400)
    m2 = g & (np.abs(v) > 50)
    rows[tk] = dict(
        on=np.mean(ov >= 0.25),
        frz=float(fz.any()),
        fl1=fl1,
        fl2=fl2,
        al2=np.mean(e[m]) if m.sum() >= 2 else np.nan,
        alall=np.mean(e[m2]) if m2.sum() >= 3 else np.nan,
        abserr=np.mean(np.abs(zf - zhi)[g]),
        p90=np.percentile(-e[m2], 90) if m2.sum() >= 5 else np.nan,
    )
X = T.join(pd.DataFrame(rows).T)


def boot(a, b, n=4000, rng=np.random.default_rng(3)):
    a = a.dropna().values
    b = b.dropna().values
    bs = [rng.choice(b, len(b)).mean() - rng.choice(a, len(a)).mean() for _ in range(n)]
    return b.mean() - a.mean(), np.percentile(bs, [2.5, 97.5])


for c in ['on', 'frz', 'fl1', 'fl2', 'al2', 'alall', 'abserr', 'p90']:
    dlt, ci = boot(X[X.ad == -2][c], X[X.ad == 2][c])
    dlt0, ci0 = boot(X[(X.ad == -2) & ~X.y][c], X[(X.ad == 2) & ~X.y][c])
    print(
        f'{c:7s} -2 {X[X.ad == -2][c].mean():8.2f} +2 {X[X.ad == 2][c].mean():8.2f} diff {dlt:7.2f} [{ci[0]:.2f},{ci[1]:.2f}] | no-stall takeoffs diff {dlt0:6.2f} [{ci0[0]:.2f},{ci0[1]:.2f}]'
    )
# paired
M = (
    X.reset_index()
    .pivot_table(index=['sess', 'bpair', 'path'], columns='ad', values=['al2', 'alall', 'p90', 'y', 'fl1', 'fl2'])
    .dropna()
)


def sf(dv, rng=np.random.default_rng(5)):
    dv = dv.values
    o = abs(dv.mean())
    c = sum(abs((dv * rng.choice([-1, 1], len(dv))).mean()) >= o for _ in range(20000))
    return dv.mean(), c / 20000


for c in ['al2', 'alall', 'p90', 'fl1', 'fl2']:
    dv = M[(c, 2)] - M[(c, -2)]
    nsf = (M[('y', 2)] == 0) & (M[('y', -2)] == 0)
    print(
        f'paired {c:6s} all n={len(dv)} diff %.2f p %.3f | stall-free pairs n={nsf.sum()} diff %.2f p %.3f'
        % (*sf(dv), *sf(dv[nsf]))
    )
# stall size given stall
S = X[X.y]
for c in ['P_len', 'P_dur', 'P_mean', 'P_min', 'P_t0']:
    a = S[S.ad == -2][c].values
    b = S[S.ad == 2][c].values
    # exact-ish MW via permutation
    allv = np.r_[a, b]
    obs = np.mean(a) - np.mean(b)
    rng = np.random.default_rng(1)
    cnt = 0
    for _ in range(20000):
        p = rng.permutation(allv)
        cnt += abs(p[: len(a)].mean() - p[len(a) :].mean()) >= abs(obs)
    print(
        f'{c}: -2 median {np.median(a):.0f} mean {a.mean():.0f} | +2 median {np.median(b):.0f} mean {b.mean():.0f}  perm p {cnt / 20000:.2f}'
    )
