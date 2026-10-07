# PROTOTYPE, not runtime code.
"""Grain cap from the folder's own JPEG grain instead of the R5 Mark II ISO table (eagle, 2026-10-07).

What the cap does today (sharplib src/grain.cpp). For each operator k (HP, DOG, GY, G05; not G2) the library measures
the JPEG grain energy E_k of the AF box in its flattest quarter of 16 px blocks (NLF-normalised, grey levels^2). A box
full of fine texture has no flat block, so E_k reads texture, and the noise-robust features subtract real detail. The
cap limits E_k to grain_cap (4) x PRIOR_E[k](ISO), a table measured on R5 Mark II ISO ladders (NR off, Fine Detail 4).

Measured 2026-10-07 on the 854 study frames (R5 Mark II, NR off, AF box as the cpp backend measures it): the field
boxes' median E_HP is 1.25-1.75x the table prior at ISO 400-3200 and 12800, 0.8-1.06x at 4000-10000. The cap binds on
66 of 850 frames (any operator; 29 for HP), 53 of them at ISO 1600. NR-on frames of the R1, R5 and R5 Mark II samples
read 0.07-0.82x the prior: the cap never binds there.

Replacement: the limit comes from the same camera setting's own frames.
    calibration: the Noise Anchor's frames of the setting (up to 24, spread across ISO; their JPEG box pass is
    already run), per operator a robust log-log line  ln E_k = c0_k + c1_k ln ISO  (ISO here is only the axis along
    which one body's measured grain is interpolated; no number in it comes from another body).
    limit_k(ISO) = K x exp(c0_k + c1_k ln ISO).
K = 2.5 reproduces 51 of the 66 table caps on the 854 frames (55 capped in total) with a 24-frame calibration sample.
Without a calibration (fewer than CAL_MIN frames): no cap (the library's behaviour for iso <= 0).
"""

import numpy as np

K_CAP = 2.5  # chosen to reproduce the table's capped set on park1 (label-free); validate with the 854 AUC


def robust_loglog(isos, energies, iters=5):
    """(c0, c1) of ln E = c0 + c1 ln ISO by iteratively reweighted least squares (Tukey biweight on the residuals).
    Textured boxes sit above the line (texture adds energy), so a plain fit would be pulled up; the biweight drops
    them. isos: ISO of each calibration frame; energies: its measured (uncapped) grain energy of one operator."""
    x, y = np.log(np.asarray(isos, float)), np.log(np.asarray(energies, float))
    w = np.ones_like(x)
    c = np.zeros(2)
    for _ in range(iters):
        X = np.c_[np.ones_like(x), x]
        c = np.linalg.lstsq(X * np.sqrt(w)[:, None], y * np.sqrt(w), rcond=None)[0]
        r = y - X @ c
        s = 1.4826 * np.median(np.abs(r - np.median(r))) + 1e-9  # robust scale (MAD)
        u = r / (4.685 * s)
        w = np.where(np.abs(u) < 1, (1 - u**2) ** 2, 0.0)
    return c


def grain_limit(c, iso, k=K_CAP):
    """the cap on one operator's grain energy at this ISO (grey levels^2); NaN when uncalibrated"""
    if c is None or not (iso and iso > 0):
        return float('nan')
    return float(k * np.exp(c[0] + c[1] * np.log(iso)))


def _check():
    """synthetic setting: true grain E = 0.004 ISO^0.6 (lognormal scene scatter sd 0.25); 15 % of boxes are textured
    and read 3-8x the grain. The fitted line should land on the true grain, and the cap should catch the textured
    boxes and leave the clean ones."""
    rng = np.random.default_rng(1)
    n = 24
    iso = np.exp(rng.uniform(np.log(400), np.log(12800), n))
    true = 0.004 * iso**0.6
    meas = true * np.exp(rng.normal(0, 0.25, n))
    tex = rng.random(n) < 0.15
    meas[tex] *= rng.uniform(3, 8, tex.sum())
    c = robust_loglog(iso, meas)
    fit_over_true = np.exp(c[0] + c[1] * np.log(iso)) / true
    print(
        f'fit slope {c[1]:.3f} (true 0.600); fit / true grain: median {np.median(fit_over_true):.3f}, '
        f'range {fit_over_true.min():.3f}-{fit_over_true.max():.3f}'
    )
    lim = np.array([grain_limit(c, i) for i in iso])
    print(
        f'textured boxes capped {np.sum(tex & (meas > lim))} of {tex.sum()}; clean boxes capped '
        f'{np.sum(~tex & (meas > lim))} of {np.sum(~tex)}'
    )


if __name__ == '__main__':
    _check()
