# THROWAWAY spike (under-rating of outline-dominated subjects, 2026-10-17). Not runtime.
"""Shared code of the under-rating spike: paths, the ten radial bin sums of the RAW Detail cross spectrum (what
field/rawfeat.lum_features computes and keeps two of), the C2 feature (scene-normalised RAW Detail) and small helpers.
Units: f cycles per sensor px (rawfeat.EDGES); band sums in DN^2 summed over spectrum cells (as rawfeat); n cell counts."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'contentmap'))
import env  # noqa: E402,F401  (paths of the contentmap spike: scratch, rawnoise libraries, repository)

import numpy as np  # noqa: E402

from field import rawfeat  # noqa: E402

OUT = os.path.join(env.TOP, 'sparrow-scratch', 'underrate')  # bulk outputs of this spike
os.makedirs(OUT, exist_ok=True)
NB = len(rawfeat.EDGES) - 1
FC = 0.5 * (np.asarray(rawfeat.EDGES[:-1]) + np.asarray(rawfeat.EDGES[1:]))  # bin centres, cycles per px


def bins10(win, ph, black, obv, origin=(0, 0)):
    """the ten radial bin sums x (cross power), the cell counts n, and the a-independent sums of lum_features (mean, ob, w2)
    of one RAW window, computed exactly as rawfeat.lum_features (plain plane means, one Hann window); None when the window is
    smaller than 8 x 8 px"""
    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    if H < 8 or W < 8:
        return None
    img = img[:H, :W]
    offs = rawfeat.plane_offsets(ph, origin)
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    win_ = np.outer(np.hanning(H), np.hanning(W)).astype(np.float32)
    w24 = float((win_**2).sum()) / 4
    g = np.zeros((H, W), np.float32)
    rb = np.zeros((H, W), np.float32)
    means = []
    for k, (r, c) in enumerate(offs):
        p = img[r::2, c::2].astype(np.float32) - blk[k]
        m = float(p.mean())
        means.append(m)
        (g if k in (1, 2) else rb)[r::2, c::2] = p - m
    Fg = np.fft.rfft2(g * win_)
    Frb = np.fft.rfft2(rb * win_)
    idx, wt, sel = rawfeat._bins(H, W)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[sel]
    x = np.bincount(idx, weights=cross * wt, minlength=NB)
    n = np.bincount(idx, weights=wt, minlength=NB)
    return dict(x=x, n=n, mean=[float(m) for m in means], ob=[float(v) for v in obv], w2=4 * w24)


def bin_z(s, a):
    """per-bin detection SNR z_i = x_i / sqrt(vpb n_i) and the noise variance per cell vpb of the cross spectrum (as
    rawfeat.lum_from_sums), for the noise slope a"""
    nR, nG1, nG2, nB = ((a * max(m, 0.0) + v) * s['w2'] / 4 for m, v in zip(s['mean'], s['ob']))
    vpb = (nG1 + nG2) * (nR + nB)
    return s['x'] / np.sqrt(np.maximum(vpb * s['n'], 1e-9)), vpb


# ---- C2: scene-normalised RAW Detail -------------------------------------------------------------------------------
LOW = (0, 1)  # the two lowest bins (0-0.05 cycles per px): where blur barely acts, they give the scene slope beta
BETA_CLIP = (0.5, 5.0)  # beta read from two bins is noisy; outside this range it is clipped
LN10 = float(np.log(10.0))


def c2_raw(s, a, n_eff=float('nan'), pitch=float('nan'), low=LOW):
    """the C2 reading of one frame (the bins low give the slope, default LOW): dict(r2c, v, beta, z0, z1, zb2).
    The scene power per cell is P(f) = A f^-beta with the blur acting on the fine bins only. beta = ln(P0/P1) / ln(f1/f0)
    from the two lowest bins (centres FC[0], FC[1]); the predicted fine-band sum is S_pred = sum over the B2 bins of
    n_i P0 (FC_i / f0)^-beta; r2c = log10(S_B2 / S_pred) is the blur shortfall (0: no blur beyond the beta line, negative:
    blur). The Diffraction Correction removes log10 of the diffraction MTF^2 ratio of the fine band against the lowest
    bins (diffraction.band_mean_sq) when the frame has n_eff and pitch. v is the variance of r2c (log10 units squared):
    the fine band's 1 / z_B2^2 plus the extrapolation's, from the SNRs of bins 0 and 1 (ln P0 enters with weight 1 + k,
    ln P1 with k, k = ln(f_B2 / f0) / ln(f1 / f0), f_B2 the geometric mean of the B2 centres). r2c is NaN when a bin of LOW
    has no positive power (no scene signal at the coarse end: the caller reads it as no coarse band, like rawfeat)."""
    x, n = s['x'], s['n']
    z, vpb = bin_z(s, a)
    z0, z1 = float(z[low[0]]), float(z[low[1]])
    zb2 = float(x[list(rawfeat.B2)].sum() / np.sqrt(max(vpb * n[list(rawfeat.B2)].sum(), 1e-9)))
    out = dict(r2c=float('nan'), v=float('nan'), beta=float('nan'), z0=z0, z1=z1, zb2=zb2)
    if not (x[low[0]] > 0 and x[low[1]] > 0 and n[low[0]] > 0 and n[low[1]] > 0):
        return out
    P0, P1 = x[low[0]] / n[low[0]], x[low[1]] / n[low[1]]
    f0, f1 = FC[low[0]], FC[low[1]]
    beta = float(np.clip(np.log(P0 / P1) / np.log(f1 / f0), *BETA_CLIP))
    B2 = list(rawfeat.B2)
    spred = float(np.sum(n[B2] * P0 * (FC[B2] / f0) ** (-beta)))
    s2 = float(x[B2].sum())
    r2 = float(np.log10(max(s2, 1e-3 * spred) / spred))
    if np.isfinite(n_eff) and np.isfinite(pitch) and n_eff > 0 and pitch > 0:
        from field import diffraction

        r2 -= float(
            np.log10(
                diffraction.band_mean_sq(*diffraction.B2_BAND, n_eff, pitch)
                / diffraction.band_mean_sq(rawfeat.EDGES[low[0]], rawfeat.EDGES[low[1] + 1], n_eff, pitch)
            )
        )
    k = np.log(float(np.exp(np.mean(np.log(FC[B2])))) / f0) / np.log(f1 / f0)
    var_ln = (
        1.0 / max(zb2, rawfeat.Z_FLOOR) ** 2
        + (1 + k) ** 2 / max(z0, rawfeat.Z_FLOOR) ** 2
        + k**2 / max(z1, rawfeat.Z_FLOOR) ** 2
    )
    out.update(r2c=r2, v=var_ln / LN10**2, beta=beta)
    return out


def c2_post(o, prior_mean, prior_var):
    """the C2 posterior, the form of rawfeat.posterior: r2c shrunk toward (prior_mean, prior_var) by its variance v; an
    undefined r2c (NaN) reads -3.0 like rawfeat's no-coarse-band case, unshifted"""
    if not np.isfinite(o['r2c']):
        return -3.0
    return float((o['r2c'] / o['v'] + prior_mean / prior_var) / (1 / o['v'] + 1 / prior_var))
