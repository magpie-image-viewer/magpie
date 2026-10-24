"""PROTOTYPE, not runtime code.

Band Ratio Level *(proposed, not accepted: see notes/eagle/2026-10-25-edge-saturation.md)*: a one-shot blur estimate on the
disc-diameter px scale from the Band Ratio BR = tdm - tdf of the target, with the system limit in the SAME units (no sd-vs-disc mix,
no clamp below the limit other than the physical one).

Reading (runtime already stores it): tdm, tdf = log10 detection SNR of the structure G1 and G2 share in the mid [0.03, 0.08) and fine
[0.08, 0.25] cy/px bands (field/emptytarget.py). With the same noise variance in both bands,
    BR = log10(P_mid / P_fine) + 0.5 log10(nb_fine / nb_mid),
P the shared power summed over the band, nb the band's bin count (an annulus area ratio, 3.24 -> +0.255). Noise and contrast cancel.

Forward model (derived): P_band = int_band f^(1 - alpha) M_sys^2(f) G_D^2(f) df (2-D annulus, scene power f^-alpha), M_sys = pixel
box (1 px) x 4-spot OLPF (d 1 px) x circular-aperture diffraction (lambda 0.55 um, pitch from the file), G_D = MTF of the extra blur,
taken as a Gaussian of sd D / 4 (equal variance with a uniform disc of diameter D, sensor px). Then
    BR(D, N) = BR_floor + dBR_diff(N) + dBR_blur(D, N),
BR_floor the in-focus content floor at a reference aperture (the one empirical constant: alpha and lens aberrations sit in it),
dBR_diff the derived diffraction shift against the reference aperture, dBR_blur the derived blur term (+0.07 at D 2 px, +0.14 at 3,
+0.23 at 4, +0.45 at 6, alpha 2.4). The level inverts it: D_eq = dBR_blur^-1(BR - BR_floor - dBR_diff(N)), u = log2 hypot(D_lim,
D_eq), S = 100 2^-max(0, u - u_lim) with u_lim = log2 D_lim (D_lim = max(D_PIX, airy), plus the noise term if kept).
What is derived: the band algebra, the diffraction shift, the blur curve. What is empirical: BR_floor. Checked numerically: the round
trip D -> BR -> D_eq below (synthetic, exact model).
"""

import math

import numpy as np

LAM_UM = 0.55
F_MID = (0.03, 0.08)
F_FINE = (0.08, 0.25)
NB_TERM = 0.5 * math.log10((F_FINE[1] ** 2 - F_FINE[0] ** 2) / (F_MID[1] ** 2 - F_MID[0] ** 2))


def m_sys(f, fnum, pitch_um, olpf_px=1.0):
    """system MTF at f (cy/px): pixel box x 4-spot OLPF (one axis cosine) x diffraction (circular aperture)"""
    fc = pitch_um / (LAM_UM * fnum)
    x = np.clip(f / fc, 0.0, 1.0)
    diff = 2.0 / np.pi * (np.arccos(x) - x * np.sqrt(1.0 - x * x))
    return np.abs(np.sinc(f)) * np.abs(np.cos(np.pi * f * olpf_px)) * diff


def band_ratio_model(D, fnum, pitch_um, alpha=2.4):
    """model BR (without the floor's content constant) for extra blur disc D (px) at f-number fnum"""
    s = D / 4.0
    out = []
    for lo, hi in (F_MID, F_FINE):
        f = np.linspace(lo, hi, 600)
        w = f ** (1.0 - alpha) * m_sys(f, fnum, pitch_um) ** 2 * np.exp(-4.0 * np.pi**2 * s**2 * f**2)
        out.append(np.trapezoid(w, f))
    return math.log10(out[0] / out[1]) + NB_TERM


def d_eq_from_br(br, br_floor, fnum, pitch_um, fnum_ref=5.6, alpha=2.4):
    """invert the model: extra-blur disc D_eq (px) that explains br at this aperture, given the floor at the reference aperture.
    0 when br is at or below the floor; bisection on D in [0, 64] px"""
    target = (
        br
        - br_floor
        - (band_ratio_model(0.0, fnum, pitch_um, alpha) - band_ratio_model(0.0, fnum_ref, pitch_um, alpha))
    )
    base = band_ratio_model(0.0, fnum, pitch_um, alpha)
    if target <= 0:
        return 0.0
    lo, hi = 0.0, 64.0
    if band_ratio_model(hi, fnum, pitch_um, alpha) - base < target:
        return hi
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if band_ratio_model(mid, fnum, pitch_um, alpha) - base < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def score(br, br_floor, fnum, pitch_um, airy_px, d_pix=0.9):
    """S on the shipped scale from a Band Ratio reading"""
    d_lim = max(d_pix, airy_px)
    d = d_eq_from_br(br, br_floor, fnum, pitch_um)
    e = math.log2(math.hypot(d_lim, d)) - math.log2(d_lim)
    return 100.0 * 2.0 ** -max(0.0, e), d


if __name__ == '__main__':
    pitch = 4.39
    print(
        'derived diffraction shift dBR vs f/5.6 (alpha 2.4):',
        ', '.join(
            f'f/{N}: {band_ratio_model(0, N, pitch) - band_ratio_model(0, 5.6, pitch):+.3f}' for N in (2.8, 5.6, 10, 14)
        ),
    )
    print('round trip D -> BR -> D_eq (floor 0.87 at f/5.6):')
    for N in (2.8, 10.0):
        for D in (0.0, 1.0, 2.0, 3.0, 4.0, 8.0):
            br = (
                0.87
                + (band_ratio_model(0, N, pitch) - band_ratio_model(0, 5.6, pitch))
                + (band_ratio_model(D, N, pitch) - band_ratio_model(0, N, pitch))
            )
            S, d = score(br, 0.87, N, pitch, 0.958 * N / pitch)
            print(f'   f/{N:4.1f} D {D:4.1f} -> BR {br:.3f} -> D_eq {d:5.2f}  S {S:5.1f}')
