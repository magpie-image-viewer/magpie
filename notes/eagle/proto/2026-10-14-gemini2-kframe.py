# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-2 check. Paths are placeholders: set them for your machine.
# Whittle Fisher information for K frames sharing an unknown scene spectrum P(u) (one nuisance per bin) and, optionally,
# a per-frame gain g_k. CRB of the contrast D_1 - D_2 with known vs profiled nuisances. Low SNR, D near 2 px.
import numpy as np

f = np.linspace(0.02, 0.25, 400)  # cycles per sensor px, one bin per frequency (weights equal)
nb = 4000 / 400  # each listed f stands for nb bins (same statistics)


def H2(D):
    x = np.pi * D * f
    return np.exp(-(x**2) / 4)  # |H|^2, Gaussian form of the near-focus disc OTF


sig2 = 1.0
for snr in (0.3, 1.0, 3.0):
    P = snr * (f / f[0]) ** -2 * 0.05 / 0.05  # scene power, falls as f^-2; snr = signal/noise at the lowest bin
    for K in (2, 5, 20):
        D = 2.0 + 0.3 * np.arange(K) / max(K - 1, 1)
        for gain in (False, True):
            npar = K + len(f) + (K if gain else 0)
            I = np.zeros((npar, npar))
            for u in range(len(f)):
                lam = np.array([H2(Dk)[u] * P[u] + sig2 for Dk in D])
                g = np.zeros((K, npar))
                for k in range(K):
                    dH = (H2(D[k] + 1e-4)[u] - H2(D[k] - 1e-4)[u]) / 2e-4
                    g[k, k] = dH * P[u]
                    g[k, K + u] = H2(D[k])[u]
                    if gain and k > 0:
                        g[k, K + len(f) + k] = 2 * H2(D[k])[u] * P[u]  # d lambda / d ln g
                I += nb * 0.5 * (g / lam[:, None]).T @ (g / lam[:, None])
            c = np.zeros(npar)
            c[0], c[1] = 1, -1
            known = 1 / np.linalg.inv(I[:K, :K])[0, 0] if False else None
            Ck = c[:K] @ np.linalg.inv(I[:K, :K]) @ c[:K]  # spectrum (and gain) known
            if gain:
                I[K + len(f), K + len(f)] = 1.0  # g_1 fixed (reference): drop the degenerate common scale
            Ip = np.linalg.pinv(I)
            Cp = c @ Ip @ c
            print(
                'snr %.1f K %2d gain %-5s: Var(dD) known %.4g profiled %.4g ratio %.3f'
                % (snr, K, gain, Ck, Cp, Cp / Ck)
            )
