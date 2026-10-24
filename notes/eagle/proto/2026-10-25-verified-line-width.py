"""PROTOTYPE, not runtime code. eagle 2026-10-25 (eye-box conflict, notes/eagle/2026-10-25-eye-box-conflict.md).

Verified Line Width (proposed name): Line Width (proto 2026-10-24-line-width.py) with every line pixel checked across the two green
planes (KB section 0, the green-pair rule). G1 and G2 see the same scene one sensor px apart with independent noise, so a real line
gives a filter response of the same sign in an image built from G1 samples alone and in one built from G2 samples alone, while a
noise ridge does not (its two half-responses are independent).

Method per target window (full-res RAW mosaic, DN above black; noise var = a m + b from the frame's own Frame Noise line):
  1. G   = full-res green (G1 and G2 at their sites, R / B sites filled by the mean of the 4 green neighbours), as Line Width.
     Ga  = full-res image interpolated (bilinear) from the G1 lattice only; Gb = the same from G2 only. Bilinear interpolation from
           a 2 px lattice blurs both equally (variance 2^2 / 6 = 0.67 px^2 per axis, derived); Ga / Gb are used only to VERIFY a
           line, never to measure its width.
  2. For each scale sigma_i and orientation theta_j (the Line Width bank): c_ij = k_ij * G, a_ij = k_ij * Ga, b_ij = k_ij * Gb.
     Scale selection on c as Line Width (gamma 3/4: sigma_sel = line sd; z = |c| / (sn ||k||) >= Z_MIN; ridge thinning).
  3. Per kernel, the half-response noise SD s_a = s_b = 1.4826 MAD((a - b) / sqrt 2) over the window (a - b holds no shared signal
     except sampling differences; this over-estimates the noise a little, so the test is conservative).
  4. A line pixel is VERIFIED when sign(a) = sign(b) = sign(c) and min(|a|, |b|) / s_a >= Z_PLANE at its selected kernel.
Reading: q10 of sigma_sel over verified line pixels (sensor px, Gaussian sd incl. the pixel box), their count; missing under 20.
Z_PLANE = 2.5 is set in advance (derived false rate for pure noise, given the line test, ~ 2 x 0.0062^2 ~ 1e-4 per pixel).

Why it should fix the high-ISO failure of Line Width (KB 5bl: at ISO >= 6400 far-defocused frames read thinner, 1.34 vs 1.45 px):
the max over 132 noisy responses favours small sigma (noise ridges); those ridges are not shared by G1 and G2.
Run: python 2026-10-25-verified-line-width.py   (synthetic checks)
"""

import importlib.util
import math
import os

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('lw', os.path.join(_HERE, '2026-10-24-line-width.py'))
LW = importlib.util.module_from_spec(_s)
_s.loader.exec_module(LW)

Z_MIN = LW.Z_MIN
Z_PLANE = 2.5


def plane_masks(shape, g1, g2):
    """boolean masks of the G1 and G2 sites; g1, g2 = (row, col) offsets of the two greens in the 2 x 2 cell"""
    m1 = np.zeros(shape, bool)
    m2 = np.zeros(shape, bool)
    m1[g1[0] :: 2, g1[1] :: 2] = True
    m2[g2[0] :: 2, g2[1] :: 2] = True
    return m1, m2


def full_green(mosaic, m1, m2):
    """G at full resolution: green sites as measured, R / B sites = mean of the 4 edge neighbours (all green on a Bayer grid)"""
    gm = m1 | m2
    G = np.where(gm, mosaic, 0.0)
    p = np.pad(G, 1, mode='reflect')
    nb = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4.0
    return np.where(gm, mosaic, nb)


def lattice_interp(mosaic, off):
    """full-res image bilinearly interpolated from one green lattice (sites at off + 2 k), edge-clamped"""
    h, w = mosaic.shape
    P = mosaic[off[0] :: 2, off[1] :: 2]
    ph, pw = P.shape
    y = (np.arange(h) - off[0]) / 2.0
    x = (np.arange(w) - off[1]) / 2.0
    y0 = np.clip(np.floor(y).astype(int), 0, ph - 1)
    x0 = np.clip(np.floor(x).astype(int), 0, pw - 1)
    y1, x1 = np.clip(y0 + 1, 0, ph - 1), np.clip(x0 + 1, 0, pw - 1)
    fy = np.clip(y - y0, 0, 1)[:, None]
    fx = np.clip(x - x0, 0, 1)[None, :]
    return (
        P[y0][:, x0] * (1 - fy) * (1 - fx)
        + P[y0][:, x1] * (1 - fy) * fx
        + P[y1][:, x0] * fy * (1 - fx)
        + P[y1][:, x1] * fy * fx
    )


def verified_map(mosaic, noise_var, g1, g2):
    """per pixel: sigma_sel (sensor px), z (combined), verified flag (bool), line flag (combined only)"""
    m1, m2 = plane_masks(mosaic.shape, g1, g2)
    G = full_green(mosaic, m1, m2)
    Ga, Gb = lattice_interp(mosaic, g1), lattice_interp(mosaic, g2)
    sn = np.sqrt(noise_var)
    nS, nT = len(LW.SIGMAS), LW.N_THETA
    Rs = np.zeros((nS,) + G.shape)
    best_R = np.full(G.shape, -np.inf)
    best_z = np.zeros(G.shape)
    best_s = np.zeros(G.shape, int)
    best_ok = np.zeros(G.shape, bool)  # plane verification at the selected kernel
    for i, s in enumerate(LW.SIGMAS):
        Rmax = np.zeros(G.shape)
        zmax = np.zeros(G.shape)
        okmax = np.zeros(G.shape, bool)
        for j in range(nT):
            k = LW.kernel(s, math.pi * j / nT)
            c = LW.fftconv(G, k)
            a = LW.fftconv(Ga, k)
            b = LW.fftconv(Gb, k)
            sab = 1.4826 * np.median(np.abs(a - b)) / math.sqrt(2) + 1e-12
            ver = (
                (np.sign(a) == np.sign(c))
                & (np.sign(b) == np.sign(c))
                & (np.minimum(np.abs(a), np.abs(b)) >= Z_PLANE * sab)
            )
            resp = np.abs(c)
            R = s ** (2 * LW.GAMMA) * resp
            z = resp / (sn * math.sqrt(float(np.sum(k**2))))
            better = R > Rmax
            Rmax = np.where(better, R, Rmax)
            zmax = np.where(better, z, zmax)
            okmax = np.where(better, ver, okmax)
        Rs[i] = Rmax
        better = Rmax > best_R
        best_R = np.where(better, Rmax, best_R)
        best_z = np.where(better, zmax, best_z)
        best_s = np.where(better, i, best_s)
        best_ok = np.where(better, okmax, best_ok)
    # sub-scale refinement of sigma_sel (as Line Width)
    ls = np.log(LW.SIGMAS)
    kk = np.clip(best_s, 1, nS - 2)
    ii = np.indices(best_s.shape)
    r0, r1, r2 = Rs[kk - 1, ii[0], ii[1]], Rs[kk, ii[0], ii[1]], Rs[kk + 1, ii[0], ii[1]]
    den = r0 - 2 * r1 + r2
    off = np.clip(np.where(np.abs(den) > 1e-12, 0.5 * (r0 - r2) / den, 0.0), -0.5, 0.5)
    lsel = ls[kk] + off * (ls[kk + 1] - ls[kk - 1]) / 2
    lsel = np.where((best_s == 0) | (best_s == nS - 1), ls[best_s], lsel)
    line = LW.ridge_pixels(best_z, best_R, Z_MIN)
    return np.exp(lsel), best_z, line & best_ok, line


def reading(mosaic, noise_var, g1, g2):
    sig, z, ver, line = verified_map(mosaic, noise_var, g1, g2)
    out = dict(n_line=int(line.sum()), n_ver=int(ver.sum()), q10=math.nan, q10_all=math.nan, q25=math.nan)
    if ver.sum() >= 20:
        v = sig[ver]
        out.update(q10=float(np.quantile(v, 0.10)), q25=float(np.quantile(v, 0.25)))
    if line.sum() >= 20:
        out['q10_all'] = float(np.quantile(sig[line], 0.10))
    return out


# ------------------------------------------------------------------------------------------------ synthetic checks
def render(kind, s_blur, contrast, a, b, m=1200.0, n=160, seed=1):
    """full-res scene (DN): 'lines' = 5 thin dark lines of sd 0.5 px, 'edges' = random step edges; blurred by a Gaussian of sd
    s_blur (sensor px), pixel box, then Poisson-Gaussian noise var = a level + b on every photosite (independent)"""
    rng = np.random.default_rng(seed)
    sup = 4
    N = n * sup
    yy, xx = (np.mgrid[0:N, 0:N] + 0.5) / sup
    img = np.full((N, N), m)
    s_tot = math.hypot(0.5 if kind == 'lines' else 0.0, s_blur) + 1e-3
    for _ in range(5):
        th = rng.uniform(0, math.pi)
        c = rng.uniform(0.3 * n, 0.7 * n, 2)
        d = (xx - c[0]) * math.sin(th) - (yy - c[1]) * math.cos(th)
        if kind == 'lines':
            area = contrast * m * 0.5 * math.sqrt(2 * math.pi)
            img -= area * np.exp(-0.5 * (d / s_tot) ** 2) / (math.sqrt(2 * math.pi) * s_tot)
        else:  # blurred step (erf profile)
            from math import erf

            e = np.vectorize(erf)(d / (math.sqrt(2) * s_tot))
            img += 0.5 * contrast * m * e
    img = img.reshape(n, sup, n, sup).mean(axis=(1, 3))
    var = a * np.maximum(img, 0) + b
    return img + rng.standard_normal(img.shape) * np.sqrt(var), var


def main():
    g1, g2 = (0, 1), (1, 0)
    print(
        'case                                   n_line  n_ver  q10_all  q10_verified  (expected line sd incl. pixel box)'
    )
    cases = [
        ('lines s0.5 blur0   c0.2 ISO5000', 'lines', 0.0, 0.2, 13.2, 1432.0),
        ('lines s0.5 blur0.8 c0.2 ISO5000', 'lines', 0.8, 0.2, 13.2, 1432.0),
        ('lines s0.5 blur0   c0.2 ISO25600', 'lines', 0.0, 0.2, 66.0, 30000.0),
        ('edges blur 3.0 (D12) c0.3 ISO25600', 'edges', 3.0, 0.3, 66.0, 30000.0),
        ('edges blur 1.5 (D6)  c0.3 ISO12800', 'edges', 1.5, 0.3, 33.0, 8000.0),
        ('noise only ISO25600', 'lines', 0.0, 0.0, 66.0, 30000.0),
    ]
    for name, kind, sb, c, a, b in cases:
        img, var = render(kind, sb, c, a, b)
        r = reading(img, var, g1, g2)
        exp = math.sqrt(0.5**2 + sb**2 + 1 / 12) if kind == 'lines' else float('nan')
        print(
            f'{name:38s} {r["n_line"]:6d} {r["n_ver"]:6d}   {r["q10_all"]:.2f}      {r["q10"]:.2f}        ({exp:.2f})'
        )


if __name__ == '__main__':
    main()
