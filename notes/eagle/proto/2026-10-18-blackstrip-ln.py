#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Content-independent RAW noise input for the Fusion Score's Ln.
"""Predicted Scoring-Tone noise sigma of a box (sn_pred) from the frame's own noise model, against the measured rb_sn.

Problem. merged12b's noise input rb_sn is the library's noise sigma of the RAW grey of the box: the median, over the
flattest quarter of the 16 px blocks (mean local range), of sd(Y - G_1(Y)) / 0.62, on the tone-mapped 8-bit grey
(sharplib src/kernels_impl.inl, the noise_sigma block). Two content paths reach it:
  (1) texture: when the box has no flat quarter (feathers, foliage, bark), the "flattest" blocks hold detail, and the
      high pass Y - G_1(Y) reads that detail as noise;
  (2) tone: the Scoring Tone (field/rawcrop.py tone_m) puts the box MEDIAN at linear 0.18 and applies the sRGB gamma, so
      the noise of a flat block in tone units is sigma_lin(m) * gain * dT/dv(v): a dark flat block (v << 0.18, where the
      gamma slope is steep) reads several times the noise of a block at the median, a bright one less.
Both make rb_sn a property of the box content, not of the sensor at that exposure.

Observation model (the noise model of field/framenoise.py, Frame Noise): per Bayer plane p (R, G1, G2, B)
  raw_p = black_p + m_p + n,   var(n) = a * m_p + b_p   (DN^2)
a = the frame's shot-noise slope (Frame Noise, AF window + 64 px excluded), b_p = the read variance of plane p from the
frame's own optical-black strip (Dark Strip, rawfeat_cpp.ob_variances). Both from the file; no camera table.

Estimator (sn_pred). The noise sigma the runtime's own chain would read on a FLAT box at the box's own per-plane median
signal m_p: build a synthetic mosaic of the box window with raw_p = black_p + m_p + N(0, a m_p + b_p) (Gaussian
approximation of Poisson-Gaussian: fine above ~20 e-), run it through the exact runtime chain (crxfast_shrink_hf with
the frame's a and b, rawcrop.luma demosaic + camera-matrix luma, tone_m, sharplib noise_sigma). Because tone_m maps the
median to 0.18, sn_pred is "the noise at mid grey of this box": same 8-bit Scoring Tone units as rb_sn, so Ln =
log2(sn_pred / s0) keeps its meaning (rb_sn of a box whose flat blocks sit at the median and carry no texture).
Content enters only through the per-plane medians m_p (exposure and colour of the box), never through texture or the
spatial layout of light and dark.

Closed form (for a fast runtime; derived, checked against the simulation in run_burst):
  sigma_lin^2(y) = sum_c w_c^2 g_c^2 (a m_c + b_c) * kappa       (luma of a demosaiced, shrunk mosaic; kappa absorbs demosaic
                                                                 correlation and the Wiener shrink)
  sn_pred ~= 255 * (1.055 / 2.4) * 0.18^(1/2.4 - 1) * 0.18 * sigma_lin / y_med = 54.9 * sigma_lin / y_med
i.e. sn_pred is proportional to the inverse SNR of the box luma at its median. kappa depends on the shrink strength,
which is a function of SNR; the simulation is the reference.
"""

import math
import os
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)


def noise_line(path, rd):
    """(a, step) of the frame: its own Frame Noise a when it passes own_ok (the runtime's step 1), else the file-wide
    estimate (framenoise.measure_file) when that passes, else NaN"""
    from field import framenoise

    est = dict(rd['est'])
    sx0, sy0, sx1, sy1 = rd['window']
    win = rd['win']
    est['m_w'] = float(np.mean(win)) - float(np.mean(rd['inf']['black']))
    if framenoise.own_ok(est):
        return float(est['a']), 'frame'
    a, b, why = framenoise.file_line(path)
    return (float(a), 'file') if math.isfinite(a) else (math.nan, 'none')


def plane_index(shape, ph, origin):
    """per pixel the plane index 0..3 (R, G1, G2, B) of a mosaic of `shape` whose (0, 0) is sensor pixel origin (x, y)"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    idx = np.empty((2, 2), int)
    for p, (r, c) in enumerate(offs):
        idx[r, c] = p
    yy, xx = np.arange(shape[0]) % 2, np.arange(shape[1]) % 2
    return idx[yy[:, None], xx[None, :]]


def measure(path, box, iso, seed=1, want_map=False, a_fill=None):
    """measured rb_sn and predicted sn_pred of the region `box` (JPEG px, x0, y0, x1, y1) of one CR3.
    -> dict(rb_sn (measured, as the runtime), sn_pred (flat-box simulation), sn_cf (closed form, kappa 1), m (per-plane
    medians above black, DN), a, b (Dark Strip variances), y_med, srel (sigma_lin / y_med), step, nmap (noise_map dict when
    want_map), grey (the real box grey when want_map), bx)"""
    from field import cppbox, rawcrop, rawgate

    row = dict(af_mode='single', af_boxes=','.join(str(int(round(v))) for v in box), iso=iso)
    rd = rawgate._noise_read(path, row, box_read=True, window=box)
    inf, obv, est = rd['inf'], [float(v) for v in rd['obv']], rd['est']
    black = [float(v) for v in inf['black']]  # R, G1, G2, B
    a, step = noise_line(path, rd)
    if (
        not math.isfinite(a) and a_fill is not None
    ):  # the runtime's step 2 / 3: a from the other frames (pool), given by the caller
        a, step = float(a_fill), 'pool'
    out = dict(
        a=a,
        b=obv,
        step=step,
        a_frame=float(est['a']),
        contam=float(est['contam']),
        black=black,
        white=float(inf['white']),
    )
    reg = rawgate.box_region(tuple(int(round(v)) for v in box), inf['crop'][2], inf['crop'][3])
    Rd, ib, bx = reg
    out['bx'] = bx
    shrink = rawgate.shrink_plan(dict(est, a=a), obv, rd['box_read'])
    # measured: the runtime's own grey and noise_sigma
    img = rawcrop.box_grey(path, Rd, black=black, shrink=shrink)
    rc, f = cppbox.measure_u8(img, bx, iso)
    out['rb_sn'] = float(f.as_dict()['noise_sigma']) if rc == 0 else math.nan
    if want_map:
        from field import heatlib_box

        out['nmap'] = heatlib_box.noise_map(img, bx, iso)
        out['grey'] = img
    # the real mosaic of the shrink window: per-plane medians inside the box (sensor px of the box)
    big, (gx0, gy0) = rd['box_read']
    X0, Y0, X1, Y1 = rawcrop.shrink_box(Rd, inf['crop'], inf['sensor'])
    cl, ct = inf['crop'][0], inf['crop'][1]
    bsx0, bsy0, bsx1, bsy1 = ib[0] + cl, ib[1] + ct, ib[2] + cl, ib[3] + ct
    real = big[bsy0 - gy0 : bsy1 - gy0, bsx0 - gx0 : bsx1 - gx0]
    pidx = plane_index(real.shape, inf['ph'], (bsx0, bsy0))
    m = np.array([max(float(np.median(real[pidx == p])) - black[p], 1.0) for p in range(4)])
    out['m'] = m.tolist()
    # synthetic flat mosaic over the whole shrink window
    rng = np.random.default_rng(seed)
    shape = (Y1 - Y0, X1 - X0)
    sidx = plane_index(shape, inf['ph'], (X0, Y0))
    mu = np.array(black)[sidx] + m[sidx]
    sd = np.sqrt(np.maximum(a * m[sidx] + np.array(obv)[sidx], 0.0))
    syn = np.clip(np.rint(mu + sd * rng.standard_normal(shape)), 0, 65535).astype(np.uint16)
    if shrink is not None:
        syn = rawcrop.shrink_mosaic(syn, (X0, Y0), inf['ph'], black, obv, a, shrink['k'])
    y = rawcrop.luma(path, Rd, black=black, mosaic=(syn, (X0, Y0)))
    g = rawcrop.tone_m(y)
    rc2, f2 = cppbox.measure_u8(g, bx, iso)
    out['sn_pred'] = float(f2.as_dict()['noise_sigma']) if rc2 == 0 else math.nan
    out['y_med'] = float(np.median(y))
    # closed form with kappa = 1: luma noise of the un-shrunk, un-demosaiced planes
    fr = rawcrop._frame(path).meta
    bl = np.array([black[0], black[1], black[3]], np.float32)
    gain = fr['wb'] / (fr['white'] - np.mean([black[0], black[1], black[3], black[2]]))
    wy = np.array([0.299, 0.587, 0.114]) @ fr['rgb_cam']
    var_c = np.array([a * m[0] + obv[0], 0.5 * (a * m[1] + obv[1] + a * m[2] + obv[2]) / 2, a * m[3] + obv[3]])
    mean_c = np.array([m[0], 0.5 * (m[1] + m[2]), m[3]])
    y_mean = float(np.sum(wy * gain * mean_c))
    s_lin = float(np.sqrt(np.sum((wy * gain) ** 2 * var_c)))
    out['srel'] = s_lin / y_mean if y_mean > 0 else math.nan
    out['sn_cf'] = 255 * (1.055 / 2.4) * 0.18 ** (1 / 2.4 - 1) * 0.18 * out['srel']
    return out


def synthetic_check():
    """numpy-only check of the tone-mapping argument (no library): a flat patch at mid grey vs the same noise on a dark
    flat patch inside a box whose median is set by a bright half. Shows path (2): the same sensor noise reads x times
    higher in tone units on a dark block. Returns (sigma_mid, sigma_dark)"""
    rng = np.random.default_rng(0)

    def tone(v):
        v = np.clip(v, 0, 1)
        return np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055) * 255

    # linear luma, Poisson-Gaussian: var = a y + b (luma units), a = 1e-4, b = 1e-7
    a, b = 1e-4, 1e-7
    flat = 0.1 + np.sqrt(a * 0.1 + b) * rng.standard_normal((256, 256))
    s_mid = np.std(tone(flat * 0.18 / np.median(flat)))
    dark = 0.02 + np.sqrt(a * 0.02 + b) * rng.standard_normal((256, 128))
    bright = 0.2 + np.sqrt(a * 0.2 + b) * rng.standard_normal((256, 128))
    box = np.hstack([dark, bright])
    g = 0.18 / np.median(box)
    s_dark = np.std(tone(dark * g))
    return s_mid, s_dark


if __name__ == '__main__':
    print('synthetic tone check (sigma at median grey, sigma on a dark flat half):', synthetic_check())
