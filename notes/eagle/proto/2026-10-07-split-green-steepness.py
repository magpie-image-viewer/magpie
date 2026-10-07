# PROTOTYPE, not runtime code. eagle 2026-10-07. numpy only; synthetic data; slow and readable on purpose.
#
# Split-Green Steepness (proposed name "Edge Steepness" for the spike): the edge-local steepness ratio that the JPEG
# library measure (and e1) uses -- fine-scale gradient over coarse-scale gradient at the steepest edge points -- computed
# on the RAW green planes so that sensor noise does not bias it.
#
# Why: e1 (library measure on the Bayer-denoised grey) ranks frames within a burst about as well as v1 at ISO 1600-5000
# (0.893 vs 0.902 pair accuracy, 854 set, human grades) but collapses at ISO >= 6400 (0.667 vs 0.893). A squared
# gradient measured on a noisy image is biased upward by the noise energy, more at the fine scale than at the coarse
# one, so noise reads as "steep" (sharp). Fitted erf widths (e2, Edge Spread) avoid the bias but do not rank (0.49-0.67).
#
# Observation model (half-res planes, DN above black):
#   G1(p) = s(x_p) + n1(p),  G2(q) = s(x_q) + n2(q),  n ~ N(0, a s + b) independent per photosite,
#   x_p, x_q the true sensor positions (G2 sits one sensor px down and one left of G1 in this RGGB layout).
# Estimator:
#   1. Resample G2 onto the G1 positions with a Fourier phase ramp (exact for the band-limited part of s; the shifted
#      noise stays independent of n1): G2s(p) = s(x_p) + n2'(p).
#   2. Gaussian-derivative gradients at a fine scale sf and a coarse scale sc (half-res px) on both planes.
#   3. Noise-free squared gradients by the cross product of the two planes:  Q_k(p) = grad_k G1(p) . grad_k G2s(p),
#      E[Q_k] = |grad_k s(p)|^2  (the noise terms have zero mean because n1, n2' are independent).
#   4. Average Q_f and Q_c over the points of one edge (along the edge: noise falls as 1/sqrt(points)), then
#      rho = sqrt(mean Q_f / mean Q_c).  For a Gaussian-blurred step of width sigma (half px):
#      peak |grad_k| = C / sqrt(2 pi (sigma^2 + s_k^2))  =>  rho^2 = (sigma^2 + sc^2) / (sigma^2 + sf^2),
#      sigma^2 = (sc^2 - rho^2 sf^2) / (rho^2 - 1).  rho is contrast-free; sigma is the reading (sensor px = 2 x half px).
#   The naive form (step 3 with |grad_k L|^2, L = (G1 + G2) / 2) is computed for comparison.
#
# Synthetic test below: a straight edge at a random angle and sub-pixel offset, Gaussian blur sigma (sensor px),
# R5 Mark II-like noise a = 2.633 ISO/1000, b = (2.5 a)^2 + 19 (the KNOWLEDGE.md prototype assumption).
import math

import numpy as np

SF, SC = 0.7, 2.0  # half-res px: fine and coarse gradient scales
rng = np.random.default_rng(20261007)


def phi(x):
    """standard normal CDF via math.erf (vectorised)"""
    return 0.5 * (1.0 + np.vectorize(math.erf)(x / math.sqrt(2.0)))


def render_planes(n, sigma_sensor, theta, offset, lo, hi, iso):
    """G1 and G2 half-res planes (n x n) of an edge lo -> hi with Gaussian blur sigma (sensor px) and the noise of ISO.
    Sensor positions: G1 at (2i, 2j + 1), G2 at (2i + 1, 2j)."""
    a = 2.633 * iso / 1000.0
    b = (2.5 * a) ** 2 + 19.0
    i, j = np.mgrid[0:n, 0:n].astype(float)
    c = n  # edge through the zone centre (sensor px)
    out = []
    for dy, dx in ((0.0, 1.0), (1.0, 0.0)):
        y, x = 2 * i + dy, 2 * j + dx
        d = (x - c) * math.cos(theta) + (y - c) * math.sin(theta) - offset
        s = lo + (hi - lo) * phi(d / sigma_sensor)
        out.append(s + rng.standard_normal(s.shape) * np.sqrt(a * s + b))
    return out[0], out[1], (a, b)


def fourier_shift(P, dr, dc):
    """P resampled at (i + dr, j + dc), half-res px; reflect padding against wrap-around"""
    pad = 16
    Q = np.pad(P, pad, mode='reflect')
    kr = np.fft.fftfreq(Q.shape[0])[:, None]
    kc = np.fft.fftfreq(Q.shape[1])[None, :]
    out = np.real(np.fft.ifft2(np.fft.fft2(Q) * np.exp(2j * np.pi * (kr * dr + kc * dc))))
    return out[pad:-pad, pad:-pad]


def gauss_grad(P, s):
    """Gaussian-derivative gradient (gy, gx) at scale s (half-res px), by FFT (exact derivative of the Gaussian)"""
    pad = int(4 * s) + 4
    Q = np.pad(P, pad, mode='reflect')
    kr = np.fft.fftfreq(Q.shape[0])[:, None]
    kc = np.fft.fftfreq(Q.shape[1])[None, :]
    G = np.exp(-2 * (np.pi * s) ** 2 * (kr**2 + kc**2))
    F = np.fft.fft2(Q) * G
    gy = np.real(np.fft.ifft2(F * 2j * np.pi * kr))[pad:-pad, pad:-pad]
    gx = np.real(np.fft.ifft2(F * 2j * np.pi * kc))[pad:-pad, pad:-pad]
    return gy, gx


def edge_points(n, theta, offset, half_len=12):
    """the half-res G1 samples nearest to the edge line (|d| < 1 sensor px) within +-half_len half px of the centre;
    in real use these are the detected edge pieces (es.detect_pieces), here the known edge"""
    i, j = np.mgrid[0:n, 0:n].astype(float)
    y, x = 2 * i, 2 * j + 1
    d = (x - n) * math.cos(theta) + (y - n) * math.sin(theta) - offset
    t = -(x - n) * math.sin(theta) + (y - n) * math.cos(theta)
    return (np.abs(d) < 1.0) & (np.abs(t) < 2 * half_len)


def sigma_from_rho(rho2):
    """half-res px; NaN when rho^2 is outside (1, (sc/sf)^2) (sharper than the fine scale can resolve, or noise)"""
    if not np.isfinite(rho2) or rho2 <= 1.0:
        return float('inf')
    s2 = (SC**2 - rho2 * SF**2) / (rho2 - 1.0)
    return math.sqrt(s2) if s2 > 0 else 0.0


def measure(G1, G2, mask):
    G2s = fourier_shift(G2, -0.5, 0.5)  # G2 (2i+1, 2j) sampled at G1 positions (2i, 2j+1): row -0.5, col +0.5 half px
    L = 0.5 * (
        G1 + fourier_shift(G2, -0.5, 0.5)
    )  # (the naive form also gets the aligned G2, so only the noise differs)
    res = {}
    for name, (A, B) in (('cross', (G1, G2s)), ('naive', (L, L))):
        q = {}
        for k, s in (('f', SF), ('c', SC)):
            ay, ax = gauss_grad(A, s)
            by, bx = gauss_grad(B, s)
            q[k] = float((ay * by + ax * bx)[mask].mean())
        rho2 = q['f'] / q['c'] if q['c'] > 0 else float('nan')
        res[name] = 2.0 * sigma_from_rho(rho2)  # sensor px
    return res


def main():
    n = 48  # half-res px: a 96 x 96 sensor px zone
    lo, hi = 600.0, 1400.0  # DN: contrast C = 800
    print('sigma in sensor px; median [q10, q90] over 20 random edges (angle, offset); edge length 48 sensor px')
    print('true   ISO   cross                naive')
    for iso in (100, 1600, 6400, 12800):
        for sig in (0.7, 1.0, 1.5, 2.5):
            out = {'cross': [], 'naive': []}
            for _ in range(20):
                th, off = rng.uniform(0, np.pi), rng.uniform(-1, 1)
                G1, G2, _ = render_planes(n, sig, th, off, lo, hi, iso)
                r = measure(G1, G2, edge_points(n, th, off))
                for k in out:
                    out[k].append(r[k])
            f = lambda v: f'{np.median(v):5.2f} [{np.percentile(v, 10):5.2f}, {np.percentile(v, 90):5.2f}]'
            print(f'{sig:4.1f} {iso:6d}  {f(out["cross"])}  {f(out["naive"])}')
    print('low contrast C = 200 (900 -> 1100 DN)')
    for iso in (1600, 6400, 12800):
        for sig in (0.7, 1.5):
            out = {'cross': [], 'naive': []}
            for _ in range(20):
                th, off = rng.uniform(0, np.pi), rng.uniform(-1, 1)
                G1, G2, _ = render_planes(n, sig, th, off, 900.0, 1100.0, iso)
                r = measure(G1, G2, edge_points(n, th, off))
                for k in out:
                    out[k].append(r[k])
            f = lambda v: f'{np.median(v):5.2f} [{np.percentile(v, 10):5.2f}, {np.percentile(v, 90):5.2f}]'
            print(f'{sig:4.1f} {iso:6d}  {f(out["cross"])}  {f(out["naive"])}')
    # pure noise: the naive ratio reads a steep (sharp) "edge"; the cross ratio has no signal (rho undefined / large)
    for iso in (1600, 12800):
        rn, rc = [], []
        for _ in range(20):
            G1, G2, _ = render_planes(n, 1.0, 0.3, 0.0, 1000.0, 1000.0, iso)
            r = measure(G1, G2, edge_points(n, 0.3, 0.0))
            rn.append(r['naive'])
            rc.append(r['cross'])
        print(f'pure noise ISO {iso}: naive sigma median {np.median(rn):.2f} sensor px; cross: '
              f'{np.mean(~np.isfinite(rc)) * 100:.0f} % undefined, finite median {np.median([v for v in rc if np.isfinite(v)] or [np.nan]):.2f}')  # fmt: skip


if __name__ == '__main__':
    main()
