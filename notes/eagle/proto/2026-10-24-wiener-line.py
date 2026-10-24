"""PROTOTYPE, not runtime code. eagle 2026-10-24, Wiener review: what the RAW Box shrink (crxfast_shrink_hf, empirical Wiener
on the finest LeGall 5/3 level of one Bayer plane) does to a thin line, against its strength k, and the Oriented Wiener variant.

Model: one Bayer plane (half-res px), a flat level m0 (DN above black) with thin dark lines of contrast c (DN) and width 1 plane
px, Poisson-Gaussian noise var = a m + b. The shrink scales each L0 coefficient d by g = clip(1 - k v gain2 / E, 0, 1) with E the
3 x 3 mean of d^2 (box3) or the max over 4 orientations of a 5-tap mean (ow, k calibrated for equal white-noise leak).
Reported per line SNR (c / sigma): the fraction of the clean line's L0 energy that survives (signal kept, from the gain applied to
the noisy coefficients times the clean ones), and the noise energy leaked in flat areas. numpy only; reuses the transform of the
study module (magpie-data/eagle-wiener/arms.py is not imported: a copy of the few functions keeps this file self-contained).
Run: .venv/bin/python notes/eagle/proto/2026-10-24-wiener-line.py"""

import math

import numpy as np

GAIN_HL, GAIN_HH = 1.5 * 0.71875, 2.25


def fwd(a, axis):
    a = np.moveaxis(a, axis, -1)
    e, o = a[..., 0::2], a[..., 1::2]
    er = np.concatenate([e[..., 1:], e[..., -1:]], -1)
    d = o - 0.5 * (e + er)
    dl = np.concatenate([d[..., :1], d[..., :-1]], -1)
    return np.moveaxis(e + 0.25 * (dl + d), -1, axis), np.moveaxis(d, -1, axis)


def bands(P):
    lo, hi = fwd(P, 1)
    ll, lh = fwd(lo, 0)
    hl, hh = fwd(hi, 0)
    return ll, {'HL': hl, 'LH': lh, 'HH': hh}


def mean3(x):
    p = np.pad(x, 1, mode='edge')
    h, w = x.shape
    return sum(p[i : i + h, j : j + w] for i in range(3) for j in range(3)) / 9


def omax(x, t=5):
    r = t // 2
    p = np.pad(x, r, mode='edge')
    h, w = x.shape
    best = None
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        m = sum(p[r + s * dy : r + s * dy + h, r + s * dx : r + s * dx + w] for s in range(-r, r + 1)) / t
        best = m if best is None else np.maximum(best, m)
    return best


def leak(k, kind, n=512, seed=7):
    d = np.random.default_rng(seed).standard_normal((n, n))
    E = mean3(d * d) if kind == 'box3' else omax(d * d)
    return float(np.mean((np.clip(1 - k / np.maximum(E, 1e-9), 0, 1) * d) ** 2))


def k_ow():
    target, lo, hi = leak(1.0, 'box3'), 0.5, 8.0
    for _ in range(40):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if leak(mid, 'ow') > target else (lo, mid)
    return math.sqrt(lo * hi)


def scene(n, c, angle):
    """flat plane with parallel 1-px dark lines every 16 px at the given angle (deg), contrast c"""
    y, x = np.mgrid[0:n, 0:n].astype(float)
    t = math.radians(angle)
    dist = (x * math.cos(t) + y * math.sin(t)) % 16.0
    return -c * np.clip(1 - np.abs(dist - 8.0), 0, 1)  # triangle profile, FWHM 1 px


def kept(c_over_sigma, angle, k, kind, sigma=10.0, n=256, seed=1):
    clean = scene(n, c_over_sigma * sigma, angle)
    noisy = clean + np.random.default_rng(seed).normal(0, sigma, clean.shape)
    _, bc = bands(clean)
    _, bn = bands(noisy)
    num = den = 0.0
    for name, g2 in (('HL', GAIN_HL), ('LH', GAIN_HL), ('HH', GAIN_HH)):
        d = bn[name]
        v = sigma**2 * g2
        E = mean3(d * d) if kind == 'box3' else omax(d * d)
        g = np.clip(1 - k * v / np.maximum(E, 1e-9), 0, 1)
        num += float(np.sum(g * bc[name] ** 2))  # clean line energy weighted by the gain it receives
        den += float(np.sum(bc[name] ** 2))
    return num / den


def main():
    kw = k_ow()
    print(f'k_ow {kw:.3f} (equal white-noise leak with box3 k 1: {leak(1.0, "box3"):.4f} vs {leak(kw, "ow"):.4f})')
    print(
        'noise leak (share of white-noise energy passed): '
        + ', '.join(f'box3 k{k}: {leak(k, "box3"):.3f}' for k in (2, 1, 0.5, 0.35))
    )
    print('\nshare of the clean 1-px line L0 energy kept (gain-weighted), lines at 0 / 30 / 45 deg')
    print('%8s' % 'c/sigma' + ''.join('%14s' % s for s in ('box3 k2', 'box3 k1', 'box3 k0.5', 'box3 k0.35', 'ow')))
    for cs in (0.5, 1, 2, 4, 8):
        cells = []
        for k, kind in ((2, 'box3'), (1, 'box3'), (0.5, 'box3'), (0.35, 'box3'), (kw, 'ow')):
            v = [kept(cs, a, k, kind) for a in (0, 30, 45)]
            cells.append('%4.2f/%4.2f/%4.2f' % tuple(v))
        print('%8.1f' % cs + ''.join('%15s' % c for c in cells))


if __name__ == '__main__':
    main()
