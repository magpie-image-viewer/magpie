"""Re-check of the EXIF corroboration with the float tag 0x4058 (lag LAGF stills, interpolated):
(a) F1 step gain vs lag; (b) sign agreement and artefact bound; (c) episode-level confirmation (tag reverses with legs >= 5 mm)
at the true and misaligned lags, vs ordinary windows; (d) stall stills: tag closer to strip than to head;
(e) the two batch-7 perched zig-zags."""

import sys

sys.path.insert(0, '.')
from vlib import *

LAGF = float(sys.argv[1]) if len(sys.argv) > 1 else 2.5
S = pd.read_pickle('S_tag.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
seqs = {tk: h.reset_index(drop=True) for tk, h in S.groupby('tk', sort=False)}
fidx = {tk: flight_keep(h[h.fly]).index.values for tk, h in seqs.items()}


def tag_at(tk, idx, k):
    h = seqs[tk]
    return interp_at(h.fdf.values.astype(float), np.asarray(idx, float) + k)


# (a) F1 step gain by lag, and ordinary steps
F2 = FL[FL.batch.isin(SIM2)]
steps = []
for tk, h in F2.groupby('tk'):
    idx = fidx[tk]
    z = h.z.values
    ep = h.ep.values
    zh = h.z_head_mm.values
    for k in range(1, len(h)):
        d = z[k] - z[k - 1]
        if not np.isfinite(d) or abs(d) < 10:
            continue
        nxt = z[k + 1] - z[k] if k + 1 < len(h) else np.nan
        steps.append(
            dict(
                tk=tk,
                batch=h.batch.iloc[0],
                i0=idx[k - 1],
                i1=idx[k],
                d=d,
                zh=zh[k],
                f1=('F1' in ep[k]) and ('F1' in ep[k - 1]),
                cont=(not ep[k]) and (not ep[k - 1]) and np.isfinite(nxt) and np.sign(nxt) == np.sign(d),
            )
        )
st = pd.DataFrame(steps)
print(f'(a) gain of the float tag on strip steps >= 10 mm (bird-sim2), by lag k (tag at still i+k)')
for nm, q in (('F1 steps', st[st.f1]), ('ordinary continuing', st[st.cont])):
    line = []
    for k in (0, 1, 1.5, 2, 2.5, 3, 3.5, 4):
        de = np.array([tag_at(r.tk, [r.i1], k)[0] - tag_at(r.tk, [r.i0], k)[0] for r in q.itertuples()])
        m = np.isfinite(de)
        line.append(f'{k}:{np.polyfit(q.d.values[m], de[m], 1)[0]:+.2f}')
    print(f'   {nm:20} n {len(q)}: ' + ' '.join(line))
st['de'] = [tag_at(r.tk, [r.i1], LAGF)[0] - tag_at(r.tk, [r.i0], LAGF)[0] for r in st.itertuples()]
st['sb'] = pd.cut(st.d.abs(), [10, 15, 20, 30, 1000], right=False)
st['zt'] = st.groupby('batch').zh.transform(lambda x: pd.qcut(x, 3, labels=['near', 'mid', 'far']))
print(f'\n(b) at lag {LAGF}: tag step in the strip direction (and >= 3 mm); by step size')
for lab, q in (('F1', st[st.f1]), ('ordinary', st[st.cont])):
    same = (np.sign(q.de) == np.sign(q.d)) & (q.de.abs() >= 3)
    opp = (np.sign(q.de) != np.sign(q.d)) & (q.de.abs() >= 3)
    print(
        f'   {lab:8}: n {len(q)}, same-direction >= 3 mm {same.mean():.3f}, opposite >= 3 mm {opp.mean():.3f}, |tag step|/|strip step| median {np.nanmedian(q.de.abs() / q.d.abs()):.2f}'
    )
    for sb, g in q.groupby('sb', observed=True):
        s_ = (np.sign(g.de) == np.sign(g.d)) & (g.de.abs() >= 3)
        print(
            f'      {str(sb):12} n {len(g):4d}: same-direction {s_.mean():.2f}; gain {np.polyfit(g.d[g.de.notna()], g.de[g.de.notna()], 1)[0]:.2f}'
        )
st['follow'] = (np.sign(st.de) == np.sign(st.d)) & (st.de.abs() >= 3)


def ratio(df):
    o = df[df.cont].groupby(['batch', 'sb', 'zt'], observed=True).follow.mean()
    f = df[df.f1]
    exp = np.array([o.get(tuple(r), np.nan) for r in f[['batch', 'sb', 'zt']].values])
    return f.follow.mean() / np.nanmean(exp)


r0, lo, hi = boot_tk(st, ratio, n=500)
print(
    f'   F1/ordinary follow ratio (matched on batch x size x depth): {r0:.2f} [{lo:.2f}, {hi:.2f}] -> artefact share <= {max(0, 1 - lo):.2f}'
)


# (c) episode-level confirmation with the float tag
def tag_rev(y, leg=5.0):
    """True if the sequence goes one way by >= leg and back by >= leg (a reversal)"""
    y = y[np.isfinite(y)]
    if len(y) < 3:
        return False
    for i in range(1, len(y) - 1):
        a = y[: i + 1]
        b = y[i:]
        if (y[i] - a.min() >= leg and y[i] - b.min() >= leg) or (a.max() - y[i] >= leg and b.max() - y[i] >= leg):
            return True
    return False


rows = []
for r in E[E.batch.isin(SIM2)].itertuples():
    idx = fidx[r.tk]
    lo_, hi_ = max(0, r.a - 1), min(len(idx) - 1, r.c + 1)
    ii = idx[lo_ : hi_ + 1]
    rec = dict(kind=r.kind, tk=r.tk)
    for k in (LAGF, 2.0, 0.0, -3.0, 6.0):
        rec[k] = tag_rev(tag_at(r.tk, ii, k))
    rows.append(rec)
C = pd.DataFrame(rows)
print(f'\n(c) episodes whose float tag reverses (legs >= 5 mm) over the episode stills +-1:')
for kind, g in C.groupby('kind'):
    print(
        f'   {kind}: n {len(g)}; lag {LAGF}: {g[LAGF].mean():.2f}; lag 2: {g[2.0].mean():.2f}; misaligned lag 0: {g[0.0].mean():.2f}, -3: {g[-3.0].mean():.2f}, +6: {g[6.0].mean():.2f}'
    )
# ordinary windows of 4 usable stills with a strip reversal >= 10 mm legs that are head-explained (bird reversal), not episodes
cal = []
rng = np.random.default_rng(2)
for tk, h in F2.groupby('tk'):
    idx = fidx[tk]
    z = h.z.values
    ep = h.ep.values
    for a in range(0, len(h) - 4, 3):
        w = z[a : a + 4]
        if not np.isfinite(w).all() or any(ep[max(0, a - 3) : a + 7]):
            continue
        cal.append(
            dict(
                strip_rev=tag_rev(w, 10.0),
                tag=tag_rev(tag_at(tk, idx[max(0, a - 1) : a + 5], LAGF)),
                tag_mis=tag_rev(tag_at(tk, idx[max(0, a - 1) : a + 5], -3.0)),
            )
        )
cal = pd.DataFrame(cal)
for sr, g in cal.groupby('strip_rev'):
    print(
        f'   non-episode 4-still windows, strip reversal (10 mm legs) = {sr}: n {len(g)}, tag reverses {g.tag.mean():.2f} (misaligned {g.tag_mis.mean():.2f})'
    )

# (d) stalls with the float tag
from stall import loadb, stall_runs

print(
    f'\n(d) stall stills: aligned float tag closer to the strip-predicted than to the head-predicted value (per-batch fit tag ~ strip)'
)
for b in ('batch13', 'batch14'):
    d = loadb(b, 'bird_frames.csv').merge(S[['batch', 'file', 'fdf']], on=['batch', 'file'], how='left')
    X, Y = [], []
    for tk, h in d.groupby('tk'):
        h = h.reset_index(drop=True)
        z = np.where(h.focus_state == 'ok', h.z_focus_mm, np.nan)
        y = interp_at(h.fdf.values.astype(float), np.arange(len(h)) + LAGF)
        m = np.isfinite(z) & np.isfinite(y)
        X += list(z[m])
        Y += list(y[m])
    c = np.polyfit(X, Y, 1)
    out = []
    for tk, h in d.groupby('tk', sort=False):
        h = h.reset_index(drop=True)
        F, runs = stall_runs(h)
        if not runs:
            continue
        y = interp_at(h.fdf.values.astype(float), np.arange(len(h)) + LAGF)
        for run in runs:
            ii = F.index.values[run]
            ps = np.polyval(c, F.z_focus_mm.values[run])
            ph = np.polyval(c, F.zhi.values[run])
            ag = np.abs(y[ii] - ps) < np.abs(y[ii] - ph)
            out.append(
                dict(
                    tk=tk,
                    n=len(run),
                    agree=np.nanmean(ag),
                    behind_tag=np.nanmedian(np.polyval(c, F.zhi.values[run]) - y[ii]),
                )
            )
    Q = pd.DataFrame(out)
    print(
        f'   {b}: fit tag = {c[0]:.3f} x strip {c[1]:+.0f} mm; {len(Q)} runs: agreement median {Q.agree.median():.2f}, min {Q.agree.min():.2f}; '
        f'tag behind the head-predicted value by a median {Q.behind_tag.median():.0f} mm (run medians {Q.behind_tag.min():.0f} to {Q.behind_tag.max():.0f})'
    )
# (e) the two batch-7 perched zig-zags
for f0 in ('R52_1225.CR3', 'R52_1482.CR3'):
    tk = S[(S.batch == 'batch7') & (S.file == f0)].tk.iloc[0]
    h = seqs[tk]
    P = h[h.perch]
    print(f'(e) batch7 {tk} perched: strip {P.zf.round(0).tolist()}; float tag {P.fdf.round(1).tolist()}')
