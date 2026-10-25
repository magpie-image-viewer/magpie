"""PROTOTYPE, not runtime code. eagle 2026-10-25, level v3 with the two corrections of the content-correction study ("v3c"). numpy only.
Design note: notes/eagle/2026-10-25-content-correction.md. Builds on notes/eagle/proto/2026-10-25-level-v3.py (imported).

What changes against level v3 (everything else, the grid posterior, censoring, Level Evidence, S, caps, is v3's):

1. Box Edges source split (a v3 defect, not content). Below sn_ref 1.70 the level reads Box Edges from the camera JPEG box, above it from
   the RAW Box grey. The camera JPEG is sharpened: on the u_geo stacks' own in-focus crops the JPEG box reads ~0.3 log2 steeper than the
   RAW grey of the same frame, while far from focus the gain is small (unsharp masking adds a fixed-radius overshoot, which matters for
   a narrow edge and not for a wide one). v3 fitted ONE constant offset o_jpeg (-0.06), so its intercept sits between the two sources and
   every RAW-path frame near focus reads ~0.6 octave over the limit, the u_geo calibration crops included (18 RAW-path in-focus crops:
   e_be +0.60; 32 JPEG-path: -0.10). Fix: the JPEG offset may depend on blur, o_jpeg(u) = o0 + o1 u (the RAW line is the reference).

2. Spectral Cutoff content-SNR term (content, physics). The cutoff is the frequency where the G1 x G2 cross spectrum falls to z = 3. For a
   content spectrum C f^-alpha seen through the system MTF M(f) the crossing solves C f^-alpha M(f)^2 = 3 sigma_N(f): it moves with the
   content amplitude over the noise, not only with the blur. Low-detail content (skin, a soft card scene) at moderate noise therefore
   reads 'blurry' with no blur at all. v3 only removed the AVERAGE noise drift (card ladder); the content part stayed. Fix: the cutoff's
   forward mean carries g (c_zc - C_REF), c_zc = log10 of the coarse-band detection z of the same cross spectrum (sum of S over the
   bins below 0.03 cycles per sensor px divided by the root of the summed imaginary-part variance V of those bins): a content-to-noise
   ratio measured where blur up to D ~ 8 px does not reach (disc MTF power at 0.03 cy/px for D = 8 px is 0.86). It is noise-referenced
   and exposure-referenced (the frame's own noise in its own exposure), so it replaces the label-free ISO-ladder drift of the cutoff.
   g is fitted on the u_geo stacks (Tobit, leave one scene out); expected sign negative (more content SNR -> cutoff further out).

Units: u, u_lim in log2 sensor px (equal-disc diameter); x readings in log2 (cycles per px or 1 / steepness); c_zc in log10."""

import importlib.util
import math

import numpy as np

_spec = importlib.util.spec_from_file_location(
    'lv3', __file__.replace('2026-10-25-content-correction.py', '2026-10-25-level-v3.py')
)
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

C_REF = 2.5  # log10 coarse-band z at which the cutoff's intercept a is quoted (centring only; no effect on the fit)
F_COARSE = 0.03  # cycles per sensor px: upper edge of the coarse band
NB, FMAX = 40, 0.25  # the Spectral Cutoff's radial bins (field/cutofflib.py)
FC = (np.arange(NB) + 0.5) * (FMAX / NB)


def coarse_z(cx):
    """log10 coarse-band detection z of a stored cross spectrum cx = dict(S, V) (per-bin sums of Re(F1 F2*) and of Im(F1 F2*)^2); None if
    the band has no positive signal. Noise-unbiased numerator (G1 x G2), noise-only denominator (the imaginary part carries no signal)."""
    S, V = np.asarray(cx['S'], float), np.asarray(cx['V'], float)
    m = FC < F_COARSE
    z = float(np.sum(S[m])) / math.sqrt(max(float(np.sum(V[m])), 1e-30))
    return math.log10(z) if z > 0 else None


def posterior(f, K):
    """v3 posterior with the two corrections. f: fa_tile75, raw_cut, sn_ref, box_src, airy, tdf, c_zc. K: per reading a, b, c (drift),
    o_jpeg, o_jpeg1 (Box Edges only), g (cutoff only), sg, hi, k_sig."""
    ln = math.log2(f['sn_ref'] / L.S0)
    x = L.readings_of(f)
    logp = np.zeros_like(L.U_GRID)
    used = []
    for r in ('be', 'cut'):
        if x[r] is None:
            continue
        k = K[r]
        mu = k['a'] + k['b'] * L.U_GRID + L.drift(k['c'], ln)
        if r == 'be' and (f.get('box_src') or 'raw') == 'jpeg':
            mu = mu + k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * L.U_GRID
        if r == 'cut' and k.get('g'):
            if f.get('c_zc') is None:
                continue  # no coarse band: the cutoff cannot be referenced to its content; leave it out
            mu = mu + k['g'] * (f['c_zc'] - C_REF)
        sd = L.sigma_of(k['sg'], ln)
        logp = logp + L.loglik_reading(x[r], mu, sd, L.X_NYQ if r == 'cut' else None, k.get('hi'))
        used.append(r)
    if not used:
        return None
    p = np.exp(logp - logp.max())
    p /= p.sum()
    u_med = float(np.interp(0.5, np.cumsum(p), L.U_GRID))
    mean = float((p * L.U_GRID).sum())
    sd = float(math.sqrt(max((p * (L.U_GRID - mean) ** 2).sum(), 1e-12)))
    return dict(u_abs=u_med, sigma_u=sd * K.get('k_sig', 1.0), used=used, ln=ln)


def level(f, K):
    """-> dict(state, S, u_abs, sigma_u, u_lim) as level v3 (S None when noise-limited)"""
    st = L.evidence(f)
    po = posterior(f, K)
    if po is None:
        return dict(state='none', S=None, u_abs=None, u_lim=None)
    ul = L.u_limit(f.get('airy'), po['ln'])
    S = None if st == 'noise-limited' else 100.0 * 2.0 ** -max(0.0, po['u_abs'] - ul)
    return dict(state=st, S=S, u_abs=po['u_abs'], sigma_u=po['sigma_u'], u_lim=ul, used=po['used'])


# --------------------------------------------------------------------------------------------------------------- synthetic test
# ================================================================================================================================
# 3. One-sided content excess (the 'content floor' as a likelihood, not a constant). Content can remove fine structure from an in-focus
#    frame (skin, a soft card scene: no isolated step, little power near Nyquist), so every blur-like reading x_r can only read BLURRIER
#    than its blur predicts, never sharper (apart from noise, which each reading's drift and scatter carry). Observation model:
#        x_r = mu_r(u, Ln) + c_r + eps_r,   c_r >= 0 ~ Exponential(rate lam_r) (content excess),   eps_r ~ N(0, sd_r(Ln)^2)
#    so x_r | u is exponentially modified Gaussian (EMG). Combining readings by the product of EMG likelihoods: a reading that reads
#    much blurrier than another is explained by content at an exponential (cheap) cost, a reading that reads much sharper is not
#    (Gaussian cost), so the posterior follows the sharpest reading that is consistent with the noise, and a frame reads blurry only when
#    every reading agrees. mu_r, sd_r and lam_r are fitted on the u_geo stacks (Tobit-EMG, censored at the pins); lam_r is the stacks'
#    own one-sided spread, not tuned on any acceptance frame.
#    Third reading: RAW Edge Width x_ew = log2 ew_s (sensor px), only when the fine band is detected (z_f = 10^tdf >= 3, the signal
#    gate: a blank target's selection-bias pin cannot enter); the 0.40 px floor is a censored observation 'at or below'.
def emg_logpdf(x, mu, sd, lam):
    """log pdf of x = mu + c + eps, c ~ Exp(lam), eps ~ N(0, sd^2): log lam + lam (mu - x) + lam^2 sd^2 / 2 + log Phi((x - mu)/sd - lam sd)"""
    z = (x - mu) / sd
    return math.log(lam) + lam * (mu - x) + 0.5 * (lam * sd) ** 2 + L.norm_logcdf(z - lam * sd)


def emg_logcdf(x, mu, sd, lam):
    """log P(X <= x): Phi(z) - exp(lam (mu - x) + lam^2 sd^2 / 2) Phi(z - lam sd), z = (x - mu) / sd, in logs"""
    z = (x - mu) / sd
    l1 = L.norm_logcdf(z)
    l2 = lam * (mu - x) + 0.5 * (lam * sd) ** 2 + L.norm_logcdf(z - lam * sd)
    r = np.exp(np.minimum(l2 - l1, 0.0))
    return l1 + np.log(np.maximum(1.0 - r, 1e-300))


def emg_logsf(x, mu, sd, lam):
    """log P(X >= x) = log(1 - F(x))"""
    lf = emg_logcdf(x, mu, sd, lam)
    return np.log(np.maximum(1.0 - np.exp(lf), 1e-300))


EW_PIN = math.log2(0.40)  # RAW Edge Width floor (sensor px): readings at the floor are censored 'at or below'
Z_GATE = 3.0  # fine-band detection z for RAW Edge Width to enter


def readings3(f):
    """blur-like readings: Box Edges, Spectral Cutoff, RAW Edge Width (gated by the frame's own fine-band detection)"""
    x = L.readings_of(f)
    ew, tdf = f.get('ew_s'), f.get('tdf')
    x['ew'] = math.log2(ew) if (ew and ew > 0 and tdf is not None and 10.0**tdf >= Z_GATE) else None
    return x


def posterior3(f, K, use=('be', 'cut', 'ew')):
    """posterior of u with one-sided content excess per reading. K[r]: a, b, c (drift), o_jpeg, o_jpeg1 (Box Edges), sg, lam, hi (Box
    Edges ceiling); lam None -> plain Gaussian (v3)."""
    ln = math.log2(f['sn_ref'] / L.S0)
    x = readings3(f)
    logp = np.zeros_like(L.U_GRID)
    used = []
    for r in use:
        if x.get(r) is None or r not in K:
            continue
        k = K[r]
        mu = k['a'] + k['b'] * L.U_GRID + L.drift(k['c'], ln)
        if r == 'be' and (f.get('box_src') or 'raw') == 'jpeg':
            mu = mu + k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * L.U_GRID
        sd = L.sigma_of(k['sg'], ln)
        lam = k.get('lam')
        lo = L.X_NYQ if r == 'cut' else (EW_PIN if r == 'ew' else None)
        hi = k.get('hi') if r == 'be' else None
        xv = x[r]
        if lam is None:
            ll = L.loglik_reading(xv, mu, sd, lo, hi)
        elif lo is not None and xv <= lo + 1e-9:
            ll = emg_logcdf(lo, mu, sd, lam)
        elif hi is not None and xv >= hi - 1e-9:
            ll = emg_logsf(hi, mu, sd, lam)
        else:
            ll = emg_logpdf(xv, mu, sd, lam)
        logp = logp + ll
        used.append(r)
    if not used:
        return None
    p = np.exp(logp - logp.max())
    p /= p.sum()
    u_med = float(np.interp(0.5, np.cumsum(p), L.U_GRID))
    mean = float((p * L.U_GRID).sum())
    sd = float(math.sqrt(max((p * (L.U_GRID - mean) ** 2).sum(), 1e-12)))
    return dict(u_abs=u_med, sigma_u=sd * K.get('k_sig', 1.0), used=used, ln=ln)


def level3(f, K, use=('be', 'cut', 'ew')):
    st = L.evidence(f)
    po = posterior3(f, K, use)
    if po is None:
        return dict(state='none', S=None, u_abs=None, u_lim=None)
    ul = L.u_limit(f.get('airy'), po['ln'])
    S = None if st == 'noise-limited' else 100.0 * 2.0 ** -max(0.0, po['u_abs'] - ul)
    return dict(state=st, S=S, u_abs=po['u_abs'], sigma_u=po['sigma_u'], u_lim=ul, used=po['used'])


def _emg_check(seed=4):
    """numerical check of the EMG formulas against a Monte-Carlo sample, and of the 'follow the sharpest consistent reading' behaviour"""
    rng = np.random.default_rng(seed)
    mu, sd, lam = 0.3, 0.25, 1.5
    xs = mu + rng.exponential(1 / lam, 200000) + rng.normal(0, sd, 200000)
    for q in (0.0, 0.5, 1.0, 2.0):
        print(
            f'  EMG CDF at {q:.1f}: formula {math.exp(float(emg_logcdf(q, mu, sd, lam))):.4f}  Monte Carlo {np.mean(xs <= q):.4f}'
        )
    h, e = np.histogram(xs, bins=60, range=(-0.5, 3.5), density=True)
    c = 0.5 * (e[1:] + e[:-1])
    print(
        f'  EMG pdf max abs error vs histogram: {np.max(np.abs(np.exp(emg_logpdf(c, mu, sd, lam)) - h)):.3f} (peak {h.max():.2f})'
    )


def _synthetic_test():
    """the cutoff crossing of a power-law content through a Gaussian MTF in white noise, for several content amplitudes at FIXED blur.
    Per mode: signal power s(f) = A f^-alpha M(f)^2, noise power N per plane; a radial bin of n modes has z ~ sqrt(n / 2) s / N for s << N
    (G1 x G2: the product of the noises has sd N / sqrt(2) per mode), n ~ 2 pi f / df^2 df for a plane of side P (df = 1 / (2 P) cycles per
    sensor px). The crossing moves with A at fixed blur (the content floor) and log10 coarse z moves with A: the slope d x_cut / d c_zc
    at fixed blur is the g the fit should find. Closed form (derived): near the crossing log s falls with slope -(alpha + 8 pi^2 sg^2 f^2)
    per ln f, so d ln f_c / d ln A = 1 / (alpha + 8 pi^2 sg^2 f_c^2 - 1/2), and c_zc ~ log10 A: g = -log2(10) / (alpha + 8 pi^2 sg^2 f_c^2 - 1/2)"""
    P, alpha, sg, N = (
        120,
        2.5,
        0.6,
        1.0,
    )  # plane side (px), content exponent, system Gaussian sigma (sensor px), noise power
    df = 1.0 / (2 * P)
    f = (np.arange(NB) + 0.5) * (FMAX / NB)
    n = 2 * math.pi * f * (FMAX / NB) / df**2 / 2  # half plane
    print('A        log10 coarse z   x_cut   closed-form g at the crossing')
    pts = []
    for A in (1e-3, 3e-3, 1e-2, 3e-2, 1e-1):
        s = A * f**-alpha * np.exp(-((2 * math.pi * sg * f) ** 2))
        z = np.sqrt(n / 2) * s / N
        k = np.nonzero(z < 3)[0]
        fc = f[k[0]] if len(k) else FMAX
        m = f < F_COARSE
        zc = math.log10(np.sum(n[m] * s[m]) / math.sqrt(np.sum(n[m] * N**2 / 2)))
        g = -math.log2(10) / (alpha + 8 * math.pi**2 * sg**2 * fc**2 - 0.5)
        pts.append((zc, -math.log2(fc)))
        print(f'{A:7.0e}  {zc:6.2f}           {-math.log2(fc):5.2f}   {g:+.2f}')
    q = [(a, b) for a, b in pts if b > 2.0 + 1e-9]
    if len(q) >= 2:
        print(f'numerical slope d x_cut / d c_zc (unpinned points): {np.polyfit(*zip(*q), 1)[0]:+.2f}')


if __name__ == '__main__':
    _synthetic_test()
    _emg_check()
