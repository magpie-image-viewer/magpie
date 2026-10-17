# PROTOTYPE, not runtime code. eagle 2026-10-17, note notes/eagle/2026-10-17-noedge-sky-box.md section 8.
"""Scene-normalised spectral blur: fit the G x RB cross spectrum of a RAW window, bin by bin (field/rawfeat.py EDGES, cycles
per sensor px), with  P(f) = A f^-beta exp(-4 pi^2 s^2 f^2)  (beta the scene's spectral slope, s the total Gaussian blur
sigma in sensor px: lens + defocus + OLPF + pixel aperture). lum_r2post reads only the ratio of two bands, so a scene with a
steeper spectrum (outline-dominated: a silhouette on sky, beta near 3) reads as blur; fitting beta takes that out.

Units: f cycles per sensor px; s sensor px; P in DN^2 per cell (cross power). Weighted least squares on log P over the bins
whose cross power is detected (z >= Z_MIN); grid search over (beta, s), A in closed form.
Run: python 2026-10-17-spectral-slope-blur.py              synthetic check
     python 2026-10-17-spectral-slope-blur.py REAL <card> <replay dir> names...
"""

import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from field import rawfeat  # noqa: E402

KAPPA = 1.94  # Hann cell correlation of a band sum (note section 3.2)
Z_MIN = 3.0
BETAS = np.linspace(1.0, 4.0, 61)
SIGMAS = np.linspace(0.3, 6.0, 115)


def bin_spectrum(win, ph, black, obv, a, origin=(0, 0)):
    """per radial bin: mean cross power per cell (DN^2), its noise sd (Hann-corrected), bin centre f"""
    img = np.asarray(win, np.float64)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    img = img[:H, :W]
    offs = rawfeat.plane_offsets(ph, origin)
    w = np.outer(np.hanning(H), np.hanning(W))
    g = np.zeros((H, W))
    rb = np.zeros((H, W))
    noise = []
    for k, (r, c) in enumerate(offs):
        p = img[r::2, c::2] - black[k]
        m = p.mean()
        (g if k in (1, 2) else rb)[r::2, c::2] = p - m
        noise.append((a * max(m, 0) + obv[k]) * (w**2).sum() / 4)
    Fg, Frb = np.fft.rfft2(g * w), np.fft.rfft2(rb * w)
    idx, wt, sel = rawfeat._bins(H, W)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[sel]
    nb = len(rawfeat.EDGES) - 1
    S = np.bincount(idx, weights=cross * wt, minlength=nb)
    n = np.bincount(idx, weights=wt, minlength=nb)
    vpb = (noise[1] + noise[2]) * (noise[0] + noise[3])
    sd = KAPPA * np.sqrt(vpb * n)  # sd of the bin sum
    fc = 0.5 * (np.asarray(rawfeat.EDGES[:-1]) + np.asarray(rawfeat.EDGES[1:]))
    return S / np.maximum(n, 1), sd / np.maximum(n, 1), fc, S / sd


def fit(P, sdP, fc, z, fmin=0.025):
    """grid fit of (beta, s); returns dict(beta, s, rms, nbins) or None with fewer than 4 detected bins"""
    ok = (z >= Z_MIN) & (fc >= fmin)
    if ok.sum() < 4:
        return None
    y = np.log(P[ok])
    wts = (P[ok] / sdP[ok]) ** 2  # var(log P) ~ (sd / P)^2
    f = fc[ok]
    best = None
    for b in BETAS:
        for s in SIGMAS:
            m = -b * np.log(f) - 4 * np.pi**2 * s**2 * f**2
            lnA = np.sum(wts * (y - m)) / wts.sum()
            r = np.sum(wts * (y - m - lnA) ** 2) / wts.sum()
            if best is None or r < best[0]:
                best = (r, b, s)
    return dict(beta=best[1], s=best[2], rms=float(np.sqrt(best[0])), nbins=int(ok.sum()))


def synthetic():
    rng = np.random.default_rng(3)
    ph = np.array([[0, 1], [1, 2]], np.int8)
    a, b, black, N = 3.0, 250.0, 2048.0, 1024
    fy, fx = np.meshgrid(np.fft.fftfreq(N), np.fft.fftfreq(N), indexing='ij')
    fr = np.maximum(np.hypot(fx, fy), 1.0 / N)
    print('synthetic (1024 px, a 3, b 250): true beta, s -> fitted beta, s; r2 of rawfeat for comparison')
    for beta in (2.0, 3.0):
        for s in (0.8, 1.3, 2.0, 3.0):
            amp = fr ** (-beta / 2) * np.exp(-2 * np.pi**2 * s**2 * fr**2)
            sc = np.real(np.fft.ifft2(np.fft.fft2(rng.normal(0, 1, (N, N))) * amp))
            sc = 600 + 120 * sc / sc.std()
            img = black + sc + rng.normal(0, 1, (N, N)) * np.sqrt(a * np.maximum(sc, 0) + b)
            P, sdP, fc, z = bin_spectrum(img, ph, [black] * 4, [b] * 4, a)
            f = fit(P, sdP, fc, z)
            lf = rawfeat.lum_features(img, ph, black, [b] * 4, a)
            fit_s = f'beta {f["beta"]:.2f} s {f["s"]:.2f} (bins {f["nbins"]})' if f else 'too few detected bins'
            print(f'  beta {beta:.1f} s {s:.1f} -> {fit_s}   lum r2 {lf["r2"]:+.2f}')


def real(card, replay, names):
    import rawpy

    for name in names:
        st = lambda k: json.load(open(f'{replay}/{name}/stages/{k}'))  # noqa: E731
        s1, s2 = st('01-raw-decode.json')['outputs'], st('02-dark-strip-noise.json')
        o = s2['outputs']
        if o['frame_noise_a'] is None:
            print(name, 'no own a')
            continue
        wx0, wy0, wx1, wy1 = s2['inputs']['window_sensor_px']
        with rawpy.imread(f'{card}/{name}.CR3') as r:
            win = r.raw_image[wy0:wy1, wx0:wx1].astype(np.float64)
        P, sdP, fc, z = bin_spectrum(
            win,
            np.array(s1['bayer_phase'], np.int8),
            o['black_measured'],
            o['read_noise_variance_R_G1_G2_B'],
            o['frame_noise_a'],
            (wx0, wy0),
        )
        f = fit(P, sdP, fc, z)
        zs = ' '.join(f'{v:.0f}' for v in z)
        print(name, 'z per bin', zs, '|', f if f else 'too few bins')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'REAL':
        real(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        synthetic()
