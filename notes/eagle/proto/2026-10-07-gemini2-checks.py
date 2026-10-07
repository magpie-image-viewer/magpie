# PROTOTYPE, not runtime code. eagle 2026-10-07: numerical checks of formulas in the second Gemini report
# ("RAW Edge Sharpness Estimation"). numpy only, synthetic data, seed fixed. Run: python 2026-10-07-gemini2-checks.py
import math

import numpy as np

rng = np.random.default_rng(20261007)


def check_gradient_null():
    """Report p4 table: E|grad Y| under the null = sqrt(pi/4 (a Y + b)). Y = (G1 + G2) / 2, central difference
    0.5 (Y(x+1) - Y(x-1)) per axis. Derived: var(Y) = v / 2 with v = a Y + b; var(grad_x) = 2 var(Y) / 4 = v / 4;
    |grad| is Rayleigh with scale sqrt(v / 4): mean sqrt(pi v / 8)."""
    v = 1000.0
    n = 400_000
    Y = rng.normal(0, np.sqrt(v / 2), size=(n, 2, 2))  # [sample, axis, (x-1, x+1)]
    g = 0.5 * (Y[:, :, 1] - Y[:, :, 0])
    mean_mag = np.sqrt((g**2).sum(1)).mean()
    print(f'gradient null: measured E|grad| = {mean_mag:.2f}; derived sqrt(pi v/8) = {math.sqrt(math.pi * v / 8):.2f}; '
          f'report sqrt(pi v/4) = {math.sqrt(math.pi * v / 4):.2f}')  # fmt: skip


def check_sagitta():
    """Report p10: averaging a straight chord of length L along an arc of radius R spreads the edge position with
    variance L^4 / (720 R^2) (mean offset L^2 / (24 R))."""
    for L, R in ((24.0, 50.0), (16.0, 20.0)):
        y = rng.uniform(-L / 2, L / 2, 1_000_000)
        d = y * y / (2 * R)
        print(f'sagitta L {L} R {R}: mean {d.mean():.4f} (L^2/24R {L * L / (24 * R):.4f}), '
              f'var {d.var():.4f} (L^4/720R^2 {L**4 / (720 * R * R):.4f})')  # fmt: skip


def binom_tail(n, k, p):
    return sum(math.comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(k, n + 1))


def check_lsd_power(snr=1.5, L=12, n_tests=2e5, trials=20000):
    """Report p5: a subtle step with gradient SNR 1.5 per pixel 'accumulates 1.5 sqrt(12) = 5.2 sigma over a 12 px
    path and passes the NFA test'. The LSD-style NFA it cites counts ALIGNED ORIENTATIONS (binomial, p = 1/8), not
    summed magnitudes. Compare, on simulated edge pixels (true gradient along x, magnitude snr x noise sd per
    component), the NFA of the alignment count with the NFA of the summed matched-filter z (Gaussian tail)."""
    g = np.stack([snr + rng.standard_normal((trials, L)), rng.standard_normal((trials, L))], -1)
    ang = np.abs(np.arctan2(g[..., 1], g[..., 0]))  # angle to the true normal
    k = (ang <= np.pi / 8).sum(1)  # aligned within +-22.5 deg (p = 1/8 under the null: full circle 2 pi)
    nfa_align = np.array([n_tests * binom_tail(L, int(kk), 1 / 8) for kk in k])
    z = g[..., 0].sum(1) / math.sqrt(L)  # matched sum of the gradient component along the known normal
    nfa_z = n_tests * 0.5 * np.array([math.erfc(zz / math.sqrt(2)) for zz in z])
    print(f'LSD power at SNR {snr}/px, L {L}: aligned share {np.mean(ang <= np.pi / 8):.3f} (null 0.125); '
          f'P(NFA_align < 1) = {np.mean(nfa_align < 1):.3f}; P(NFA_z < 1) = {np.mean(nfa_z < 1):.3f}; '
          f'median NFA align {np.median(nfa_align):.3g}, z {np.median(nfa_z):.3g}')  # fmt: skip


if __name__ == '__main__':
    check_gradient_null()
    check_sagitta()
    for snr in (1.0, 1.5, 2.5):
        check_lsd_power(snr)
    check_lsd_power(1.5, L=32)
