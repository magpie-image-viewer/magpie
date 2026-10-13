# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only.
"""Comparison crops for pairwise rating: noise equalisation, then one noise-model-driven Wiener shrink, and a check that
the blur ranking survives.

Pipeline for a pair (A, B) of crops (DN above black, linear, before any tone curve)
  1  relative noise of each crop at its own mean level m: r = sqrt(a m + b) / m (Frame Noise a, Dark Strip b).
  2  equalise: scale both crops to the same mean (gain m_B / m_A on A: noise scales with it), then add white Gaussian
     noise to the cleaner crop until its relative noise equals the noisier one's: var_add = (r_hi^2 - r_lo^2) m^2,
     per pixel with the signal dependence var_add(x) = var_hi(x) - var_lo(x). After this both crops carry the same
     noise statistics, so step 3 treats them identically and ISO cannot leak into the judgement.
  3  denoise both with the SAME shrink: undecimated B3-spline wavelet (a trous), levels 1..J, local Wiener gain per
     coefficient  d' = d max(0, 1 - k v_j(x) / E_loc(x)),  v_j = g_j (a_eq m(x) + b_eq), g_j the level's white-noise
     gain, m(x) the coarsest approximation, E_loc the 5 x 5 mean of d^2. (The same rule as the RAW Box shrink, extended
     to three levels.)
  4  the display (tone curve, 100 %) is applied after; it is the same for both crops.

Self test: dead leaves and band-limited fine texture through the physical PSF (pixel box, OLPF 4-spot, lens + Airy
Gaussian 0.45 px, defocus disc D), R5 Mark II noise. A proxy observer picks the crop with the larger detail energy
(levels 1 + 2 of the wavelet, measured on the displayed crop) as 'sharper'. Reported: proxy accuracy for D pairs
(0 vs 1.5, 1.5 vs 3, 3 vs 6) at each ISO, raw (equalised, no denoise) and denoised; the residual noise; the share of
the level-1 signal the shrink keeps on a noise-free D 0 crop. Single plane at sensor resolution (a stand-in for the
luma of the full decode; demosaic-correlated noise is not modelled)."""

import importlib.util
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('sr', os.path.join(HERE, '2026-10-12-sharpest-region.py'))
SR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SR)

B3 = np.array([1, 4, 6, 4, 1], float) / 16.0


def smooth_atrous(x, level):
    """B3-spline smoothing with holes 2^level (separable, reflect padding)"""
    step = 2**level
    r = 2 * step
    out = x
    for axis in (0, 1):
        p = np.pad(out, [(r, r) if ax == axis else (0, 0) for ax in (0, 1)], mode='reflect')
        acc = np.zeros_like(out)
        for t, w in zip(range(-2, 3), B3):
            sl = [slice(None), slice(None)]
            sl[axis] = slice(r + t * step, r + t * step + out.shape[axis])
            acc += w * p[tuple(sl)]
        out = acc
    return out


def atrous(x, J):
    """detail planes d_1..d_J and the coarse approximation c_J (x = sum d + c)"""
    d, c = [], x
    for j in range(J):
        c2 = smooth_atrous(c, j)
        d.append(c - c2)
        c = c2
    return d, c


_GAINS = {}


def level_gains(J):
    """white-noise variance gain g_j of each detail level (numerically, unit white noise)"""
    if J not in _GAINS:
        z = np.random.default_rng(0).standard_normal((512, 512))
        d, _ = atrous(z, J)
        _GAINS[J] = [float(np.var(v[16:-16, 16:-16])) for v in d]
    return _GAINS[J]


def box_mean(x, r):
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.cumsum(np.cumsum(p, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def wiener_shrink(x, a, b, J=3, k=1.0, r=2):
    """noise-model-driven local Wiener shrink in the a trous domain. x: DN above black; noise var = a m + b"""
    d, c = atrous(x, J)
    m = np.maximum(c, 0.0)
    g = level_gains(J)
    out = c.copy()
    for j in range(J):
        v = g[j] * (a * m + b)
        E = box_mean(d[j] ** 2, r)
        out += d[j] * np.maximum(0.0, 1.0 - k * v / np.maximum(E, 1e-12))
    return out


def equalise(xa, na, xb, nb, rng):
    """xa, xb: crops (DN); na, nb: (a, b) noise models. Scales A to B's mean, adds noise to the cleaner crop so both
    have the noisier one's relative noise. -> (xa', xb', (a_eq, b_eq)) in B's DN scale"""
    ga = xb.mean() / xa.mean()
    xa = xa * ga
    aA, bA = na[0] * ga, na[1] * ga * ga  # var(g x) = g^2 (a m / g ... ) -> a g (signal-dependent part), b g^2
    aB, bB = nb
    m = xb.mean()
    if aA * m + bA >= aB * m + bB:  # A is noisier: add to B
        mb = np.maximum(xb, 0)
        xb = xb + np.sqrt(np.maximum((aA - aB) * mb + (bA - bB), 0)) * rng.standard_normal(xb.shape)
        return xa, xb, (aA, bA)
    ma = np.maximum(xa, 0)
    xa = xa + np.sqrt(np.maximum((aB - aA) * ma + (bB - bA), 0)) * rng.standard_normal(xa.shape)
    return xa, xb, (aB, bB)


def render_mono(S, D, a, b, rng, os_=4):
    nf = S.shape[0]
    img = np.real(np.fft.ifft2(np.fft.fft2(S) * SR.psf_otf(nf, os_, D, 0.45, 1.0)))
    n = nf // os_
    x = img.reshape(n, os_, n, os_).mean(axis=(1, 3))
    clean = x.copy()
    return x + np.sqrt(a * np.maximum(x, 0) + b) * rng.standard_normal(x.shape), clean


def detail_energy(x):
    d, _ = atrous(x, 2)
    return float(np.mean(d[0][8:-8, 8:-8] ** 2) + np.mean(d[1][8:-8, 8:-8] ** 2))


def scene(kind, rng, nf):
    if kind == 'deadleaves':
        return SR.dead_leaves(nf, rng, 200, 1400, 3.2, nf / 6, 4000)
    yy, xx = np.mgrid[0:nf, 0:nf] / 4.0
    ph = rng.random(2) * 6.28
    return (
        800
        + 250
        * np.sin(2 * math.pi * (xx * np.cos(0.5) + yy * np.sin(0.5)) / 3.6 + ph[0])
        * (0.6 + 0.4 * np.sin(2 * math.pi * yy / 41))
        + 150 * np.sin(2 * math.pi * (xx * np.cos(2.0) + yy * np.sin(2.0)) / 5.0 + ph[1])
    )


def self_test(n_seeds=12, J=3, k=1.0):
    print(f'Pair crops: equalise + a trous Wiener shrink (J {J}, k {k}); proxy observer = larger level 1+2 energy')
    pairs = ((0.0, 1.5), (1.5, 3.0), (3.0, 6.0))
    for kind in ('deadleaves', 'fine-texture'):
        for iso in (400, 3200, 12800):
            a, b = SR.r5m2_noise(iso)
            acc_raw = {p: 0 for p in pairs}
            acc_dn = {p: 0 for p in pairs}
            resid, kept = [], []
            for seed in range(n_seeds):
                rng = np.random.default_rng(1000 + seed)
                S = scene(kind, rng, 256 * 4)
                crops = {}
                for D in (0.0, 1.5, 3.0, 6.0):
                    crops[D] = render_mono(S, D, a, b, rng)
                for p in pairs:
                    xs, _ = crops[p[0]]
                    xb, _ = crops[p[1]]
                    acc_raw[p] += detail_energy(xs) > detail_energy(xb)
                    acc_dn[p] += detail_energy(wiener_shrink(xs, a, b, J, k)) > detail_energy(
                        wiener_shrink(xb, a, b, J, k)
                    )
                x0, c0 = crops[0.0]
                y = wiener_shrink(x0, a, b, J, k)
                d1c, _ = atrous(c0, 1)
                d1y, _ = atrous(y, 1)
                kept.append(
                    float(np.sum(d1y[0] * d1c[0]) / np.sum(d1c[0] ** 2))
                )  # projection of the output on the clean level 1
                resid.append(float(np.std((y - c0)[8:-8, 8:-8]) / np.std((x0 - c0)[8:-8, 8:-8])))
            line = '  '.join(
                f'{p[0]:g} vs {p[1]:g}: raw {acc_raw[p] / n_seeds:.2f} dn {acc_dn[p] / n_seeds:.2f}' for p in pairs
            )
            print(
                f'  {kind:12s} ISO {iso:5d}  {line}  | error sd out/in {np.mean(resid):.2f}, level-1 signal kept {np.mean(kept):.2f}',
                flush=True,
            )
    # cross-ISO bias: same D, ISO 400 vs ISO 12800, with and without equalisation: does the proxy prefer one ISO?
    print('\n  cross-ISO, same D 1.5, ISO 400 crop vs ISO 12800 crop, share where the ISO 400 crop reads sharper')
    for kind in ('deadleaves', 'fine-texture'):
        na, nb = SR.r5m2_noise(400), SR.r5m2_noise(12800)
        res = {'no equalise, own shrink': 0, 'equalise + same shrink': 0}
        for seed in range(n_seeds):
            rng = np.random.default_rng(2000 + seed)
            S = scene(kind, rng, 256 * 4)
            xa, _ = render_mono(S, 1.5, *na, rng)
            S2 = S  # same content, different noise: any preference is ISO bias
            xb, _ = render_mono(S2, 1.5, *nb, rng)
            res['no equalise, own shrink'] += detail_energy(wiener_shrink(xa, *na, J, k)) > detail_energy(
                wiener_shrink(xb, *nb, J, k)
            )
            ea, eb, neq = equalise(xa, na, xb, nb, rng)
            res['equalise + same shrink'] += detail_energy(wiener_shrink(ea, *neq, J, k)) > detail_energy(
                wiener_shrink(eb, *neq, J, k)
            )
        print(
            f'  {kind:12s} ' + ', '.join(f'{k_}: {v / n_seeds:.2f}' for k_, v in res.items()) + ' (0.50 = no ISO bias)'
        )


if __name__ == '__main__':
    import sys

    a = sys.argv[1:]
    self_test(int(a[0]) if a else 12, int(a[1]) if len(a) > 1 else 3, float(a[2]) if len(a) > 2 else 1.0)
