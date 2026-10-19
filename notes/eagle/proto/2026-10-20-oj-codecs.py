#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study: 8 x 8 DCT quantisation in numpy, a DCT soft-threshold
# denoiser, and wrappers for Pillow JPEG, JPEG XL (cjxl / djxl) and AVIF (avifenc / avifdec).
"""Every function takes a uint8 grey crop and returns a uint8 grey crop of the same shape.

Observation model. The camera JPEG is Y' (the gamma-encoded, Picture-Style-toned luma, 8 bit) cut into 8 x 8 blocks on a grid
that starts at JPEG px (0, 0). Each block is shifted by -128, transformed by the orthonormal 2-D DCT-II, divided by the
quantisation table Q[u, v] and rounded to the nearest integer; the decoder multiplies back by Q, inverts the DCT, adds 128,
rounds and clips. A coefficient |c| < Q / 2 becomes 0 (a dead zone that grows with frequency), so the step removes small
high-frequency coefficients, which on a noisy flat patch are mostly noise and on a soft edge are most of the remaining
detail. Rounding error per coefficient is uniform with variance Q^2 / 12 where the coefficient survives.

Block alignment. The grey crop covers JPEG px x0 .. x1 (and y0 .. y1); the camera's block grid has a column boundary every 8
JPEG px from 0, so in crop coordinates the boundaries are at (-x0) mod 8 + 8 k. dct_quantise pads the crop on the left / top
so that the padded origin lies on a grid line (edge replication, at most 7 px), quantises full blocks, and crops back. The
camera saw real pixels where we replicate, which affects only the outer few px of the RAW Box margin (32 px).

Soft-threshold NR (the 'is it just denoising' control). Same blocks, AC coefficients shrunk by sign(c) max(|c| - k sigma, 0)
where sigma(m) is the grey-level noise sd at the block's mean level m, estimated from the crop itself: per block, the MAD of
its 28 highest-frequency coefficients (u + v >= 8) / 0.6745; per decile of block means, the 25th percentile of those (the
noise floor, texture pushes the median up); linear interpolation in m. Orthonormal DCT: white noise of sd sigma per px has
sd sigma per coefficient, so k is in units of the noise sd. This is frequency-flat (one threshold for every (u, v)), unlike
the JPEG table, which grows about 6x from DC to the highest frequency.

Codec wrappers write a PGM / PNG into a scratch folder (never near the raws) and decode back. Thread limits: cjxl / djxl
--num_threads=2, avifenc / avifdec -j 2. AVIF is encoded 4:4:4 from the grey (R = G = B), decoded and converted back to L."""

import io
import os
import subprocess
import tempfile
import time

import numpy as np

# Canon's luma table of the embedded full-size JPEG (natural order); identical on every CR3 read (R1, R5, R5 Mark II, R8;
# RAW and C-RAW; ISO 100 - 65535; 2026-10-20-oj-dqt.py). Its best IJG fit is Q82 (sum |err| 44, max 5); Q81 gives 62 / 4.
CANON_LUMA = np.array(
    [
        [6, 4, 4, 6, 10, 15, 19, 23],
        [4, 4, 6, 8, 10, 21, 21, 25],
        [6, 4, 6, 10, 15, 21, 25, 21],
        [6, 6, 8, 12, 19, 33, 29, 23],
        [6, 8, 13, 21, 25, 40, 38, 29],
        [10, 13, 19, 23, 29, 38, 40, 33],
        [17, 23, 29, 33, 38, 44, 44, 36],
        [27, 33, 35, 36, 40, 36, 38, 36],
    ],
    float,
)
STD_LUMA = np.array(
    [
        [16, 11, 10, 16, 24, 40, 51, 61],
        [12, 12, 14, 19, 26, 58, 60, 55],
        [14, 13, 16, 24, 40, 57, 69, 56],
        [14, 17, 22, 29, 51, 87, 80, 62],
        [18, 22, 37, 56, 68, 109, 103, 77],
        [24, 35, 55, 64, 81, 104, 113, 92],
        [49, 64, 78, 87, 103, 121, 120, 101],
        [72, 92, 95, 98, 112, 100, 103, 99],
    ],
    float,
)


def ijg_table(q):
    """IJG luma table at quality q (libjpeg jpeg_quality_scaling, force_baseline)"""
    s = 5000 // q if q < 50 else 200 - 2 * q
    return np.clip((STD_LUMA * s + 50) // 100, 1, 255)


def dct_matrix(n=8):
    """orthonormal DCT-II matrix C (C @ x transforms a column); C @ C.T = I"""
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    C = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * np.sqrt(2.0 / n)
    C[0] /= np.sqrt(2.0)
    return C


C8 = dct_matrix()


def _blocks(g, ox, oy):
    """pad g (float) so that crop px (ox, oy) is a block corner of a full grid; returns (padded, (pl, pt), shape)"""
    pl, pt = (8 - ox) % 8, (8 - oy) % 8  # px before the first full block that belong to a block starting off-crop
    h, w = g.shape
    pr = (-(w + pl)) % 8
    pb = (-(h + pt)) % 8
    p = np.pad(g, ((pt, pb), (pl, pr)), mode='edge')
    return p, (pl, pt), (h, w)


def _to_coef(p):
    H, W = p.shape
    b = p.reshape(H // 8, 8, W // 8, 8).transpose(0, 2, 1, 3)  # (by, bx, 8, 8)
    return C8 @ b @ C8.T


def _from_coef(c, H, W):
    b = C8.T @ c @ C8
    return b.transpose(0, 2, 1, 3).reshape(H, W)


def grid_offset(rd):
    """(ox, oy): crop column / row of the first JPEG block boundary, for a crop whose origin is JPEG px (rd[0], rd[1])"""
    return (-int(rd[0])) % 8, (-int(rd[1])) % 8


def dct_quantise(g8, table, ox=0, oy=0):
    """JPEG luma quantise / dequantise of uint8 grey g8 with the 8 x 8 table (natural order), grid offset (ox, oy)"""
    p, (pl, pt), (h, w) = _blocks(np.asarray(g8, np.float64) - 128.0, ox, oy)
    c = _to_coef(p)
    q = np.asarray(table, float)
    cq = np.sign(c) * np.floor(np.abs(c) / q + 0.5) * q  # round half away from zero, as libjpeg's encoder
    r = _from_coef(cq, *p.shape) + 128.0
    return np.clip(np.rint(r[pt : pt + h, pl : pl + w]), 0, 255).astype(np.uint8)


def noise_curve(c, dc_level):
    """sigma(m) of the crop: per-block MAD of the u + v >= 8 coefficients / 0.6745, 25th percentile per decile of m"""
    u, v = np.meshgrid(np.arange(8), np.arange(8), indexing='ij')
    hf = (u + v) >= 8
    s = np.median(np.abs(c[..., hf]), axis=-1).ravel() / 0.6745
    m = dc_level.ravel()
    o = np.argsort(m)
    m, s = m[o], s[o]
    edges = np.linspace(0, len(m), 11).astype(int)
    xm = np.array([np.median(m[a:b]) for a, b in zip(edges[:-1], edges[1:]) if b > a])
    ys = np.array([np.percentile(s[a:b], 25) for a, b in zip(edges[:-1], edges[1:]) if b > a])
    return xm, ys


def dct_soft_threshold(g8, k=1.0, ox=0, oy=0):
    """frequency-flat DCT denoiser: AC coefficients soft-thresholded at k sigma(block mean), same block grid as the JPEG"""
    p, (pl, pt), (h, w) = _blocks(np.asarray(g8, np.float64) - 128.0, ox, oy)
    c = _to_coef(p)
    m = c[..., 0, 0] / 8.0 + 128.0  # block mean in grey levels (DC / 8 for the orthonormal 8 x 8 DCT)
    xm, ys = noise_curve(c, m)
    T = k * np.interp(m, xm, ys)[..., None, None]
    ac = np.ones((8, 8), bool)
    ac[0, 0] = False
    c2 = c.copy()
    c2[..., ac] = (np.sign(c) * np.maximum(np.abs(c) - T, 0.0))[..., ac]
    r = _from_coef(c2, *p.shape) + 128.0
    return np.clip(np.rint(r[pt : pt + h, pl : pl + w]), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------------------------------------------------
# codecs (research only: Pillow in process, cjxl / avifenc as subprocesses)
# ---------------------------------------------------------------------------------------------------------------------
TIMES = {}  # codec name -> list of (encode + decode) seconds


def _tick(name, t0):
    TIMES.setdefault(name, []).append(time.perf_counter() - t0)


def pillow_jpeg(g8, quality=None, table=None, ox=0, oy=0):
    """Pillow (libjpeg-turbo) grey JPEG at IJG quality or with an explicit luma table, on the camera's block grid"""
    from PIL import Image

    t0 = time.perf_counter()
    pl, pt = (8 - ox) % 8, (8 - oy) % 8
    h, w = g8.shape
    p = np.pad(g8, ((pt, 0), (pl, 0)), mode='edge')
    b = io.BytesIO()
    kw = (
        dict(qtables=[[int(x) for x in np.asarray(table).ravel()]]) if table is not None else dict(quality=int(quality))
    )
    Image.fromarray(np.ascontiguousarray(p), 'L').save(b, 'JPEG', **kw)
    r = np.asarray(Image.open(io.BytesIO(b.getvalue())).convert('L'))[pt : pt + h, pl : pl + w]
    _tick(f'pillow_q{quality}' if table is None else 'pillow_table', t0)
    return np.ascontiguousarray(r)


def _pgm(path, g8):
    h, w = g8.shape
    with open(path, 'wb') as f:
        f.write(f'P5\n{w} {h}\n255\n'.encode())
        f.write(np.ascontiguousarray(g8, np.uint8).tobytes())


def _read_pgm(path):
    b = open(path, 'rb').read()
    parts, i = [], 0
    while len(parts) < 4:  # magic, w, h, maxval (no comments from djxl)
        while b[i : i + 1].isspace():
            i += 1
        j = i
        while not b[j : j + 1].isspace():
            j += 1
        parts.append(b[i:j])
        i = j
    i += 1
    w, h, mx = int(parts[1]), int(parts[2]), int(parts[3])
    dt = np.uint8 if mx < 256 else np.dtype('>u2')
    a = np.frombuffer(b[i:], dt, w * h).reshape(h, w)
    return a if mx < 256 else np.clip(np.rint(a / mx * 255.0), 0, 255).astype(np.uint8)


def jxl(g8, distance, effort=7, tmp=None, extra=()):
    """cjxl -d distance -e effort (lossy VarDCT), djxl back to 8-bit PGM"""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=tmp) as d:
        src, enc, dec = (os.path.join(d, n) for n in ('in.pgm', 'o.jxl', 'o.pgm'))
        _pgm(src, g8)
        subprocess.run(
            ['cjxl', src, enc, '-d', str(distance), '-e', str(effort), '--num_threads=2', '--quiet', *extra],
            check=True,
            capture_output=True,
            timeout=120,
        )
        subprocess.run(['djxl', enc, dec, '--num_threads=2', '--quiet'], check=True, capture_output=True, timeout=120)
        r = _read_pgm(dec)
    _tick(f'jxl_d{distance}', t0)
    return np.ascontiguousarray(r)


def avif(g8, quality, speed=6, tmp=None, yuv='444', extra=()):
    """avifenc -q quality -s speed -y yuv (aom), avifdec back to 8-bit PNG, converted to L"""
    from PIL import Image

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=tmp) as d:
        src, enc, dec = (os.path.join(d, n) for n in ('in.png', 'o.avif', 'o.png'))
        Image.fromarray(np.ascontiguousarray(g8), 'L').convert('RGB').save(src)
        cmd = ['avifenc', '-q', str(quality), '-s', str(speed), '-y', yuv, '-j', '2', '-c', 'aom']
        for kv in extra:
            cmd += ['-a', kv]
        subprocess.run(cmd + [src, enc], check=True, capture_output=True, timeout=120)
        subprocess.run(['avifdec', '-j', '2', '-d', '8', enc, dec], check=True, capture_output=True, timeout=120)
        r = np.asarray(Image.open(dec).convert('L'))
    _tick(f'avif_q{quality}' + ('_' + '_'.join(extra) if extra else ''), t0)
    return np.ascontiguousarray(r)


# ---------------------------------------------------------------------------------------------------------------------
# synthetic check: a blurred edge with Poisson-Gaussian noise through the tone, then the DCT step
# ---------------------------------------------------------------------------------------------------------------------
def _edge_rise(g):
    """10-90 % rise (px) of the column-mean profile of a vertical edge"""
    prof = g.astype(float).mean(0)
    lo, hi = np.percentile(prof, 5), np.percentile(prof, 95)
    t = (prof - lo) / (hi - lo)
    x = np.arange(len(t))

    def cross(level):
        i = int(np.argmax(t >= level))
        return x[i - 1] + (level - t[i - 1]) / (t[i] - t[i - 1])

    return cross(0.9) - cross(0.1)


def selftest(seed=1):
    rng = np.random.default_rng(seed)
    H, W = 256, 256
    x = np.arange(W) - W / 2 + 0.37
    out = []
    for sigma in (0.7, 1.0, 2.0):
        # erf edge from 0.03 to 0.25 linear, Gaussian blur sigma (px)
        from math import erf, sqrt

        e = np.array([0.5 * (1 + erf(v / (sigma * sqrt(2)))) for v in x])
        y = 0.03 + 0.22 * np.tile(e, (H, 1))
        for gain in (4000.0, 400.0):  # photons at y = 1: low ISO and about ISO 1600-like shot noise
            yn = rng.poisson(y * gain) / gain + rng.normal(0, 2.0 / gain, y.shape)
            v = (np.maximum(yn, 0) / 0.1058) ** 1.10
            g = np.clip(np.rint(275 * v / (v + 1)), 0, 255).astype(np.uint8)  # Exposure Tone
            gq = dct_quantise(g, CANON_LUMA)
            gs = dct_soft_threshold(g, 1.0)
            flat = slice(10, 90)
            out.append(
                (
                    sigma,
                    gain,
                    round(2.563 * sigma, 2),
                    round(_edge_rise(g), 2),
                    round(_edge_rise(gq), 2),
                    round(_edge_rise(gs), 2),
                    round(float(g[:, flat].std()), 2),
                    round(float(gq[:, flat].std()), 2),
                    round(float(gs[:, flat].std()), 2),
                )
            )
    print('sigma gain true_rise rise_tone rise_canonDCT rise_softthr  sd_flat tone / canonDCT / softthr')
    for r in out:
        print(*r)
    # numpy DCT vs libjpeg with the same table (aligned grid): agreement in grey levels
    g = np.clip(rng.normal(120, 12, (64, 72)), 0, 255).astype(np.uint8)
    a = dct_quantise(g, CANON_LUMA, 3, 5).astype(int)
    b = pillow_jpeg(g, table=CANON_LUMA, ox=3, oy=5).astype(int)
    print('numpy vs libjpeg, same table: max |diff|', np.abs(a - b).max(), 'mean |diff|', np.abs(a - b).mean().round(3))


if __name__ == '__main__':
    selftest()
