# PROTOTYPE, not runtime code.
"""Noise Anchor transfer by measured RAW noise instead of ISO (eagle, 2026-10-07).

Problem. The Noise Gate opens the RAW step when the JPEG noise of the AF box, fa_sn (8-bit grey levels), reaches a
threshold. The threshold ANCHOR_T = 2.3 was fitted on the R5 Mark II park1 shoot (human labels). A camera setting
(body, NR, picture style, sharpness) gets t = ANCHOR_T x clamp(ratio, 0.4, 1.0), where ratio is how noisy this setting's
JPEG is compared with the reference shoot "at equal X". Today X = ISO. ISO is not body-independent: at equal ISO a body
with smaller pixels has more RAW noise per pixel, so its JPEG is noisier for reasons that have nothing to do with the
JPEG engine, and the ratio mixes the two.

Fix. X = srel, the frame's own relative RAW noise at a fixed fraction of its RAW range:

    m_ref = (white - black) / 8                       DN above black; about 3 stops below clipping (mid-tone region)
    srel  = sqrt(a * m_ref + b) / m_ref               dimensionless; a = Frame Noise slope (DN^2 per DN),
                                                      b = Dark Strip read variance of the green planes (DN^2)

srel is what the JPEG engine receives at a mid-tone, per pixel, whatever the body, ISO, gain or bit depth.
Reference curve (the park1 shoot, R5 Mark II, NR off, Fine Detail, sharpness 4):

    ln fa_ref(srel) = A2 + B2 * ln(srel / S0)

A2, B2, S0 are obtained from the existing curve ln fa = REF_A + REF_B ln(ISO/1600) by mapping each ISO of the shoot to
its median srel (Frame Noise medians of the 854 study frames, per ISO); see derive_reference(). Measured 2026-10-07:
A2 0.7738, B2 0.7390, S0 0.04960 (srel of the R5 Mark II at ISO 1600), max deviation from the ISO curve 0.013 in
ln fa over ISO 1600-12800. So on the reference body the two curves agree to 1.3 %.

Calibration frames need a and b, so they need a RAW read of the AF window (the RAW step's own read, about 80 ms per
frame; 24 frames per camera setting, once, cached in the calibration file). The per-frame gate stays fa_sn >= t,
with no RAW read before it.
"""

import numpy as np

ANCHOR_T = 2.3
REF_A, REF_B = 0.7733, 0.3821  # current ISO reference curve (park1 shoot, 6,137 frames at ISO >= 1600)
RATIO_MIN, RATIO_MAX = 0.4, 1.0

# RAW-noise reference curve, derived below from the R5 Mark II per-ISO medians (854 study frames, Frame Noise a and
# Dark Strip b_g, white 16383, black 2048). These three numbers describe the labelled shoot, not a body table.
A2, B2, S0 = 0.7738, 0.7390, 0.04960


def srel_ref(a, b, white, black):
    """relative RAW noise (dimensionless) at m_ref = (white - black) / 8 DN above black.
    a: shot-noise slope, DN^2 per DN (Frame Noise). b: read variance, DN^2 (Dark Strip, green planes).
    white, black: from the file (DN). Assumption (inferred, not measured): every Canon body maps about the same
    fraction of its RAW range to the JPEG mid-tones (ISO rating by standard output sensitivity). Highlight Tone
    Priority breaks it (one stop less RAW exposure): use m_ref / 2 for those frames."""
    m_ref = (white - black) / 8.0
    return np.sqrt(a * m_ref + b) / m_ref


def derive_reference(iso_levels, srel_median, n_frames):
    """(A2, B2, S0): the ISO reference curve rewritten in srel.
    iso_levels: ISO values of the reference shoot (>= 1600); srel_median: median srel of the shoot's frames at each
    ISO; n_frames: frames per ISO (weights). Weighted least squares of REF(ISO) on ln srel."""
    x = np.log(srel_median)
    y = REF_A + REF_B * np.log(np.asarray(iso_levels, float) / 1600.0)
    w = np.sqrt(np.asarray(n_frames, float))
    X = np.c_[np.ones_like(x), x]
    c = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)[0]
    s0 = float(np.interp(np.log(1600.0), np.log(iso_levels), srel_median))
    return c[0] + c[1] * np.log(s0), c[1], s0


def ratio_threshold_iso(isos, sns):
    """current rule: median of ln fa_sn - ln fa_ref(ISO)"""
    r = np.log(sns) - (REF_A + REF_B * np.log(np.asarray(isos) / 1600.0))
    ratio = float(np.exp(np.median(r)))
    return ratio, ANCHOR_T * min(RATIO_MAX, max(RATIO_MIN, ratio))


def ratio_threshold_raw(srels, sns):
    """proposed rule: median of ln fa_sn - ln fa_ref(srel); srels from each calibration frame's own a and b"""
    r = np.log(sns) - (A2 + B2 * np.log(np.asarray(srels) / S0))
    ratio = float(np.exp(np.median(r)))
    return ratio, ANCHOR_T * min(RATIO_MAX, max(RATIO_MIN, ratio))


# ---------------------------------------------------------------------------------------------------------------------
# Synthetic test. Bodies differ in gain per ISO (pixel size); JPEG engines differ by a factor `engine` on the JPEG noise
# at equal RAW noise (NR on lowers it). The right ratio is `engine`: the threshold should follow the JPEG engine only.


def simulate_body(gain_vs_r5m2, engine, n=24, seed=0):
    """(isos, srels, fa_sn) of n calibration frames of a body whose shot slope is gain_vs_r5m2 x the R5 Mark II's at
    equal ISO, through a JPEG engine with factor `engine`, with scene scatter of fa_sn (lognormal, sd 0.23, the
    residual sd measured on the 854 frames)"""
    rng = np.random.default_rng(seed)
    isos = np.exp(rng.uniform(np.log(1600), np.log(12800), n))
    a = gain_vs_r5m2 * 2.633 * isos / 1000.0  # R5 Mark II: a / (ISO/1000) = 2.633 (median, 159 frames)
    b = gain_vs_r5m2**2 * (150.0 + 48.0 * (isos / 1000.0) ** 2)  # read variance scales with gain^2 (assumption)
    s = srel_ref(a, b, 16383.0, 2048.0)
    fa = engine * np.exp(A2 + B2 * np.log(s / S0)) * np.exp(rng.normal(0, 0.23, n))
    return isos, s, fa


def _check():
    print('body (gain vs R5 II), engine   ratio_ISO  t_ISO   ratio_RAW  t_RAW   t_true')
    for gain, engine, name in [
        (1.00, 1.0, 'R5 II, NR off (reference)'),
        (0.55, 1.0, 'R1-like (6.0 um), NR off'),
        (0.55, 0.6, 'R1-like, NR on'),
        (1.90, 1.0, 'APS-C 3.2 um, NR off'),
        (1.90, 0.6, 'APS-C 3.2 um, NR on'),
    ]:
        ri, ti, rr, tr = [], [], [], []
        for seed in range(200):
            isos, s, fa = simulate_body(gain, engine, seed=seed)
            r1, t1 = ratio_threshold_iso(isos, fa)
            r2, t2 = ratio_threshold_raw(s, fa)
            ri.append(r1), ti.append(t1), rr.append(r2), tr.append(t2)
        t_true = ANCHOR_T * min(RATIO_MAX, max(RATIO_MIN, engine))
        print(
            f'{name:28s} {np.median(ri):7.3f} {np.median(ti):6.2f}   {np.median(rr):7.3f} {np.median(tr):6.2f}'
            f'   {t_true:5.2f}   (t_RAW 90 % range {np.quantile(tr, 0.05):.2f}-{np.quantile(tr, 0.95):.2f})'
        )


if __name__ == '__main__':
    _check()
