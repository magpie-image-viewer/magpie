"""Claims 5/6: batch13/14 stalls (primary rule P, own implementation), sensitivity to X1/X2, and the EXIF check of
stall stills with and without the 2-still EXIF lag.
Rule P: flight (t_ms>=0, bird_in), drop rule, camera order; >= 5 consecutive stills with overlap >= .25, not frozen,
strip ok, e = sign(v)*(z_focus - z_head) <= -40 mm, |v| > 50 mm/s, v = +-2-still central difference of the
(interpolated) head depth."""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import BINS

C = pd.read_pickle('epclass.pkl')
E = pd.read_pickle('ep.pkl')


def loadb(b, fn):
    d = pd.read_csv(R + 'cr3/' + b + '/' + fn, low_memory=False)
    d = d[(d.status == 'ok') & d.takeoff.notna() & (d.code_fmt == 5)].copy()
    d['batch'] = b
    t = d.time.astype(str).str.extract(r'(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d):(\d\d)\.?(\d*)')
    base = pd.to_datetime(t[0] + '-' + t[1] + '-' + t[2] + ' ' + t[3] + ':' + t[4] + ':' + t[5])
    d['cam_s'] = (base - pd.Timestamp('2026-01-01')).dt.total_seconds() + t[6].apply(
        lambda s: float('0.' + s) if s else 0.0
    )
    d['takeoff'] = d.takeoff.astype(int)
    if b == 'batch14':
        d.loc[d.takeoff == 47, 'takeoff'] = 45
        d = d[d.takeoff != 11]
    d['tk'] = b + ':' + d.takeoff.astype(str)
    d['fly'] = (d.t_ms >= 0) & (d.bird_in == 1)
    d['fdm'] = (d.fd_lo + d.fd_hi) / 2 * 1000
    return d.sort_values(['tk', 'cam_s', 'file']).reset_index(drop=True)


def vel(t, z, h=2):
    n = len(z)
    v = np.full(n, np.nan)
    for i in range(n):
        a, c = max(0, i - h), min(n - 1, i + h)
        if t[c] > t[a]:
            v[i] = (z[c] - z[a]) / (t[c] - t[a])
    return v


def stall_runs(h, drop=frozenset()):
    """h: all stills of one takeoff (camera order). -> (flight frame, list of runs as index arrays into it)"""
    F = flight_keep(h[h.fly])
    F = F[[f not in drop for f in F.file]]
    if len(F) < 8:
        return F, None
    t = F.t_ms.values / 1000
    zh = F.z_head_mm.values.astype(float)
    ok = np.isfinite(zh)
    if ok.sum() < 5:
        return F, None
    zhi = np.interp(t, t[ok], zh[ok])
    v = vel(t, zhi)
    zf = np.where(F.focus_state == 'ok', F.z_focus_mm, np.nan)
    e = np.sign(v) * (zf - zhi)
    c = (
        (F.af_overlap.fillna(0).values >= 0.25)
        & (F.af_frozen.fillna(0).values != 1)
        & (F.focus_state.values == 'ok')
        & (e <= -40)
        & (np.abs(v) > 50)
    )
    runs = []
    cur = []
    for i, x in enumerate(c):
        if x:
            cur.append(i)
        else:
            if len(cur) >= 5:
                runs.append(np.array(cur))
            cur = []
    if len(cur) >= 5:
        runs.append(np.array(cur))
    F = F.assign(zhi=zhi, e=e)
    return F, runs


X1 = {'batch13:14', 'batch13:55', 'batch14:5', 'batch14:11', 'batch14:46'}
O1 = {('batch14', 'R52_0305.CR3'), ('batch14', 'R52_2069.CR3')}
UNC = set()
# stills of episodes not CONFIRMED at lag -2 (own classification), per batch
FLs = pd.read_pickle('fl.pkl')
for i, r in E.iterrows():
    if C.loc[i, 'ex-2'] == 'CONFIRMED':
        continue
    g = FLs[(FLs.tk == r.tk)]
    for f in g.file.values[r.a : r.c + 1]:
        UNC.add((r.batch, f))
# analyst's windows for F2 were a-2..c+2 in their 'files' list; add that variant
UNC_wide = set(UNC)
for i, r in E.iterrows():
    if C.loc[i, 'ex-2'] == 'CONFIRMED' or r.kind != 'F2':
        continue
    g = FLs[(FLs.tk == r.tk)]
    for f in g.file.values[max(0, r.a - 2) : r.c + 3]:
        UNC_wide.add((r.batch, f))

if __name__ == '__main__':
    print('== stall rates (rule P)')
    for b, fn in (
        ('batch13', 'bird_frames.csv'),
        ('batch13', 'bird_edgefix_frames.csv'),
        ('batch14', 'bird_frames.csv'),
    ):
        d = loadb(b, fn)
        for v in ('V0', 'X1', 'X2', 'X2wide'):
            res = {-2: [], 2: [], 0: []}
            lost = []
            for tk, h in d.groupby('tk', sort=False):
                if v != 'V0' and tk in X1:
                    continue
                drop = frozenset()
                if v == 'X2':
                    drop = frozenset(f for (bb, f) in (O1 | UNC) if bb == b)
                if v == 'X2wide':
                    drop = frozenset(f for (bb, f) in (O1 | UNC_wide) if bb == b)
                F, runs = stall_runs(h, drop)
                if runs is None:
                    continue
                res[int(h.AFAccelDecelTracking.iloc[0])].append((tk, len(runs) > 0))
            a = [x for _, x in res[-2]]
            c = [x for _, x in res[2]]
            print(
                f'   {b} {fn[:14]:14} {v:6}: A/D -2 {sum(a)}/{len(a)}  +2 {sum(c)}/{len(c)}  Fisher p {fisher(sum(a), len(a) - sum(a), sum(c), len(c) - sum(c)):.3f}'
                + (f'  stall takeoffs -2: {sorted(t for t, x in res[-2] if x)}' if v == 'V0' else '')
            )

    print(
        '\n== EXIF check of stall stills: share of run stills whose EXIF bin centre is closer to the strip-predicted fd than to the head-predicted fd'
    )
    for b, fn in (('batch13', 'bird_frames.csv'), ('batch14', 'bird_frames.csv')):
        d = loadb(b, fn)
        fits = {}
        for L in (0, -2):
            X, Y = [], []
            for tk, h in d.groupby('tk'):
                z = np.where(h.focus_state == 'ok', h.z_focus_mm, np.nan)
                e = h.fdm.values
                n = len(h)
                for k in range(n):
                    if 0 <= k - L < n and np.isfinite(z[k]) and np.isfinite(e[k - L]):
                        X.append(z[k])
                        Y.append(e[k - L])
            fits[L] = np.polyfit(X, Y, 1)
        rows = []
        for tk, h in d.groupby('tk', sort=False):
            h = h.reset_index(drop=True)
            F, runs = stall_runs(h)
            if not runs:
                continue
            for run in runs:
                idx = F.index.values[run]
                rec = dict(tk=tk, ad=int(h.AFAccelDecelTracking.iloc[0]), n=len(run), file0=h.file[idx[0]])
                for L in (0, -2):
                    ex = np.array([h.fdm[i - L] if 0 <= i - L < len(h) else np.nan for i in idx])
                    ps = np.polyval(fits[L], F.z_focus_mm.values[run])
                    ph = np.polyval(fits[L], F.zhi.values[run])
                    rec[f'agree{L}'] = np.nanmean(np.abs(ex - ps) < np.abs(ex - ph))
                    rec[f'tie{L}'] = np.nanmean(np.abs(ex - ps) == np.abs(ex - ph))
                    # first two stills of the run separately
                    rec[f'agree_first2_{L}'] = np.nanmean((np.abs(ex - ps) < np.abs(ex - ph))[:2])
                rows.append(rec)
        Q = pd.DataFrame(rows)
        print(
            f'   {b}: {len(Q)} stall runs; median agreement lag 0 {Q.agree0.median():.2f} (min {Q.agree0.min():.2f}), with the 2-still lag {Q["agree-2"].median():.2f} (min {Q["agree-2"].min():.2f}); '
            f'first two stills of a run: lag 0 {Q.agree_first2_0.mean():.2f}, lag-aligned {Q["agree_first2_-2"].mean():.2f}'
        )
        print(Q.round(2).to_string(index=False))
