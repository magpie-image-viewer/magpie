"""PROTOTYPE, not runtime code. eagle 2026-10-24 (eyelash debug, notes/eagle/2026-10-24-eyelash-debug.md).

Line Width (proposed name, not approved): the width of the thinnest credible lines in a target, read on the RAW green at full
sensor resolution, by scale selection of an oriented, gamma-normalised second-derivative line filter (Lindeberg ridge scale
selection, with an along-line Gaussian that integrates the line's length so that thin, low-contrast lines are detectable).

Why: an eyelash (about 0.1 mm) at 3.7 m with an 85 mm lens images to 0.1 mm x 85 / 3608 = 2.4 um, about 0.55 sensor px on the
R5 Mark II (4.39 um pitch): narrower than the system PSF. Its image IS the line-spread function of the system at that depth,
whatever its contrast. Contrast-scaled box readings (steepness over local range, Detail SNR) see a thin low-area line weakly;
a width reading does not depend on the line's contrast once the line is detected.

Mathematics (derived; checked numerically in main()):
  across-line profile l(u) = A g(u; s), g a unit-area Gaussian of sd s (sensor px); the along-line direction v is constant.
  filter k_{sigma,theta}(u, v) = g''(u; sigma) g(v; sv): along a straight line the v-Gaussian integrates to 1 and only adds
  averaging (noise sd falls as 1 / sqrt(sv)), so the response at the line centre is A g''(0; sqrt(s^2 + sigma^2)) =
  -A / (sqrt(2 pi) (s^2 + sigma^2)^(3/2)).
  gamma-normalised strength R(sigma) = sigma^(2 gamma) |response|; dR/dsigma = 0 -> sigma_sel^2 = 2 gamma s^2 / (3 - 2 gamma),
  gamma = 3/4 -> sigma_sel = s. Pixel integration adds 1/12 px^2 to s^2 (box aperture).
  Noise: for white noise of sd sn the response sd is sn sqrt(sum k^2) (exact, per kernel). z = R / (sigma^(2 gamma) sn ||k||).
Reading: q25 / q50 of sigma_sel over line pixels (z >= Z_MIN and the local maximum across the line), and their count.
Units: sigma in sensor px, a Gaussian sd (NOT a disc diameter: a defocus disc of diameter D adds about D / 4 in sd).

Known limits (seen in the synthetic test): max over scales and orientations of noisy responses favours small sigma at low z;
Z_MIN guards it. Curved lines and line ends shorten the effective length. numpy only (FFT convolution).
Run: python 2026-10-24-line-width.py  (synthetic test)
"""

import math

import numpy as np

GAMMA = 0.75
SIGMAS = np.array([0.45, 0.55, 0.7, 0.85, 1.0, 1.2, 1.45, 1.75, 2.1, 2.5, 3.0])  # sensor px
N_THETA = 12
SV = 3.0  # along-line Gaussian sd, sensor px (a line about 7 px long is integrated)
Z_MIN = 5.0
SUB = 5  # sub-samples per px for pixel-integrated kernels


def kernel(sigma, theta, sv=SV):
    """oriented kernel g''(u; sigma) g(v; sv), u across the line at angle theta, integrated over each pixel (SUB x SUB)"""
    r = int(math.ceil(4 * max(sigma, sv))) + 1
    n = 2 * r + 1
    t = (np.arange(n * SUB) + 0.5) / SUB - n / 2.0
    y, x = np.meshgrid(t, t, indexing='ij')
    u = x * math.cos(theta) + y * math.sin(theta)
    v = -x * math.sin(theta) + y * math.cos(theta)
    gu = np.exp(-0.5 * (u / sigma) ** 2) / (math.sqrt(2 * math.pi) * sigma)
    g2 = (u**2 / sigma**4 - 1 / sigma**2) * gu
    gv = np.exp(-0.5 * (v / sv) ** 2) / (math.sqrt(2 * math.pi) * sv)
    k = (g2 * gv).reshape(n, SUB, n, SUB).mean(axis=(1, 3))
    return k - k.mean()  # zero DC: a flat level gives no response


def fftconv(img, k):
    """same-size linear convolution (reflect padding) by FFT"""
    r = k.shape[0] // 2
    p = np.pad(img, r, mode='reflect')
    H, W = p.shape
    F = np.fft.rfft2(p) * np.fft.rfft2(k, s=(H, W))
    out = np.fft.irfft2(F, s=(H, W))
    return out[2 * r : 2 * r + img.shape[0], 2 * r : 2 * r + img.shape[1]]


def line_width_map(img, noise_var):
    """(sigma_sel, z, theta index) per pixel of a full-res image img (DN) with noise variance noise_var (DN^2, array or float)"""
    sn = np.sqrt(noise_var)
    best_R = np.full(img.shape, -np.inf)
    best_z = np.zeros(img.shape)
    best_s = np.zeros(img.shape)
    Rs = np.zeros((len(SIGMAS),) + img.shape)
    for i, s in enumerate(SIGMAS):
        Rmax = np.zeros(img.shape)
        zmax = np.zeros(img.shape)
        for j in range(N_THETA):
            k = kernel(s, math.pi * j / N_THETA)
            resp = np.abs(fftconv(img, k))  # both polarities (dark and bright lines)
            R = s ** (2 * GAMMA) * resp
            z = resp / (sn * math.sqrt(float(np.sum(k**2))))
            better = R > Rmax
            Rmax = np.where(better, R, Rmax)
            zmax = np.where(better, z, zmax)
        Rs[i] = Rmax
        better = Rmax > best_R
        best_R = np.where(better, Rmax, best_R)
        best_z = np.where(better, zmax, best_z)
        best_s = np.where(better, i, best_s)
    k = best_s.astype(int)
    ls = np.log(SIGMAS)
    kk = np.clip(k, 1, len(SIGMAS) - 2)
    ii = np.indices(k.shape)
    r0, r1, r2 = Rs[kk - 1, ii[0], ii[1]], Rs[kk, ii[0], ii[1]], Rs[kk + 1, ii[0], ii[1]]
    den = r0 - 2 * r1 + r2
    off = np.clip(np.where(np.abs(den) > 1e-12, 0.5 * (r0 - r2) / den, 0.0), -0.5, 0.5)
    lsel = ls[kk] + off * (ls[kk + 1] - ls[kk - 1]) / 2
    lsel = np.where((k == 0) | (k == len(SIGMAS) - 1), ls[k], lsel)
    return np.exp(lsel), best_z, best_R


def ridge_pixels(z, R, z_min=Z_MIN, border=12):
    """pixels with z >= z_min that are a local maximum of R in their 3 x 3 neighbourhood along some axis (thin the line)"""
    ok = z >= z_min
    p = np.pad(R, 1, mode='edge')
    c = p[1:-1, 1:-1]
    hmax = (c >= p[1:-1, :-2]) & (c >= p[1:-1, 2:])
    vmax = (c >= p[:-2, 1:-1]) & (c >= p[2:, 1:-1])
    ok &= hmax | vmax
    ok[:border] = ok[-border:] = False
    ok[:, :border] = ok[:, -border:] = False
    return ok


def reading(img, noise_var, mask=None, z_min=Z_MIN):
    sig, z, R = line_width_map(img, noise_var)
    ok = ridge_pixels(z, R, z_min)
    if mask is not None:
        ok &= mask
    out = dict(n=int(ok.sum()), q25=math.nan, q50=math.nan)
    if ok.sum() >= 20:
        v = sig[ok]
        out.update(q25=float(np.quantile(v, 0.25)), q50=float(np.quantile(v, 0.5)))
    return out, sig, z, ok


# ------------------------------------------------------------------------------------------------ synthetic test
def synth(s_line, contrast, m=1200.0, a=13.2, b=1432.0, n=128, nlines=5, seed=1):
    """n x n image (DN above black): level m, nlines dark straight lines of Gaussian sd s_line (sensor px, before the pixel box)
    with the AREA of a reference line of sd 0.5 px and peak depth contrast x m (blur lowers the peak, the area is fixed, as for a
    defocused lash), random orientations; Poisson-Gaussian noise var = a x level + b (the R52_0491 Frame Noise line, ISO 5000)"""
    rng = np.random.default_rng(seed)
    sup = 4
    N = n * sup
    yy, xx = (np.mgrid[0:N, 0:N] + 0.5) / sup
    img = np.full((N, N), m)
    area = contrast * m * 0.5 * math.sqrt(2 * math.pi)
    for _ in range(nlines):
        th = rng.uniform(0, math.pi)
        c = rng.uniform(0.3 * n, 0.7 * n, 2)
        d = (xx - c[0]) * math.sin(th) - (yy - c[1]) * math.cos(th)
        img -= area * np.exp(-0.5 * (d / s_line) ** 2) / (math.sqrt(2 * math.pi) * s_line)
    img = img.reshape(n, sup, n, sup).mean(axis=(1, 3))  # pixel box aperture
    var = a * np.maximum(img, 0) + b
    return img + rng.standard_normal(img.shape) * np.sqrt(var), var


def main():
    sn = math.sqrt(13.2 * 1200 + 1432)
    print(f'noise sd per px {sn:.0f} DN at level 1200 (ISO 5000 line); expected read = sqrt(s^2 + 1/12)')
    print('s_line  peak/sd(ref 0.5px)  n_line_px  q25    q50    expected')
    for s in (0.5, 0.8, 1.2, 2.0):
        for c in (0.1, 0.2, 0.4):
            img, var = synth(s, c)
            r, *_ = reading(img, var)
            print(
                f'{s:6.2f}  {c * 1200 / sn:17.2f}  {r["n"]:9d}  {r["q25"]:.2f}   {r["q50"]:.2f}   {math.sqrt(s * s + 1 / 12):.2f}'
            )
    img, var = synth(1.0, 0.0)
    r, *_ = reading(img, var)
    print('noise only: n_line_px', r['n'], 'q25', r['q25'])
    img, _ = synth(0.5, 0.4, a=0.0, b=1e-6)
    r, *_ = reading(img, 1e-6)
    print('noiseless s 0.5: q25 %.3f q50 %.3f (expected 0.58)' % (r['q25'], r['q50']))
    img, _ = synth(1.2, 0.4, a=0.0, b=1e-6)
    r, *_ = reading(img, 1e-6)
    print('noiseless s 1.2: q25 %.3f q50 %.3f (expected 1.23)' % (r['q25'], r['q50']))


if __name__ == '__main__':
    main()
