#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-27). Own Render: our own grey development of the RAW box for Box Edges.
"""Own Render (proposed name; technical name `own_render`): the grey image Box Edges (sharplib tile steepness, fa_tile75) reads,
made from the RAW alone, with known geometry, to replace the embedded Canon JPEG box below Exposure Noise 1.70 (owner decision
2026-10-27, option A) and perhaps the RAW Box Scoring Tone everywhere.

Pipeline (every step already exists in crxfast / focuskern / sharplib except the tone curve):
  1. full CRX decode of the box window plus pad (crxfast), black from the frame's own Dark Strip      [DN]
  2. Box Shrink: per-coefficient empirical Wiener on the finest 5/3 wavelet level of each Bayer plane,
     gain clip(1 - k v / E3x3, 0, 1), v from the frame's noise line (a m + b) - the RAW layer's NR, k = 1  [DN]
  3. Malvar-He-Cutler demosaic, white balance, camera matrix -> linear luma y, 1.0 = white level        [linear]
  4. tone: one of the curves below -> uint8 grey                                                       [grey 0..255]
  5. sharplib sharp_measure_tiles on the box (120 and 240 px tiles, q75) -> two-pass Box Edges
No sharpening anywhere (the record: Canon Fine Detail is a blur core, 5aq; sharpening without NR doubles the noise, 5f).
Geometry: sensor px -> box px is the crop offset only; no lens-correction warp is ever applied, so the box sits on the
same scene content as the AF point coordinates (the JPEG box is the misplaced one when Distortion Correction is On, 5aq).

Tones (linear luma y of the window, float):
  scoring  shipped Scoring Tone: gain to median 0.18, clip, sRGB                        (exposure-invariant, clips)
  capped   Scoring Tone with the gain capped so p99.9 <= 0.98 (tone_m cap=True)        (exposure-invariant, no clip)
  expo     Exposure Tone (5aq): Canon-fitted log-logistic on ABSOLUTE luma             (JPEG-like, exposure-dependent)
  anchor   Anchored Exposure Tone: the Exposure Tone of y * clamp(0.98 / p99.9, 1, 64)  (JPEG-like curve, no clip, a dark
           window is lifted until its highlights reach white: exposure-invariant below white, equal to `expo` on a
           frame whose highlights already reach white)

The synthetic test (run the file) shows why the curve matters to a tile steepness: a dark subject against bright sky, Gaussian
blur sigma 1 / 2 / 3 px, Poisson-Gaussian noise; the 10-90 rise and a gradient-steepness proxy per tone, and the R52_2706-like
case (the whole scene 6.5 stops down)."""

import math

import numpy as np

N_EXP, C_EXP, TOP_EXP = 1.10, 0.1058, 275.0  # Exposure Tone constants (5aq, label-free fit to the pooled Canon curve)
ANCHOR_Q, ANCHOR_TOP, ANCHOR_MAX = 99.9, 0.98, 64.0  # anchor: percentile, its target luma, the largest lift (6 stops)


def srgb(v):
    """sRGB transfer of linear v in [0, 1] -> [0, 1]"""
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)


def to_u8(g):
    return np.clip(np.rint(g), 0, 255).astype(np.uint8)


def tone_scoring(y, mid=0.18):
    """shipped Scoring Tone (rawcrop.tone_m cap=False) in numpy"""
    return to_u8(255 * srgb(y * (mid / max(float(np.median(y)), 1e-6))))


def tone_capped(y, mid=0.18):
    """Scoring Tone with its gain capped so the 99.9th percentile lands at 0.98 at most (rawcrop.tone_m cap=True)"""
    g = min(mid / max(float(np.median(y)), 1e-6), ANCHOR_TOP / max(float(np.percentile(y, ANCHOR_Q)), 1e-6))
    return to_u8(255 * srgb(y * g))


def tone_expo(y):
    """Exposure Tone: grey = 275 v / (v + 1), v = (y / 0.1058)^1.10, y absolute linear luma (1.0 = white)"""
    v = np.power(np.maximum(y, 0.0) / C_EXP, N_EXP)
    return to_u8(TOP_EXP * v / (v + 1.0))


def anchor_gain(y):
    """the lift of the Anchored Exposure Tone: 0.98 / p99.9 of the window, never below 1 (a normally exposed frame keeps the
    camera's exposure) and at most 64 (6 stops: beyond that the RAW SNR, not the tone, limits the reading)"""
    return float(np.clip(ANCHOR_TOP / max(float(np.percentile(y, ANCHOR_Q)), 1e-9), 1.0, ANCHOR_MAX))


def tone_anchor(y):
    return tone_expo(y * anchor_gain(y))


TONES = dict(scoring=tone_scoring, capped=tone_capped, expo=tone_expo, anchor=tone_anchor)


# ---------------------------------------------------------------------------------------------------------------------
# synthetic test
# ---------------------------------------------------------------------------------------------------------------------
def edge_scene(sigma, dark=0.012, bright=0.45, n=256, dark_share=0.7, full_well=6000.0, read_e=3.0, seed=1):
    """vertical step edge, dark on the left (dark_share of the width), Gaussian blur sigma px, Poisson shot noise for
    full_well electrons at y = 1, Gaussian read noise read_e electrons -> (n, n) linear luma"""
    x = np.arange(n) - dark_share * n
    erf = np.vectorize(math.erf)
    prof = dark + (bright - dark) * 0.5 * (1 + erf(x / (math.sqrt(2) * sigma)))
    rng = np.random.default_rng(seed)
    e = rng.poisson(np.tile(prof, (n, 1)) * full_well) + rng.normal(0, read_e, (n, n))
    return e / full_well


def rise_10_90(grey, dark_share=0.7):
    p = grey.astype(float).mean(0)
    c = int(dark_share * len(p))
    lo, hi = np.median(p[: c - 20]), np.median(p[c + 20 :])
    t = (p[c - 20 : c + 20] - lo) / max(hi - lo, 1e-9)
    xs = np.arange(len(t))

    def cross(level):
        k = int(np.argmax(t >= level))
        return float(xs[0]) if k == 0 else xs[k - 1] + (level - t[k - 1]) / max(t[k] - t[k - 1], 1e-9)

    return cross(0.9) - cross(0.1)


def steep(grey):
    """a tile-steepness proxy: peak of the row-mean gradient over the edge contrast (1 / px); Box Edges' tile measure is a
    normalised gradient statistic of the same kind (sharplib), so a tone that flattens one side of the edge raises it"""
    p = grey.astype(float).mean(0)
    d = np.abs(np.diff(p))
    return d.max() / max(p.max() - p.min(), 1e-9)


def main():
    print('dark subject 0.012 vs sky 0.45; true 10-90 rise = 2.563 sigma px')
    print(f'{"sigma":>5} {"true":>6} ' + ' '.join(f'{t:>16}' for t in TONES))
    for s in (1.0, 2.0, 3.0):
        y = edge_scene(s)
        cells = []
        for t, f in TONES.items():
            g = f(y)
            cells.append(f'{rise_10_90(g):5.2f}/{steep(g):.3f}/{100 * np.mean(g == 255):3.0f}%')
        print(f'{s:5.1f} {2.563 * s:6.2f} ' + ' '.join(f'{c:>16}' for c in cells))
    print('cells: 10-90 rise px / steepness proxy / share of the window at 255')
    print(
        '\nR52_2706-like: the same scene 6.5 stops down (x 1/90), same electrons per DN scale; distinct grey levels in the box'
    )
    for s in (1.0, 3.0):
        y = edge_scene(s, dark=0.012 / 90, bright=0.45 / 90)
        row = []
        for t, f in TONES.items():
            g = f(y)
            row.append(f'{t} levels {len(np.unique(g)):3d} rise {rise_10_90(g):5.2f}')
        print(f'sigma {s}: ' + ' | '.join(row))


if __name__ == '__main__':
    main()
