"""Coordinator's extra check: the undocumented Canon tag 0x4058 (word 1 = float32 focus distance, mm; read as field/meta.py
does) vs the FocusDistanceLower/Upper bracket. Per batch and file type:
 (1) coverage, resolution, agreement with the bracket;
 (2) lag of each tag behind the image (strip z_focus), fractional lags by linear interpolation of the tag series within a
     takeoff; scored by within-takeoff correlation (as the field agent did), by a lag-specific OLS residual SD, and by the
     correlation of 3-still changes (fit-free);
 (3) tag noise while perched."""

import sys, json, struct

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S.pkl')


def f32(w):
    return struct.unpack('<f', struct.pack('<I', int(w) & 0xFFFFFFFF))[0]


rows = []
for b in BATCHES:
    for e in json.load(open(f'tag4058_{b}.json')):
        v = e.get('Canon_0x4058')
        d = np.nan
        if isinstance(v, str) and len(v.split()) >= 2:
            try:
                x = f32(v.split()[1])
                d = x if 50 < x < 1e6 else np.nan
            except (ValueError, struct.error):
                pass
        rows.append(
            dict(
                batch=b,
                file=e['SourceFile'].split('/')[-1],
                fdf=d,
                lo2=e.get('FocusDistanceLower'),
                hi2=e.get('FocusDistanceUpper'),
            )
        )
T = pd.DataFrame(rows)
S = S.merge(T, on=['batch', 'file'], how='left')
S.to_pickle('S_tag.pkl')
print('(1) coverage and agreement')
for b, g in S.groupby('batch', sort=False):
    ok = g.fdf.notna()
    inb = ((g.fdf >= g.fd_lo * 1000 - 0.5) & (g.fdf <= g.fd_hi * 1000 + 0.5))[ok].mean()
    same_br = ((g.lo2 == g.fd_lo) & (g.hi2 == g.fd_hi)).mean()
    steps = g.groupby('tk').fdf.diff().abs()
    nz = steps[steps > 0]
    print(
        f'   {b:8} {g.file.str[-3:].iloc[0]}: tag present {ok.mean():.3f}; inside the bracket {inb:.3f}; bracket re-read == CSV {same_br:.3f}; '
        f'non-zero still-to-still steps: median {nz.median():.2f} mm, 10th pct {nz.quantile(0.1):.2f}; share of steps with no change {(steps == 0).mean():.2f}'
    )


LAGS = [0, 0.5, 1, 1.5, 1.75, 2, 2.25, 2.5, 2.75, 3, 3.25, 3.5, 4]
print('\n(2) lag of the tag behind the image: tag at still i+k vs strip at still i (k > 0 = tag lags)')
res = {}
for b, g in S.groupby('batch', sort=False):
    for col, nm in (('fdf', 'float 0x4058'), ('fdm', 'bracket mid')):
        wc, rs, dc = {}, {}, {}
        for k in LAGS:
            Z, Y, Zd, Yd, G = [], [], [], [], []
            for tk, h in g.groupby('tk'):
                z = h.zf.values.astype(float)
                y = h[col].values.astype(float)
                n = len(h)
                yk = interp_at(y, np.arange(n) + k)
                m = np.isfinite(z) & np.isfinite(yk)
                if m.sum() >= 3:
                    Z += list(z[m] - z[m].mean())
                    Y += list(yk[m] - yk[m].mean())
                    G += list(z[m] * 0 + 1)
                z3 = np.r_[z[3:] - z[:-3], [np.nan] * 3]
                y3 = np.r_[yk[3:] - yk[:-3], [np.nan] * 3]
                m3 = np.isfinite(z3) & np.isfinite(y3)
                Zd += list(z3[m3])
                Yd += list(y3[m3])
            Z, Y = np.array(Z), np.array(Y)
            wc[k] = np.corrcoef(Z, Y)[0, 1]
            c = np.polyfit(Z, Y, 1)
            rs[k] = (Y - np.polyval(c, Z)).std()
            dc[k] = np.corrcoef(Zd, Yd)[0, 1]
        res[(b, nm)] = (wc, rs, dc)
        bw = max(wc, key=wc.get)
        br = min(rs, key=rs.get)
        bd = max(dc, key=dc.get)
        # fine peak among the tested lags, plus the equal-smoothing comparisons: integers (2 vs 3) and half-integers (1.5 / 2.5 / 3.5)
        print(
            f'   {b:8} {nm:13}: best k within-tk corr {bw} ('
            + ' '.join(f'{k}:{wc[k]:.4f}' for k in (1, 1.5, 2, 2.25, 2.5, 2.75, 3, 3.5))
            + f') | resid SD best {br} ('
            + ' '.join(f'{k}:{rs[k]:.1f}' for k in (1.5, 2, 2.5, 3))
            + f') | 3-still-change corr best {bd} ('
            + ' '.join(f'{k}:{dc[k]:.3f}' for k in (1.5, 2, 2.25, 2.5, 2.75, 3))
            + ')'
        )
print('\n(3) float tag while perched (lens should be steady): within-sequence SD and still-to-still |step|')
for b, g in S[S.perch].groupby('batch', sort=False):
    sd = g.groupby('tk').fdf.std()
    st = g.groupby('tk').fdf.diff().abs()
    zsd = g.groupby('tk').zf.std()
    print(
        f'   {b:8}: tag SD median {sd.median():.2f} mm (strip SD {zsd.median():.2f}); |step| median {st.median():.2f}, 90th pct {st.quantile(0.9):.2f} mm'
    )

print('\n(4) is the float inside the bracket of the same still, the previous or the next? (timing of the two tags)')
for b, g in S.groupby('batch', sort=False):
    out = []
    for m in (-2, -1, 0, 1, 2):
        ins = []
        for tk, h in g.groupby('tk'):
            f = h.fdf.values
            lo = h.fd_lo.values * 1000
            hi = h.fd_hi.values * 1000
            n = len(h)
            for j in range(n):
                if 0 <= j + m < n and np.isfinite(f[j]):
                    ins.append(lo[j + m] - 0.5 <= f[j] <= hi[j + m] + 0.5)
        out.append(f'{m:+d}: {np.mean(ins):.3f}')
    print(f'   {b:8} float(j) inside bracket(j+m): ' + ' '.join(out))
