"""Claim 2 continued: episode-level EXIF classes at the true lag and at misaligned lags; calibration windows;
artefact share bound from the EXIF-moved share; F1/F2 overlap; F1 opportunity-adjusted perched vs flight."""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import BINS

S = pd.read_pickle('S.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values).astype(float)
# per-batch strip->fd fit at lag -2 (lag-specific), predicted bin
fit = {}
for b, g in S.groupby('batch'):
    X, Y = [], []
    for tk, h in g.groupby('tk'):
        z = h.zf.values
        e = h.fdm.values
        for k in range(len(h) - 2):
            if np.isfinite(z[k]) and np.isfinite(e[k + 2]):
                X.append(z[k])
                Y.append(e[k + 2])
    fit[b] = np.polyfit(X, Y, 1)
EDGES = np.array(BINS) * 1000  # lower edges in mm


def predbin(b, z):
    return np.where(np.isfinite(z), np.searchsorted(EDGES, np.polyval(fit[b], z), side='right') - 1, np.nan)


def compress(s):
    o = []
    for x in s:
        if np.isfinite(x) and (not o or x != o[-1]):
            o.append(x)
    return o


def cls(seq):
    c = compress(seq)
    if len(c) == 0:
        return 'NA'
    if any((c[i] - c[i - 1]) * (c[i + 1] - c[i]) < 0 for i in range(1, len(c) - 1)):
        return 'CONFIRMED'
    return 'PARTIAL' if len(c) > 1 else 'FLAT'


seqs = {}
for tk, h in S.groupby('tk', sort=False):
    h = h.reset_index(drop=True)
    F = flight_keep(h[h.fly])
    seqs[tk] = (h, F.index.values)


def classify(tk, a, c, lag, kind):
    h, idx = seqs[tk]
    b = h.batch.iloc[0]
    lo, hi = max(0, a - 1), min(len(idx) - 1, c + 1)
    ii = idx[lo : hi + 1]
    ex = [h.fdb[i - lag] if 0 <= i - lag < len(h) else np.nan for i in ii]
    pr = predbin(b, np.where(h.on[ii].values, h.zf[ii].values, np.nan))
    return cls(ex), cls(pr) == 'CONFIRMED'


rows = []
for r in E.itertuples():
    rec = dict(tk=r.tk, batch=r.batch, kind=r.kind, amp=r.amp)
    for lag in (-2, -1, 0, 3, -7):
        rec[f'ex{lag}'], rec[f'pr'] = classify(r.tk, r.a, r.c, lag, r.kind)
    rows.append(rec)
C = pd.DataFrame(rows)
C.to_pickle('epclass.pkl')
c2 = C[C.batch.isin(SIM2)]
print('(d) bird-sim2 episodes: EXIF class at lag -2 (true) and misaligned lags, among strip-predicted reversals')
for kind in ('F1', 'F2'):
    q = c2[(c2.kind == kind) & c2.pr]
    print(
        f'   {kind}: predicted reversal {len(q)}; CONFIRMED share by lag: '
        + ', '.join(f'{lag:+d}: {(q[f"ex{lag}"] == "CONFIRMED").mean():.2f}' for lag in (-2, -1, 0, 3, -7))
    )
    print(
        f'       at lag -2: '
        + str(q['ex-2'].value_counts().to_dict())
        + '; not predicted: '
        + str(c2[(c2.kind == kind) & ~c2.pr]['ex-2'].value_counts().to_dict())
    )
# calibration: random windows of 4 consecutive usable flight stills (F1-length) not overlapping episodes, where the strip predicts a bin reversal
rng = np.random.default_rng(3)
cal = []
for tk, h in FL[FL.batch.isin(SIM2)].groupby('tk'):
    j = h.j.values
    ep = h.ep.values
    use = h.use.values
    for a in range(0, len(h) - 4, 2):
        if not use[a : a + 4].all() or any(ep[max(0, a - 3) : a + 7]):
            continue
        e_, p_ = classify(tk, a, a + 3, -2, 'win')
        if p_:
            cal.append(dict(tk=tk, ex=e_, ex7=classify(tk, a, a + 3, -7, 'win')[0]))
cal = pd.DataFrame(cal)
print(
    f'   calibration: non-episode 4-still windows with a strip-predicted bin reversal: {len(cal)} ({cal.tk.nunique()} takeoffs); CONFIRMED at lag -2 {(cal.ex == "CONFIRMED").mean():.2f}, at lag -7 {(cal.ex7 == "CONFIRMED").mean():.2f}'
)

# artefact share bound: EXIF-moved share of F1 steps vs ordinary steps, matched on step size and batch (bootstrap over takeoffs)
print(
    '\n(c2) share of steps with an EXIF bin change (lag -2): F1 steps vs ordinary steps of the same size (reweighted)'
)
st = []
for tk, h in FL[FL.batch.isin(SIM2)].groupby('tk'):
    hh, idx = seqs[tk]
    z = h.z.values
    ep = h.ep.values
    jj = h.j.values
    for k in range(1, len(h)):
        d = z[k] - z[k - 1]
        if not np.isfinite(d) or abs(d) < 10:
            continue
        i0, i1 = idx[k - 1], idx[k]
        if i1 + 2 >= len(hh):
            continue
        de = hh.fdb[i1 + 2] - hh.fdb[i0 + 2]
        if not np.isfinite(de):
            continue
        f1 = ('F1' in ep[k]) and ('F1' in ep[k - 1])
        nxt = z[k + 1] - z[k] if k + 1 < len(h) else np.nan
        cont = (not ep[k]) and (not ep[k - 1]) and np.isfinite(nxt) and np.sign(nxt) == np.sign(d)
        st.append(
            dict(
                tk=tk,
                batch=h.batch.iloc[0],
                d=abs(d),
                moved=de != 0,
                same=np.sign(de) == np.sign(d) if de != 0 else np.nan,
                f1=f1,
                cont=cont,
            )
        )
st = pd.DataFrame(st)
st['sb'] = pd.cut(st.d, [10, 15, 20, 30, 1000], right=False)


def ratio(df):
    o = df[df.cont].groupby(['batch', 'sb'], observed=True).moved.mean()
    f = df[df.f1]
    exp = np.array([o.get((b_, s_), np.nan) for b_, s_ in zip(f.batch, f.sb)])
    return f.moved.mean() / np.nanmean(exp)


r0, lo, hi = boot_tk(st, ratio, n=1000)
print(
    f'   F1 steps {st.f1.sum()}, moved {st[st.f1].moved.mean():.3f}; ordinary {st.cont.sum()}, moved {st[st.cont].moved.mean():.3f}; '
    f'ratio F1/ordinary (size- and batch-matched) {r0:.2f} [{lo:.2f}, {hi:.2f}] -> strip-artefact share <= {max(0, 1 - lo):.2f}'
)
print(
    f'   EXIF moves opposite to the strip step: F1 {int((st[st.f1].same == False).sum())} of {int(st[st.f1].moved.sum())}; ordinary {int((st[st.cont].same == False).sum())} of {int(st[st.cont].moved.sum())}'
)

# F1/F2 overlap
ov = 0
for tk, g in E[E.batch.isin(SIM2)].groupby('tk'):
    f1 = g[g.kind == 'F1']
    f2 = g[g.kind == 'F2']
    for r in f2.itertuples():
        ov += any((r.a <= q.c + 2) and (q.a <= r.c + 2) for q in f1.itertuples())
n2 = (E.batch.isin(SIM2) & (E.kind == 'F2')).sum()
print(f'\n(e) bird-sim2 F2 episodes overlapping an F1 episode (+-2 stills): {ov} of {n2}')
# distinct wobble "events": union of F1/F2 intervals per takeoff
ev = 0
for tk, g in E[E.batch.isin(SIM2)].groupby('tk'):
    iv = sorted((r.a - 2, r.c + 2) for r in g.itertuples())
    cur = None
    for a, c in iv:
        if cur is None or a > cur[1]:
            ev += 1
            cur = [a, c]
        else:
            cur[1] = max(cur[1], c)
on_s = FL[FL.batch.isin(SIM2)].on.sum() / 30
print(
    f'   distinct wobble events (merged): {ev}, per box-on s {ev / on_s:.2f} (vs {E.batch.isin(SIM2).sum() / on_s:.2f} counting F1+F2 separately)'
)


# opportunity-adjusted F1: rate per 4-usable-still window, perched vs flight (bird-sim2)
def windows(z):
    ok = np.isfinite(z)
    return sum(ok[i : i + 4].all() for i in range(len(z) - 3))


wp = sum(windows(np.where(h.on.values, h.zf.values, np.nan)) for tk, h in S[S.perch & S.batch.isin(SIM2)].groupby('tk'))
wf = sum(windows(h.z.values) for tk, h in FL[FL.batch.isin(SIM2)].groupby('tk'))
nf = (E.batch.isin(SIM2) & (E.kind == 'F1')).sum()
print(
    f'\n(a2) F1 per 4-still window: flight {nf}/{wf} = {nf / wf:.4f}; perched 0/{wp}; expected perched at the flight rate {wp * nf / wf:.1f} (Poisson P(0) = {np.exp(-wp * nf / wf):.2g})'
)
pl = S[S.perch].groupby(['batch', 'tk']).size()
print(
    '   perched stills per takeoff by batch (median, p90, max):',
    pl.groupby('batch').agg(['median', lambda x: x.quantile(0.9), 'max']).to_dict('index'),
)
