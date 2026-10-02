import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
import sharp
from auc_dev import auc


def kernel_disk(r):
    n = int(np.ceil(r)) * 2 + 1
    yy, xx = np.mgrid[:n, :n] - n // 2
    # antialiased disk by supersampling
    ss = 8
    sy, sx = np.mgrid[: n * ss, : n * ss] / ss - n / 2 + 0.5 / ss
    k = ((sx**2 + sy**2) <= r * r).reshape(n, ss, n, ss).mean((1, 3))
    return k / k.sum()


def kernel_line(L, ang):
    n = int(np.ceil(L)) + 3
    n += (n + 1) % 2
    ss = 8
    sy, sx = np.mgrid[: n * ss, : n * ss] / ss - n / 2 + 0.5 / ss
    t = np.radians(ang)
    along = sx * np.cos(t) + sy * np.sin(t)
    perp = -sx * np.sin(t) + sy * np.cos(t)
    k = ((np.abs(along) <= L / 2) & (np.abs(perp) <= 0.5)).reshape(n, ss, n, ss).mean((1, 3))
    return k / k.sum()


def conv(img, k):
    H, W = img.shape
    kh, kw = k.shape
    P = np.pad(img, ((kh, kh), (kw, kw)), mode='reflect')
    F = np.fft.rfft2(P) * np.fft.rfft2(k, P.shape)
    out = np.fft.irfft2(F, P.shape)
    return out[kh + kh // 2 : kh + kh // 2 + H, kw + kw // 2 : kw + kw // 2 + W]


def one(a):
    i, box = a
    g = np.load(f'crops/{i}.npy').astype(np.float32)
    rows = []
    base = sharp.measures(g, box)
    rows.append(dict(i=i, kind='none', p=0, ang=np.nan, es=base['box_es40'], mb=base['box_mb'], mbd=base['box_mb_dir']))
    for r in (2, 3.5, 5):
        m = sharp.measures(np.clip(conv(g, kernel_disk(r)), 0, 255), box)
        rows.append(dict(i=i, kind='defocus', p=r, ang=np.nan, es=m['box_es40'], mb=m['box_mb'], mbd=m['box_mb_dir']))
    for L in (5, 9, 14):
        for ang in (0, 45, 90, 135):
            m = sharp.measures(np.clip(conv(g, kernel_line(L, ang)), 0, 255), box)
            rows.append(dict(i=i, kind='motion', p=L, ang=ang, es=m['box_es40'], mb=m['box_mb'], mbd=m['box_mb_dir']))
    return rows


if __name__ == '__main__':
    s = pd.read_pickle('crops_meta.pkl')
    s = s[(s.err_box_dof.abs() <= 0.5)]
    s = s[s.cbox.apply(lambda b: (b[2] - b[0]) < 500)].sample(120, random_state=2)
    with ProcessPoolExecutor(12) as ex:
        R = [r for rows in ex.map(one, list(zip(s.index, s.cbox))) for r in rows]
    d = pd.DataFrame(R)
    d.to_pickle('synth_blur.pkl')
    base = d[d.kind == 'none'].set_index('i').es
    d['es_rel'] = d.es / d.i.map(base)
    print(
        d.groupby(['kind', 'p'])
        .agg(
            es=('es', 'median'),
            es_rel=('es_rel', 'median'),
            mb=('mb', 'median'),
            mb_q90=('mb', lambda v: v.quantile(0.9)),
            n=('mb', 'count'),
        )
        .round(3)
    )
    for L, r in ((5, 2), (9, 3.5), (14, 5)):
        print(
            f'AUC mb motion L={L} vs defocus r={r}: {auc(d.mb[(d.kind == "motion") & (d.p == L)], d.mb[(d.kind == "defocus") & (d.p == r)]):.3f}',
            f' vs none: {auc(d.mb[(d.kind == "motion") & (d.p == L)], d.mb[d.kind == "none"]):.3f}',
        )
    mo = d[d.kind == 'motion']
    print(
        'direction correct (mb_dir == motion angle):',
        mo.groupby('p').apply(lambda g: (g.mbd == g.ang).mean()).round(2).to_dict(),
    )
