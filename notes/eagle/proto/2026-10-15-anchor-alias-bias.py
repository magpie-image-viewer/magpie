# PROTOTYPE, not runtime code. eagle, 2026-10-15. numpy only.
"""How much sharper does a Pair Rating anchor look than its label? (weak spot 7 of notes/2026-10-15-weak-spots-ranking.md)

field/pairs.py anchor_plane blurs each Bayer plane on its own 2-px grid: the disc OTF is applied at the plane's own
(aliased) frequency, not at the scene's true frequency. Content between the plane Nyquist limit (0.25 cycles per sensor
px) and the sensor Nyquist limit (0.5) folds to f' = 0.5 - f in the plane, so it is attenuated as if it were coarse
detail and survives. In-band content (|fx|, |fy| < 0.25) gets the right OTF.

Synthetic test (noise-free; the anchor's noise top-up is built to match the frames and is left out here):
  scene   grey 1/f texture (beta 2, the alias-meter scene), the same in R, G, B
  base    true disc D0 (sensor px) on the continuous scene, 4-spot OLPF (1 px), pixel box, then the RGGB mosaic
  truth   true disc of diameter Dt on top of the base blur (continuous domain), then the mosaic
  anchor  the base mosaic, each of the four planes blurred by a disc of D_a on its own grid (pairs.anchor_plane, minus
          the noise top-up), D_a from the ANCHOR_D ladder
  render  bilinear demosaic (each channel: missing sites = mean of the nearest same-colour sites), luma = (R + 2G + B)/4
Equivalent true blur: the Dt whose rendered luma has the same high-pass power as the anchor's, in a band of true sensor
frequency |f| (cycles per sensor px). Bands: 0.10-0.25 (in-band; should give Dt ~ D_a, a check of the method), 0.25-0.5
(beyond the plane Nyquist limit: where the error lives), 0.10-0.5 (all fine detail).
Reported: Dt / D_a per anchor (< 1: the anchor looks sharper than its label).
"""

import math

import numpy as np

N = 512


def scene(seed, beta=2.0):
    rng = np.random.default_rng(seed)
    fy = np.fft.fftfreq(N)[:, None]
    fx = np.fft.fftfreq(N)[None, :]
    f = np.hypot(fx, fy)
    f[0, 0] = 1
    amp = f ** (-beta / 2)
    amp[0, 0] = 0
    x = np.real(np.fft.ifft2(amp * np.exp(2j * np.pi * rng.random((N, N)))))
    return 1.0 + 0.3 * x / x.std()


def disc_otf(D, f):
    """OTF of a uniform disc of diameter D (sensor px) at radial frequency f (cycles per sensor px): 2 J1(x) / x"""
    x = np.pi * D * np.asarray(f, float)
    th = np.linspace(0, np.pi, 257)
    J1 = np.trapezoid(np.cos(th[None, :] - x.ravel()[:, None] * np.sin(th[None, :])), th, axis=1) / np.pi
    xs = np.where(x.ravel() == 0, 1e-12, x.ravel())
    out = np.where(x.ravel() == 0, 1.0, 2 * J1 / xs)
    return out.reshape(x.shape)


def disc_otf_grid(D, fy, fx):
    """radial table + interpolation (as pairs.disc_otf_grid)"""
    if D <= 0:
        return np.ones(np.broadcast(fy, fx).shape)
    g = np.linspace(0, 0.75, 1500)
    return np.interp(np.hypot(fy, fx), g, disc_otf(D, g))


def optics(img, D):
    """continuous-domain blur on the sensor grid: pixel box, 4-spot OLPF (1 px), disc D"""
    fy = np.fft.fftfreq(N)[:, None]
    fx = np.fft.fftfreq(N)[None, :]
    H = np.sinc(fx) * np.sinc(fy) * np.cos(np.pi * fx) * np.cos(np.pi * fy) * disc_otf_grid(D, fy, fx)
    return np.real(np.fft.ifft2(np.fft.fft2(img) * H))


def disc_after(img, D):
    """an extra true disc D (applied to an already-blurred sensor-grid image, continuous domain)"""
    fy = np.fft.fftfreq(N)[:, None]
    fx = np.fft.fftfreq(N)[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(img) * disc_otf_grid(D, fy, fx)))


def anchor(mosaic, D):
    """pairs.anchor_plane without the noise top-up: each 2 x 2 phase plane blurred on its own grid, plane frequency
    fftfreq(n) / 2 cycles per sensor px"""
    out = mosaic.copy()
    for oy in (0, 1):
        for ox in (0, 1):
            P = mosaic[oy::2, ox::2]
            fy = np.fft.fftfreq(P.shape[0])[:, None] / 2
            fx = np.fft.fftfreq(P.shape[1])[None, :] / 2
            out[oy::2, ox::2] = np.real(np.fft.ifft2(np.fft.fft2(P) * disc_otf_grid(D, fy, fx)))
    return out


def demosaic_luma(m):
    """bilinear demosaic of an RGGB mosaic (R at (0,0), G at (0,1) and (1,0), B at (1,1)), luma (R + 2G + B) / 4"""
    r, c = np.mgrid[0:N, 0:N]
    masks = {
        'R': (r % 2 == 0) & (c % 2 == 0),
        'G': (r + c) % 2 == 1,
        'B': (r % 2 == 1) & (c % 2 == 1),
    }
    kG = np.array([[0, 1, 0], [1, 4, 1], [0, 1, 0]]) / 4.0
    kRB = np.array([[1, 2, 1], [2, 4, 2], [1, 2, 1]]) / 4.0
    out = {}
    for ch, mk in masks.items():
        k = kG if ch == 'G' else kRB
        x = np.where(mk, m, 0.0)
        p = np.pad(x, 1, mode='wrap')
        y = sum(k[i, j] * p[i : i + N, j : j + N] for i in range(3) for j in range(3))
        out[ch] = y
    return (out['R'] + 2 * out['G'] + out['B']) / 4


def band_power(img, lo, hi):
    F = np.fft.fft2(img - img.mean())
    fy = np.fft.fftfreq(N)[:, None]
    fx = np.fft.fftfreq(N)[None, :]
    f = np.hypot(fx, fy)
    sel = (f >= lo) & (f < hi)
    return float((np.abs(F[sel]) ** 2).sum())


BANDS = ((0.10, 0.25), (0.25, 0.50), (0.10, 0.50))


def main():
    D0 = 1.4  # the base's own blur, about the pair-scale D0 (notes/2026-10-14-r1-weights-final.md: 1.43 px)
    ladder = (1.0, 1.5, 2.1, 3.0, 4.2, 6.0)  # pairs.ANCHOR_D
    grid = np.linspace(0.0, 8.0, 161)
    seeds = (11, 12, 13)
    # truth curves: band power of the rendered luma for an extra true disc Dt on the base
    res = {b: np.zeros((len(seeds), len(ladder))) for b in BANDS}
    for si, sd in enumerate(seeds):
        base = optics(scene(sd), D0)
        truth_pow = {b: [] for b in BANDS}
        for Dt in grid:
            L = demosaic_luma(disc_after(base, Dt))
            for b in BANDS:
                truth_pow[b].append(band_power(L, *b))
        for ai, Da in enumerate(ladder):
            L = demosaic_luma(anchor(base, Da))
            for b in BANDS:
                pa = band_power(L, *b)
                tp = np.array(truth_pow[b])  # falls with Dt (monotone over the grid for these bands, checked below)
                k = int(np.argmin(np.abs(np.log(tp) - math.log(pa))))
                res[b][si, ai] = grid[k]
        mono = all(np.all(np.diff(truth_pow[b]) <= 1e-9 * truth_pow[b][0]) for b in BANDS[:1])
        print(f'seed {sd}: in-band truth curve monotone: {mono}')
    print(f'base blur D0 {D0} px; equivalent true extra disc Dt for each anchor D_a (mean over {len(seeds)} seeds)')
    for b in BANDS:
        row = ', '.join(f'{Da:.1f}->{res[b][:, ai].mean():.2f}' for ai, Da in enumerate(ladder))
        print(f'  band {b[0]:.2f}-{b[1]:.2f} cyc/px: {row}')
    # what the pair scale would then report: anchors labelled hypot(D_a, D0) but looking like hypot(Dt, D0)
    print('label hypot(D_a, D0) vs look hypot(Dt, D0), band 0.10-0.50:')
    for ai, Da in enumerate(ladder):
        Dt = res[BANDS[2]][:, ai].mean()
        print(
            f'  D_a {Da:.1f}: label {math.hypot(Da, D0):.2f} px, look {math.hypot(Dt, D0):.2f} px, '
            f'log2 ratio {math.log2(math.hypot(Dt, D0) / math.hypot(Da, D0)):+.2f}'
        )


if __name__ == '__main__':
    main()
