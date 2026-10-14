# PROTOTYPE, not runtime code.
"""Which aperture tag predicts b? Sessions 1-3 cap-on frames (image b_G at ISO >= 6400, strip b_G at ISO <= 800).

Per cell (session, lens, ISO, shutter mode, compression): y = ln(b / median b of the cell's nominal f/4 frames).
Per tag, x = Av = 2 log2(N_tag). Model: y = cubic polynomial in x, fitted per cell (degree <= n distinct x - 1).
Report the pooled residual SD (frame level) and its bootstrap CI over frames; the floor is the per-(cell, nominal f)
median (categorical) model.
Usage: python 2026-10-15-aperture-tagfit.py <scratch dir>
"""

import os, sys

import numpy as np
import pandas as pd

RNG = np.random.default_rng(3)
TAGS = {
    'ExifIFD:FNumber': 'Exif FNumber (rounded)',
    'ExifIFD:ApertureValue': 'Exif ApertureValue',
    'Canon:FNumber': 'Canon FNumber',
    'Canon:TargetAperture': 'Canon TargetAperture',
}


def load(sd):
    parts = []
    for s, f, tags in (
        ('1', 'aperture-ab/merged.csv', 'aperture-tags.csv'),
        ('2', 'aperture-ab2/merged.csv', 'aperture-tags-2.csv'),
        ('3', 'aperture-ab3/dark.csv', 'aperture-tags-3.csv'),
    ):
        d = pd.read_csv(os.path.join(sd, f), low_memory=False)
        t = pd.read_csv(os.path.join(sd, tags)).rename(columns={'System:FileName': 'file'})
        keep = ['file'] + list(TAGS) + ['ExifIFD:ISO', 'Canon:ShutterMode', 'Canon:Quality', 'ExifIFD:LensModel']
        d = d[[c for c in d.columns if c in ('file', 'img_b_G1', 'img_b_G2', 'strip_b_G1', 'strip_b_G2')]].merge(
            t[keep], on='file'
        )
        d['session'] = s
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    d = d[
        (d['Canon:Quality'] == 4) | (d['ExifIFD:ISO'] != 51200) | (d.session != '1')
    ]  # session 1: lossless 51200 only
    d = d[~((d.session == '3') & (d['ExifIFD:ISO'] == 6400))]  # lit set: no dark b in the image
    use_img = d['ExifIFD:ISO'] >= 6400
    d['b'] = np.where(use_img, (d.img_b_G1 + d.img_b_G2) / 2, (d.strip_b_G1 + d.strip_b_G2) / 2)
    d['cell'] = (
        d.session
        + '|'
        + d['ExifIFD:LensModel']
        + '|'
        + d['ExifIFD:ISO'].astype(str)
        + '|'
        + d['Canon:ShutterMode'].astype(str)
    )
    ref = d[d['ExifIFD:FNumber'] == 4.0].groupby('cell').b.median()
    d = d[d.cell.isin(ref.index)].copy()
    d['y'] = np.log(d.b / d.cell.map(ref))
    return d


def resid(d, tag):
    r = np.empty(len(d))
    for c, g in d.groupby('cell'):
        x = 2 * np.log2(g[tag].to_numpy(float))
        deg = min(3, len(np.unique(np.round(x, 4))) - 1)
        p = np.polyfit(x, g.y, deg)
        r[d.index.get_indexer(g.index)] = g.y - np.polyval(p, x)
    return r


def main():
    d = load(sys.argv[1]).reset_index(drop=True)
    print(f'frames {len(d)}, cells {d.cell.nunique()}')
    floor = d.y - d.groupby(['cell', 'ExifIFD:FNumber']).y.transform('median')
    res = {'categorical (cell x nominal f median)': floor.to_numpy()}
    for t, name in TAGS.items():
        res[name + ', cubic in Av'] = resid(d, t)
    for k, r in res.items():
        sd = np.sqrt(np.mean(r**2))
        bs = [np.sqrt(np.mean(RNG.choice(r, len(r)) ** 2)) for _ in range(2000)]
        lo, hi = np.percentile(bs, [2.5, 97.5])
        print(f'  {k}: residual RMS {sd:.5f} [{lo:.5f}, {hi:.5f}] (ln b), n {len(r)}')
    # cells with 1/3-stop sweeps (more than 4 distinct f): where the tags' x spacings differ
    big = d[d.groupby('cell')['ExifIFD:FNumber'].transform('nunique') > 4]
    print(f'-- cells with > 4 f-numbers only: frames {len(big)}, cells {big.cell.nunique()}')
    for t, name in TAGS.items():
        r = resid(big.reset_index(drop=True), t)
        print(f'  {name}: RMS {np.sqrt(np.mean(r**2)):.5f}')
    fl = big.y - big.groupby(['cell', 'ExifIFD:FNumber']).y.transform('median')
    print(f'  categorical floor: RMS {np.sqrt(np.mean(fl**2)):.5f}')


if __name__ == '__main__':
    main()
