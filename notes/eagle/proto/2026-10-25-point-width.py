"""PROTOTYPE, not runtime code. eagle 2026-10-25 (Joint Level v2, notes/eagle/2026-10-25-joint-level-v2.md, section 2).

Point Width (proposed name): the width of the thinnest credible bright point sources of a target (unclipped catchlights,
specular glints), read on the full-res RAW green (G1, G2 at their sites, R/B sites the mean of the four green neighbours) like
Line Width (notes/eagle/proto/2026-10-24-line-width.py). A point source narrower than the PSF images AS the PSF, so its width
is a direct reading of the system blur at that depth, whatever its brightness, as long as it is not clipped.

Mathematics (derived; checked numerically in main()):
  blob b(x) = A g2(x; s) (2-D unit-volume Gaussian of sd s px). Smoothed Hessian at the centre: both eigenvalues equal
  -A / (2 pi t^2), t = s^2 + sigma^2. Blob strength R(sigma) = sigma^(2 gamma) (-lambda_max), lambda_max the eigenvalue of
  smaller magnitude (a line has lambda_max ~ 0 along it and is rejected). dR/dsigma = 0 -> sigma_sel^2 = gamma s^2 / (2 - gamma),
  gamma = 1 -> sigma_sel = s. The pixel aperture adds 1/12 px^2 to s^2, and the pixel-integrated kernel adds 1/12 to sigma^2:
  the strength is normalised by (sigma^2 + 1/12)^gamma and the reading is sqrt(sigma_sel^2 + 1/12) = sqrt(s^2 + 1/12).
  Noise: z = |lambda_max response| / (sn ||k_xx||) (sd of a second-derivative response to white noise of sd sn, exact for one
  kernel; an approximation for the eigenvalue).
Point pixels: local maxima of R over 3 x 3, both eigenvalues negative (bright), |lambda_min| / |lambda_max| <= 2 (round),
z >= Z_MIN (6), and the brightest mosaic value within 2 px below CLIP x the white level (unclipped).
Reading: n (points), min and median of sigma_sel over the points (px, Gaussian sd).
STATUS (checked, synthetic, main()): NOT USED in the 2026-10-25 runs. On the pixel grid the Hessian of an off-centre point
source narrower than about 1 px sd peaks at the smallest scale (s 0.4 and 0.7 px are missed or read 0.53 px); s 1.0 / 1.5 px
read 1.15 / 1.58 against 1.04 / 1.53. Reading the PSF from catchlights needs a sub-pixel fit (2-D Gaussian moments on the
unclipped core), not scale selection. Noise only: 0 points.
Run: python 2026-10-25-point-width.py
"""

import math

import numpy as np

GAMMA = 1.0
SIGMAS = np.array([0.45, 0.55, 0.7, 0.85, 1.0, 1.2, 1.45, 1.75, 2.1, 2.5, 3.0])
Z_MIN = 6.0
ROUND = 2.0
CLIP = 0.9
SUB = 5


def hess_kernels(sigma):
    """pixel-integrated Gaussian second-derivative kernels kxx, kyy, kxy of sd sigma (px), zero mean"""
    r = int(math.ceil(4 * sigma)) + 1
    n = 2 * r + 1
    t = (np.arange(n * SUB) + 0.5) / SUB - n / 2.0
    y, x = np.meshgrid(t, t, indexing='ij')
    g = np.exp(-0.5 * (x * x + y * y) / sigma**2) / (2 * math.pi * sigma**2)
    kxx = (x * x / sigma**4 - 1 / sigma**2) * g
    kyy = (y * y / sigma**4 - 1 / sigma**2) * g
    kxy = (x * y / sigma**4) * g
    out = []
    for k in (kxx, kyy, kxy):
        k = k.reshape(n, SUB, n, SUB).mean(axis=(1, 3))
        out.append(k - k.mean())
    return out


def fftconv(img, k):
    r = k.shape[0] // 2
    p = np.pad(img, r, mode='reflect')
    H, W = p.shape
    out = np.fft.irfft2(np.fft.rfft2(p) * np.fft.rfft2(k, s=(H, W)), s=(H, W))
    return out[2 * r : 2 * r + img.shape[0], 2 * r : 2 * r + img.shape[1]]


def point_map(img, noise_var):
    sn = np.sqrt(noise_var)
    best_R = np.full(img.shape, -np.inf)
    best = dict(s=np.zeros(img.shape), z=np.zeros(img.shape), ratio=np.full(img.shape, np.inf))
    Rs = []
    for s in SIGMAS:
        kxx, kyy, kxy = hess_kernels(s)
        hxx, hyy, hxy = fftconv(img, kxx), fftconv(img, kyy), fftconv(img, kxy)
        tr, det = hxx + hyy, hxx * hyy - hxy * hxy
        disc = np.sqrt(np.maximum(tr * tr / 4 - det, 0))
        l_small = tr / 2 + disc  # larger (less negative) eigenvalue = smaller magnitude for a bright blob
        l_big = tr / 2 - disc
        bright = (l_small < 0) & (l_big < 0)
        se2 = s * s + 1.0 / 12.0  # the pixel-integrated kernel has variance sigma^2 + 1/12: normalise by that scale
        R = np.where(bright, se2**GAMMA * (-l_small), 0.0)
        z = np.where(bright, -l_small / (sn * math.sqrt(float(np.sum(kxx**2)))), 0.0)
        ratio = np.where(bright, l_big / np.minimum(l_small, -1e-30), np.inf)
        Rs.append(R)
        b = R > best_R
        best_R = np.where(b, R, best_R)
        best['s'] = np.where(b, s, best['s'])
        best['z'] = np.where(b, z, best['z'])
        best['ratio'] = np.where(b, ratio, best['ratio'])
    # parabolic refinement of the selected scale in log sigma
    Rs = np.array(Rs)
    k = np.searchsorted(SIGMAS, best['s'])
    kk = np.clip(k, 1, len(SIGMAS) - 2)
    ii = np.indices(k.shape)
    r0, r1, r2 = Rs[kk - 1, ii[0], ii[1]], Rs[kk, ii[0], ii[1]], Rs[kk + 1, ii[0], ii[1]]
    den = r0 - 2 * r1 + r2
    with np.errstate(invalid="ignore", divide="ignore"):
        off = np.clip(np.where(np.abs(den) > 1e-12, 0.5 * (r0 - r2) / den, 0.0), -0.5, 0.5)
    ls = np.log(SIGMAS)
    lsel = np.where((k == 0) | (k == len(SIGMAS) - 1), ls[k], ls[kk] + off * (ls[kk + 1] - ls[kk - 1]) / 2)
    return np.sqrt(np.exp(2 * lsel) + 1.0 / 12.0), best['z'], best_R, best['ratio']  # the selected effective scale (px)


def reading(img, noise_var, clip_ok=None, border=12):
    """dict(n, min, med) of the point sources of img (DN above black, full-res green) with noise variance noise_var;
    clip_ok: bool map, True where the mosaic is unclipped (None: all)"""
    sig, z, R, ratio = point_map(img, noise_var)
    p = np.pad(R, 1, mode='constant', constant_values=-np.inf)
    c = p[1:-1, 1:-1]
    lm = np.ones(R.shape, bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                lm &= c >= p[1 + dy : 1 + dy + R.shape[0], 1 + dx : 1 + dx + R.shape[1]]
    ok = lm & (z >= Z_MIN) & (ratio <= ROUND)
    if clip_ok is not None:
        ok &= clip_ok
    ok[:border] = ok[-border:] = False
    ok[:, :border] = ok[:, -border:] = False
    v = sig[ok]
    return dict(
        n=int(ok.sum()), min=float(v.min()) if v.size else math.nan, med=float(np.median(v)) if v.size else math.nan
    ), ok


def main():
    rng = np.random.default_rng(3)
    n, sup = 128, 4
    print('s_point  peak/sd   n  min    med    expected sqrt(s^2+1/12)')
    for s in (0.4, 0.7, 1.0, 1.5):
        for amp in (500.0, 3000.0):
            yy, xx = (np.mgrid[0 : n * sup, 0 : n * sup] + 0.5) / sup
            img = np.full((n * sup, n * sup), 1000.0)
            for cx, cy in ((30, 30), (90, 40), (60, 95)):
                img += amp * np.exp(-0.5 * ((xx - cx) ** 2 + (yy - cy) ** 2) / s**2)
            # a straight line, which must not count
            img += 300 * np.exp(-0.5 * ((xx - 0.7 * yy - 20) / 0.8) ** 2)
            img = img.reshape(n, sup, n, sup).mean(axis=(1, 3))
            var = 13.2 * img + 1432
            noisy = img + rng.standard_normal(img.shape) * np.sqrt(var)
            r, _ok = reading(noisy, var)
            pk = amp / math.sqrt(13.2 * 1000 + 1432)
            print(
                f'{s:6.2f}  {pk:7.2f}  {r["n"]:2d}  {r["min"]:.2f}   {r["med"]:.2f}   {math.sqrt(s * s + 1 / 12):.2f}'
            )
    noise = 1000 + rng.standard_normal((n, n)) * math.sqrt(13.2 * 1000 + 1432)
    r, _ = reading(noise, np.full((n, n), 13.2 * 1000 + 1432.0))
    print('noise only: n', r['n'])


if __name__ == '__main__':
    main()
