# PROTOTYPE, not runtime code.
"""Aperture A/B session 3 (R52_8101..8190, lossless RAW, electronic shutter, RF 50 f/1.4L).

Part 1 (comb): cap-on ISO 12800 frames. Code-histogram comb of the G1+G2 image codes per frame (same method as
2026-10-15-aperture-ab-comb.py): a digital gain y = round(G x) on an integer lattice leaves a comb at the distance of
u0 / g to the nearest integer (cycles per code). Fit u0 with g = sqrt(b ratio to f/4).

Part 2 (a on a lit flat field, ISO 6400): photon transfer from frame pairs.
  Observation model per plane pixel: x = s(i, j) + n, var(n) = a s + b, s smooth (defocused wall, vignetting).
  Two frames 1, 2 at the same f-number and shutter speed: d = x1 - k_r x2, with k_r = rowmean1 / rowmean2 per row
  (removes flicker and electronic-shutter row banding, which are multiplicative per row, and the fixed pattern s and
  PRNU, which are the same in both frames). Per tile (central tiles of the crop, 128 x 128 plane px):
      var(d) = (a m1 + b) + k^2 (a m2 + b)  ->  a = (var(d) - (1 + k^2) b) / (m1 + k^2 m2)
  b = the frame pair's Dark Strip variance of the same plane (strip column means removed), DN^2.
  The row normalisation removes one degree of freedom per tile row: var(d) is scaled by W / (W - 1) (W tile width).
  Also: the slope of var(d) / (1 + k^2) on m over all tiles (vignetting gives a range of m), as a check with b free.
Usage: python 2026-10-15-aperture-ab3.py <cr3 folder> <scratch dir>
"""

import os, sys

import numpy as np
import pandas as pd

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(__file__))
RNG = np.random.default_rng(8101)
TILE = 128  # plane px


def comb_spectrum(codes, nfft=1 << 14):
    c = codes.astype(np.int64).ravel()
    mu, sd = c.mean(), c.std()
    lo, hi = int(mu - 2.5 * sd), int(mu + 2.5 * sd)
    h = np.bincount(c[(c >= lo) & (c < hi)] - lo, minlength=hi - lo).astype(float)
    s = np.convolve(h, np.ones(15) / 15, mode='same')
    e = (h / s - 1)[8:-8]
    e = (e - e.mean()) * np.hanning(len(e))
    P = np.abs(np.fft.rfft(e, nfft)) ** 2
    return np.fft.rfftfreq(nfft), P / len(e)


def planes(path):
    """G1, G2 image planes (float64) and the strip variance of G1, G2 (column means removed), DN^2."""
    from field import rawcrop, rawfeat

    inf = rawcrop.info(path)
    W, H = inf['sensor']
    cl, ct, cw, ch = inf['crop']
    o0, o1 = inf['ob']
    y0, y1 = ct & ~1, (ct + ch) & ~1
    m = rawcrop.sensor(path, 0, y0, (cl + cw) & ~1, y1)
    io = rawfeat.plane_offsets(inf['ph'], (cl & ~1, y0))
    so = rawfeat.plane_offsets(inf['ph'], (o0, y0))
    img = m[:, cl & ~1 :]
    strip = m[:, o0:o1].astype(np.float64)
    out = {}
    for k, name in ((1, 'G1'), (2, 'G2')):
        r, c = io[k]
        out[name] = img[r::2, c::2].astype(np.float64) - inf['black'][k]
        sr, sc = so[k]
        s = strip[sr::2, sc::2]
        out['b_' + name] = float((s - s.mean(0, keepdims=True)).var())
    return out


def part1(folder, d):
    from field import rawcrop, rawfeat

    sel = d[d.ISO == 12800]
    rows = []
    for _, r in sel.iterrows():
        p = os.path.join(folder, r.file)
        inf = rawcrop.info(p)
        cl, ct, cw, ch = inf['crop']
        m = rawcrop.sensor(p, cl & ~1, ct & ~1, (cl + cw) & ~1, (ct + ch) & ~1)
        o = rawfeat.plane_offsets(inf['ph'], (cl & ~1, ct & ~1))
        g = np.concatenate([m[o[1][0] :: 2, o[1][1] :: 2].ravel(), m[o[2][0] :: 2, o[2][1] :: 2].ravel()])
        f, P = comb_spectrum(g)
        band = f > 0.02
        k = int(np.argmax(np.where(band, P, 0)))
        rows.append(
            dict(
                file=r.file,
                num=r.num,
                f=r.FNumber,
                peak=f[k],
                snr=P[k] / np.median(P[band]),
                b=(r.img_b_G1 + r.img_b_G2) / 2,
            )
        )
    c = pd.DataFrame(rows)
    print('== Part 1: comb at ISO 12800, lossless, cap-on')
    b4 = c[c.f == 4.0].b.median()
    t = c.groupby('f').agg(
        n=('num', 'size'),
        peak=('peak', 'median'),
        pmin=('peak', 'min'),
        pmax=('peak', 'max'),
        snr=('snr', 'median'),
        b=('b', 'median'),
    )
    t['b_ratio'] = t.b / b4
    print(t.round(4).to_string())
    wide = t[t.index < 4.0]
    us = np.linspace(2, 12, 100001)

    def err(u0):
        u = u0 / np.sqrt(wide.b_ratio.to_numpy())
        return np.abs(u - np.round(u)) - wide.peak.to_numpy()

    s = np.array([np.sum(err(u) ** 2) for u in us])
    u0 = us[int(np.argmin(s))]
    print(
        f'fit u0 {u0:.4f} rms {np.sqrt(s.min() / len(wide)):.5f}; integer u0 rms: '
        + ', '.join(f'{k} {np.sqrt(np.mean(err(k) ** 2)):.4f}' for k in range(3, 9))
    )
    U = round(u0)
    for f, r in wide.iterrows():
        u = U / np.sqrt(r.b_ratio)
        # comb from u0 = U: peak = |U/g - round(U/g)|; invert on the branch U/g in (U-0.5, U)
        g = U / (U - r.peak)
        print(
            f'  f/{f:g}: b ratio {r.b_ratio:.4f}, g from b {np.sqrt(r.b_ratio):.4f}, g from comb {g:.4f}, g^2 {g * g:.4f}'
        )
    c.to_csv('comb12800.csv', index=False)


def tile_pairs(A, B, b1, b2):
    """per central tile: m1, m2, k, var(d) corrected, a. A, B: planes of frames 1 and 2 (black removed)."""
    H, W = A.shape
    out = []
    for i in range(H // TILE):
        for j in range(W // TILE):
            ys, xs = slice(i * TILE, (i + 1) * TILE), slice(j * TILE, (j + 1) * TILE)
            a1, a2 = A[ys, xs], B[ys, xs]
            r1, r2 = a1.mean(1, keepdims=True), a2.mean(1, keepdims=True)
            k = r1 / r2
            dd = a1 - k * a2
            v = dd.var(1).mean() * TILE / (TILE - 1)
            m1, m2 = a1.mean(), a2.mean()
            kk = float((k**2).mean())
            out.append(
                dict(
                    ti=i,
                    tj=j,
                    m1=m1,
                    m2=m2,
                    k2=kk,
                    v=v,
                    a=(v - b1 - kk * b2) / (m1 + kk * m2),
                    y=v / (1 + kk),
                    m=(m1 + kk * m2) / (1 + kk),
                )
            )
    return pd.DataFrame(out)


def part2(folder, d):
    sel = d[d.ISO == 6400].sort_values('num')
    cache = {}

    def get(f):
        if f not in cache:
            cache[f] = planes(os.path.join(folder, f))
        return cache[f]

    # pairs: consecutive frames (in shooting order) of the same group (f-number, exposure time), disjoint
    rows, prof = [], []
    for (fn, t), g in sel.groupby(['FNumber', 'ExposureTime']):
        files = g.sort_values('num').file.tolist()
        for i in range(0, len(files) - 1, 2):
            P1, P2 = get(files[i]), get(files[i + 1])
            for pl in ('G1', 'G2'):
                T = tile_pairs(P1[pl], P2[pl], P1['b_' + pl], P2['b_' + pl])
                H, W = T.ti.max() + 1, T.tj.max() + 1
                cen = T[(T.ti >= H // 4) & (T.ti < H - H // 4) & (T.tj >= W // 4) & (T.tj < W - W // 4)]
                sl = np.polyfit(T.m, T.y, 1)
                rows.append(
                    dict(
                        f=fn,
                        t=t,
                        pair=f'{files[i][4:8]}-{files[i + 1][4:8]}',
                        plane=pl,
                        m=cen.m.median(),
                        m_min=T.m.min(),
                        m_max=T.m.max(),
                        a=cen.a.median(),
                        a_all=T.a.median(),
                        slope=sl[0],
                        icpt=sl[1],
                        b=(P1['b_' + pl] + P2['b_' + pl]) / 2,
                        n_cen=len(cen),
                    )
                )
        # flatness and row banding: one frame per group
        P = get(files[0])['G1']
        H, W = P.shape
        c = P[H // 4 : 3 * H // 4, W // 4 : 3 * W // 4]
        rm = P.mean(1)
        x = np.arange(len(rm))
        smooth = np.polyval(np.polyfit(x, rm, 4), x)
        band = rm / smooth - 1
        spec = np.abs(np.fft.rfft(band)) ** 2
        fr = np.fft.rfftfreq(len(band))
        k = 3 + int(np.argmax(spec[3:]))
        prof.append(
            dict(
                f=fn,
                t=t,
                n=len(files),
                mean=P.mean(),
                centre_mean=c.mean(),
                corner_over_centre=np.mean(
                    [
                        P[: H // 8, : W // 8].mean(),
                        P[-H // 8 :, -W // 8 :].mean(),
                        P[: H // 8, -W // 8 :].mean(),
                        P[-H // 8 :, : W // 8].mean(),
                    ]
                )
                / c.mean(),
                centre_rel_sd_64=np.std(
                    [
                        c[i : i + 64, j : j + 64].mean()
                        for i in range(0, c.shape[0] - 63, 64)
                        for j in range(0, c.shape[1] - 63, 64)
                    ]
                )
                / c.mean(),
                row_band_rms=band.std(),
                row_band_period_rows=1 / fr[k] if fr[k] > 0 else np.nan,
            )
        )
    R = pd.DataFrame(rows)
    R.to_csv('flat_pairs.csv', index=False)
    print('\n== Part 2: flat-field profile (G1 plane of the first frame per group)')
    print(pd.DataFrame(prof).round(4).to_string(index=False))
    print('\n== a per pair (central tiles, median), both planes')
    print(R.round(3).to_string(index=False))
    return R


def ratios(R):
    print('\n== a ratio to f/4 (pair-level bootstrap; pairs x planes as units, planes of one pair kept together)')
    for label, sel in (('EV-matched (t ~ N^2)', R[R.t > 0.00045]), ('1/2500 s (m differs with f)', R[R.t < 0.00045])):
        print(f'-- {label}')
        ref = sel[sel.f == 4.0]
        if not len(ref):
            continue
        for f, g in sel.groupby('f'):
            if f == 4.0:
                continue
            pa = g.groupby('pair').a.mean().to_numpy()
            pr = ref.groupby('pair').a.mean().to_numpy()
            r = np.median(pa) / np.median(pr)
            bs = [np.median(RNG.choice(pa, len(pa))) / np.median(RNG.choice(pr, len(pr))) for _ in range(4000)]
            lo, hi = np.percentile(bs, [2.5, 97.5])
            print(
                f'  f/{f:g}: pairs {len(pa)} vs {len(pr)}; m {g.m.median():.0f} vs {ref.m.median():.0f} DN; '
                f'a {np.median(pa):.3f} vs {np.median(pr):.3f}; ratio {r:.4f} [{lo:.4f}, {hi:.4f}]; '
                f'slope ratio {g.slope.median() / ref.slope.median():.4f}'
            )


def main():
    folder, sd = sys.argv[1], sys.argv[2]
    os.chdir(sd)
    d = pd.read_csv('dark.csv').merge(pd.read_csv('exif.csv').rename(columns={'FileName': 'file'}), on='file')
    d['num'] = d.file.str[4:8].astype(int)
    part1(folder, d)
    ratios(part2(folder, d))


if __name__ == '__main__' and len(sys.argv) == 3:
    main()


# --- Part 2b (added after the first run): m-matched tiles and image-area b ---------------------------------------
# The first run showed (a) the image-area read variance is about 0.88 x the Dark Strip's (pair-fit intercepts, and the
# cap-on frames of sessions 1-2), which biases a low at small m; (b) the pair-fit a still rises slowly with m
# (f/2: 17.45 at m 600, 17.80 at m 1158, slope fits with b free). So apertures are compared on tiles of the SAME mean
# level: every tile (whole crop) with m in [M_LO, M_HI], b = R_IMG x strip b, R_IMG from the median pair intercept /
# strip b. Also a local slope fit over those tiles (b free). Usage: python ... <cr3 folder> <scratch dir> matched
M_LO, M_HI = 750.0, 1150.0


def part2b(folder, d):
    sel = d[d.ISO == 6400].sort_values('num')
    R = pd.read_csv('flat_pairs.csv')
    r_img = float((R.icpt / R.b)[R.t > 0.00045].median())
    print(f'image b / strip b (median pair intercept ratio, EV-matched pairs): {r_img:.4f}')
    rows = []
    for (fn, t), g in sel.groupby(['FNumber', 'ExposureTime']):
        files = g.sort_values('num').file.tolist()
        for i in range(0, len(files) - 1, 2):
            P1, P2 = planes(os.path.join(folder, files[i])), planes(os.path.join(folder, files[i + 1]))
            for pl in ('G1', 'G2'):
                T = tile_pairs(P1[pl], P2[pl], r_img * P1['b_' + pl], r_img * P2['b_' + pl])
                T = T[(T.m >= M_LO) & (T.m <= M_HI)]
                if len(T) < 20:
                    continue
                sl = np.polyfit(T.m, T.y, 1)[0] if T.m.max() - T.m.min() > 150 else np.nan
                rows.append(
                    dict(
                        f=fn,
                        t=t,
                        pair=f'{files[i][4:8]}-{files[i + 1][4:8]}',
                        plane=pl,
                        n_tiles=len(T),
                        m=T.m.median(),
                        a=T.a.median(),
                        slope=sl,
                    )
                )
    M = pd.DataFrame(rows)
    M.to_csv('flat_pairs_matched.csv', index=False)
    print(
        M.groupby(['f', 't'])
        .agg(
            pairs=('pair', 'nunique'),
            tiles=('n_tiles', 'median'),
            m=('m', 'median'),
            a=('a', 'median'),
            slope=('slope', 'median'),
        )
        .round(3)
        .to_string()
    )
    print(f'-- a ratio, tiles with m in [{M_LO:g}, {M_HI:g}] DN (pair bootstrap); reference f/4 EV-matched')
    ref = M[(M.f == 4.0)]
    pr = ref.groupby('pair').a.mean().to_numpy()
    for (fn, t), g in M.groupby(['f', 't']):
        if fn == 4.0:
            continue
        pa = g.groupby('pair').a.mean().to_numpy()
        if len(pa) < 2:
            print(f'  f/{fn:g} t {t:g}: {len(pa)} pair, a ratio {np.median(pa) / np.median(pr):.4f}')
            continue
        bs = [np.median(RNG.choice(pa, len(pa))) / np.median(RNG.choice(pr, len(pr))) for _ in range(4000)]
        lo, hi = np.percentile(bs, [2.5, 97.5])
        print(
            f'  f/{fn:g} t {t:g}: pairs {len(pa)} vs {len(pr)}, a ratio {np.median(pa) / np.median(pr):.4f} '
            f'[{lo:.4f}, {hi:.4f}], slope ratio {g.slope.median() / ref.slope.median():.4f}'
        )


if __name__ == '__main__' and len(sys.argv) > 3 and sys.argv[3] == 'matched':
    os.chdir(sys.argv[2])
    dd = pd.read_csv('dark.csv').merge(pd.read_csv('exif.csv').rename(columns={'FileName': 'file'}), on='file')
    dd['num'] = dd.file.str[4:8].astype(int)
    part2b(sys.argv[1], dd)
