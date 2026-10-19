# PROTOTYPE, not runtime code.
"""Three numeric checks of claims in the external report "Single-Shot RAW Sharpness Research" (2026-10-19 review).

1. Edge-width Cramer-Rao bound: the report's closed form (known amplitude, background and position) against the full
   bound with those three as nuisance parameters, and the report's example noise levels against the R5 Mark II noise
   lines measured here (KNOWLEDGE.md section 4 and 5u).
2. The report's multi-scale cross-gradient ratio R = E(s1) / E(s2) and its inversion sigma^2 = (s2^2 - R s1^2) / (R - 1):
   noise-free 1-D step and thin line, Gaussian blur sigma in sensor px.
3. Eigenvalues of the dual-green cross structure tensor on isotropic texture (no motion) with high-ISO noise:
   is the anisotropy noise-free, as the report says?

Units: sensor px for widths, DN for levels. numpy only. Run: .venv/bin/python -I <this file>
"""

import numpy as np

SQ2 = np.sqrt(2.0)


def erf(x):
    # Abramowitz-Stegun 7.1.26 (|error| < 1.5e-7); numpy has no erf
    s = np.sign(x)
    x = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * x)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(
        -x * x
    )
    return s * y


# ---------------------------------------------------------------- 1. Cramer-Rao bound of an erf edge width
def crlb_report(A, L, sn, sig):
    """Report's form: SD >= 2 pi^(1/4) sn sqrt(sig) / (A sqrt(L)); one sample per px across and along the edge."""
    return 2 * np.pi**0.25 * sn * np.sqrt(sig) / (A * np.sqrt(L))


def crlb_full(A, L, sn, sig, half_width=8.0, step=1.0):
    """Full bound with A, background B and edge position x0 unknown, on a finite window of +-half_width px across the
    edge, one sample per px (step), L samples along the edge. Fisher matrix by finite sums of the exact derivatives."""
    x = np.arange(-half_width, half_width + 1e-9, step) + 0.3  # sub-px offset: generic edge position
    g = np.exp(-(x**2) / (2 * sig**2)) / (np.sqrt(2 * np.pi) * sig)  # derivative of the blurred step
    d_sig = -A * x / sig * g  # dI/dsigma
    d_A = 0.5 * erf(x / (SQ2 * sig))  # dI/dA
    d_B = np.ones_like(x)  # dI/dB
    d_x0 = -A * g  # dI/dx0
    J = np.stack([d_sig, d_A, d_B, d_x0])
    F = L * (J @ J.T) / sn**2
    return np.sqrt(np.linalg.inv(F)[0, 0]), np.sqrt(1.0 / F[0, 0])


def check_crlb():
    print("1. erf edge width bound, A 100 DN, L 50 px, sigma 1.0 / 2.0 sensor px")
    # R5 Mark II noise lines (KNOWLEDGE 4, 5u): var = a m + b, m = 1000 DN above black
    lines = {"ISO 6400": (2.633 * 6.4, 1970.0), "ISO 12800": (34.8, 8827.0), "ISO 25600": (68.0, 34504.0)}
    for sig in (1.0, 2.0):
        for sn_lab, sn in (("report sn 14", 14.0), ("report sn 40", 40.0)):
            full, known = crlb_full(100, 50, sn, sig)
            print(
                f"   sigma {sig}  {sn_lab:13s}: report form {crlb_report(100, 50, sn, sig):.3f}  sampled, A/B/x0 known {known:.3f}"
                f"  A/B/x0 unknown {full:.3f} px"
            )
        for lab, (a, b) in lines.items():
            sn = np.sqrt(a * 1000 + b)
            full, known = crlb_full(100, 50, sn, sig)
            print(
                f"   sigma {sig}  R5II {lab} sn {sn:5.0f}: report form {crlb_report(100, 50, sn, sig):.3f}  unknown A/B/x0 {full:.3f} px"
            )
    # note: on one green plane the edge has half the samples per sensor px^2 of a full-res image: x sqrt(2) more again


# ---------------------------------------------------------------- 2. multi-scale cross-gradient ratio
def dog_energy(profile, dx, s):
    """Integrated squared derivative-of-Gaussian response (scale s, sensor px) of a 1-D profile sampled at dx."""
    n = len(profile)
    f = np.fft.rfftfreq(n, dx)  # cycles per sensor px
    H = 2j * np.pi * f * np.exp(-2 * np.pi**2 * s**2 * f**2)
    r = np.fft.irfft(np.fft.rfft(profile) * H, n)
    return np.sum(r**2) * dx


def blurred(kind, sig, x):
    if kind == "step":
        return 0.5 * erf(x / (SQ2 * sig))
    # thin line of width 0.3 px (below the pixel), blurred: a Gaussian of sigma hypot(sig, 0.3/sqrt(12))
    se = np.hypot(sig, 0.3 / np.sqrt(12))
    return np.exp(-(x**2) / (2 * se**2))


def check_ratio():
    print("2. multi-scale ratio R = E(s1)/E(s2), report inversion sigma^2 = (s2^2 - R s1^2)/(R - 1)")
    dx = 0.05
    x = np.arange(-200, 200, dx)
    for s1, s2 in ((0.8, 2.0), (1.6, 4.0)):
        print(f"   scales s1 {s1}, s2 {s2} sensor px")
        for kind in ("step", "line"):
            row = []
            for sig in (0.7, 1.0, 1.5, 2.5, 4.0):
                p = blurred(kind, sig, x)
                if kind == "step":  # make the step periodic-safe: subtract the ramp the FFT sees
                    p = p - np.linspace(p[0], p[-1], len(p))
                R = dog_energy(p, dx, s1) / dog_energy(p, dx, s2)
                est2 = (s2**2 - R * s1**2) / (R - 1)
                est = np.sqrt(est2) if est2 > 0 else float("nan")
                # integrated energy of a step goes as (sig^2 + s^2)^(-1/2): the matching inversion
                est2b = (s2**2 - R**2 * s1**2) / (R**2 - 1)
                row.append(f"{sig}->{est:.2f}/{np.sqrt(max(est2b, 0)):.2f}")
            print(f"     {kind:4s} true->report/sqrt-law: " + "  ".join(row))


# ---------------------------------------------------------------- 3. cross structure tensor anisotropy
def gauss_kernel_fft(n, s):
    f = np.fft.fftfreq(n)
    return np.exp(-2 * np.pi**2 * s**2 * (f[:, None] ** 2 + f[None, :] ** 2))


def check_tensor(seed=3):
    print("3. dual-green cross structure tensor, isotropic 1/f^2 texture, no motion, 16x16 plane-px tiles")
    rng = np.random.default_rng(seed)
    n = 256  # plane px (a 512 sensor px box)
    f = np.fft.fftfreq(n)
    fr = np.hypot(f[:, None], f[None, :])
    fr[0, 0] = 1.0
    spec = (rng.standard_normal((n, n)) + 1j * rng.standard_normal((n, n))) / fr  # amplitude 1/f: power 1/f^2
    spec[0, 0] = 0
    scene = np.real(np.fft.ifft2(spec * gauss_kernel_fft(n, 0.75)))  # blur 0.75 plane px = 1.5 sensor px
    scene *= 60.0 / scene.std()  # texture sd 60 DN
    fx = 2j * np.pi * f[None, :]
    fy = 2j * np.pi * f[:, None]
    gs = gauss_kernel_fft(n, 1.0)  # derivative scale 1 plane px

    def grads(img):
        F = np.fft.fft2(img) * gs
        return np.real(np.fft.ifft2(F * fx)), np.real(np.fft.ifft2(F * fy))

    for lab, sn in (("noise-free", 0.0), ("sn 137 (ISO 6400, m 1000)", 137.0), ("sn 326 (ISO 25600)", 326.0)):
        g1 = scene + sn * rng.standard_normal((n, n))
        g2 = scene + sn * rng.standard_normal((n, n))  # same positions here: the half-px shift is not the point
        ax1, ay1 = grads(g1)
        ax2, ay2 = grads(g2)
        jxx, jyy, jxy = ax1 * ax2, ay1 * ay2, 0.5 * (ax1 * ay2 + ay1 * ax2)
        an, neg = [], 0
        for i in range(0, n, 16):
            for j in range(0, n, 16):
                a, c, b = (
                    jxx[i : i + 16, j : j + 16].mean(),
                    jyy[i : i + 16, j : j + 16].mean(),
                    jxy[i : i + 16, j : j + 16].mean(),
                )
                tr, det = a + c, a * c - b * b
                disc = np.sqrt(max(tr * tr / 4 - det, 0))
                l1, l2 = tr / 2 + disc, tr / 2 - disc
                neg += l2 < 0
                an.append((l1 - l2) / max(abs(l1) + abs(l2), 1e-12))
        an = np.array(an)
        print(
            f"   {lab:28s}: anisotropy median {np.median(an):.2f}  p90 {np.quantile(an, 0.9):.2f}  lambda2 < 0 in {neg} of {an.size} tiles"
        )


if __name__ == "__main__":
    check_crlb()
    check_ratio()
    check_tensor()
