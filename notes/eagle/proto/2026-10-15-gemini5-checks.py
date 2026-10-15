# PROTOTYPE, not runtime code. eagle 2026-10-15, Gemini round-5 checks (problems 3, 5, 8 and the noise budget).
# Run with cwd = the data package folder (scratch/gemini-data) and argv[1] = the repository root.
# 1. Octave gains of the Band Ladder DoG filters on noise with Gemini's "true" 51200 ACF (lags <= 2) vs white noise.
# 2. R10 = (E1 / E0) / (g1 / g0) on the ladders (PHYSICAL agent-made c), strongly defocused (|c| > 40 px) and mild
#    (10-20 px), per ISO: is the pure-noise R10 near 1.00 and does a 1.05 cut separate them?
# 3. Comb of y = round(round(g * x_U) / U) for g = 12/11 and U = 4, 8, 16 (Gemini: 1/3 for every power of two).
# 4. ISO 51200 / 25600 at f/4, mechanical lossless (D10): strip b ratio (a pure x2 digital push predicts 4.00).
# 5. Share of b in the total variance of the D1 51200 lossless frames (Gemini: b 16000-20000 DN^2, about 70 %).
import json
import os
import sys

import numpy as np
import pandas as pd

repo = sys.argv[1]
sys.path.insert(0, os.path.join(repo, "analysis-scripts/bandladder"))
import bl_lib as B  # noqa: E402

# ---- 1. octave gains
n = 256
r = B.resp(n)
H = [r[k][:, None] * r[k][None, :] - r[k + 1][:, None] * r[k + 1][None, :] for k in range(B.NOCT)]


def psd(R):
    a = np.zeros((n, n))
    for (dy, dx), v in R.items():
        for sy in (1, -1):
            for sx in (1, -1):
                a[(sy * dy) % n, (sx * dx) % n] = v
    return np.fft.fft2(a).real


gem = {
    (0, 0): 1.0,
    (0, 1): 0.034040,
    (1, 0): 0.032751,
    (1, 1): 0.019926,
    (0, 2): 0.003606,
    (2, 0): 0.007078,
    (2, 2): 0.001635,
}
P, Pw = psd(gem), psd({(0, 0): 1.0})
ratio = [np.mean(P * H[k] ** 2) / np.mean(Pw * H[k] ** 2) for k in range(B.NOCT)]
print("1. octave gain ratio (Gemini ACF / white):", " ".join("oct%d %.4f" % (k, v) for k, v in enumerate(ratio)))
print("   predicted pure-noise R10 at 51200: %.3f" % (ratio[1] / ratio[0]))

# ---- 2. R10 on the ladders
b = pd.read_csv("D7_ladder_stacks/band_features.csv")
L = pd.read_csv("D7_ladder_stacks/ladder_frames_labels.csv")
cal = json.load(open("D7_ladder_stacks/band_calibration.json"))
d = b.merge(L, on="stem", suffixes=("", "_l"))
d["ac"] = d.c_px_signed.abs()
for z in (288, 576):
    g = cal[str(z)]["g"]
    s = d[d.zone == z].assign(R=lambda t: (t.E1 / t.E0) / (g[1] / g[0]))
    for iso, t in s.groupby("iso"):
        far, mid = t[t.ac > 40], t[(t.ac >= 10) & (t.ac <= 20)]
        if len(far) < 20:
            continue
        print(
            "2. zone %d ISO %5d |c|>40 n %4d R10 median %.3f [p10 %.3f, p90 %.3f] share > 1.05 %.2f | |c| 10-20 n %3d median %.3f share > 1.05 %.2f"
            % (
                z,
                iso,
                len(far),
                far.R.median(),
                far.R.quantile(0.1),
                far.R.quantile(0.9),
                (far.R > 1.05).mean(),
                len(mid),
                mid.R.median(),
                (mid.R > 1.05).mean(),
            )
        )


# ---- 3. comb for g = 12/11
def comb_peak(codes, nfft=1 << 14):
    c = codes.astype(np.int64)
    mu, sd = c.mean(), c.std()
    lo, hi = int(mu - 2.5 * sd), int(mu + 2.5 * sd)
    h = np.bincount(c[(c >= lo) & (c < hi)] - lo, minlength=hi - lo).astype(float)
    sm = np.convolve(h, np.ones(15) / 15, mode="same")
    e = (h / sm - 1)[8:-8]
    e = (e - e.mean()) * np.hanning(len(e))
    Pk = np.abs(np.fft.rfft(e, nfft)) ** 2
    f = np.fft.rfftfreq(nfft)
    Pk[f <= 0.02] = 0
    return f[np.argmax(Pk)]


rng = np.random.default_rng(3)
analog = 2048.0 + 63.0 * rng.standard_normal(4_000_000)
for U in (4, 8, 16):
    v = np.floor(analog * U + 0.5)
    w = np.floor(12 / 11 * (v - 2048.0 * U) + 0.5)
    print("3. g = 12/11, U = %2d: comb peak %.4f cycles per code" % (U, comb_peak(np.floor(w / U + 0.5) + 2048)))

# ---- 4. 51200 / 25600 strip b, f/4 mechanical lossless, DPRAW Off
f25 = pd.read_csv("D10_lossless_25600_dpraw/frames.csv")
f25 = f25[(f25.fnum == 4.0) & (f25.shutter == "Mechanical") & (f25.dual_pixel_raw == "Off")]
f51 = pd.read_csv("D10_lossless_25600_dpraw/frames_51200.csv")
f51 = f51[f51.file.isin(["R52_8344.CR3", "R52_8345.CR3", "R52_8348.CR3", "R52_8349.CR3"])]  # the f/4 frames
for p in ("G1", "G2"):
    print(
        "4. strip b %s: 25600 %.0f (n %d), 51200 %.0f (n %d), ratio %.3f"
        % (
            p,
            f25["strip_b_" + p].median(),
            len(f25),
            f51["strip_b_" + p].median(),
            len(f51),
            f51["strip_b_" + p].median() / f25["strip_b_" + p].median(),
        )
    )

# ---- 5. b share at 51200 (D1 frames, D4 noise line)
nl = pd.read_csv("D4_noise_ladder/noise_ladder_by_iso_quality.csv")
row = nl[(nl.iso == 51200) & (nl.Quality == "RAW")].iloc[0]
fr = pd.read_csv("D1_noise_spectra/noise_corr_per_frame.csv")
m = fr[(fr.iso == 51200) & (fr.qual == "RAW")].m.median()
print(
    "5. 51200 RAW: b %.0f DN^2, a %.1f, m %.0f DN: b share of a m + b = %.2f"
    % (row.b_median, row.a_median, m, row.b_median / (row.a_median * m + row.b_median))
)
