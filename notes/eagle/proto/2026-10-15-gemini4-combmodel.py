# PROTOTYPE, not runtime code. eagle 2026-10-15, Gemini round-4 check (problem 6).
# Which simple digital-gain pipelines reproduce the measured code-histogram comb at f/1.4 (0.333 cycles per code at
# ISO 6400, 12800 and 51200) with g = sqrt(b ratio)? Synthetic dark frames (Gaussian, sd 63 DN), the same comb
# statistic as `2026-10-15-aperture-ab-comb.py` (h / smooth15(h) - 1, Hann window, strongest peak above 0.02).
import numpy as np

rng = np.random.default_rng(3)


def rnd(x):
    return np.floor(x + 0.5)  # round half up (np.round rounds half to even, which adds a 0.5 cycle/code artefact)


def comb_peak(codes, nfft=1 << 14):
    c = codes.astype(np.int64)
    mu, sd = c.mean(), c.std()
    lo, hi = int(mu - 2.5 * sd), int(mu + 2.5 * sd)
    h = np.bincount(c[(c >= lo) & (c < hi)] - lo, minlength=hi - lo).astype(float)
    s = np.convolve(h, np.ones(15) / 15, mode="same")
    e = (h / s - 1)[8:-8]
    e = (e - e.mean()) * np.hanning(len(e))
    P = np.abs(np.fft.rfft(e, nfft)) ** 2
    f = np.fft.rfftfreq(nfft)
    P[f <= 0.02] = 0
    return f[np.argmax(P)]


N, sd, black = 4_000_000, 63.0, 2048.0
analog = black + sd * rng.standard_normal(N)  # continuous signal before the ADC
for g, label in ((1.0888, "12800 f/1.4, g = sqrt(1.1856)"), (1.0721, "51200 f/1.4, g = sqrt(1.1495)")):
    print(label)
    # M1: 14-bit ADC code, then y = round(g x)  (plain digital gain on output codes)
    x = rnd(analog)
    print("  M1 round(g * int code)                       peak %.4f" % comb_peak(rnd(g * (x - black)) + black))
    for U in (4, 5):
        # M2: ADC at 1/U code resolution, gain with rounding at that resolution, then rounded back to output codes
        v = rnd(analog * U)
        w = rnd(g * (v - black * U))
        print("  M2 U=%d: round(round(g * fine)/U)            peak %.4f" % (U, comb_peak(rnd(w / U) + black)))
    print(
        "  measured: 0.3332 (12800, U=4), 0.3330 (51200, U=5); Gemini formula |U/g - round(U/g)|:",
        ", ".join("U=%d %.4f" % (U, abs(U / g - round(U / g))) for U in (2, 4, 5)),
    )
