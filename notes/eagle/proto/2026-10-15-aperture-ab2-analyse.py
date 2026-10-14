# PROTOTYPE, not runtime code.
"""Aperture A/B session 2 (R52_7689..8099): b vs f-number per (lens, ISO, shutter mode), shutter-mode offsets, ISO
dependence, drift. All frames C-RAW (Quality 7), cap-on dark.

Inputs in <scratch>: exif.csv (exiftool -n -csv), dark.csv (2026-10-15-aperture-ab-measure.py).
Usage: python 2026-10-15-aperture-ab2-analyse.py <scratch dir>
"""

import os, sys

import numpy as np
import pandas as pd

RNG = np.random.default_rng(1015)
NB = 4000


def load(sd):
    e = pd.read_csv(os.path.join(sd, 'exif.csv')).rename(columns={'FileName': 'file'})
    d = pd.read_csv(os.path.join(sd, 'dark.csv')).merge(e, on='file')
    d['lens'] = np.where(d.LensModel.str.startswith('RF50'), 'RF50/1.4L', 'RF70-200/2.8L@183')
    t = pd.to_datetime(d.DateTimeOriginal, format='%Y:%m:%d %H:%M:%S') + pd.to_timedelta(
        d.SubSecTimeOriginal / 100, 's'
    )
    d['t'] = (t - t.min()).dt.total_seconds()
    d['num'] = d.file.str[4:8].astype(int)
    for k in ('strip_b', 'img_b', 'img_mu'):
        d[k + '_G'] = (d[k + '_G1'] + d[k + '_G2']) / 2
    return d.sort_values('num').reset_index(drop=True)


def ratio_ci(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    r = np.median(x) / np.median(y)
    if len(x) < 2 or len(y) < 2:
        return r, np.nan, np.nan
    b = np.median(RNG.choice(x, (NB, len(x))), 1) / np.median(RNG.choice(y, (NB, len(y))), 1)
    return r, *np.percentile(b, [2.5, 97.5])


def drift_adjusted(g, q):
    """ln q = c_f + beta t; returns {f: ratio to f/4}, beta per 100 s. Pairs in a sweep and back make beta identifiable."""
    fs = sorted(g.FNumber.unique())
    X = np.column_stack([(g.FNumber == f).to_numpy(float) for f in fs] + [g.t.to_numpy(float) / 100])
    c, *_ = np.linalg.lstsq(X, np.log(g[q].to_numpy(float)), rcond=None)
    i4 = fs.index(4.0)
    return {f: np.exp(c[i] - c[i4]) for i, f in enumerate(fs)}, c[-1]


def fmt(r, lo, hi):
    return f'{r:.3f}' if not np.isfinite(lo) else f'{r:.3f} [{lo:.3f}, {hi:.3f}]'


def main():
    sd = sys.argv[1]
    d = load(sd)
    print('== per cell, ratio to f/4 (cell median / f/4 median, frame bootstrap 95 % CI); adj = drift-adjusted ln fit')
    for (lens, iso, sm), g in d.groupby(['lens', 'ISO', 'ShutterMode']):
        r4 = g[g.FNumber == 4.0]
        qs = ['strip_b_G'] if iso <= 800 else ['img_b_G', 'strip_b_G']
        adj = {q: drift_adjusted(g, q) for q in qs}
        print(
            f'\n## {lens} ISO {iso} shutter {sm}: f/4 n {len(r4)}, f/4 median '
            + ', '.join(f'{q} {r4[q].median():.1f}' for q in qs)
            + ' DN^2; beta per 100 s '
            + ', '.join(f'{q} {adj[q][1]:+.4f}' for q in qs)
        )
        for f, h in g.groupby('FNumber'):
            if f == 4.0:
                continue
            cols = []
            for q in qs:
                cols.append(fmt(*ratio_ci(h[q], r4[q])) + f' adj {adj[q][0][f]:.3f}')
            print(f'| f/{f:g} | {len(h)} | ' + ' | '.join(cols) + ' |')
    print(
        '\n== shutter-mode offsets at one ISO and f-number (RF50; img_b_G at ISO >= 6400): median ratio to mechanical'
        ' or, where no mechanical, to EFC'
    )
    for iso in (12800, 25600):
        g = d[(d.ISO == iso) & (d.lens == 'RF50/1.4L')]
        for f in sorted(g.FNumber.unique()):
            h = g[g.FNumber == f]
            ms = {sm: h[h.ShutterMode == sm].img_b_G for sm in sorted(h.ShutterMode.unique())}
            ref = 0 if 0 in ms else 1
            s = ', '.join(
                f'sm{sm} n {len(v)} med {v.median():.0f} ratio ' + fmt(*ratio_ci(v, ms[ref])) for sm, v in ms.items()
            )
            print(f'  ISO {iso} f/{f:g} (ref sm{ref}): {s}')
    g = d[(d.ISO == 12800) & (d.lens != 'RF50/1.4L')]
    for f in (2.8, 4.0):
        h = g[g.FNumber == f]
        print(
            f'  70-200 ISO 12800 f/{f:g}: sm2 vs sm0 '
            + fmt(*ratio_ci(h[h.ShutterMode == 2].img_b_G, h[h.ShutterMode == 0].img_b_G))
        )
    print('\n== ISO dependence (RF50, electronic, strip_b_G and img_b_G): ratio f/1.4, f/2, f/2.8 to f/4')
    for iso, g in d[(d.lens == 'RF50/1.4L') & (d.ShutterMode == 2)].groupby('ISO'):
        r4 = g[g.FNumber == 4.0]
        s = []
        for f in (1.4, 2.0, 2.8):
            h = g[g.FNumber == f]
            s.append(
                f'f/{f:g} strip '
                + fmt(*ratio_ci(h.strip_b_G, r4.strip_b_G))
                + ('' if iso <= 800 else ' img ' + fmt(*ratio_ci(h.img_b_G, r4.img_b_G)))
            )
        print(f'  ISO {iso} (f/4 n {len(r4)}, strip b_G {r4.strip_b_G.median():.1f}): ' + '; '.join(s))
    print('\n== dark offset img_mu_G (DN) ratio f/1.4 / f/4 per cell (light would give x 8)')
    for (lens, iso, sm), g in d.groupby(['lens', 'ISO', 'ShutterMode']):
        lo_f = g.FNumber.min()
        print(
            f'  {lens} {iso} sm{sm}: f/4 {g[g.FNumber == 4].img_mu_G.median():.1f} DN, f/{lo_f:g}/f/4 '
            + fmt(*ratio_ci(g[g.FNumber == lo_f].img_mu_G, g[g.FNumber == 4].img_mu_G))
        )
    d.to_csv(os.path.join(sd, 'merged.csv'), index=False)


if __name__ == '__main__':
    main()
