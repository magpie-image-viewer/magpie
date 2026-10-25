"""PROTOTYPE, not runtime code. eagle 2026-10-25, noise-confidence design (notes/eagle/2026-10-25-noise-confidence.md).

Question: can a frame measure the uncertainty of its own blur reading by sub-sample replication, i.e. by reading the four
quadrants of its target separately? And for a PAIR of registered frames, does the quadrant-wise difference cancel the content so
that its spread measures only the measurement noise of the difference?

Observation model (synthetic, numpy only):
  scene      c(x, y): 1/f texture plus a few step edges, the same for every frame of a burst (registered crop)
  blur       Gaussian PSF of sd b px (b differs between the two frames of a pair)
  sensor     two independent noisy copies of the blurred scene (stand-ins for the green planes G1 and G2):
             g_k = blur(c) + n_k, n_k ~ N(0, a * m + r^2) (Poisson-Gaussian, DN)
  reading    the cross-spectrum G1 x G2* summed in a fine band F (0.20-0.35 cy/px) and a mid band M (0.08-0.16 cy/px):
             noise-unbiased (independent noise has zero cross power); the blur read from the ratio
             q = ln(S_F / S_M) through the noise-free Gaussian curve: q(b) = q0 - 4 pi^2 b^2 (fF^2 - fM^2) on a flat spectrum,
             here inverted numerically from noise-free synthetic references (a table), u = log2 b.
Estimators of the reading's standard error from ONE frame:
  sd_q4      sd of u over the four quadrants / sqrt(4)  (sub-sample replication; assumes quadrant errors are independent and
             the full reading is about the mean of the quadrant readings)
  for a pair (frames A, B on the same content): sd over quadrants of (u_A,q - u_B,q) / sqrt(4): content common to A and B cancels
Truth: the Monte-Carlo sd of u (and of u_A - u_B) over many noise realisations of the same scene.
Units: px of the synthetic image (think: half-res Bayer-plane px), cycles per px, DN."""

import numpy as np

N = 256  # crop side, px (quadrants 128)


def make_scene(rng, n=N):
    """1/f texture (unit rms) plus three step edges of contrast 2, mean level 1 (arbitrary signal units)"""
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    f = np.hypot(fx, fy)
    f[0, 0] = 1.0
    spec = (rng.standard_normal((n, n)) + 1j * rng.standard_normal((n, n))) / f
    spec[0, 0] = 0
    tex = np.real(np.fft.ifft2(spec))
    tex /= tex.std()
    y, x = np.mgrid[0:n, 0:n]
    edges = 2.0 * ((x * 0.8 + y * 0.6) > 0.55 * n) + 2.0 * ((x - 0.3 * y) > 0.7 * n) + 2.0 * (y > 0.8 * n)
    return 1.0 + 0.5 * tex + edges


def blur(img, b):
    """Gaussian blur of sd b px by FFT (periodic boundary; the scene is the same for every frame, so this is harmless)"""
    n = img.shape[0]
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    mtf = np.exp(-2 * np.pi**2 * b**2 * (fx**2 + fy**2))
    return np.real(np.fft.ifft2(np.fft.fft2(img) * mtf))


def band_ratio(g1, g2):
    """ln(S_F / S_M): the cross-spectrum (G1 x G2*, real part) summed over the fine and the mid band, Hann window"""
    n = g1.shape[0]
    w = np.outer(np.hanning(n), np.hanning(n))
    F1 = np.fft.fft2((g1 - g1.mean()) * w)
    F2 = np.fft.fft2((g2 - g2.mean()) * w)
    cross = np.real(F1 * np.conj(F2))
    f = np.hypot(np.fft.fftfreq(n)[None, :], np.fft.fftfreq(n)[:, None])
    sF = cross[(f >= 0.20) & (f < 0.35)].sum()
    sM = cross[(f >= 0.08) & (f < 0.16)].sum()
    # a fine band lost in the noise (sF <= 0) reads as 'no fine detail': floor at 1e-4 of the mid band (the table end)
    return np.log(max(sF, 1e-4 * abs(sM)) / abs(sM))


class BlurReader:
    """u = log2 b from the band ratio, through a table of noise-free references on the same scene (the table plays the role of
    the runtime's noise-free step table; in the real pipeline the content dependence is the Stage-A / edge model's problem)"""

    def __init__(self, scene, part=(slice(None), slice(None))):
        self.bs = 2.0 ** np.linspace(-1.5, 2.0, 36)
        refs = (blur(scene, b)[part] for b in self.bs)  # noise-free: G1 = G2, the cross-spectrum's expectation
        self.q = np.array([band_ratio(c, c) for c in refs])

    def u(self, q):
        # q falls with blur: interpolate on the reversed (increasing) table
        # np.interp clamps at the table ends: a reading past the table SATURATES (the analogue of the RAW Edge Width pin)
        return float(np.interp(q, self.q[::-1], np.log2(self.bs[::-1])))

    def saturated(self, q):
        return bool(q <= self.q.min() or q >= self.q.max())


QUADS = [
    (slice(0, N // 2), slice(0, N // 2)),
    (slice(0, N // 2), slice(N // 2, N)),
    (slice(N // 2, N), slice(0, N // 2)),
    (slice(N // 2, N), slice(N // 2, N)),
]


def noisy_pair(rng, clean, a, r):
    """two independent noisy copies (G1, G2 stand-ins) of the clean blurred image: var = a * m + r^2 (DN, m in DN = 100 x signal)"""
    m = 100.0 * clean
    sd = np.sqrt(np.maximum(a * m, 0) + r**2)
    return m + sd * rng.standard_normal(m.shape), m + sd * rng.standard_normal(m.shape)


def run(noise_r, b_a=1.0, b_b=1.0 * 2**0.25, trials=150, seed=3):
    rng = np.random.default_rng(seed)
    scene = make_scene(rng)
    full = BlurReader(scene)
    quad = [BlurReader(scene, part=q) for q in QUADS]
    ca, cb = blur(scene, b_a), blur(scene, b_b)
    uA, uB, sdq_frame, sdq_pair, sat = [], [], [], [], []
    for _ in range(trials):
        a1, a2 = noisy_pair(rng, ca, 1.0, noise_r)
        b1, b2 = noisy_pair(rng, cb, 1.0, noise_r)
        qA = band_ratio(a1, a2)
        sat.append(full.saturated(qA))
        uA.append(full.u(qA))
        uB.append(full.u(band_ratio(b1, b2)))
        qa = np.array([quad[k].u(band_ratio(a1[q], a2[q])) for k, q in enumerate(QUADS)])
        qb = np.array([quad[k].u(band_ratio(b1[q], b2[q])) for k, q in enumerate(QUADS)])
        sdq_frame.append(qa.std(ddof=1) / 2.0)
        sdq_pair.append((qa - qb).std(ddof=1) / 2.0)
    uA, uB = np.array(uA), np.array(uB)
    return dict(
        noise_r=noise_r,
        u_true=(np.log2(b_a), np.log2(b_b)),
        u_mean=(uA.mean(), uB.mean()),
        mc_sd_frame=uA.std(ddof=1),
        q4_sd_frame=float(np.median(sdq_frame)),
        mc_sd_pair=(uA - uB).std(ddof=1),
        q4_sd_pair=float(np.median(sdq_pair)),
        order_right=float(np.mean(uA < uB)),
        saturated=float(np.mean(sat)),
    )


def main():
    print(
        'PROTOTYPE quadrant spread: Monte-Carlo truth vs the one-frame quadrant estimate (u in log2 px; pair gap 0.25 oct)'
    )
    print(
        f'{"read r (DN)":>11} {"u_true A,B":>12} {"u_mean A,B":>14} {"MC sd u":>8} {"q4 sd u":>8} {"MC sd dU":>9} {"q4 sd dU":>9} {"P(order right)":>15} {"A saturated":>12}'
    )
    for r in (5.0, 40.0, 120.0, 250.0):
        o = run(r)
        print(
            f'{o["noise_r"]:11.0f} {o["u_true"][0]:5.2f},{o["u_true"][1]:5.2f} {o["u_mean"][0]:6.2f},{o["u_mean"][1]:6.2f} '
            f'{o["mc_sd_frame"]:8.3f} {o["q4_sd_frame"]:8.3f} {o["mc_sd_pair"]:9.3f} {o["q4_sd_pair"]:9.3f} {o["order_right"]:15.2f} {o["saturated"]:12.2f}'
        )


if __name__ == '__main__':
    main()
