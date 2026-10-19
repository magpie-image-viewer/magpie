#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Exposure Tone: the RAW Box grey anchored to the camera's exposure.
"""The recommended replacement for the Scoring Tone (rawcrop.tone_m) of the RAW Box grey below ISO 1600, and a synthetic test
of why the per-window tone loses edges.

Scoring Tone (shipped):  v = y * 0.18 / median(y over the window), clip to [0, 1], sRGB gamma, round to 0..255.
Exposure Tone (proposed): v = (y / C_EXP) ** N_EXP;  grey = TOP_EXP * v / (v + 1), round to 0..255.

y is the linear camera-matrix luma of rawcrop.luma: white-balanced camera RGB over (white - black), so 1.0 is the saturation
level. The Exposure Tone uses no statistic of the window: a crop is as bright as the camera exposed it. N_EXP, C_EXP and TOP_EXP
are a two-parameter log-logistic (Naka-Rushton) fit to the embedded JPEG's tone (Picture Style Fine Detail), pooled over 236
pair crops below ISO 1600 (label-free: no pick enters the fit; 2026-10-20-jl-ablate.py fit_nr): rms 2.5 grey levels against
the pooled Canon curve.

Why the window median hurts (measured, 2026-10-20 note): the Scoring Tone brightens a dark crop by its own median. On the
owner's low-ISO pair crops, 22 % of frames have > 10 % of the box at 255 (JPEG 2 %), and where the Scoring Tone lifts the
crop 0.5 stop or more above the camera exposure (11 bursts, 72 pairs) the JPEG box beats the RAW Box by 11.1 points; elsewhere
by 2.2. Clipped highlights flatten the bright side of every edge, so a soft edge and a sharp edge read alike.

Synthetic test (run this file): a dark subject (luma 0.012) against bright sky (0.45) in the same window, a Gaussian blur of
sigma 1.0 / 2.0 / 3.0 sensor px, Poisson-Gaussian noise at a low-ISO level. Measured: the 10-90 % edge rise of the grey, by
each tone, against the true rise (2.563 sigma). Units: px, linear luma 0..1, grey levels 0..255."""

import math

import numpy as np

N_EXP = 1.10  # contrast of the log-logistic curve (grey slope n ln2 / 4 x TOP_EXP per stop at C_EXP)
C_EXP = 0.1058  # linear luma that lands at TOP_EXP / 2 (about grey 137)
TOP_EXP = 275.0  # asymptote; 255 is reached only at y = C_EXP * 12.7 ** (1 / N_EXP) = 1.07 (above saturation)


def exposure_tone(y):
    """uint8 grey of linear luma y (float array, 1.0 = white level), anchored to the camera's exposure"""
    v = np.power(np.maximum(y, 0.0) / C_EXP, N_EXP)
    return np.clip(np.rint(TOP_EXP * v / (v + 1.0)), 0, 255).astype(np.uint8)


def scoring_tone(y, mid=0.18):
    """the shipped Scoring Tone (rawcrop.tone_m) in plain numpy: window median -> mid, clip, sRGB, uint8"""
    v = np.clip(y * (mid / max(float(np.median(y)), 1e-6)), 0.0, 1.0)
    g = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)
    return np.clip(np.rint(255 * g), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------------------------------------------------
# synthetic test
# ---------------------------------------------------------------------------------------------------------------------
def edge_scene(sigma, dark=0.012, bright=0.45, n=256, dark_share=0.7, rng=None, full_well=6000.0, read_e=3.0):
    """a vertical step edge (dark on the left, dark_share of the width) blurred by a Gaussian of sigma px, with Poisson
    shot noise for full_well electrons at y = 1 and Gaussian read noise of read_e electrons. -> (n, n) linear luma"""
    x = np.arange(n) - dark_share * n
    erf = np.vectorize(math.erf)
    prof = dark + (bright - dark) * 0.5 * (1 + erf(x / (math.sqrt(2) * sigma)))
    y = np.tile(prof, (n, 1))
    rng = rng or np.random.default_rng(1)
    e = rng.poisson(y * full_well) + rng.normal(0, read_e, y.shape)
    return e / full_well


def rise_10_90(grey, dark_share=0.7):
    """10-90 % rise width (px) of the row-averaged profile around the edge, from the grey levels themselves"""
    p = grey.astype(float).mean(0)
    n = len(p)
    c = int(dark_share * n)
    lo, hi = np.median(p[: c - 20]), np.median(p[c + 20 :])
    seg = p[c - 20 : c + 20]
    t = (seg - lo) / max(hi - lo, 1e-9)
    xs = np.arange(len(seg))

    def cross(level):
        k = int(np.argmax(t >= level))
        if k == 0:
            return float(xs[0])
        return xs[k - 1] + (level - t[k - 1]) / max(t[k] - t[k - 1], 1e-9)

    return cross(0.9) - cross(0.1), lo, hi


def main():
    print('true 10-90 rise = 2.563 sigma (px); scoring tone vs exposure tone (rise, dark grey, bright grey)')
    for s in (1.0, 2.0, 3.0):
        y = edge_scene(s)
        a = rise_10_90(scoring_tone(y))
        b = rise_10_90(exposure_tone(y))
        print(
            f'sigma {s:.1f}: true {2.563 * s:5.2f} | scoring {a[0]:5.2f} (grey {a[1]:5.1f} -> {a[2]:5.1f}) | '
            f'exposure {b[0]:5.2f} (grey {b[1]:5.1f} -> {b[2]:5.1f})'
        )


if __name__ == '__main__':
    main()
