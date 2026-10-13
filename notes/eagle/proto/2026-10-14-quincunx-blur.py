"""PROTOTYPE, not runtime code.

Why the synthetic blur for training must be applied on the green quincunx lattice, not plane by plane.

Scene: one cosine at a frequency beyond the Bayer-plane Nyquist limit on one axis (fx = 0.30 cycles per sensor px,
fy = 0.05), plus a low-frequency cosine. Truth: blur the continuous scene with a Gaussian PSF (sigma in sensor px),
then sample at the green sites G1 (2i, 2j+1) and G2 (2i+1, 2j). Two ways to fake the blur from the unblurred samples:
  per-plane: FFT of each plane on its own 2-px grid, multiply by the OTF at the plane's (aliased) frequencies
             (what field/pairs.py anchor_plane does);
  quincunx:  put G1 and G2 into a full-resolution array (zeros at R and B sites), FFT, multiply by the OTF at the true
             frequencies inside the diamond |fx| + |fy| < 0.5 cycles per sensor px and zero outside it (this removes
             the quincunx replica at (0.5, 0.5)), inverse FFT, read the green sites, times 2.
Reported: rms error of each method against the truth, relative to the truth's rms. Exact (noise-free) arithmetic.
"""

import numpy as np

N = 256  # sensor px (even)


def scene(r, c):
    """continuous scene (two cosines), r, c in sensor px"""
    return np.cos(2 * np.pi * (0.30 * c + 0.05 * r) + 0.3) + 0.7 * np.cos(2 * np.pi * (0.04 * c + 0.07 * r) + 1.1)


def otf_gauss(fr, fc, sigma):
    return np.exp(-2 * np.pi**2 * sigma**2 * (fr**2 + fc**2))


def truth(sigma):
    """blurred continuous scene: each cosine scaled by the OTF at its own frequency, then sampled"""
    r, c = np.mgrid[0:N, 0:N].astype(float)
    return otf_gauss(0.05, 0.30, sigma) * np.cos(2 * np.pi * (0.30 * c + 0.05 * r) + 0.3) + otf_gauss(
        0.07, 0.04, sigma
    ) * 0.7 * np.cos(2 * np.pi * (0.04 * c + 0.07 * r) + 1.1)


def green_masks():
    r, c = np.mgrid[0:N, 0:N]
    return (r % 2 == 0) & (c % 2 == 1), (r % 2 == 1) & (c % 2 == 0)  # G1, G2


def per_plane(full, sigma):
    """blur each 2-px plane alone with the OTF at the plane grid's frequencies (cycles per sensor px)"""
    out = np.zeros_like(full)
    for r0, c0 in ((0, 1), (1, 0)):
        P = full[r0::2, c0::2]
        fr = np.fft.fftfreq(P.shape[0], d=2.0)[:, None]
        fc = np.fft.fftfreq(P.shape[1], d=2.0)[None, :]
        out[r0::2, c0::2] = np.real(np.fft.ifft2(np.fft.fft2(P) * otf_gauss(fr, fc, sigma)))
    return out


def quincunx(full, sigma):
    """blur on the green quincunx lattice: diamond band limit, OTF at the true frequencies"""
    g1, g2 = green_masks()
    Z = np.where(g1 | g2, full, 0.0)
    fr = np.fft.fftfreq(N)[:, None]
    fc = np.fft.fftfreq(N)[None, :]
    diamond = (np.abs(fr) + np.abs(fc)) < 0.5
    Y = np.real(np.fft.ifft2(np.fft.fft2(Z) * otf_gauss(fr, fc, sigma) * diamond)) * 2.0
    return np.where(g1 | g2, Y, 0.0)


def main():
    r, c = np.mgrid[0:N, 0:N].astype(float)
    full = scene(r, c)
    g1, g2 = green_masks()
    G = g1 | g2
    for sigma in (0.5, 1.0, 1.5):
        T = truth(sigma)
        e_p = np.sqrt(np.mean((per_plane(full, sigma) - T)[G] ** 2)) / np.sqrt(np.mean(T[G] ** 2))
        e_q = np.sqrt(np.mean((quincunx(full, sigma) - T)[G] ** 2)) / np.sqrt(np.mean(T[G] ** 2))
        # amplitude of the beyond-Nyquist cosine left after each method (projection), against the truth
        ref = np.cos(2 * np.pi * (0.30 * c + 0.05 * r) + 0.3)
        amp = lambda X: np.sum((X * ref)[G]) / np.sum((ref * ref)[G])
        print(
            f'sigma {sigma}: rel rms error per-plane {e_p:.3f}, quincunx {e_q:.2e}; '
            f'hf amplitude truth {otf_gauss(0.05, 0.30, sigma):.4f}, per-plane {amp(per_plane(full, sigma)):.4f}, '
            f'quincunx {amp(quincunx(full, sigma)):.4f}'
        )


if __name__ == '__main__':
    main()
