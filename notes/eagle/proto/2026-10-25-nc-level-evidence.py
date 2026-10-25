"""PROTOTYPE, not runtime code. eagle 2026-10-25, noise-confidence design (notes/eagle/2026-10-25-noise-confidence.md).

Level Evidence: can a frame tell, from its own data, whether a missing fine-scale reading means "blurred" or "noise-limited"?

Problem. When the fine band of the G1 x G2 cross spectrum is not detected (z_f < 3), the frame either has no fine detail (it is
defocused) or its fine detail is under the noise. Only the first is evidence of blur. The difference is what an IN-FOCUS version of
the same frame would show: its expected fine-band SNR z_f_exp. If z_f_exp >= 3 and the frame shows z_f < 3, the frame is blurred
(blur-evidenced: confidently not sharp). If z_f_exp < 3, a sharp frame would look the same: the frame is noise-limited (no level at
this noise; the shipped fallback S is then the noise prior b0 + b_Ln Ln, a direct noise penalty).

Estimator of z_f_exp from the frame alone:
  1. the coarse band C (0.01-0.04 cy/px) of the cross spectrum is nearly blur-invariant for the blurs that decide the level (a disc of
     D px attenuates f by |2 J1(pi D f)/(pi D f)|: at f 0.03, D 4 px -> 0.86), so its signal power P_C estimates the content;
  2. extrapolate to the fine band F (0.20-0.35) with a power law P(f) ~ f^-alpha and the in-focus system MTF M_sys(f) (pixel aperture
     + lens at focus; here a Gaussian of sd 0.4 px), using the STEEPEST plausible content slope alpha_max (3.5: the eye boxes of 5bm;
     natural-image stacks 2.4), so the expectation is conservative: a frame is called blur-evidenced only if even smooth content
     would have shown fine detail when sharp;
  3. z_f_exp = expected fine signal sum / sd of the fine-band cross sum under the frame's noise (the null sd, from the noise line;
     here computed exactly from the known noise).
Synthetic test: 1/f^alpha texture (alpha drawn in 2..3.5), Gaussian blur b, Poisson-Gaussian noise; two independent noise copies
(G1, G2 stand-ins). Report the state against the truth (sharp: b <= 0.6 px; soft: b >= 1.5 px) over a grid of noise levels.
Units: px of the synthetic plane, cycles per px, DN."""

import numpy as np

N = 192
BANDS = dict(C=(0.01, 0.04), M=(0.08, 0.16), F=(0.20, 0.35))
ALPHA_MAX = 3.5
SYS_SD = 0.4  # px: the in-focus system blur (Gaussian sd) assumed by the extrapolation


def freq(n=N):
    return np.hypot(np.fft.fftfreq(n)[None, :], np.fft.fftfreq(n)[:, None])


def scene(rng, alpha, contrast, n=N):
    f = freq(n)
    f[0, 0] = 1.0
    amp = f ** (-alpha / 2.0)
    amp[0, 0] = 0
    spec = amp * (rng.standard_normal((n, n)) + 1j * rng.standard_normal((n, n)))
    t = np.real(np.fft.ifft2(spec))
    return 1000.0 * (1.0 + contrast * t / t.std())  # DN above black


def blur(img, sd):
    f2 = freq(img.shape[0]) ** 2
    return np.real(np.fft.ifft2(np.fft.fft2(img) * np.exp(-2 * np.pi**2 * sd**2 * f2)))


def cross_bands(g1, g2, var):
    """per band: signal sum S of Re(G1 G2*) and its null sd under independent noise of variance var (white), Hann window"""
    n = g1.shape[0]
    w = np.outer(np.hanning(n), np.hanning(n))
    F1, F2 = np.fft.fft2((g1 - g1.mean()) * w), np.fft.fft2((g2 - g2.mean()) * w)
    cr = np.real(F1 * np.conj(F2))
    f = freq(n)
    # null: Re(n1 n2*) per bin has variance (sum w^2 var)^2 / 2 (independent complex Gaussians, Hermitian pairs counted twice)
    s2 = (w**2).sum() * var
    out = {}
    for k, (lo, hi) in BANDS.items():
        m = (f >= lo) & (f < hi)
        out[k] = (cr[m].sum(), np.sqrt(m.sum() * s2**2 / 2.0 * 2.0), m)
    return out, f


def expected_fine_snr(bands, f):
    """z_f_exp: the coarse-band signal extrapolated to the fine band with f^-alpha_max and the in-focus system MTF^2"""
    sC, _sdC, mC = bands['C']
    _sF, sdF, mF = bands['F']
    mtf2 = lambda x: np.exp(-4 * np.pi**2 * SYS_SD**2 * x**2)
    shape = lambda x: np.maximum(x, 1e-6) ** (-ALPHA_MAX) * mtf2(x)
    scale = sC / shape(f[mC]).sum()
    return scale * shape(f[mF]).sum() / sdF


def classify(g1, g2, var):
    b, f = cross_bands(g1, g2, var)
    zf = b['F'][0] / b['F'][1]
    zexp = expected_fine_snr(b, f)
    if zf >= 3:
        return 'fine detail seen', zf, zexp
    return ('blur-evidenced' if zexp >= 3 else 'noise-limited'), zf, zexp


def main():
    rng = np.random.default_rng(7)
    print('PROTOTYPE Level Evidence (synthetic). Rows: noise read sd r (DN); columns: share of frames per state')
    print(
        f'{"r DN":>6} {"truth":>6} {"n":>4} {"fine seen":>10} {"blur-evid.":>11} {"noise-lim.":>11} {"z_f med":>8} {"z_f_exp med":>12}'
    )
    for r in (2.0, 10.0, 40.0, 120.0):
        for truth, blurs in (('sharp', (0.3, 0.6)), ('soft', (1.5, 3.0))):
            res = []
            for _ in range(40):
                alpha = rng.uniform(2.0, 3.5)
                c = scene(rng, alpha, rng.uniform(0.05, 0.3))
                b = rng.uniform(*blurs)
                clean = blur(c, np.hypot(b, SYS_SD))
                var = clean.mean() * 1.0 + r**2  # a = 1 DN/DN shot slope, flat variance for the null (prototype)
                sd = np.sqrt(np.maximum(clean, 0) * 1.0 + r**2)
                g1 = clean + sd * rng.standard_normal(clean.shape)
                g2 = clean + sd * rng.standard_normal(clean.shape)
                res.append(classify(g1, g2, var))
            st = [x[0] for x in res]
            print(
                f'{r:6.0f} {truth:>6} {len(st):4d} {st.count("fine detail seen") / len(st):10.2f} {st.count("blur-evidenced") / len(st):11.2f} '
                f'{st.count("noise-limited") / len(st):11.2f} {np.median([x[1] for x in res]):8.1f} {np.median([x[2] for x in res]):12.1f}'
            )
    print(
        'Read: a "sharp" frame must never be blur-evidenced (that would be a false soft call); at high noise sharp and soft frames'
    )
    print('should both move to noise-limited (no level), not to a level.')


if __name__ == '__main__':
    main()
