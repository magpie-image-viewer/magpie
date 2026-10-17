"""PROTOTYPE, not runtime code. Checks the G1/G2 registration that ResFiLM's compute_physical_raw_input assumes.

Runtime extraction (field/regdetail.py read_gd): G1 = green of the red rows, at sensor (2i, 2j+1); G2 = green of the
blue rows, at sensor (2i+1, 2j) for the RGGB phase of every CR3 body in the project. So G2(i, j) sits at G1 plane
coordinates (i + 0.5, j - 0.5): half a plane px down and half a plane px LEFT.
The model's channel 1 shifts G2 by (-0.5, -0.5) plane px (assumes G2 down-RIGHT of G1), and channel 2 compares G2(i, j)
with the mean of G1(i-1..i, j-1..j) (assumes G2 up-LEFT of G1). This script builds a noise-free, band-limited scene,
samples it like the runtime, and measures the misregistration of each choice against the geometrically correct one.
Units: plane px; scene values arbitrary. numpy only.
"""

import numpy as np

HALF_TAPS = 4


def taps(s, n=HALF_TAPS):  # copied from resfilm inference.py (_half_shift_taps)
    m = np.arange(-n + 1, n + 1, dtype=np.float64)
    x = s - m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):  # copied from resfilm inference.py (_shift_axis): out[k] ~ P(k + s)
    m, h = taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (HALF_TAPS, HALF_TAPS)
    Pp = np.pad(P, pad, mode='reflect')
    out = np.zeros_like(P, dtype=np.float64)
    for sh, w in zip(m, h):
        r = np.roll(Pp, -sh, axis=axis)
        sl = [slice(None), slice(None)]
        sl[axis] = slice(HALF_TAPS, HALF_TAPS + P.shape[axis])
        out += w * r[tuple(sl)]
    return out


def scene(n_sensor, cutoff, rng):
    """Band-limited random scene on the sensor grid: white noise low-passed to |f| < cutoff cycles per sensor px."""
    F = np.fft.fft2(rng.standard_normal((n_sensor, n_sensor)))
    fy = np.fft.fftfreq(n_sensor)[:, None]
    fx = np.fft.fftfreq(n_sensor)[None, :]
    F[np.hypot(fy, fx) > cutoff] = 0
    return np.real(np.fft.ifft2(F))


def main():
    rng = np.random.default_rng(0)
    for cutoff in (0.05, 0.10, 0.20):  # cycles per sensor px (Nyquist of a green plane along an axis is 0.25)
        S = scene(1080, cutoff, rng)
        G1 = S[0::2, 1::2]
        G2 = S[1::2, 0::2]
        c = slice(20, -20)
        ref = np.std(G1[c, c])
        code = shift_axis(shift_axis(G2, -0.5, 0), -0.5, 1)  # model channel 1
        right = shift_axis(shift_axis(G2, -0.5, 0), +0.5, 1)  # geometrically correct for this extraction
        # channel 2 neighbourhoods: model uses G1(i-1..i, j-1..j); the true quincunx neighbours of G2(i,j) at sensor
        # (2i+1, 2j) are G1 at (2i, 2j-1), (2i, 2j+1), (2i+2, 2j-1), (2i+2, 2j+1) = G1(i..i+1, j-1..j)
        Gp = np.pad(G1, 1, mode='reflect')
        q_code = 0.25 * (Gp[:-2, :-2] + Gp[:-2, 1:-1] + Gp[1:-1, :-2] + Gp[1:-1, 1:-1])
        q_true = 0.25 * (Gp[1:-1, :-2] + Gp[1:-1, 1:-1] + Gp[2:, :-2] + Gp[2:, 1:-1])
        print(
            f'cutoff {cutoff:.2f} cyc/sensor px: rms(g2s - G1)/sd(G1): model shift {np.std((code - G1)[c, c]) / ref:.3f}, '
            f'correct shift {np.std((right - G1)[c, c]) / ref:.3f}; rms(G2 - quincunx mean)/sd: model '
            f'{np.std((G2 - q_code)[c, c]) / ref:.3f}, true neighbours {np.std((G2 - q_true)[c, c]) / ref:.3f}'
        )
    # ramp test of the tap set: effective shift of the model's s = -0.5 filter
    P = np.tile(np.arange(40.0), (40, 1))
    print('effective shift of the s = -0.5 filter on a ramp (ideal -0.5):', shift_axis(P, -0.5, 1)[20, 20] - 20)


if __name__ == '__main__':
    main()
