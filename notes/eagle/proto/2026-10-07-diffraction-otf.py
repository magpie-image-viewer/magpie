# PROTOTYPE, not runtime code
"""Diffraction terms for the Magpie sharpness readings (eagle, 2026-10-07).

What it shows:
  1. The exact diffraction MTF of a circular, aberration-free pupil, averaged over a visible
     spectrum (polychromatic), against the Gaussian approximation sigma = 0.42 * lambda * N / pitch.
  2. The correction of the RAW Detail band ratio r2 = log10(S_B2 / S_REF) for diffraction:
     delta_r2(N) = log10( <MTF^2>_B2 / <MTF^2>_REF ), the expected shift of a perfectly focused
     frame's r2 caused by the aperture alone. A corrected reading is r2 - delta_r2(N).
  3. The width floor of a Gaussian-equivalent edge, sigma_floor = sqrt(s0^2 + s_airy^2), and the
     corrected width sqrt(max(s^2 - s_airy^2, s_min^2)).
  4. A synthetic check: an ideal step blurred by the exact polychromatic PSF (made in the Fourier
     domain), with Poisson-Gaussian noise; the measured band ratio shift matches delta_r2(N).

Units: pitch in micrometres, spatial frequency in cycles per sensor pixel, sigma in sensor pixels.
Assumptions: thin lens, no aberration, uniform weight over 450-650 nm (green-weighted spectrum would
shift the numbers by a few percent), effective f-number N_eff = N * (1 + m) with N from EXIF (Canon
EXIF FNumber already includes the extender factor).
numpy only.
"""

import numpy as np

LAMBDAS_UM = np.linspace(0.45, 0.65, 21)  # visible band; uniform weight (assumption)
GAUSS_K = 0.42  # sigma of the Gaussian fit to the Airy pattern, in units of lambda * N
LAMBDA_MID_UM = 0.55


def mtf_circular(nu):
    """diffraction MTF of a circular pupil at normalised frequency nu = f / fc, fc = 1 / (lambda N)"""
    nu = np.clip(np.abs(nu), 0.0, 1.0)
    return (2.0 / np.pi) * (np.arccos(nu) - nu * np.sqrt(1.0 - nu * nu))


def mtf_poly(f_cyc_px, n_eff, pitch_um):
    """polychromatic diffraction MTF at spatial frequency f (cycles per sensor px)"""
    f_cyc_um = np.asarray(f_cyc_px, float)[..., None] / pitch_um  # cycles per micrometre
    nu = f_cyc_um * LAMBDAS_UM * n_eff  # f / fc with fc = 1 / (lambda N)
    return mtf_circular(nu).mean(axis=-1)


def mtf_gauss(f_cyc_px, n_eff, pitch_um):
    """Gaussian approximation: exp(-2 pi^2 sigma^2 f^2), sigma = 0.42 lambda N / pitch (px)"""
    s = GAUSS_K * LAMBDA_MID_UM * n_eff / pitch_um
    return np.exp(-2.0 * np.pi**2 * s**2 * np.asarray(f_cyc_px, float) ** 2)


def band_mean_sq(mtf_fn, lo, hi, n_eff, pitch_um):
    """mean of MTF^2 over an annulus lo..hi (cycles per px), weighted by ring circumference
    (2-D spectrum bins are uniform in area, so the ring at radius f carries weight ~ f)"""
    f = np.linspace(lo, hi, 201)
    m2 = mtf_fn(f, n_eff, pitch_um) ** 2
    return np.sum(m2 * f) / np.sum(f)


def delta_r2(n_eff, pitch_um, mtf_fn=mtf_poly, ref=(0.05, 0.10), b2=(0.15, 0.25)):
    """expected shift of log10(S_B2 / S_REF) caused by diffraction alone (relative to N -> 0)"""
    return np.log10(band_mean_sq(mtf_fn, *b2, n_eff, pitch_um) / band_mean_sq(mtf_fn, *ref, n_eff, pitch_um))


def sigma_airy(n_eff, pitch_um):
    """Gaussian-equivalent Airy sigma in sensor px (NOT the disc diameter 2.44 lambda N / pitch)"""
    return GAUSS_K * LAMBDA_MID_UM * n_eff / pitch_um


def width_corrected(s_px, n_eff, pitch_um, s_min=0.3):
    """remove the diffraction part of a Gaussian-equivalent edge width (quadrature subtraction)"""
    sa = sigma_airy(n_eff, pitch_um)
    return np.sqrt(np.maximum(s_px**2 - sa**2, s_min**2))


def synthetic_check(n_eff, pitch_um, size=512, photons=2000.0, read_dn=2.0, seed=0):
    """random-phase texture (1/f amplitude) blurred by the exact polychromatic PSF; returns the
    measured r2 = log10(S_B2/S_REF) with the white-noise floor subtracted"""
    rng = np.random.default_rng(seed)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.fftfreq(size)[None, :]
    fr = np.hypot(fx, fy)
    amp = 1.0 / np.maximum(fr, 1.0 / size)
    spec = amp * np.exp(2j * np.pi * rng.random((size, size)))
    scene = np.real(np.fft.ifft2(spec))
    scene = (scene - scene.min()) / np.ptp(scene)  # 0..1
    otf = mtf_poly(fr, n_eff, pitch_um) if n_eff > 0 else np.ones_like(fr)
    img = np.real(np.fft.ifft2(np.fft.fft2(scene) * otf))
    img = np.clip(img, 0, None) * photons
    noisy = rng.poisson(img) + rng.normal(0, read_dn, img.shape)
    var_noise = img.mean() + read_dn**2  # Poisson + read, white
    P = np.abs(np.fft.fft2(noisy - noisy.mean())) ** 2 / noisy.size - var_noise

    def band(lo, hi):
        m = (fr >= lo) & (fr < hi)
        return P[m].mean()

    return np.log10(max(band(0.15, 0.25), 1e-12) / band(0.05, 0.10))


if __name__ == '__main__':
    pitch = 4.39  # R5 Mark II, from FocalPlaneXResolution 5773 /inch (EXIF)
    print('N     sigma_airy  airy_diam  dR2_exact  dR2_gauss  MTF(0.2)exact  MTF(0.2)gauss')
    for n in (4, 5.6, 7.1, 8, 10, 11, 14, 16):
        print(
            f'{n:4.1f}  {sigma_airy(n, pitch):9.3f}  {2.44 * 0.55 * n / pitch:9.2f}  '
            f'{delta_r2(n, pitch):9.3f}  {delta_r2(n, pitch, mtf_gauss):9.3f}  '
            f'{mtf_poly(0.2, n, pitch).item():12.3f}  {mtf_gauss(0.2, n, pitch):12.3f}'
        )
    d = delta_r2(10, pitch) - delta_r2(7.1, pitch)
    print(f'predicted r2 shift f/7.1 -> f/10 (exact): {d:+.3f}  (observed sharp-median v1 shift -0.062)')
    s0 = np.sqrt(0.5**2 + 0.29**2)  # OLPF (inferred) + pixel aperture
    for n in (7.1, 10, 14):
        print(f'floor N={n}: {np.hypot(s0, sigma_airy(n, pitch)):.3f} px')

    print('\nsynthetic check (measured r2 shift vs N=0, mean of 4 seeds, vs predicted delta_r2):')
    base = np.mean([synthetic_check(0, pitch, seed=s) for s in range(4)])
    for n in (7.1, 10, 14):
        meas = np.mean([synthetic_check(n, pitch, seed=s) for s in range(4)]) - base
        print(f'N={n:4.1f} measured {meas:+.3f} predicted {delta_r2(n, pitch):+.3f}')
