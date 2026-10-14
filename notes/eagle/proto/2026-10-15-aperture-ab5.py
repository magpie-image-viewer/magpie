# PROTOTYPE, not runtime code.
"""Aperture A/B session 5 (lit flat on a lamp, lossless, ISO 6400, electronic): exposure check per frame, then the
pair photon-transfer a (reuses 2026-10-15-aperture-ab3.py: tile_pairs, planes).

Per frame: G1 mean above black in the central 20 % (w x h), corner/centre ratio (8 % corners), fraction of G1 and of all
CFA samples at or above 0.98 x white, raw maximum, row banding (row-mean residual after a 4th-order fit, rms and
dominant period).
Usage: python 2026-10-15-aperture-ab5.py <cr3 folder> <scratch dir> [m_lo m_hi]
"""

import importlib.util, os, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('ab3', os.path.join(HERE, '2026-10-15-aperture-ab3.py'))
ab3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab3)
RNG = np.random.default_rng(5)


def profile(path):
    from field import rawcrop

    inf = rawcrop.info(path)
    cl, ct, cw, ch = inf['crop']
    m = rawcrop.sensor(path, cl & ~1, ct & ~1, (cl + cw) & ~1, (ct + ch) & ~1)
    white = float(inf['white'])
    P = ab3.planes(path)
    g = P['G1']
    H, W = g.shape
    c = g[int(0.4 * H) : int(0.6 * H), int(0.4 * W) : int(0.6 * W)]
    k = int(0.08 * min(H, W))
    corners = np.mean([g[:k, :k].mean(), g[:k, -k:].mean(), g[-k:, :k].mean(), g[-k:, -k:].mean()])
    rm = g.mean(1)
    x = np.arange(len(rm))
    band = rm / np.polyval(np.polyfit(x, rm, 4), x) - 1
    spec_ = np.abs(np.fft.rfft(band)) ** 2
    fr = np.fft.rfftfreq(len(band))
    j = 3 + int(np.argmax(spec_[3:]))
    return dict(
        centre=float(c.mean()),
        corner_over_centre=float(corners / c.mean()),
        centre_sd_rel=float(
            np.std(
                [
                    c[i : i + 64, jj : jj + 64].mean()
                    for i in range(0, c.shape[0] - 63, 64)
                    for jj in range(0, c.shape[1] - 63, 64)
                ]
            )
            / c.mean()
        ),
        sat_all=float((m >= 0.98 * white).mean()),
        raw_max=int(m.max()),
        white=white,
        black_g=float(inf['black'][1]),
        band_rms=float(band.std()),
        band_period=float(1 / fr[j]),
        b_strip=(P['b_G1'] + P['b_G2']) / 2,
    )


def main():
    folder, sd = sys.argv[1], sys.argv[2]
    os.chdir(sd)
    e = pd.read_csv('exif.csv').rename(columns={'FileName': 'file'})
    rows = [dict(file=f, **profile(os.path.join(folder, f))) for f in e.file]
    d = pd.DataFrame(rows).merge(e[['file', 'FNumber', 'ExposureTime']], on='file')
    d['num'] = d.file.str[4:8].astype(int)
    d.to_csv('profile.csv', index=False)
    pd.set_option('display.width', 220)
    print(d.drop(columns=['white']).round(4).to_string(index=False))
    print(
        d.groupby(['FNumber', 'ExposureTime'])
        .agg(
            n=('file', 'size'),
            centre=('centre', 'median'),
            cc=('corner_over_centre', 'median'),
            sat=('sat_all', 'max'),
            rawmax=('raw_max', 'max'),
            band=('band_rms', 'median'),
            b=('b_strip', 'median'),
        )
        .round(4)
        .to_string()
    )
    if len(sys.argv) > 4:
        lo, hi = float(sys.argv[3]), float(sys.argv[4])
        pairs(folder, d, lo, hi)


def pairs(folder, d, lo, hi):
    """pair estimator on tiles with m in [lo, hi]; b = image-area b = R_IMG x strip b (R_IMG 0.946 from session 3);
    also the central-tile variant with strip b."""
    rows = []
    for (fn, t), g in d.groupby(['FNumber', 'ExposureTime']):
        files = g.sort_values('num').file.tolist()
        for i in range(0, len(files) - 1, 2):
            P1, P2 = ab3.planes(os.path.join(folder, files[i])), ab3.planes(os.path.join(folder, files[i + 1]))
            for pl in ('G1', 'G2'):
                T = ab3.tile_pairs(P1[pl], P2[pl], 0.946 * P1['b_' + pl], 0.946 * P2['b_' + pl])
                Tm = T[(T.m >= lo) & (T.m <= hi)]
                H, W = T.ti.max() + 1, T.tj.max() + 1
                cen = T[(T.ti >= H // 4) & (T.ti < H - H // 4) & (T.tj >= W // 4) & (T.tj < W - W // 4)]
                rows.append(
                    dict(
                        f=fn,
                        t=t,
                        pair=f'{files[i][4:8]}-{files[i + 1][4:8]}',
                        plane=pl,
                        n_m=len(Tm),
                        m_matched=Tm.m.median() if len(Tm) else np.nan,
                        a_matched=Tm.a.median() if len(Tm) >= 10 else np.nan,
                        m_cen=cen.m.median(),
                        a_cen=cen.a.median(),
                    )
                )
    R = pd.DataFrame(rows)
    R.to_csv('pairs5.csv', index=False)
    print(R.round(3).to_string(index=False))
    for col in ('a_matched', 'a_cen'):
        print(f'-- {col}: ratio to f/4 (pair bootstrap)')
        ok = R.dropna(subset=[col])
        for t4, ref in ok[ok.f == 4.0].groupby('t'):
            pr = ref.groupby('pair')[col].mean().to_numpy()
            for (fn, t), g in ok[ok.f != 4.0].groupby(['f', 't']):
                pa = g.groupby('pair')[col].mean().to_numpy()
                r = np.median(pa) / np.median(pr)
                if len(pa) > 1 and len(pr) > 1:
                    bs = [np.median(RNG.choice(pa, len(pa))) / np.median(RNG.choice(pr, len(pr))) for _ in range(4000)]
                    lo_, hi_ = np.percentile(bs, [2.5, 97.5])
                else:
                    lo_ = hi_ = np.nan
                print(
                    f'  f/{fn:g} t {t:g} (pairs {len(pa)}, m {g.m_matched.median() if col == "a_matched" else g.m_cen.median():.0f}) '
                    f'vs f/4 t {t4:g} (pairs {len(pr)}, m {ref.m_matched.median() if col == "a_matched" else ref.m_cen.median():.0f}): '
                    f'{r:.4f} [{lo_:.4f}, {hi_:.4f}]'
                )


if __name__ == '__main__':
    main()
