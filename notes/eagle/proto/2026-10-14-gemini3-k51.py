# PROTOTYPE, not runtime code. eagle 2026-10-14, Gemini round-3 check. Paths are placeholders: set them for your machine.
# 51200 filter checks: ACF and PSD of Gemini's 3x3 and 5x5 kernels; the measured D1 ACF ring; octave noise ratios on
# defocused scene-2 zones (PHYSICAL ladder labels) to size a Band Ladder octave-0 correction.
import numpy as np, pandas as pd, sys

sys.path.insert(0, '<repo>/analysis-scripts/bandladder')
import bl_lib as B


def stats(h, n=256):
    H = np.zeros((n, n))
    r = h.shape[0] // 2
    for i in range(h.shape[0]):
        for j in range(h.shape[1]):
            H[(i - r) % n, (j - r) % n] = h[i, j]
    F = np.abs(np.fft.fft2(H)) ** 2
    ac = np.fft.ifft2(F).real
    ac /= ac[0, 0]
    f = np.fft.fftfreq(n)
    R = np.hypot(f[:, None], f[None, :])
    return ac[0, 1], ac[1, 1], ac[0, 2], F[(R > 0.35) & (R < 0.5)].mean() / F[(R > 0.08) & (R < 0.2)].mean()


c, d = 0.0126, 0.0056
k3 = np.array([[d, c, d], [c, 1 - 4 * c - 4 * d, c], [d, c, d]])
k5 = np.array(
    [
        [0, 0.002, 0.003, 0.002, 0],
        [0.002, 0.006, 0.013, 0.006, 0.002],
        [0.003, 0.013, 0.908, 0.013, 0.003],
        [0.002, 0.006, 0.013, 0.006, 0.002],
        [0, 0.002, 0.003, 0.002, 0],
    ]
)
print('k5 sum %.3f' % k5.sum())
for nm, k in (('3x3', k3), ('5x5', k5 / k5.sum())):
    print(nm, 'lag1 %.4f diag %.4f lag2 %.4f psd %.3f' % stats(k))
A = np.load('D1_noise_spectra/acf2d_G1_iso51200_RAW.npy')
c0 = 8
print(
    'D1 51200 RAW acf: lag1 x %.4f y %.4f diag %.4f lag2 x %.4f y %.4f (2,1) %.4f (2,2) %.4f'
    % (
        A[c0, c0 + 1],
        A[c0 + 1, c0],
        A[c0 + 1, c0 + 1],
        A[c0, c0 + 2],
        A[c0 + 2, c0],
        A[c0 + 2, c0 + 1],
        A[c0 + 2, c0 + 2],
    )
)
# expected ring from the sigma-6 detrend on white noise
n = 384
w = np.random.default_rng(0).standard_normal((n, n))


def gb(x, s):
    f0 = np.fft.fftfreq(x.shape[0])[:, None]
    f1 = np.fft.fftfreq(x.shape[1])[None, :]
    return np.fft.ifft2(np.fft.fft2(x) * np.exp(-2 * np.pi**2 * s**2 * (f0**2 + f1**2))).real


r = w - gb(w, 6)
r = r - r.mean()
F = np.abs(np.fft.fft2(r)) ** 2
ac = np.fft.ifft2(F).real
ac /= ac[0, 0]
print('white + detrend: lag1 %.4f lag2 %.4f (2,2) %.4f' % (ac[0, 1], ac[0, 2], ac[2, 2]))
# octave noise ratios
fr = pd.read_csv('D5_green_planes_scene2/frames.csv')
fr = fr[fr.c_px_signed.abs() > 60]
for (iso, q), g in fr.groupby(['iso', 'Quality']):
    R0 = []
    R1 = []
    for st in g.stem:
        z = np.load('D5_green_planes_scene2/%s.npz' % st)
        g1 = z['g1'].astype(float) - float(z['black'])
        g2 = z['g2'].astype(float) - float(z['black'])
        s = B._s_plane(g1, g2, z['delta'])
        lv = B._levels(s)
        cut = slice(64, 352)
        E = [np.mean((lv[k][cut, cut] - lv[k + 1][cut, cut]) ** 2) for k in range(3)]
        R0.append((E[0] / B.GAIN[0]) / (E[1] / B.GAIN[1]))
        R1.append((E[0] / B.GAIN[0]) / (E[2] / B.GAIN[2]))
    print(iso, q, 'n', len(R0), 'oct0/oct1 noise-per-gain %.3f  oct0/oct2 %.3f' % (np.median(R0), np.median(R1)))
