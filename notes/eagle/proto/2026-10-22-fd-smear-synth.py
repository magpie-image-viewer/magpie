#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-22). Synthetic check of the focusdb motion-smear and detail readings.
"""A 1/f^alpha scene with a strongly anisotropic part (horizontal stripes, like grass or a branch), sampled at sensor
resolution, blurred by a defocus disc of diameter D (sensor px) or by a linear smear of length L at angle u, sampled into
G1 / G2 planes (RGGB: G1 at (2i, 2j+1), G2 at (2i+1, 2j)), Poisson-Gaussian noise. A burst = several defocus frames and
one or two smear frames. The focusdb readings (fdlib.cross_readings) and the burst verdict (s2_static.burst_verdict)
must flag the smear frames and not the defocus ones, whatever the scene's anisotropy.

Run: .venv/bin/python -I notes/eagle/proto/2026-10-22-fd-smear-synth.py
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..', 'analysis-scripts', 'focusdb'))
import fdlib as L
import s2_static as S2

N = 480


def scene(rng, alpha=2.0, stripes=0.6):
    f = np.hypot(np.fft.fftfreq(N)[:, None], np.fft.fftfreq(N)[None, :])
    f[0, 0] = 1
    ph = np.exp(2j * np.pi * rng.random((N, N)))
    s = np.real(np.fft.ifft2(ph / f ** (alpha / 2)))
    s = (s - s.mean()) / s.std()
    y = np.arange(N)[:, None] * np.ones((1, N))
    s += stripes * np.sin(2 * np.pi * y / 7.0) + stripes * 0.5 * np.sin(2 * np.pi * y / 3.3)  # anisotropic content
    return s


def otf_disc(D):
    fy, fx = np.fft.fftfreq(N)[:, None], np.fft.fftfreq(N)[None, :]
    r = np.hypot(fy, fx) * np.pi * max(D, 1e-6)
    j1 = np.where(r > 1e-9, _j1(r) * 2 / np.maximum(r, 1e-9), 1.0)
    return j1


def _j1(x):
    # Bessel J1 by its integral form (numpy only)
    t = np.linspace(0, np.pi, 200)
    return (
        np.trapezoid(np.cos(t[None, :] - x.ravel()[:, None] * np.sin(t[None, :])), t, axis=1).reshape(x.shape) / np.pi
    )


def otf_line(Lpx, u_deg):
    fy, fx = np.fft.fftfreq(N)[:, None], np.fft.fftfreq(N)[None, :]
    u = np.radians(u_deg)
    proj = fx * np.cos(u) + fy * np.sin(u)
    return np.sinc(Lpx * proj)


def frame(s, otf, rng, level=2000.0, contrast=0.25, a=2.6, b=150.0):
    img = np.real(np.fft.ifft2(np.fft.fft2(s) * otf))
    img = level * (1 + contrast * img / 3)
    m = np.clip(img, 1, None)
    noisy = rng.poisson(m / a) * a + rng.normal(0, np.sqrt(b), m.shape)
    g1 = noisy[0::2, 1::2]
    g2 = noisy[1::2, 0::2]
    return L.cross_readings(g1, g2, (0.5, -0.5)), noisy[0::2, 1::2]


def run(seed, iso_a, iso_b, smear_L, smear_u):
    rng = np.random.default_rng(seed)
    s = scene(rng)
    frames, truth = [], []
    for D in (2, 4, 8, 14, 22, 6):
        r, g1 = frame(s, otf_disc(D), rng, a=iso_a, b=iso_b)
        r.update(ok=1, file=f'D{D}', blocks=L.coarse_blocks(g1).tolist(), gd_z=r['det'] / np.sqrt(r['det_v']))
        frames.append(r)
        truth.append(0)
    r, g1 = frame(s, otf_disc(3) * otf_line(smear_L, smear_u), rng, a=iso_a, b=iso_b)
    r.update(
        ok=1, file=f'L{smear_L}@{smear_u}', blocks=L.coarse_blocks(g1).tolist(), gd_z=r['det'] / np.sqrt(r['det_v'])
    )
    frames.append(r)
    truth.append(1)
    v, rows = S2.burst_verdict(dict(frames=frames, ref=0))
    return v, rows, truth


if __name__ == '__main__':
    for iso, (a, b) in (('ISO 400', (1.0, 100.0)), ('ISO 3200', (8.4, 600.0)), ('ISO 12800', (33.0, 7800.0))):
        for Ls, u in ((8, 30), (12, 90), (16, 135), (24, 45), (32, 0)):
            hits, fa, cf = 0, 0, 0
            amps = []
            for seed in range(4):
                v, rows, truth = run(seed, a, b, Ls, u)
                for r, t in zip(rows, truth):
                    if t:
                        hits += r['smear']
                        amps.append(r['smear_amp'])
                    else:
                        fa += r['smear']
                        cf += r['content']
            print(f'{iso:9s} L {Ls:2d} px at {u:3d} deg: smear found {hits}/4, false on defocus frames {fa}/24 (content flags {cf}), '
                  f'amp median {np.median(amps):.2f} log2')  # fmt: skip
