"""PROTOTYPE, not runtime code.

Why a per-Bayer-plane noise reduction followed by a full-resolution demosaic draws a 2-px crosshatch (the Library View
"blocky / moire" look at ISO >= 12800, 2026-10-25).

Model: a flat grey scene, white-balanced mosaic m = s + n, n independent per sensor px (Gaussian, sd sigma, DN). Each of
the four Bayer planes (R, G1, G2, B; half-res) is low-passed on its own (a stand-in for the L0 Wiener shrink / the pruned
decode: both remove the plane's finest wavelet level where noise dominates). Then a Malvar-He-Cutler demosaic and the
luma weights. The residual noise of each plane is now low-frequency but still independent between planes; the demosaic
puts plane differences (R - G, B - G, G1 - G2) onto the Bayer carriers (0.5, 0), (0, 0.5), (0.5, 0.5) cyc/px: a copy of
the low-frequency noise at the Nyquist rows / columns, i.e. a 2-px crosshatch whose strength wanders in blotches.
Control: the same low-pass applied to the demosaiced luma (one plane, no carriers) has no peak.

Reading: power within 0.05 cyc/px of the carriers over the power within 0.05 of (0.375, 0) / (0, 0.375) (mid ring).
White noise ~1 by construction; a peak >> 1 is a visible grid.
Run: .venv/bin/python notes/eagle/proto/2026-10-25-plane-nr-crosshatch.py  (numpy only; ~1 s)
"""

import numpy as np

N = 256  # sensor px per side
SIGMA = 20.0  # noise sd, DN
LEVEL = 1000.0  # flat signal, DN after white balance


def box_lowpass(a, r=2):
    """separable box mean of radius r (plane px), reflect edges: a crude stand-in for 'drop the finest wavelet level'"""
    k = 2 * r + 1
    p = np.pad(a, r, mode='reflect')
    c = np.cumsum(np.cumsum(p, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / k**2


def mhc_luma(m):
    """Malvar-He-Cutler demosaic of an RGGB mosaic m (R at (0,0)) and luma 0.299 R + 0.587 G + 0.114 B (sRGB weights;
    camera matrix omitted: the point is the carrier, not the colour)"""
    p = np.pad(m, 2, mode='reflect')

    def at(dy, dx):
        return p[2 + dy : 2 + dy + m.shape[0], 2 + dx : 2 + dx + m.shape[1]]

    c = at(0, 0)
    n4 = at(-1, 0) + at(1, 0) + at(0, -1) + at(0, 1)
    f4 = at(-2, 0) + at(2, 0) + at(0, -2) + at(0, 2)
    d4 = at(-1, -1) + at(-1, 1) + at(1, -1) + at(1, 1)
    g_at_rb = (4 * c + 2 * n4 - f4) / 8
    rowe = (5 * c + 4 * (at(0, -1) + at(0, 1)) - (at(0, -2) + at(0, 2) + d4) + 0.5 * (at(-2, 0) + at(2, 0))) / 8
    cole = (5 * c + 4 * (at(-1, 0) + at(1, 0)) - (at(-2, 0) + at(2, 0) + d4) + 0.5 * (at(0, -2) + at(0, 2))) / 8
    c_at_c = (6 * c + 2 * d4 - 1.5 * f4) / 8
    y, x = np.mgrid[: m.shape[0], : m.shape[1]]
    isR, isB = (y % 2 == 0) & (x % 2 == 0), (y % 2 == 1) & (x % 2 == 1)
    isG1, isG2 = (y % 2 == 0) & (x % 2 == 1), (y % 2 == 1) & (x % 2 == 0)
    R = np.where(isR, c, np.where(isB, c_at_c, np.where(isG1, rowe, cole)))
    B = np.where(isB, c, np.where(isR, c_at_c, np.where(isG2, rowe, cole)))
    G = np.where(isG1 | isG2, c, g_at_rb)
    return 0.299 * R + 0.587 * G + 0.114 * B


def carrier_ratio(img):
    a = img - img.mean()
    h, w = a.shape
    P = np.abs(np.fft.fft2(a * np.outer(np.hanning(h), np.hanning(w)))) ** 2
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    pw = lambda cx, cy: P[np.hypot(np.abs(fx) - cx, np.abs(fy) - cy) <= 0.05].mean()
    mid = np.mean([pw(0.375, 0), pw(0, 0.375)])
    return pw(0.5, 0) / mid, pw(0, 0.5) / mid, pw(0.5, 0.5) / mid


def main():
    rng = np.random.default_rng(1)
    m = LEVEL + SIGMA * rng.standard_normal((N, N))
    # per-plane low-pass (each Bayer plane on its own grid)
    mp = m.copy()
    for py in (0, 1):
        for px in (0, 1):
            mp[py::2, px::2] = box_lowpass(m[py::2, px::2])
    y_raw = mhc_luma(m)
    y_plane = mhc_luma(mp)
    y_luma = box_lowpass(mhc_luma(m), r=2)  # control: same strength of smoothing, applied after the demosaic
    for name, y in (('raw (no NR)', y_raw), ('per-plane NR then demosaic', y_plane), ('demosaic then luma NR', y_luma)):
        rx, ry, rc = carrier_ratio(y)
        print(f'{name:28s} carrier/mid  (0.5,0) {rx:7.2f}  (0,0.5) {ry:7.2f}  (0.5,0.5) {rc:7.2f}')


if __name__ == '__main__':
    main()
