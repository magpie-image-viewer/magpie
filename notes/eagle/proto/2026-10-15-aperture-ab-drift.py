# PROTOTYPE, not runtime code.
"""Aperture A/B, part 2: drift, settling, field position, f-number curve, lens comparison.

Input: <scratch>/merged.csv (written by 2026-10-15-aperture-ab-analyse.py, Quality column merged in).
Quality 7 = C-RAW, 4 = lossless RAW (Canon maker note). Every cell is C-RAW except ISO 51200 from R52_7173 on (RAW);
the ten C-RAW f/1.4 frames at 51200 are left out of the 51200 cell and used only for the C-RAW vs RAW check.
Usage: python 2026-10-15-aperture-ab-drift.py <scratch dir>
"""

import sys, os

import numpy as np
import pandas as pd

RNG = np.random.default_rng(1015)


def cells(d):
    d = d.copy()
    d['cellname'] = d.lens + ' ISO' + d.ISO.astype(str) + ' sh' + d.ShutterMode.astype(str)
    craw51 = (d.ISO == 51200) & (d.Quality == 7)
    return d[~craw51], d[craw51]


def residuals(d, q):
    """per frame: r = ln q - ln median(q over the main block of the same cell and f-number). The main block is the
    first run of ten or more frames at that f-number; later frames (sweep back, interleaved tail) are 'tail'."""
    d = d.sort_values('num').copy()
    d['run'] = (d.FNumber != d.FNumber.shift()).cumsum()
    runlen = d.groupby('run').FNumber.transform('size')
    d['block'] = runlen >= 10
    ref = d[d.block].groupby(['cellname', 'FNumber'])[q].median()
    d['r'] = np.log(d[q]) - np.log([ref.get((c, f), np.nan) for c, f in zip(d.cellname, d.FNumber)])
    # position inside the run (0 = first frame after an aperture change)
    d['pos'] = d.groupby('run').cumcount()
    return d


def boot_med(x, n=4000):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) < 2:
        return np.median(x) if len(x) else np.nan, np.nan, np.nan
    b = np.median(RNG.choice(x, (n, len(x))), 1)
    return np.median(x), *np.percentile(b, [2.5, 97.5])


def abab_contrasts(g, q):
    """three consecutive frames X Y X with Y at another f-number: c = ln q(Y) - (ln q(X1) + ln q(X3)) / 2 cancels
    linear drift. Compared with the block-median log ratio of the same pair: delta = c - ln(med_Y / med_X)."""
    g = g.sort_values('num')
    f = g.FNumber.to_numpy()
    v = np.log(g[q].to_numpy(float))
    med = g[g.block].groupby('FNumber')[q].median()
    out = []
    for i in range(1, len(f) - 1):
        if f[i - 1] == f[i + 1] != f[i]:
            c = v[i] - (v[i - 1] + v[i + 1]) / 2
            out.append((int(g.num.iloc[i]), f[i - 1], f[i], c, c - np.log(med[f[i]] / med[f[i - 1]])))
    return out


def main():
    sd = sys.argv[1]
    d = pd.read_csv(os.path.join(sd, 'merged.csv'))
    d, craw51 = cells(d)
    for q in ('img_b_G', 'strip_b_G'):
        print(f'\n===== {q}')
        r = residuals(d, q)
        print(
            '-- tail frames (after the main block of their f-number): median residual ln(q / block median), '
            'frame bootstrap CI'
        )
        for c, g in r[~r.block].groupby('cellname'):
            m, lo, hi = boot_med(g.r)
            print(f'  {c}: n {len(g)}  {m:+.4f} [{lo:+.4f}, {hi:+.4f}]')
        print('-- settling: residual of the first frame of a run vs the others (all runs, all cells)')
        for p0, g in r.groupby(r.pos == 0):
            m, lo, hi = boot_med(g.r)
            print(f'  first frame {p0}: n {len(g)}  {m:+.4f} [{lo:+.4f}, {hi:+.4f}]')
        print('-- residual vs time inside the main blocks (slope of r on t per 100 s, per cell)')
        for c, g in r[r.block].groupby('cellname'):
            gg = g.copy()
            gg['rc'] = gg.r - gg.groupby('FNumber').r.transform('mean')
            gg['tc'] = gg.t - gg.groupby('FNumber').t.transform('mean')
            s = np.polyfit(gg.tc, gg.rc, 1)[0] * 100
            print(
                f'  {c}: within-block slope {s:+.4f} per 100 s (block span about {g.groupby("FNumber").t.agg(np.ptp).median():.1f} s)'
            )
        print('-- ABAB / XYX contrasts (ln, drift-cancelling); delta = contrast minus block-median log ratio')
        for c, g in r.groupby('cellname'):
            for num, fx, fy, cc, dl in abab_contrasts(g, q):
                print(
                    f'  {c} R52_{num}: f/{fx:g} f/{fy:g} f/{fx:g}  c {cc:+.4f}  ratio {np.exp(cc):.4f}  delta {dl:+.4f}'
                )
    print('\n===== C-RAW vs RAW at ISO 51200 f/1.4 (RF, electronic)')
    raw14 = d[(d.ISO == 51200) & (d.FNumber == 1.4)]
    for q in ('img_b_G', 'strip_b_G', 'img_hp_G', 'comb_img'):
        print(
            f'  {q}: C-RAW median {craw51[q].median():.1f} (n {len(craw51)}), RAW {raw14[q].median():.1f} '
            f'(n {len(raw14)}), ratio {craw51[q].median() / raw14[q].median():.4f}'
        )
    print('\n===== field position: G1 tile variance ratio, f/1.4 (or f/1.8 EF) vs f/4, per cell (6 x 8 tiles)')
    tiles = [c for c in d.columns if c.startswith('tile_G1_')]
    for c, g in d.groupby('cellname'):
        fw = g.FNumber.min()
        a = g[g.FNumber == fw][tiles].median()
        b = g[g.FNumber == 4.0][tiles].median()
        rr = (a / b).to_numpy().reshape(6, 8)
        print(
            f'  {c} f/{fw:g}/f/4: min {rr.min():.4f} max {rr.max():.4f} sd {rr.std():.4f} centre {rr[2:4, 3:5].mean():.4f} corners {np.mean([rr[0, 0], rr[0, -1], rr[-1, 0], rr[-1, -1]]):.4f}'
        )
        print('    ' + '\n    '.join(' '.join(f'{v:.3f}' for v in row) for row in rr))
    print('\n===== f-number curve, img_b_G ratio to f/4, by lens and cell; x = stops wider than f/4 = 2 log2(4 / N)')
    for c, g in d.groupby('cellname'):
        med = g.groupby('FNumber').img_b_G.median()
        rat = med / med[4.0]
        print('  ' + c + ': ' + '  '.join(f'f/{f:g} ({2 * np.log2(4 / f):.2f} st) {v:.4f}' for f, v in rat.items()))


if __name__ == '__main__':
    main()
