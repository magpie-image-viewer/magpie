# THROWAWAY spike code (Band Ladder / Band Shape readings on the physical ladders, 2026-10-14). Not runtime. numpy only.
"""Band Ladder and Band Shape band features of a fixed zone, from the green planes of a RAW window.

Design: eagle's note 2026-10-14-extreme-noise-readings.md (section 4.3 and 4.5). A window of two green planes (G1 and
G2, black-subtracted) is turned into S = G1 + G2s (G2 moved onto the G1 positions by a half plane-pixel Fourier shift),
the row and column means of S are removed (pattern noise), and five difference-of-Gaussians octaves band_k = G(s_k) -
G(s_k+1), s = 0.5, 1, 2, 4, 8, 16 plane px, are taken. The window carries a margin of 64 plane px around the zone, so the
filter reach (4 s of the coarsest Gaussian) lies outside the zone and the zone is cut from the middle of the filtered
window. Per octave the feature is E_k = mean(band_k^2) over the zone; the noise subtraction, the floor and the sums are
applied later from the stored E_k (so a pooled or a per-frame noise line, and a contrast jitter, cost no decode).

Functions here: zone features of one window, the white-noise gain and the noise-only sd of the octaves (calibrated on
synthetic white noise through the same code path), and the reading formulas from the stored features.
"""

import math

import numpy as np

SIGMAS = [0.5, 1.0, 2.0, 4.0, 8.0, 16.0]  # plane px; octave k = G(SIGMAS[k]) - G(SIGMAS[k + 1]), k = 0..4
NOCT = 5
MARGIN_PL = 64  # plane px of window margin around the zone (4 x the coarsest sigma)
ZONES = (288, 576)  # zone sides, sensor px
MLOC = 5  # side of the local-mean box for the signal level, plane px


def _kernel(sigma):
    """1D Gaussian taps, radius ceil(4 sigma), normalised (the pseudocode of the note)."""
    r = int(math.ceil(4 * sigma))
    x = np.arange(-r, r + 1)
    k = np.exp(-(x**2) / (2.0 * sigma**2))
    return k / k.sum()


def _kernel_resp(sigma, n):
    """Real frequency response of the 1D kernel on a length-n circle: the kernel is placed with its centre at index 0, so
    the response is real and the filtering has no shift."""
    k = _kernel(sigma)
    r = len(k) // 2
    pad = np.zeros(n)
    pad[: r + 1] = k[r:]
    pad[n - r :] = k[:r]
    return np.fft.fft(pad).real


_RESP = {}


def resp(n):
    """List of the six 1D responses (full fft length n) for SIGMAS"""
    if n not in _RESP:
        _RESP[n] = [_kernel_resp(s, n) for s in SIGMAS]
    return _RESP[n]


def white_gain():
    """g_k: sum of the squared taps of the 2D band kernel k, i.e. mean(band_k^2) for unit-variance white noise. The two
    Gaussians are separable and share the centre, so sum (ka x ka - kb x kb)^2 = (sa)^2 + (sb)^2 - 2 (sab)^2."""
    g = []
    for k in range(NOCT):
        ka, kb = _kernel(SIGMAS[k]), _kernel(SIGMAS[k + 1])
        r = len(kb) // 2
        ka_p = np.zeros_like(kb)
        ra = len(ka) // 2
        ka_p[r - ra : r + ra + 1] = ka
        g.append(float(np.sum(ka_p**2) ** 2 + np.sum(kb**2) ** 2 - 2.0 * np.sum(ka_p * kb) ** 2))
    return np.array(g)


GAIN = white_gain()


def _s_plane(g1, g2, delta):
    """S = G1 + G2s (float64, same shape as g1): G2 moved onto the G1 positions by the Fourier shift exp(-2 pi i u . delta),
    delta = (rows, cols) offset of a G2 sample from the G1 sample of the same index, in plane px. The row and column means
    of S are removed (pattern noise) and the overall mean is kept."""
    n0, n1 = g1.shape
    u0 = np.fft.fftfreq(n0)[:, None]
    u1 = np.fft.rfftfreq(n1)[None, :]
    ph = np.exp(-2j * math.pi * (u0 * delta[0] + u1 * delta[1]))
    s = np.fft.irfft2(np.fft.rfft2(g1) + np.fft.rfft2(g2) * ph, s=g1.shape)
    mu = s.mean()
    return s - s.mean(axis=1, keepdims=True) - s.mean(axis=0, keepdims=True) + 2.0 * mu


def _levels(s):
    """The six Gaussian levels of S by circular convolution (exact in the zone: the margin exceeds every kernel radius)."""
    n0, n1 = s.shape
    r0, r1 = resp(n0), resp(n1)
    sh = np.fft.rfft2(s)
    return [np.fft.irfft2(sh * (r0[i][:, None] * r1[i][None, : n1 // 2 + 1]), s=s.shape) for i in range(len(SIGMAS))]


def _box_mean(a, w):
    """w x w box mean of a (valid part), by cumulative sums"""
    c = np.cumsum(np.cumsum(np.pad(a, ((1, 0), (1, 0))), 0), 1)
    return (c[w:, w:] - c[:-w, w:] - c[w:, :-w] + c[:-w, :-w]) / (w * w)


def zone_features(g1, g2, delta, zone_pl):
    """Band features of the zone of zone_pl x zone_pl plane px in the middle of the windows g1, g2 (black-subtracted
    float64 green planes, side zone_pl + 2 MARGIN_PL). Returns dict: E (5 octave mean squares, DN^2), mloc (zone mean of
    max(local mean of S / 2, 0), DN), m (zone mean of S / 2, DN), vs (variance of S in the zone, DN^2)."""
    s = _s_plane(g1, g2, delta)
    lv = _levels(s)
    cut = slice(MARGIN_PL, MARGIN_PL + zone_pl)
    E = np.array([np.mean((lv[k][cut, cut] - lv[k + 1][cut, cut]) ** 2) for k in range(NOCT)])
    sz = s[cut, cut]
    ml = _box_mean(sz / 2.0, MLOC)
    return dict(E=E, mloc=float(np.mean(np.maximum(ml, 0.0))), m=float(sz.mean() / 2.0), vs=float(sz.var()))


def calibrate(delta=(0.5, -0.5), draws=300, seed=1):
    """Noise-only behaviour of E_k through zone_features on white noise (var 1 on every green sample, so var(S) = 2).
    Returns {zone: (mean E_k / 2 (about GAIN), relative sd of E_k)}; the relative sd is sd(E_k) / mean(E_k)."""
    rng = np.random.default_rng(seed)
    out = {}
    for z in ZONES:
        n = z // 2 + 2 * MARGIN_PL
        es = []
        for _ in range(draws):
            f = zone_features(rng.standard_normal((n, n)), rng.standard_normal((n, n)), delta, z // 2)
            es.append(f["E"])
        es = np.array(es)
        out[z] = (es.mean(axis=0) / 2.0, es.std(axis=0) / es.mean(axis=0))
    return out


# ---------------------------------------------------------------- readings from stored features
def octave_x(E, mloc, m, a, b, g, relsd, gain=None):
    """Per-octave log reading x_k = ln(max(P_k, 2 sd_k)) in relative-contrast units. E: (n, 5) stored mean squares; mloc,
    m: (n,) zone signal levels (DN above black); a, b: scalars or (n,) noise line (DN, DN^2); g: (5,) white-noise gain of
    the octaves (mean band^2 per unit variance of S); relsd: (5,) noise-only relative sd of E_k; gain: optional (n,)
    contrast gain g_i (the signal excess P is multiplied by g_i^2 before the floor, noise untouched). Returns (x (n, 5),
    P (n, 5) relative excess power, sd (n, 5) relative noise-only sd)."""
    v = 2.0 * (np.asarray(a) * mloc + np.asarray(b))  # variance of S per sample, DN^2
    noise = g[None, :] * v[:, None]  # noise power of each octave, DN^2
    P = E - noise
    if gain is not None:
        P = P * (gain[:, None] ** 2)
    m2 = (m**2)[:, None]
    sd = noise * relsd[None, :]
    P, sd = P / m2, sd / m2
    return np.log(np.maximum(np.maximum(P, 2.0 * sd), 1e-12)), P, sd


def readings(x, P, sd):
    """The score arrays of one stack (higher = sharper) from the octave logs. Burst-relative sums: a constant shift of a
    whole stack never changes an order, so the median subtraction of the note matters only to the weighted variant.
    Returns dict name -> (n,) array."""
    rel = x - np.median(x, axis=0, keepdims=True)
    out = {
        "band_ladder": rel.sum(axis=1),
        "band_shape": (rel[:, 0] + rel[:, 1]) / 2.0 - (rel[:, 3] + rel[:, 4]) / 2.0,
        "fine_only": rel[:, 0],
        "coarse_only": rel[:, 2] + rel[:, 3] + rel[:, 4],
    }
    w = 1.0 / np.median(sd / np.maximum(np.maximum(P, 2.0 * sd), 1e-12), axis=0)  # 1 / burst-median noise sd of x_k
    out["band_ladder_w"] = (rel * (w / w.sum())[None, :]).sum(axis=1)
    for k in range(NOCT):
        out["oct%d" % k] = rel[:, k]
    return out
