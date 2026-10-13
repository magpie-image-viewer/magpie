# PROTOTYPE, not runtime code.
"""Extreme-ISO ranking readings (ISO 12800 / 25600 / 51200, R5 Mark II): how much blur information each spectral band
of a fixed zone carries, and how precisely dual-pixel disparity could be measured.

Design note: notes/eagle/2026-10-14-extreme-noise-readings.md.

Model (all quantities relative to the mean signal m, i.e. relative contrast; frequencies f in cycles per SENSOR px,
u in cycles per G1-PLANE px, u = 2 f):
- Scene: relative contrast c(x) with isotropic power spectrum P(f) = A / f^2 (natural-image law) for f >= F_MIN.
- Optics: Gaussian base PSF sigma S0 sensor px (lens + 4-spot OLPF + pixel box, approximated) times a uniform blur disc
  of diameter D sensor px (thin-lens defocus), OTF 2 J1(pi D f) / (pi D f).
- Sampling: G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j); G2 is phase-shifted onto the G1 positions; S = G1 + G2s.
  Aliases (k = integer vector) of the plane sampling with kx + ky even add in S, odd ones cancel.
- Noise: per green sample var = a m + b (DN^2) from the ladder medians (card-1014 field-out, raw_a_used and raw_bg,
  m = raw_mw median 1060 DN); white, independent between G1 and G2 (the green-pair rule).
- Within a stack the scene is the SAME in every frame, so a band-power estimate varies between frames only through the
  noise: conditional on the scene s, var(|s + n|^2) = 2 |s|^2 N + N^2 per complex bin.

Estimators compared, per band:
- auto: mean over the band of |X_S|^2 - N_S with a pooled (exact) noise power N_S (Green Detail form);
- auto_eps: the same with a per-frame relative noise-model error of sd EPS (a fitted per frame, not pooled);
- cross: mean of Re(X_G1 conj X_G2s) (G1 x G2 cross spectrum, no noise model);
- fisher: the best linear combination of per-bin powers for one pair (D1, D2): an information ceiling for any
  spectral-power reading of that zone.

Checks (run the file): (1) band-power mean and sd across noise draws on a fixed simulated scene against the analytic
values; (2) expected Green Detail in focus against the ladder medians (calibrates A); (3) the dual-pixel shift estimator
sd against its Cramer-Rao bound. numpy only.
"""

import math

import numpy as np

# ---------------------------------------------------------------- constants (assumptions are marked)
M_DN = 1060.0  # mean green signal above black in the ladder AF boxes (raw_mw median, all ISO), DN
NOISE = {  # ISO: (a, b) ladder medians (raw_a_used, raw_bg), DN and DN^2; card-1014 field-out
    6400: (17.8, 2196.0),
    12800: (34.8, 8827.0),
    25600: (68.0, 34504.0),
    51200: (131.8, 115353.0),
}
S0 = 0.75  # base PSF sigma, sensor px (ASSUMPTION: KNOWLEDGE section 7 in-focus floor 0.7-0.8)
F_MIN = 1.0 / 400.0  # lowest scene frequency, cycles per sensor px (ASSUMPTION)
OCTAVES = [(0.125, 0.25), (0.0625, 0.125), (0.03125, 0.0625), (0.015625, 0.03125), (0.0078125, 0.015625)]
EPS = 0.01  # sd of a per-frame relative noise-model error (KNOWLEDGE 4: per-frame a se 0.3-3 %)
ALPHA_DP = 4.0 / (3.0 * math.pi)  # dual-pixel disparity per unit blur-disc diameter, full circular pupil (derived)


def bessel_j1(x):
    """J1(x) by its integral form (1/pi) int_0^pi cos(t - x sin t) dt; trapezoid, 400 nodes"""
    t = np.linspace(0.0, math.pi, 401)
    x = np.asarray(x, dtype=float)
    vals = np.cos(t[None, :] - x.reshape(-1, 1) * np.sin(t)[None, :])
    return (np.trapezoid(vals, t, axis=1) / math.pi).reshape(x.shape)


_X_TAB = np.linspace(0.0, 400.0, 80001)  # table of 2 J1(x) / x, step 0.005 (interpolated; J1 by its integral form)


def _j1_table():
    out = np.ones_like(_X_TAB)
    for i in range(0, len(_X_TAB), 20000):
        x = _X_TAB[i : i + 20000]
        nz = x > 1e-9
        out[i : i + 20000][nz] = 2.0 * bessel_j1(x[nz]) / x[nz]
    return out


_AIRY_TAB = None


def disc_otf(f, d):
    """OTF of a uniform disc of diameter d sensor px at radial frequency f (cycles per sensor px): 2 J1(x) / x, x = pi d f"""
    global _AIRY_TAB
    if _AIRY_TAB is None:
        _AIRY_TAB = _j1_table()
    x = math.pi * d * np.asarray(f, dtype=float)
    return np.interp(x, _X_TAB, _AIRY_TAB)


def mtf2(f, d):
    """squared system MTF: Gaussian base S0 times the defocus disc d"""
    return np.exp(-4.0 * math.pi**2 * S0**2 * f**2) * disc_otf(f, d) ** 2


def scene_psd(f, amp):
    """relative-contrast power per (cycle per sensor px)^2"""
    return np.where(f >= F_MIN, amp / np.maximum(f, F_MIN) ** 2, 0.0)


def noise_rel(iso):
    """relative noise variance of one green sample at the mean signal, and the shot share of it"""
    a, b = NOISE[iso]
    v = a * M_DN + b
    return v / M_DN**2, a * M_DN / v


# ---------------------------------------------------------------- per-bin expectations on the G1-plane DFT grid
def plane_grid(zone_px, half=True):
    """DFT frequencies of the G1 plane of a zone_px x zone_px sensor zone (cycles per plane px), Nyquist row/col dropped;
    half=True keeps one half-plane (independent complex bins)"""
    n = zone_px // 2
    u = np.fft.fftfreq(n)
    ux, uy = np.meshgrid(u, u)
    keep = (np.abs(ux) < 0.5 - 1e-9) & (np.abs(uy) < 0.5 - 1e-9)
    if half:
        keep &= (ux > 0) | ((ux == 0) & (uy > 0))
    return ux[keep], uy[keep], n


def per_bin_signal(ux, uy, d, amp, kmax=1):
    """expected per-bin powers (relative units, DFT normalised by 1/n): S1 of G1 alone, Ssum of G1 + G2s, Scross of
    Re(G1 conj G2s). Alias k adds to the sum when kx + ky is even and cancels when odd; in the cross it enters with
    sign (-1)^(kx + ky)."""
    s1 = np.zeros_like(ux)
    ssum = np.zeros_like(ux)
    scr = np.zeros_like(ux)
    for kx in range(-kmax, kmax + 1):
        for ky in range(-kmax, kmax + 1):
            f = np.hypot(ux + kx, uy + ky) / 2.0  # sensor frequency of this alias
            p = scene_psd(f, amp) * mtf2(f, d) / 4.0  # plane-unit density = sensor density / 4 (variance kept)
            s1 += p
            sign = 1.0 if (kx + ky) % 2 == 0 else -1.0
            ssum += (1.0 + sign) ** 2 * p
            scr += sign * p
    return s1, ssum, scr


def band_mask(ux, uy, band):
    f = np.hypot(ux, uy) / 2.0
    return (f >= band[0]) & (f < band[1])


def band_stats(iso, zone_px, d, amp, band, eps=0.0):
    """mean and conditional sd (frame to frame, same scene) of the band power for the auto (sum) and cross estimators"""
    ux, uy, _ = plane_grid(zone_px)
    m = band_mask(ux, uy, band)
    nrel, shot = noise_rel(iso)
    _, ssum, scr = per_bin_signal(ux[m], uy[m], d, amp)
    k = m.sum()
    nsum = 2.0 * nrel  # noise power of G1 + G2s per bin (the phase shift is unitary)
    v_auto = np.sum(2.0 * ssum * nsum + nsum**2) / k**2 + (eps * shot * nsum) ** 2
    v_cross = np.sum(scr * nrel + nrel**2 / 2.0) / k**2  # var Re(x1 x2*) | s = |s|^2 N/2 + |s|^2 N/2 + N^2/2
    return dict(k=int(k), auto=ssum.mean(), sd_auto=math.sqrt(v_auto), cross=scr.mean(), sd_cross=math.sqrt(v_cross))


def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def pair_acc_band(iso, zone_px, d1, d2, amp, band, eps=0.0, kind="auto"):
    a1 = band_stats(iso, zone_px, d1, amp, band, eps)
    a2 = band_stats(iso, zone_px, d2, amp, band, eps)
    delta = a1[kind] - a2[kind]
    return phi(delta / math.hypot(a1["sd_" + kind], a2["sd_" + kind]))


def pair_acc_fisher(iso, zone_px, d1, d2, amp, fmax=0.25):
    """best linear statistic of per-bin powers for this pair (auto form, pooled noise): d'^2 = sum dS^2 / (v1 + v2)"""
    ux, uy, _ = plane_grid(zone_px)
    m = np.hypot(ux, uy) / 2.0 < fmax
    nrel, _ = noise_rel(iso)
    nsum = 2.0 * nrel
    _, s_a, _ = per_bin_signal(ux[m], uy[m], d1, amp)
    _, s_b, _ = per_bin_signal(ux[m], uy[m], d2, amp)
    v = (2 * s_a * nsum + nsum**2) + (2 * s_b * nsum + nsum**2)
    return phi(math.sqrt(np.sum((s_a - s_b) ** 2 / v)))


def gd_expected(iso, d, amp):
    """expected Green Detail gd_z = sum w Ssum / sum w Nsum, w = |1 - Gauss(sigma 1 plane px)|^2 (field/regdetail.py)"""
    ux, uy, _ = plane_grid(480)
    nrel, _ = noise_rel(iso)
    _, ssum, _ = per_bin_signal(ux, uy, d, amp)
    w = (1.0 - np.exp(-2.0 * math.pi**2 * (ux**2 + uy**2))) ** 2
    return float(np.sum(w * ssum) / np.sum(w * 2.0 * nrel))


# ---------------------------------------------------------------- dual-pixel disparity: Cramer-Rao bound
def dp_shift_sd(iso, zone_px, d, amp, extra_read=True):
    """sd (sensor px) of the horizontal A-B shift from both green planes of a zone. Each half image carries m/2; B = (A+B)
    - A carries the read noise of both readouts when extra_read (ASSUMPTION). Gradient energy uses the full-disc OTF as a
    stand-in for the half-disc (ASSUMPTION; same scale). Per plane var(delta) = (vA + vB) / sum_u (2 pi ux)^2 S(u) over
    all DFT bins; two planes combined. Returned in sensor px (x 2)."""
    a, b = NOISE[iso]
    mh = M_DN / 2.0
    va = (a * mh + b) / mh**2
    vb = (a * mh + (2.0 * b if extra_read else b)) / mh**2
    ux, uy, n = plane_grid(zone_px)
    s1, _, _ = per_bin_signal(ux, uy, d, amp, kmax=0)
    grad_energy = 2.0 * np.sum((2.0 * math.pi * ux) ** 2 * s1)  # both half-planes of the DFT
    var_plane = (va + vb) / grad_energy
    return 2.0 * math.sqrt(var_plane / 2.0)


def dp_pair_acc(iso, zone_px, d1, d2, amp):
    s1 = dp_shift_sd(iso, zone_px, d1, amp)
    s2 = dp_shift_sd(iso, zone_px, d2, amp)
    return phi(ALPHA_DP * abs(d2 - d1) / math.hypot(s1, s2))


# ---------------------------------------------------------------- simulation checks
def make_scene(n_sensor, amp, rng):
    """one relative-contrast realisation on the sensor grid (periodic), spectrum P(f) = amp / f^2; returns its DFT"""
    f = np.fft.fftfreq(n_sensor)
    fx, fy = np.meshgrid(f, f)
    fr = np.hypot(fx, fy)
    w = rng.standard_normal((n_sensor, n_sensor))
    return np.fft.fft2(w) * np.sqrt(scene_psd(fr, amp)), fr, fx


def render(field, fr, d):
    return np.real(np.fft.ifft2(field * np.sqrt(mtf2(fr, d))))


def green_planes(img):
    return img[0::2, 1::2], img[1::2, 0::2]  # G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j)


def g2_shifted_dft(g2):
    """DFT (normalised 1/n) of G2 moved onto the G1 positions. G2[i, j] sits at G1[i, j] + (+0.5 row, -0.5 col) plane px,
    i.e. G2(p) = x(p + delta); G2s(p) = G2(p - delta), whose DFT is G2(u) exp(-2 pi i u . delta)."""
    n = g2.shape[0]
    u = np.fft.fftfreq(n)
    ux, uy = np.meshgrid(u, u)
    ph = np.exp(-2j * math.pi * (uy * 0.5 + ux * (-0.5)))
    return np.fft.fft2(g2) * ph / n


def sim_band_power(iso, zone_px, d, amp, band, n_draws=60, seed=3):
    rng = np.random.default_rng(seed)
    field, fr, _ = make_scene(zone_px, amp, rng)
    c = render(field, fr, d)
    a, b = NOISE[iso]
    mean_img = M_DN * (1.0 + c)
    nrel, _ = noise_rel(iso)
    n = zone_px // 2
    u = np.fft.fftfreq(n)
    ux, uy = np.meshgrid(u, u)
    keep = (np.abs(ux) < 0.5 - 1e-9) & (np.abs(uy) < 0.5 - 1e-9)
    f = np.hypot(ux, uy) / 2.0
    m = keep & (f >= band[0]) & (f < band[1])
    autos, crosses = [], []
    var = a * np.maximum(mean_img, 0) + b
    for _ in range(n_draws):
        noisy = mean_img + rng.standard_normal(mean_img.shape) * np.sqrt(var)
        g1, g2 = green_planes(noisy / M_DN)
        x1 = np.fft.fft2(g1) / n
        x2 = g2_shifted_dft(g2)
        autos.append(np.mean(np.abs(x1[m] + x2[m]) ** 2) - 2.0 * nrel)
        crosses.append(np.mean(np.real(x1[m] * np.conj(x2[m]))))
    return np.mean(autos), np.std(autos), np.mean(crosses), np.std(crosses)


def sim_dp_shift(iso, zone_px, d, amp, n_draws=40, seed=5):
    """A and B = the same blurred scene shifted by -/+ delta/2 (pure-shift stand-in for the half-disc pair), half signal
    each, Gaussian noise of the Poisson-Gaussian variance; shift by Gauss-Newton on the cross-power phase (weights |XA XB|),
    per green plane, averaged. Returns mean and sd of the estimate (sensor px), the truth and the CRB."""
    rng = np.random.default_rng(seed)
    field, fr, fx = make_scene(zone_px, amp, rng)
    true = ALPHA_DP * d  # sensor px
    a, b = NOISE[iso]
    base = field * np.sqrt(mtf2(fr, d))
    ia = 0.5 * M_DN * (1 + np.real(np.fft.ifft2(base * np.exp(-2j * math.pi * fx * (-true / 2)))))
    ib = 0.5 * M_DN * (1 + np.real(np.fft.ifft2(base * np.exp(-2j * math.pi * fx * (+true / 2)))))
    est = []
    for _ in range(n_draws):
        na = ia + rng.standard_normal(ia.shape) * np.sqrt(a * np.maximum(ia, 0) + b)
        nb = ib + rng.standard_normal(ib.shape) * np.sqrt(a * np.maximum(ib, 0) + 2 * b)
        shifts = []
        for pa, pb in zip(green_planes(na), green_planes(nb)):
            n = pa.shape[0]
            u = np.fft.fftfreq(n)
            ux, _ = np.meshgrid(u, u)
            cp = np.fft.fft2(pb - pb.mean()) * np.conj(np.fft.fft2(pa - pa.mean()))  # phase -2 pi ux delta
            # horizontal cross-correlation C(delta) = Re sum_u cp(u) exp(2 pi i ux delta): sum over uy first, then a
            # grid search over delta (plane px) and a parabolic refinement of the peak (no phase unwrapping needed)
            # ML (generalised cross-correlation) weight per bin: w = S / (vA vB + S (vA + vB)), S the expected signal
            # power per bin of a half image. ORACLE here (S from the model); in practice S from the burst median spectrum.
            uxx, uyy = np.meshgrid(u, u)
            s_bin, _, _ = per_bin_signal(uxx.ravel(), uyy.ravel(), d, amp, kmax=0)
            mh = 0.5 * M_DN
            s_dn = s_bin.reshape(uxx.shape) * n * n * mh**2  # unnormalised DFT, DN^2 per bin
            va_bin = n * n * (a * mh + b)
            vb_bin = n * n * (a * mh + 2 * b)
            w = s_dn / (va_bin * vb_bin + s_dn * (va_bin + vb_bin))
            c1 = (cp * w).sum(axis=0)  # function of ux only
            grid = np.arange(-12.0, 12.0, 0.02)
            corr = np.real(np.exp(2j * math.pi * np.outer(grid, u)) @ c1)
            i = int(np.argmax(corr[1:-1])) + 1
            y0, y1, y2 = corr[i - 1], corr[i], corr[i + 1]
            dlt = -grid[i] + 0.0  # sign: B is A moved by +delta, so the peak sits at -delta in this convention
            dlt = -(grid[i] + 0.02 * 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2))
            shifts.append(dlt * 2.0)  # plane px to sensor px
        est.append(np.mean(shifts))
    return float(np.mean(est)), float(np.std(est)), true, dp_shift_sd(iso, zone_px, d, amp)


# ---------------------------------------------------------------- report
def main():
    # (2) calibrate A on the ladder: in-focus (|c| < 1.5 px) median gd_z 0.826 / 0.198 / 0.063 at ISO 6400 / 12800 / 25600
    obs = {6400: 0.826, 12800: 0.198, 25600: 0.063}
    amps = {iso: obs[iso] / gd_expected(iso, 1.0, 1.0) for iso in obs}
    print("A fitted per ISO from in-focus gd_z:", {k: "%.2e" % v for k, v in amps.items()})
    amp = float(np.exp(np.mean(np.log(list(amps.values())))))
    print("A used (geometric mean) %.2e; predicted in-focus gd_z at 51200 %.3f" % (amp, gd_expected(51200, 1.0, amp)))
    for iso in (12800, 25600, 51200):
        print(
            "  gd_z expected vs D 1/3/6/12/24 at %d:" % iso,
            [round(gd_expected(iso, d, amp), 4) for d in (1, 3, 6, 12, 24)],
        )

    print("\ncheck (1): band power, analytic vs simulated (fixed scene, 60 noise draws), ISO 25600, 288 px, D 3")
    for band in OCTAVES[:4]:
        st = band_stats(25600, 288, 3.0, amp, band)
        sm = sim_band_power(25600, 288, 3.0, amp, band)
        print(
            "  band %.4f-%.4f K %4d: auto %.2e sd %.2e | sim %.2e sd %.2e ; cross %.2e sd %.2e | sim %.2e sd %.2e"
            % (
                band[0],
                band[1],
                st["k"],
                st["auto"],
                st["sd_auto"],
                sm[0],
                sm[1],
                st["cross"],
                st["sd_cross"],
                sm[2],
                sm[3],
            )
        )

    print("\ncheck (3): dual-pixel shift (sensor px), sim vs CRB, 288 px")
    for iso, d in ((25600, 3.0), (25600, 12.0), (51200, 6.0)):
        m_est, sd_est, true, crb = sim_dp_shift(iso, 288, d, amp)
        print("  ISO %d D %4.1f: true %.3f est %.3f sd %.4f, CRB %.4f" % (iso, d, true, m_est, sd_est, crb))

    pairs = [(1.0, 2.5), (2.5, 4.0), (4.0, 6.0), (6.0, 9.0), (9.0, 13.5), (13.5, 20.0), (20.0, 30.0), (30.0, 45.0)]
    for zone in (288, 576):
        for iso in (12800, 25600, 51200):
            print("\nzone %d px, ISO %d: pair accuracy per blur step D1 -> D2 (sensor px)" % (zone, iso))
            print("  pair       " + " ".join("o%.4f" % b[0] for b in OCTAVES) + "  fine_x fine_e fisher     dp")
            for d1, d2 in pairs:
                row = [pair_acc_band(iso, zone, d1, d2, amp, b) for b in OCTAVES]
                cr = pair_acc_band(iso, zone, d1, d2, amp, OCTAVES[0], kind="cross")
                ee = pair_acc_band(iso, zone, d1, d2, amp, OCTAVES[0], eps=EPS)
                fi = pair_acc_fisher(iso, zone, d1, d2, amp)
                dp = dp_pair_acc(iso, zone, d1, d2, amp)
                print(
                    "  %4.1f-%4.1f " % (d1, d2)
                    + " ".join("%7.3f" % x for x in row)
                    + "  %6.3f %6.3f %6.3f %6.3f" % (cr, ee, fi, dp)
                )
    print("\ndual-pixel shift sd (sensor px) at D 1 / 3 / 12 / 48:")
    for zone in (288, 576):
        for iso in (12800, 25600, 51200):
            print("  %d px ISO %d:" % (zone, iso), [round(dp_shift_sd(iso, zone, d, amp), 3) for d in (1, 3, 12, 48)])


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["dp"]:
        amp = 1.35e-3
        for iso, d in ((25600, 3.0), (25600, 12.0), (51200, 6.0)):
            print(
                "ISO %d D %4.1f: true %.3f est %.3f sd %.4f, CRB %.4f"
                % (
                    (iso, d)
                    + sim_dp_shift(iso, 288, d, amp)[2:3]
                    + sim_dp_shift(iso, 288, d, amp)[0:2]
                    + (dp_shift_sd(iso, 288, d, amp),)
                )
            )
    else:
        main()
