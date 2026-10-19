#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Reference reading and test vectors of the G1 x G2 cutoff (cut_i).
"""The definitive reading of notes/eagle/2026-10-20-cutoff-integration-review.md section 2, as one numpy function, and
three synthetic test vectors for a C++ port.

cut_i_reading(g1, g2, d12) -> dict(f_cut_i, f_run, k, z, S, V, n)
  g1, g2   green planes (DN above black, same shape, at least 32 x 32), d12 = (dy, dx) of G2 against G1 in plane px
  f_cut_i  cycles per SENSOR px (green Nyquist 0.25); the shipped reading is x = log2(f_cut_i), higher = sharper
  Built on the cutoff-lib functions (tukey 0.25, plane detrend, half plane fx > 0 without fy = 0, 40 bins to 0.25,
  z = sum Re X / sqrt(sum Im^2 X) >= 3 from bin 2) and the linear z = 3 crossing of cgd-eval.cut_interp.

`--dump DIR` writes each vector's g1, g2 (float64 little-endian, row-major) and expected.json, the inputs a C++ test reads.
Run: taskset -c 12-15 .venv/bin/python -I notes/eagle/proto/2026-10-20-cutoff-spec-ref.py
"""

import importlib.util
import json
import os
import sys

import numpy as np

NB, FMAX, ZMIN, K0, TAPER = 40, 0.25, 3.0, 2, 0.25


def _tukey(n, alpha=TAPER):
    x = np.linspace(0, 1, n)
    t = np.ones(n)
    lo, hi = x < alpha / 2, x > 1 - alpha / 2
    t[lo] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[lo] - alpha / 2)))
    t[hi] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[hi] - 1 + alpha / 2)))
    return t


def _detrend(g):
    """subtract the least-squares plane a + b y + c x (DN)"""
    h, w = g.shape
    yy, xx = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), yy.ravel(), xx.ravel()])
    coef = np.linalg.lstsq(A, g.ravel().astype(float), rcond=None)[0]
    return g - (A @ coef).reshape(h, w)


def cut_i_reading(g1, g2, d12):
    h, w = g1.shape
    win = np.outer(_tukey(h), _tukey(w))
    F1 = np.fft.fft2(_detrend(g1) * win)
    F2 = np.fft.fft2(_detrend(g2) * win)
    fy = np.fft.fftfreq(h)[:, None] * np.ones((1, w))  # cycles per plane px
    fx = np.fft.fftfreq(w)[None, :] * np.ones((h, 1))
    # phase-corrected cross spectrum: E[X] = |S H|^2, no noise bias (independent noise of G1 and G2)
    X = F1 * np.conj(F2) * np.exp(2j * np.pi * (fy * d12[0] + fx * d12[1]))
    keep = (fx > 0) & (fy != 0)  # half plane; the fy = 0 line (row pattern noise) and fx = 0 line are out
    f = np.hypot(fy[keep], fx[keep]) / 2.0  # cycles per sensor px
    Xk = X[keep]
    m = f <= FMAX
    f, Xk = f[m], Xk[m]
    k = np.minimum((f / FMAX * NB).astype(int), NB - 1)
    S = np.bincount(k, Xk.real, NB)
    V = np.bincount(k, Xk.imag**2, NB)
    n = np.bincount(k, None, NB)
    df = FMAX / NB
    fc = (np.arange(NB) + 0.5) * df
    z = S / np.sqrt(np.maximum(V, 1e-30))
    j = K0
    while j < NB and z[j] >= ZMIN:
        j += 1
    if j == K0:  # even bin 2 fails: half its centre (cycles per sensor px)
        f_run = f_i = fc[K0] / 2
    elif j == NB:  # the run reaches the green Nyquist: pinned
        f_run, f_i = fc[NB - 1], FMAX
    else:
        f_run = fc[j - 1]
        t = (z[j - 1] - ZMIN) / max(z[j - 1] - z[j], 1e-12)
        f_i = fc[j - 1] + t * df
    return dict(f_cut_i=float(f_i), f_run=float(f_run), k=j, z=z, S=S, V=V, n=n)


def _lib():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '2026-10-20-cutoff-lib.py')
    spec = importlib.util.spec_from_file_location('cutoff_lib', p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def vector(L, name, iso, d, scene_seed=3, noise_seed=7, dump=None):
    """a synthetic frame: scene (alpha 2, 3 edges, 480 sensor px, mean 2000 DN), floor f/5.6 on 4.39 um with sigma0 0.6,
    disc d sensor px, Poisson-Gaussian noise var = a m + b of the R5 Mark II line at `iso` (test assumption)"""
    a, b = L.r5m2_noise(iso)
    img = L.blur_full(L.synth_scene(n=480, seed=scene_seed), d)
    g1, g2, d12 = L.sample_greens(img, a, b, seed=noise_seed)
    r = cut_i_reading(g1, g2, d12)
    ref = L.cutoff_run(L.radial(L.cross_spectrum(g1, g2, d12)))
    assert abs(ref - r['f_run']) < 1e-12, 'f_run differs from cutoff-lib'
    print(
        f'{name:28s} ISO {iso:5d} d {d:4.1f}  f_run {r["f_run"]:.5f}  cut_i {r["f_cut_i"]:.5f}  bins passing {r["k"] - K0}'
    )
    if dump:
        os.makedirs(dump, exist_ok=True)
        tag = name.split()[0]
        g1.astype('<f8').tofile(os.path.join(dump, tag + '_g1.bin'))
        g2.astype('<f8').tofile(os.path.join(dump, tag + '_g2.bin'))
        meta = dict(shape=list(g1.shape), d12=list(d12), f_cut_i=r['f_cut_i'], f_run=r['f_run'], k=int(r['k']))
        json.dump(meta, open(os.path.join(dump, tag + '_expected.json'), 'w'))
    return r


if __name__ == '__main__':
    L = _lib()
    dump = sys.argv[sys.argv.index('--dump') + 1] if '--dump' in sys.argv else None
    # vector 1: pinned, a sharp frame at low ISO (the run reaches bin 40)
    v1 = vector(L, 'V1 pinned (disc 0)', 100, 0.0, dump=dump)
    # vector 2: a mid blur, an interior crossing (the interpolation case)
    v2 = vector(L, 'V2 interior (disc 8)', 1600, 8.0, dump=dump)
    v3 = vector(L, 'V3 high ISO (disc 8)', 12800, 8.0, dump=dump)
    # vector 4 (no signal): white noise only -> the fallback fc[2] / 2
    rng = np.random.default_rng(5)
    r = cut_i_reading(rng.standard_normal((240, 240)), rng.standard_normal((240, 240)), (0.5, -0.5))
    print(
        f'V4 noise only (240 plane px)       f_cut_i {r["f_cut_i"]:.7f} (fallback 0.0078125 when bin 2 fails)  k {r["k"]}'
    )
    # window check: interior vector, half the side (120 plane px) and the null sd of z
    a, b = L.r5m2_noise(1600)
    img = L.blur_full(L.synth_scene(n=480, seed=3), 8.0)
    g1, g2, d12 = L.sample_greens(img, a, b, seed=7)
    for s in (240, 160, 120):
        r = cut_i_reading(g1[:s, :s], g2[:s, :s], d12)
        print(f'window {2 * s} sensor px: f_cut_i {r["f_cut_i"]:.5f}')
    # the half-plane null: z of 20 white-noise pairs, bins 2..39
    zs = np.array(
        [
            cut_i_reading(rng.standard_normal((240, 240)), rng.standard_normal((240, 240)), d12)['z'][2:]
            for _ in range(20)
        ]
    )
    print(f'null z sd {zs.std():.3f} mean {zs.mean():+.3f}')
