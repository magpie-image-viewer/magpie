"""PROTOTYPE, not runtime code. eagle 2026-10-25 (Joint Level v2, notes/eagle/2026-10-25-joint-level-v2.md, section 3).

Resolvable Blur (proposed name): the per-frame ceiling of the 100 % score. The smallest extra blur that THIS frame's own
shared green structure and its own noise could reveal, at d' = 1, if the frame were at the system limit. It replaces the fixed
noise slope BETA of the limit u_lim = log2 hypot(D_PIX, airy) + BETA Ln by

    u_lim = log2 hypot(D_PIX, airy, D_n),     D_n = 4 sqrt(sigma_theta)

Observation model (per radial bin j of the phase-corrected G1 x G2 cross spectrum, the Spectral Cutoff's 40 bins to 0.25 cy per
sensor px; KB section 0 for why G1 x G2):
  n_j    independent complex Fourier bins in the ring (half plane, fx > 0, fy != 0)
  s_j    shared (signal) power per bin;  N  noise power per bin and plane (white; the same in G1 and G2)
  S_j  = sum Re X  -> mean n_j s_j,  var n_j (s_j N + N^2 / 2)            (X = F1 conj(F2) e^{i phase})
  V_j  = sum Im^2 X -> mean n_j (s_j N + N^2 / 2)                         (the shared signal is real: Im X is noise only)
  -> s_j = S_j / n_j and N = -s_j + sqrt(s_j^2 + 2 V_j / n_j) per bin (median over the high bins).
Blur: an extra Gaussian blur of variance theta (sensor px^2) multiplies the power by exp(-4 pi^2 f^2 theta), so
  dS_j / dtheta = -4 pi^2 f_j^2 n_j s_j  at theta = 0.
Fisher information of a PAIR of frames of the same scene (same content: the owner's judgement; each frame its own noise):
  I = sum_j (4 pi^2 f_j^2 n_j s_j)^2 / (2 n_j (s_j N + N^2 / 2)) = sum_j 16 pi^4 f_j^4 n_j s_j^2 / (2 s_j N + N^2)   [px^-4]
  sigma_theta = 1 / sqrt(I) [px^2]: the blur-variance difference seen at d' = 1 (76 % correct in a two-frame choice).
  s_n = sqrt(sigma_theta) [px, Gaussian sd], D_n = 4 s_n [px, equal-disc diameter by the LSF second moment, KB 5be].
In-focus spectrum (the ceiling must not depend on the frame's own defocus, else a blurred frame would get a lenient ceiling):
  s_j^focus = c0 f_j^-ALPHA M_sys(f_j)^2, ALPHA = 2 (natural-scene power law: van der Schaaf & van Hateren 1996, alpha 1.88-2.1;
  an assumption, its sensitivity is printed), M_sys the pixel x 4-spot OLPF (d 1 px; KB 5bh, temporary assumption) x
  diffraction MTF from EXIF f-number and pitch; c0 from the frame's measured lowest bins (1..2, f 0.006-0.019 cy/px, where a
  defocus disc up to 16 px keeps >= 70 % of the power; bins 2..5 failed the blur-independence check on the real stacks).
Regimes (derived): where the frame keeps signal above noise up to the plane Nyquist (S >> N), I ~ c0 / N, so s_n ~ (N / c0)^(1/4)
  = sigma^(1/2) / c0^(1/4): d log2 D_n / d Ln = 1/2. Where the signal sinks below noise early (S << N), I ~ c0^2 / N^2 and
  s_n ~ sigma / c0^(1/2): slope 1. Box area A: I ~ A, so D_n ~ A^(-1/4).
No constant is fitted: D_PIX (shipped), d' = 1 (definition), ALPHA = 2 and OLPF d = 1 px (stated assumptions).

Run: python 2026-10-25-resolvable-blur.py   (synthetic checks: d' = 1 calibration by simulation, the slope, the sign of d12)
"""

import importlib.util
import math
import os

import numpy as np

NB, FMAX, TAPER = 40, 0.25, 0.25  # the Spectral Cutoff's bins (field/cutofflib.py)
ALPHA = 2.0
LOW_BINS = (
    1,
    3,
)  # bins 1..2 (f 0.006-0.019 cy/px) for the content amplitude c0: a defocus disc up to 16 px keeps >= 70 % of the
# power there (bins 2..5 let c0 fall with defocus on the real stacks: within-stack rho(D_n, u_geo) +0.98, D>24 px / in focus 5x)
HIGH_BINS = (12, 40)  # bins for the noise power N
D_PRIME = 1.0
FC = (np.arange(NB) + 0.5) * (FMAX / NB)  # bin centres, cycles per sensor px

_HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('mtfp', os.path.join(_HERE, '2026-10-24-mtf-score.py'))
MTFP = importlib.util.module_from_spec(_s)
_s.loader.exec_module(MTFP)


def system_mtf_radial(f, fnum, pitch_um, olpf_d=1.0):
    """orientation-averaged system MTF (pixel box x OLPF x diffraction) at radial frequency f (cy / sensor px)"""
    th = np.linspace(0, math.pi / 2, 9)
    return np.mean([MTFP.system_mtf(np.asarray(f, float), t, fnum, pitch_um, olpf_d) for t in th], axis=0)


# ------------------------------------------------------------------ cross spectrum (numpy oracle of the Spectral Cutoff, with n)
def _tukey(n, alpha=TAPER):
    x = np.linspace(0, 1, n)
    t = np.ones(n)
    lo, hi = x < alpha / 2, x > 1 - alpha / 2
    t[lo] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[lo] - alpha / 2)))
    t[hi] = 0.5 * (1 + np.cos(2 * np.pi / alpha * (x[hi] - 1 + alpha / 2)))
    return t


def _detrend(g):
    h, w = g.shape
    yy, xx = np.mgrid[0:h, 0:w]
    A = np.column_stack([np.ones(h * w), yy.ravel(), xx.ravel()])
    c = np.linalg.lstsq(A, g.ravel().astype(float), rcond=None)[0]
    return g - (A @ c).reshape(h, w)


def cross_bins(g1, g2, d12):
    """S, V, n per radial bin (as notes/eagle/proto/2026-10-20-cutoff-spec-ref.py, plus n). g1, g2: green planes (DN above
    black); d12: (dy, dx) of the G2 samples against the G1 samples, plane px. Returns S, V (window-weighted DN^2 units), n"""
    h, w = g1.shape
    win = np.outer(_tukey(h), _tukey(w))
    F1 = np.fft.fft2(_detrend(g1) * win)
    F2 = np.fft.fft2(_detrend(g2) * win)
    fy = np.fft.fftfreq(h)[:, None] * np.ones((1, w))
    fx = np.fft.fftfreq(w)[None, :] * np.ones((h, 1))
    X = F1 * np.conj(F2) * np.exp(2j * np.pi * (fy * d12[0] + fx * d12[1]))
    keep = (fx > 0) & (fy != 0)
    f = np.hypot(fy[keep], fx[keep]) / 2.0
    Xk = X[keep]
    m = f <= FMAX
    f, Xk = f[m], Xk[m]
    k = np.minimum((f / FMAX * NB).astype(int), NB - 1)
    return np.bincount(k, Xk.real, NB), np.bincount(k, Xk.imag**2, NB), np.bincount(k, None, NB).astype(float)


def bin_counts(side_sensor):
    """n_j of a square window of side_sensor sensor px (plane side side_sensor / 2), for a runtime that stores only S and V"""
    h = side_sensor // 2
    fy = np.fft.fftfreq(h)[:, None] * np.ones((1, h))
    fx = np.fft.fftfreq(h)[None, :] * np.ones((h, 1))
    keep = (fx > 0) & (fy != 0)
    f = np.hypot(fy[keep], fx[keep]) / 2.0
    f = f[f <= FMAX]
    return np.bincount(np.minimum((f / FMAX * NB).astype(int), NB - 1), None, NB).astype(float)


# ------------------------------------------------------------------ the ceiling
def noise_power(S, V, n):
    """N per bin and plane from s = S / n and V / n = s N + N^2 / 2; median over HIGH_BINS"""
    s = S / np.maximum(n, 1)
    v = V / np.maximum(n, 1)
    N = -s + np.sqrt(np.maximum(s * s + 2 * v, 0))
    a, b = HIGH_BINS
    return float(np.median(N[a:b]))


def fisher(s, N, n, f=FC):
    """pair Fisher information about the blur variance theta (px^-4), given the per-bin signal s, noise N, counts n"""
    s = np.maximum(s, 0.0)
    return float(np.sum(16 * math.pi**4 * f**4 * n * s * s / (2 * s * N + N * N)))


def resolvable_blur(S, V, n, fnum, pitch_um, alpha=ALPHA, olpf_d=1.0, model='focus'):
    """D_n (px, equal-disc diameter) and its parts. model 'focus': the in-focus spectrum c0 f^-alpha M_sys^2 (the ceiling);
    'measured': the frame's own s_j (blur-dependent; diagnostic only)"""
    S, V, n = (np.asarray(x, float) for x in (S, V, n))
    N = noise_power(S, V, n)
    s_meas = S / np.maximum(n, 1)
    Msys = system_mtf_radial(FC, fnum, pitch_um, olpf_d)
    shape = FC ** (-alpha) * Msys**2
    a, b = LOW_BINS
    c0 = float(np.median(s_meas[a:b] / shape[a:b]))
    s = c0 * shape if model == 'focus' else s_meas
    if not (N > 0) or not (c0 > 0):
        return dict(D_n=math.nan, N=N, c0=c0, I=math.nan)
    I = fisher(s, N, n)
    sig_theta = D_PRIME / math.sqrt(I) if I > 0 else math.inf
    return dict(D_n=4.0 * math.sqrt(sig_theta), N=N, c0=c0, I=I, snr_ny=float(c0 * shape[-1] / N))


def u_limit(airy, D_n, d_pix=0.9):
    """the ceiling on the u scale (log2 px): log2 hypot(D_PIX, airy, D_n)"""
    return math.log2(math.sqrt(d_pix**2 + (airy or 0.0) ** 2 + (D_n if math.isfinite(D_n) else 0.0) ** 2))


# ------------------------------------------------------------------ synthetic checks
def scene(n_sensor, alpha, rng):
    """random-phase scene with power ~ f^-alpha on an n_sensor^2 sensor grid (DN, zero mean); returns its FFT"""
    fy = np.fft.fftfreq(n_sensor)[:, None]
    fx = np.fft.fftfreq(n_sensor)[None, :]
    f = np.hypot(fy, fx)
    f[0, 0] = 1.0
    amp = f ** (-alpha / 2)
    amp[0, 0] = 0.0
    ph = np.exp(2j * np.pi * rng.random((n_sensor, n_sensor)))
    return amp * ph * (rng.standard_normal((n_sensor, n_sensor)) ** 2 + 1) ** 0.5 / 1.2, fy, fx


def render(Fsc, fy, fx, s_blur, Msys2d, level, contrast, sigma, rng):
    """blur the scene (Gaussian sd s_blur x system MTF), sample G1 (even row, odd col) and G2 (odd row, even col), add noise"""
    T = np.exp(-2 * math.pi**2 * s_blur**2 * (fy**2 + fx**2)) * Msys2d
    ref = np.fft.ifft2(
        Fsc * Msys2d
    ).real.std()  # fixed scale: the in-focus image has the given contrast (blur lowers it)
    img = level + contrast * level * np.fft.ifft2(Fsc * T).real / ref
    g1 = img[0::2, 1::2] + sigma * rng.standard_normal(img[0::2, 1::2].shape)
    g2 = img[1::2, 0::2] + sigma * rng.standard_normal(img[1::2, 0::2].shape)
    return g1, g2


def main():
    rng = np.random.default_rng(5)
    nS = 480
    fnum, pitch = 5.6, 4.39
    fy = np.fft.fftfreq(nS)[:, None]
    fx = np.fft.fftfreq(nS)[None, :]
    fr = np.hypot(fy, fx)
    Msys2d = system_mtf_radial(fr.ravel(), fnum, pitch).reshape(fr.shape)
    Fsc, fy, fx = scene(nS, ALPHA, rng)
    d12 = (0.5, -0.5)  # G2 (odd row, even col) minus G1 (even row, odd col), plane px

    # 1. sign of d12: z of the shared signal is largest with the right sign
    g1, g2 = render(Fsc, fy, fx, 0.0, Msys2d, 1000.0, 0.10, 20.0, rng)
    for d in ((0.5, -0.5), (-0.5, 0.5), (0.5, 0.5)):
        S, V, n = cross_bins(g1, g2, d)
        print(f'd12 {d}: sum z bins 10-39 = {np.sum(S[10:] / np.sqrt(V[10:])):.1f}')

    # 2. d' = 1 calibration by simulation: same scene, independent noise; frame B has extra blur variance dtheta = sigma_theta
    print(
        '\nd\'=1 check: Fisher sigma_theta (true spectrum) vs the sd of an optimal estimate of dtheta over noise draws'
    )
    for sigma in (10.0, 40.0, 120.0):
        g1, g2 = render(Fsc, fy, fx, 0.0, Msys2d, 1000.0, 0.10, 0.0, rng)
        S0, V0, n = cross_bins(g1, g2, d12)  # noiseless: the true shared power per bin
        s_true = S0 / n
        # noise power per bin of a Tukey-windowed plane of white noise sigma: sigma^2 sum w^2
        h = g1.shape[0]
        wsum = float((np.outer(_tukey(h), _tukey(h)) ** 2).sum())
        Nw = sigma**2 * wsum
        I = fisher(s_true, Nw, n)
        sig_th = 1 / math.sqrt(I)
        est = []
        g = -4 * math.pi**2 * FC**2 * n * s_true
        for _ in range(60):
            a1, a2 = render(Fsc, fy, fx, 0.0, Msys2d, 1000.0, 0.10, sigma, rng)
            b1, b2 = render(Fsc, fy, fx, math.sqrt(sig_th), Msys2d, 1000.0, 0.10, sigma, rng)
            Sa, Va, _n = cross_bins(a1, a2, d12)
            Sb, Vb, _n = cross_bins(b1, b2, d12)
            var = 2 * n * (s_true * Nw + Nw * Nw / 2)
            w = 1 / var
            est.append(float(np.sum(w * g * (Sb - Sa)) / np.sum(w * g * g)))
        est = np.array(est)
        Nhat = noise_power(Sa, Va, n)
        print(f'  sigma {sigma:5.0f} DN: N model {Nw:.3g}, N from V {Nhat:.3g}; sigma_theta {sig_th:.4f} px^2 (D_n {4 * math.sqrt(sig_th):.2f} px); '
              f'estimates of dtheta: mean {est.mean():.4f}, sd {est.std(ddof=1):.4f}  -> d\' = {est.mean() / est.std(ddof=1):.2f}')  # fmt: skip

    # 3. the slope d log2 D_n / d log2 sigma, from a frame's own S, V (in-focus model) over a noise sweep
    print('\nslope check (in-focus model from the frame\'s own bins; contrast 0.10, level 1000 DN):')
    prev = None
    for sigma in (2.5, 5, 10, 20, 40, 80, 160, 320):
        g1, g2 = render(Fsc, fy, fx, 0.0, Msys2d, 1000.0, 0.10, sigma, rng)
        S, V, n = cross_bins(g1, g2, d12)
        r = resolvable_blur(S, V, n, fnum, pitch)
        sl = '' if prev is None else f'  slope {(math.log2(r["D_n"]) - math.log2(prev)):.2f}'
        print(f'  sigma {sigma:6.1f}: D_n {r["D_n"]:.3f} px, SNR at Nyquist bin {r["snr_ny"]:.3g}{sl}')
        prev = r['D_n']
    # 4. the ceiling must not depend on the frame's own blur (in-focus model) but the 'measured' variant does
    print('\nblur independence (sigma 40 DN): D_n focus model vs measured-spectrum variant')
    for sb in (0.0, 0.5, 1.0, 2.0):
        g1, g2 = render(Fsc, fy, fx, sb, Msys2d, 1000.0, 0.10, 40.0, rng)
        S, V, n = cross_bins(g1, g2, d12)
        print(f'  extra blur sd {sb:.1f} px (disc ~{4 * sb:.0f} px): D_n focus {resolvable_blur(S, V, n, fnum, pitch)["D_n"]:.3f}, '
              f'measured {resolvable_blur(S, V, n, fnum, pitch, model="measured")["D_n"]:.3f}')  # fmt: skip
    # 5. area and contrast
    print('\narea / contrast (sigma 40 DN): D_n')
    for side in (480, 240, 120):
        for c in (0.05, 0.10, 0.20):
            g1, g2 = render(Fsc, fy, fx, 0.0, Msys2d, 1000.0, c, 40.0, rng)
            q = side // 2
            S, V, n = cross_bins(g1[:q, :q], g2[:q, :q], d12)
            print(f'  side {side} px contrast {c:.2f}: D_n {resolvable_blur(S, V, n, fnum, pitch)["D_n"]:.3f}')


if __name__ == '__main__':
    main()
