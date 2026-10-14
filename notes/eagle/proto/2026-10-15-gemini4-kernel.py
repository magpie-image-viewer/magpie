# PROTOTYPE, not runtime code. eagle 2026-10-15, Gemini round-4 check. Run from the data package folder.
# Problem 2: Gemini's detrended 3x3 kernel. Compares its stated moments with (a) the analytic detrended ACF of the
# kernel and (b) the D1 (51200 lossless) and D2 (Dark Strip) measurements it quotes.
import numpy as np
import pandas as pd


def detrended_acf(h, n=512, sigma=6.0):
    """Normalised ACF and PSD ratio of white noise filtered by h, then detrended by x - Gauss(x, sigma)."""
    big = np.zeros((n, n))
    r = h.shape[0] // 2
    for i in range(h.shape[0]):
        for j in range(h.shape[1]):
            big[(i - r) % n, (j - r) % n] = h[i, j]
    f0 = np.fft.fftfreq(n)[:, None]
    f1 = np.fft.fftfreq(n)[None, :]
    k2 = np.abs(np.fft.fft2(big)) ** 2
    out = {}
    for name, det in (("true", 1.0), ("detrended", (1 - np.exp(-2 * np.pi**2 * sigma**2 * (f0**2 + f1**2))) ** 2)):
        spec = k2 * det
        ac = np.fft.ifft2(spec).real
        ac /= ac[0, 0]
        rad = np.hypot(f0, f1)
        psd = spec[(rad > 0.35) & (rad < 0.5)].mean() / spec[(rad > 0.08) & (rad < 0.2)].mean()
        # ac[dy, dx]: dy along the row index (vertical), dx along the column index (horizontal)
        out[name] = dict(x1=ac[0, 1], y1=ac[1, 0], d1=ac[1, 1], x2=ac[0, 2], d2=ac[2, 2], psd=psd)
    return out


cx, cy, d = 0.01519, 0.01459, 0.00899
h = np.array([[d, cy, d], [cx, 1 - 2 * cx - 2 * cy - 4 * d, cx], [d, cy, d]])
print("kernel sum %.6f c0 %.5f" % (h.sum(), h[1, 1]))
for k, v in detrended_acf(h).items():
    print(k, " ".join("%s %.4f" % kv for kv in v.items()))
print("white noise:", " ".join("%s %.4f" % kv for kv in detrended_acf(np.ones((1, 1)))["detrended"].items()))

A = np.load("D1_noise_spectra/acf2d_G1_iso51200_RAW.npy")
c = 8
print(
    "D1 51200 RAW: [0,+1] %.4f [+1,0] %.4f diag %.4f [0,+2] %.4f [+2,0] %.4f (2,2) %.4f"
    % (A[c, c + 1], A[c + 1, c], A[c + 1, c + 1], A[c, c + 2], A[c + 2, c], A[c + 2, c + 2])
)
fr = pd.read_csv("D1_noise_spectra/noise_corr_per_frame.csv")
print(fr[(fr.iso == 51200) & (fr.qual == "RAW")][["x1", "y1", "d1", "x2", "y2", "psd"]].median().round(4).to_dict())
print(fr.groupby(["iso", "qual"])[["x1", "y1", "d1", "psd"]].median().round(4))
ds = pd.read_csv("D2_dark_strip/dark_strip_stats.csv")
print(ds.to_string())
