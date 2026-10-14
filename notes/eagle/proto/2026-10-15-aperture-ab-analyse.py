# PROTOTYPE, not runtime code.
"""Aperture A/B analysis: per-cell dark statistics vs f-number, ratios to f/4 with frame-level bootstrap CIs, and drift.

Inputs: exif.csv (exiftool -n -csv of the folder) and dark.csv (2026-10-15-aperture-ab-measure.py), both in <scratch>.
Usage: python 2026-10-15-aperture-ab-analyse.py <scratch dir>
"""

import os, sys

import numpy as np
import pandas as pd

RNG = np.random.default_rng(15)
NBOOT = 4000


def load(sd):
    e = pd.read_csv(os.path.join(sd, 'exif.csv'))
    d = pd.read_csv(os.path.join(sd, 'dark.csv'))
    e['file'] = e.FileName
    d = d.merge(
        e[
            [
                'file',
                'DateTimeOriginal',
                'SubSecTimeOriginal',
                'ISO',
                'FNumber',
                'LensModel',
                'ShutterMode',
                'CameraTemperature',
            ]
        ],
        on='file',
    )
    d['lens'] = np.where(d.LensModel.str.startswith('EF'), 'EF50/1.8STM', 'RF50/1.4L')
    t = pd.to_datetime(d.DateTimeOriginal, format='%Y:%m:%d %H:%M:%S') + pd.to_timedelta(
        d.SubSecTimeOriginal / 100, 's'
    )
    d['t'] = (t - t.min()).dt.total_seconds()
    d['num'] = d.file.str[4:8].astype(int)
    for k in ('strip_b', 'img_b', 'img_hp', 'img_mu', 'strip_row', 'img_row'):
        d[k + '_G'] = (d[k + '_G1'] + d[k + '_G2']) / 2
    d['cell'] = list(zip(d.lens, d.ISO, d.ShutterMode))
    return d.sort_values('num').reset_index(drop=True)


def boot_ratio(x, y):
    """median(x) / median(y) with a frame-level bootstrap 95 % CI (frames resampled within each group)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    r = np.median(x) / np.median(y)
    bx = np.median(RNG.choice(x, (NBOOT, len(x))), 1)
    by = np.median(RNG.choice(y, (NBOOT, len(y))), 1)
    lo, hi = np.percentile(bx / by, [2.5, 97.5])
    return r, lo, hi


def cell_table(d, q, ref=4.0):
    rows = []
    for cell, g in d.groupby('cell'):
        yref = g.loc[g.FNumber == ref, q]
        for f, h in g.groupby('FNumber'):
            r, lo, hi = boot_ratio(h[q], yref) if len(h) > 1 else (np.median(h[q]) / np.median(yref), np.nan, np.nan)
            rows.append(
                dict(
                    lens=cell[0],
                    iso=cell[1],
                    shutter=cell[2],
                    f=f,
                    n=len(h),
                    med=np.median(h[q]),
                    ratio=r,
                    lo=lo,
                    hi=hi,
                    T=f"{h.CameraTemperature.min()}-{h.CameraTemperature.max()}",
                )
            )
    return pd.DataFrame(rows)


def drift_fit(g, q):
    """per cell: log q = sum_f c_f [f-number dummies] + beta * t (s). The interleaved tail and (12800) the down-sweep
    make beta identifiable; returns beta (per 100 s, relative) with a frame bootstrap CI, and the f-number effects
    relative to f/4 after the drift term."""
    fs = sorted(g.FNumber.unique())
    y = np.log(g[q].to_numpy(float))
    X = np.column_stack([(g.FNumber == f).to_numpy(float) for f in fs] + [g.t.to_numpy(float) / 100])

    def fit(idx):
        c, *_ = np.linalg.lstsq(X[idx], y[idx], rcond=None)
        return c

    c = fit(np.arange(len(y)))
    B = np.array([fit(RNG.integers(0, len(y), len(y))) for _ in range(1000)])
    i4 = fs.index(4.0)
    eff = {f: (np.exp(c[i] - c[i4]), *np.exp(np.percentile(B[:, i] - B[:, i4], [2.5, 97.5]))) for i, f in enumerate(fs)}
    beta = (c[-1], *np.percentile(B[:, -1], [2.5, 97.5]))
    return beta, eff


def abab(g, q, fa, fb):
    """drift-cancelling contrasts from adjacent frames: for every run x_A x_B x_A (or B A B) of consecutive frames,
    the log contrast log A - log B with the middle frame against the mean of the outer two (linear drift cancels)."""
    s = g.sort_values('num')
    f = s.FNumber.to_numpy()
    v = np.log(s[q].to_numpy(float))
    out = []
    for i in range(1, len(f) - 1):
        if f[i - 1] == f[i + 1] and {f[i - 1], f[i]} == {fa, fb}:
            c = v[i] - (v[i - 1] + v[i + 1]) / 2
            out.append(c if f[i] == fa else -c)
    return np.array(out)


def main():
    sd = sys.argv[1]
    d = load(sd)
    pd.set_option('display.width', 200)
    print(
        'signal check (image mean minus strip mean, G, DN): median %.2f, range %.2f..%.2f'
        % (d.img_mu_G.median(), d.img_mu_G.min(), d.img_mu_G.max())
    )
    print('Frame Noise status counts:', d.fn_status.value_counts().to_dict())
    for q in (
        'strip_b_G',
        'img_b_G',
        'img_hp_G',
        'strip_b_R',
        'strip_b_B',
        'img_b_B',
        'img_mu_G',
        'img_row_G',
        'comb_img',
        'comb_strip',
    ):
        print('\n==', q, '(ratio = cell median / f/4 median, frame bootstrap 95 % CI)')
        print(cell_table(d, q).round(4).to_string(index=False))
    print('\n== drift model log q = c_f + beta t')
    for cell, g in d.groupby('cell'):
        for q in ('strip_b_G', 'img_b_G'):
            beta, eff = drift_fit(g, q)
            print(cell, q, 'beta per 100 s %.4f [%.4f, %.4f]' % beta)
            print('   ', '  '.join('f/%g %.4f [%.4f,%.4f]' % (f, *e) for f, e in eff.items()))
    print('\n== temperature vs time per cell (corr)')
    for cell, g in d.groupby('cell'):
        print(
            cell,
            'corr(T, t) %.2f' % np.corrcoef(g.CameraTemperature, g.t)[0, 1],
            'T',
            g.CameraTemperature.min(),
            g.CameraTemperature.max(),
            'span s %.0f' % g.t.ptp() if hasattr(g.t, 'ptp') else np.ptp(g.t),
        )
    d.to_csv(os.path.join(sd, 'merged.csv'), index=False)


if __name__ == '__main__':
    main()
