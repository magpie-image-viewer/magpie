#!/usr/bin/env python3
# PROTOTYPE, not runtime code
"""Why RAW Detail's lum_r2post is not monotone in defocus (eagle, 2026-10-19). numpy only, synthetic data.

Observation model (one green-like plane pair, sensor px units):
  scene s(x, y): 'outline' (a few large dark shapes on a flat field: power ~ f^-4, the outline-dominated sharp boxes) or
                 'texture' (1/f amplitude noise: power ~ f^-2)
  blur:          system Gaussian sigma 0.75 px (pixel + OLPF + lens, the in-focus floor of KNOWLEDGE 7) convolved with a
                 uniform defocus disc of diameter d px (thin-lens defocus), d = 0 (in focus) to 24 px
  noise:         two independent Poisson-Gaussian draws of the same blurred scene (var = a m + b), standing in for the
                 independent noise of the plane pair the runtime cross-correlates ((G1 + G2) x (R + B))
  reading:       the runtime formula of field/rawfeat.py: cross power S_B in band [0.15, 0.25) and S_REF in [0.05, 0.10)
                 cycles per sensor px, r2 = log10(max(S_B2, 1e-3 |S_REF|) / S_REF), detection SNRs z = S / sqrt(var_cell * n),
                 posterior shrink toward PRIOR_R -1.5 (sd 0.5) with v = (1/z2^2 + 1/zr^2) / ln(10)^2, z2 floored at 0.3.

Prediction (derived): with a fixed scene the noise-free ratio falls with blur, but once the fine band falls under the
noise (z2 -> small) v grows and lum_r2post is pulled to -1.5. A sharp outline scene has r2 near or below -1.5 (power
law f^-4 gives a band ratio near -1.0 before the system MTF, about -1.4 after it), so far-defocused frames read AS HIGH
AS OR HIGHER THAN the sharp frame: the U-shape seen on the C and H stacks. z2 has no prior and falls monotonically.
The disc's MTF side lobes add a second, smaller rise at large d.

usage: python <this>     (prints a table; a few seconds)
"""

import numpy as np

N = 256  # window side, sensor px (the runtime box is 160-480 px)
PRIOR_R, PRIOR_VAR, Z_FLOOR = -1.5, 0.25, 0.3
BANDS = {'B2': (0.15, 0.25), 'REF': (0.05, 0.10)}  # cycles per sensor px


def freq_grid(n):
    f = np.fft.fftfreq(n)
    return np.hypot(f[:, None], f[None, :])


def scene(kind, rng, mean=1000.0, contrast=0.5):
    """noise-free scene in DN above black"""
    if kind == 'texture':  # 1/f amplitude, isotropic
        fr = freq_grid(N)
        amp = np.where(fr > 0, 1.0 / np.maximum(fr, 1.0 / N), 0.0)
        s = np.real(np.fft.ifft2(amp * np.exp(2j * np.pi * rng.random((N, N)))))
        s = s / s.std()
        return mean * (1 + 0.3 * contrast * s)
    # outline: three discs and a bar on a flat field (sharp boundaries, smooth interiors)
    y, x = np.mgrid[0:N, 0:N]
    s = np.zeros((N, N))
    for cy, cx, r in ((80, 90, 40), (170, 160, 55), (60, 200, 22)):
        s[(y - cy) ** 2 + (x - cx) ** 2 < r * r] = 1.0
    s[200:212, 20:120] = 1.0
    return mean * (1 - contrast * s)


def otf(d, sigma=0.75):
    """system OTF: Gaussian sigma (px) times a uniform disc of diameter d (px); jinc via the 2-D FFT of the disc"""
    fr = freq_grid(N)
    g = np.exp(-2 * (np.pi * sigma * fr) ** 2)
    if d <= 0.5:
        return g
    y, x = np.mgrid[0:N, 0:N]
    y = np.minimum(y, N - y)
    x = np.minimum(x, N - x)
    disc = ((x * x + y * y) <= (d / 2) ** 2).astype(float)
    disc /= disc.sum()
    return g * np.real(np.fft.fft2(disc))


def noisy(img, a, b, rng):
    """Poisson-Gaussian: var = a m + b (DN^2), a in DN per electron"""
    e = rng.poisson(np.maximum(img, 0) / a) * a
    return e + rng.normal(0, np.sqrt(b), img.shape)


def reading(p1, p2, a, b):
    """lum_r2post and lum_z2_log10 by the runtime formulas, on two independently noisy copies"""
    hann = np.outer(np.hanning(N), np.hanning(N))
    w2 = (hann**2).sum()
    F1 = np.fft.fft2((p1 - p1.mean()) * hann)
    F2 = np.fft.fft2((p2 - p2.mean()) * hann)
    cross = np.real(F1 * np.conj(F2))
    fr = freq_grid(N)
    m = 0.5 * (p1.mean() + p2.mean())
    var_cell = ((a * m + b) * w2) ** 2  # variance of one cross-spectrum cell (product of two independent noise terms)
    S, z = {}, {}
    for k, (lo, hi) in BANDS.items():
        sel = (fr >= lo) & (fr < hi)
        S[k] = cross[sel].sum()
        z[k] = S[k] / np.sqrt(var_cell * sel.sum())
    r2 = np.log10(max(S['B2'], 1e-3 * abs(S['REF'])) / S['REF']) if S['REF'] > 0 else np.nan
    v = (1 / max(z['B2'], Z_FLOOR) ** 2 + 1 / max(z['REF'], Z_FLOOR) ** 2) / np.log(10) ** 2
    rhat = r2 if np.isfinite(r2) else -3.0
    post = (rhat / v + PRIOR_R / PRIOR_VAR) / (1 / v + 1 / PRIOR_VAR)
    return post, np.log10(max(z['B2'], Z_FLOOR)), r2


def main():
    rng = np.random.default_rng(7)
    # R5 Mark II-like noise lines (KNOWLEDGE 4): a ~ 2.63 ISO/1000 DN/e, b from the strip
    isos = {'ISO 200': (0.53, 25.0), 'ISO 3200': (8.4, 554.0), 'ISO 12800': (33.7, 7807.0)}
    ds = (0, 2, 4, 6, 8, 12, 16, 24)
    for kind in ('outline', 'texture'):
        s0 = scene(kind, rng)
        S0 = np.fft.fft2(s0)
        print(
            f'\nscene {kind}: lum_r2post / lum_z2_log10 / raw r2 (median of 5 noise draws) by defocus disc diameter d px'
        )
        print('ISO        ' + ''.join(f'd={d:<12}' for d in ds))
        for name, (a, b) in isos.items():
            cells = []
            for d in ds:
                img = np.real(np.fft.ifft2(S0 * otf(d)))
                vals = np.array([reading(noisy(img, a, b, rng), noisy(img, a, b, rng), a, b) for _ in range(5)])
                med = np.nanmedian(vals, axis=0)
                cells.append(f'{med[0]:+.2f}/{med[1]:+.2f}/{med[2]:+.2f} ')
            print(f'{name:<10} ' + ''.join(f'{c:<14}' for c in cells))


if __name__ == '__main__':
    main()


# ---- fix candidate (appended): shrink toward a 'no fine detail' floor instead of the population mean ----
def floor_variant(prior=-3.0):
    """same synthetic sweep; lum_r2post recomputed with PRIOR_R = prior (a frame whose fine band is lost in the noise reads
    'no detail', not 'average detail'). Prints r2post by d for both scenes at ISO 200 and ISO 3200."""
    global PRIOR_R
    keep, PRIOR_R = PRIOR_R, prior
    rng = np.random.default_rng(7)
    ds = (0, 2, 4, 6, 8, 12, 16, 24)
    for kind in ('outline', 'texture'):
        S0 = np.fft.fft2(scene(kind, rng))
        for name, (a, b) in (('ISO 200', (0.53, 25.0)), ('ISO 3200', (8.4, 554.0))):
            r = []
            for d in ds:
                img = np.real(np.fft.ifft2(S0 * otf(d)))
                r.append(np.median([reading(noisy(img, a, b, rng), noisy(img, a, b, rng), a, b)[0] for _ in range(5)]))
            print(f'prior {prior:+.1f} {kind:<8} {name:<9} ' + ' '.join(f'{v:+.2f}' for v in r))
    PRIOR_R = keep


if __name__ == '__main__' and __import__('os').environ.get('FLOOR'):
    floor_variant()
