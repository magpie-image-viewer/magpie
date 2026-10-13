# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy only.
"""Alias Meter: how much scene detail lies beyond the Bayer-plane Nyquist limit, from the two green planes G1 and G2.

Observation model
-----------------
Sensor-resolution scene radiance s(x) (x in sensor px), blurred by the lens + defocus + motion PSF, the 4-spot OLPF and
the pixel aperture, then sampled: G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j) (RGGB; the real offsets come from the file's
CFA phase). Each green plane is a lattice of period 2 sensor px, so its own Nyquist limit is 0.25 cycles per sensor px
along each axis. Noise: independent per sample, var = a m + b (DN^2, m = signal above black).

What G1 - G2 measures (derived; checked numerically by synthetic_check below)
------------------------------------------------------------------------------
Shift G2 by half a plane px in each axis onto the G1 positions with a band-limited interpolator (it assumes the plane's
content lies inside the square |f_x|, |f_y| < 0.25 cyc/sensor px). A scene component at sensor frequency f folds in each
plane to f' = f - k/2, k in {(0,0), (1,0), (0,1), (1,1)} (cycles per sensor px). The interpolator applies the phase of f'
instead of f; the residual phase over the G1-G2 offset delta = (+-1, +-1) sensor px is exp(i pi k . delta):
  k = (0,0): 1        (in-band content: G1 and the shifted G2 agree)
  k = (1,1): +1       (beyond Nyquist on both axes: agree, invisible to the difference)
  k = (1,0), (0,1): -1 (beyond the plane Nyquist on ONE axis: G1 and the shifted G2 have opposite sign)
So with G1 = B + A + n1 and G2s = B - A + n2s (B: content that agrees, A: one-axis alias content):
  D = G1 - G2s = 2 A + (n1 - n2s)        E[D^2] = 4 |A|^2 + var1 + var2s
  S = G1 + G2s = 2 B + (n1 + n2s)
The noise-free excess of D is pure scene content at 0.25-0.5 cycles per sensor px along one axis: the "maze" a demosaic
cannot place. It needs a sharp lens, sharp focus and a weak enough OLPF (4-spot, spot spacing about 1 px: MTF cos(pi f),
zero at 0.5, 0.59 at 0.3, 0.38 at 0.375 cycles per sensor px).

Readings (all on a region of the two planes; units DN^2 unless stated)
  E_D  = mean(Dc^2) - mean(var_D)           Dc: D after removing a G1/G2 gain + offset mismatch (regression on the
                                            local mean of S); var_D per px from the noise model
  E_S  = mean(hp(S)^2) - mean(var_hpS)      hp: S minus its Gaussian blur (sigma 1 plane px): the in-band fine detail
  A1 alias z     = E_D / mean(var_D)        noise-normalised alias power (depends on contrast and ISO)
  A2 alias ratio = E_D / E_S                alias power over in-band fine power: a ratio of the MTF beyond Nyquist to
                                            the MTF just below it (contrast cancels); falls with blur
  A3 local ratio = sum E_D / sum E_S over the tiles of the top quarter by E_S (the most detailed tiles: no area dilution)
Standard errors: jackknife over 16 x 16 plane-px tiles.

Run `python 2026-10-14-alias-meter.py` for the synthetic check (blurred 1/f texture through OLPF + pixel aperture,
Poisson-Gaussian noise, several ISO levels; and a pure-noise null).
"""

import math

import numpy as np

# --------------------------------------------------------------------------------------------------------------------
# interpolation of a plane by +-half a plane px


def half_shift_taps(s, n=8):
    """taps h[m], m = -n+1 .. n, of a Lanczos-windowed sinc that samples a plane at index i + s (s = +-0.5 plane px):
    out[i] = sum_m P[i + m] h[m]. The sum of the taps is 1 (DC kept)"""
    m = np.arange(-n + 1, n + 1, dtype=float)
    x = s - m  # distance of the wanted point to sample i + m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):
    """P sampled at index + s along axis (reflect padding at the borders)"""
    m, h = half_shift_taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (-m[0], m[-1])
    Q = np.pad(P, pad, mode='reflect')
    out = np.zeros_like(P, dtype=float)
    L = P.shape[axis]
    for mi, hi in zip(m, h):
        sl = [slice(None), slice(None)]
        sl[axis] = slice(mi - m[0], mi - m[0] + L)
        out += hi * Q[tuple(sl)]
    return out


def g2_on_g1(G2, off):
    """G2 (same index grid as G1) resampled onto the G1 positions. off = (row, col) offset of the G2 grid relative to G1
    in plane px (each +-0.5): the G1 sample (i, j) sits at G2 index (i - off_r, j - off_c)"""
    Q = shift_axis(G2, -off[0], 0)
    return shift_axis(Q, -off[1], 1)


def noise_gain_shift():
    """variance gain of white noise through the separable half-px interpolator: (sum h^2)^2"""
    _, h = half_shift_taps(0.5)
    return float((h**2).sum() ** 2)


# --------------------------------------------------------------------------------------------------------------------
# small filters


def box_mean(x, r):
    """(2r+1)^2 box mean with reflect padding"""
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.cumsum(np.cumsum(p, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def gauss_blur(x, sigma):
    r = int(math.ceil(3 * sigma))
    t = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    g /= g.sum()
    p = np.pad(x, r, mode='reflect')
    y = sum(g[k] * p[k : k + x.shape[0], :] for k in range(2 * r + 1))
    return sum(g[k] * y[:, k : k + x.shape[1]] for k in range(2 * r + 1))


def hp_noise_gain(sigma=1.0):
    """variance gain of white noise through x - gauss_blur(x, sigma): 1 - 2 g0 + sum g^2 (2-D, separable)"""
    r = int(math.ceil(3 * sigma))
    t = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (t / sigma) ** 2)
    g /= g.sum()
    g2 = np.outer(g, g)
    return float(1 - 2 * g2[r, r] + (g2**2).sum())


# --------------------------------------------------------------------------------------------------------------------
# the reading


def alias_maps(G1, G2, off, a, b, white_mb=None, margin=10):
    """per-px maps on the common interior. G1, G2: black-subtracted green planes (DN), same index grid; off: G2 offset
    (plane px); a, b: noise model (DN^2 per DN, DN^2); white_mb: white minus black (DN) for the saturation mask.
    -> dict(D, S, hpS, varD, varS_hp, ok) cropped by margin plane px on each side"""
    G2s = g2_on_g1(G2, off)
    D = G1 - G2s
    S = G1 + G2s
    m = np.maximum(box_mean(S / 2, 2), 0.0)  # local signal above black, DN
    v = a * m + b  # per-plane noise variance, DN^2
    gs = noise_gain_shift()
    varD = v * (1 + gs)
    # G1/G2 gain and offset mismatch (green imbalance; Section 4: -0.26 .. +0.39 %): it leaks the baseband into D. Remove
    # it by a regression of D on the local mean of S over the region (two numbers; alias content has no such
    # low-frequency correlation with the brightness)
    Lm = box_mean(S, 3)
    sl = (slice(margin, -margin), slice(margin, -margin))
    X = np.stack([np.ones_like(Lm[sl]).ravel(), Lm[sl].ravel()], 1)
    coef, *_ = np.linalg.lstsq(X, D[sl].ravel(), rcond=None)
    Dc = D - coef[0] - coef[1] * Lm
    # also take off the local (7x7) mean of D: any slowly varying mismatch (vignetting of the green ratio, C-RAW LL drift)
    Dc = Dc - box_mean(Dc, 3)
    varD_c = varD * (1 - 2 / 49 + 1 / 49)  # the local-mean removal takes 1/49 of white noise variance off (approx.)
    hpS = S - gauss_blur(S, 1.0)
    varS_hp = v * (1 + gs) * hp_noise_gain(1.0)
    ok = np.ones_like(D, bool)
    if white_mb is not None:
        sat = (G1 > 0.9 * white_mb) | (G2 > 0.9 * white_mb)
        ok &= box_mean(sat.astype(float), 4) == 0
    return dict(D=Dc[sl], S=S[sl], hpS=hpS[sl], varD=varD_c[sl], varS_hp=varS_hp[sl], ok=ok[sl], gain=coef[1], m=m[sl])


def tile_sums(M, T=16):
    """per-tile sums of the maps (only ok px): arrays of E_D numerator parts per tile"""
    D2 = np.where(M['ok'], M['D'] ** 2 - M['varD'], 0.0)
    H2 = np.where(M['ok'], M['hpS'] ** 2 - M['varS_hp'], 0.0)
    vD = np.where(M['ok'], M['varD'], 0.0)
    vH = np.where(M['ok'], M['varS_hp'], 0.0)
    n = M['ok'].astype(float)
    ny, nx = D2.shape[0] // T, D2.shape[1] // T

    def ts(x):
        return x[: ny * T, : nx * T].reshape(ny, T, nx, T).sum((1, 3)).ravel()

    return dict(eD=ts(D2), eH=ts(H2), vD=ts(vD), vH=ts(vH), n=ts(n))


def readings(M, T=16, top=0.25):
    """the three readings and their jackknife se from the maps of alias_maps"""
    t = tile_sums(M, T)
    keep = t['n'] > 0.5 * T * T
    t = {k: v[keep] for k, v in t.items()}
    K = len(t['n'])
    if K < 4:
        return None

    def stats(ix):
        eD = t['eD'][ix].sum() / t['n'][ix].sum()
        eH = t['eH'][ix].sum() / t['n'][ix].sum()
        vD = t['vD'][ix].sum() / t['n'][ix].sum()
        vH = t['vH'][ix].sum() / t['n'][ix].sum()
        return eD, eH, vD, vH

    def jack(fn):
        full = fn(np.arange(K))
        loo = np.array([fn(np.delete(np.arange(K), k)) for k in range(K)])
        se = math.sqrt((K - 1) / K * ((loo - loo.mean()) ** 2).sum())
        return full, se

    eD, eH, vD, vH = stats(np.arange(K))
    zD = jack(lambda ix: stats(ix)[0])
    zH = jack(lambda ix: stats(ix)[1])
    A1 = eD / vD
    A2 = jack(lambda ix: stats(ix)[0] / max(stats(ix)[1], 1e-9))
    # A3: tiles of the top quarter by in-band excess (selection on E_S, reading on E_D / E_S of the same tiles: the
    # selection uses S, the numerator uses D, whose noise is nearly independent of S's noise for equal-variance planes)
    rH = t['eH'] / t['n']
    k3 = max(2, int(round(top * K)))
    sel = np.argsort(-rH)[:k3]
    A3 = t['eD'][sel].sum() / max(t['eH'][sel].sum(), 1e-9)
    # A4, tile regression (immune to a multiplicative error k of the noise model): per tile,
    #   mean D^2 = k varD + A2 (mean hpS^2 - k varH)  =  k (varD - A2 varH) + A2 mean hpS^2
    # so OLS of mean D^2 on (varD, mean hpS^2) over the tiles gives the slope on mean hpS^2 = the alias ratio, with the
    # noise level absorbed in the first coefficient. Needs tiles that differ in detail (coverage); the noise in mean hpS^2
    # biases the slope towards 0 at high ISO (regression dilution), the same for every frame of one burst.
    yD = (t['eD'] + t['vD']) / t['n']  # mean D^2 per tile
    xS = (t['eH'] + t['vH']) / t['n']  # mean hpS^2 per tile
    vd = t['vD'] / t['n']
    X = np.stack([vd, xS], 1)
    w = 1.0 / np.maximum(vd, 1e-9)  # tiles of similar noise weight alike; brighter (noisier) tiles count less
    cf, *_ = np.linalg.lstsq(X * w[:, None], yD * w, rcond=None)
    A4, k_noise = float(cf[1]), float(cf[0])
    return dict(
        E_D=eD,
        E_S=eH,
        varD=vD,
        varH=vH,
        z_D=zD[0] / zD[1] if zD[1] > 0 else 0.0,
        z_S=zH[0] / zH[1] if zH[1] > 0 else 0.0,
        A1=A1,
        A2=A2[0],
        A2_se=A2[1],
        A3=A3,
        A4=A4,
        k_noise=k_noise,
        tiles=K,
    )


# --------------------------------------------------------------------------------------------------------------------
# synthetic check


def synth_scene(n, rng, beta=2.0):
    """1/f^(beta/2) amplitude random texture at sensor resolution, mean 1, contrast about 0.3"""
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    f = np.hypot(fx, fy)
    f[0, 0] = 1
    amp = f ** (-beta / 2)
    amp[0, 0] = 0
    ph = np.exp(2j * np.pi * rng.random((n, n)))
    x = np.real(np.fft.ifft2(amp * ph))
    x = x / x.std() * 0.3
    return 1.0 + x


def optics(img, D_disc, olpf=1.0):
    """pixel aperture (box 1 px), 4-spot OLPF (spot spacing olpf px), defocus disc of diameter D_disc sensor px"""
    n = img.shape[0]
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    H = np.sinc(fx) * np.sinc(fy) * np.cos(np.pi * fx * olpf) * np.cos(np.pi * fy * olpf)
    if D_disc > 0:
        r = np.pi * D_disc * np.hypot(fx, fy)
        r[0, 0] = 1e-9
        # disc OTF 2 J1(r) / r, J1 by its integral (numpy has no Bessel)
        th = np.linspace(0, np.pi, 257)
        J1 = np.trapezoid(np.cos(th[None, :] - r.ravel()[:, None] * np.sin(th[None, :])), th, axis=1) / np.pi
        H = H * (2 * J1.reshape(r.shape) / r)
    return np.real(np.fft.ifft2(np.fft.fft2(img) * H))


def bayer_greens(img, level, a, b, rng):
    """G1 at (2i, 2j+1), G2 at (2i+1, 2j) of img * level, with Poisson-Gaussian noise (var a m + b)"""
    m = np.maximum(img * level, 0)
    noisy = m + rng.normal(size=m.shape) * np.sqrt(a * m + b)
    G1 = noisy[0::2, 1::2]
    G2 = noisy[1::2, 0::2]
    return G1, G2, (0.5, -0.5)  # G2 grid relative to G1: +1 sensor row, -1 sensor col = (+0.5, -0.5) plane px


def synthetic_check():
    rng = np.random.default_rng(1)
    n = 512
    print('synthetic: 1/f texture, contrast 0.3, OLPF 1 px, pixel box; level 1000 DN; 4 seeds per cell')
    print('ISO-like noise (a, b): low (0.3, 20), mid (4, 150), high (34, 7800)')
    for name, a, b in (('low', 0.3, 20.0), ('mid', 4.0, 150.0), ('high', 34.0, 7800.0)):
        for D in (0.0, 1.0, 2.0, 3.0, 4.5, 6.0):
            out = []
            for s in range(4):
                scene = synth_scene(n, np.random.default_rng(100 + s))
                img = optics(scene, D)
                G1, G2, off = bayer_greens(img, 1000.0, a, b, rng)
                r = readings(alias_maps(G1, G2, off, a, b))
                # a 5 % noise-model error (the model says 1.05 x the true variance), as on the real ISO 12800 crops
                r5 = readings(alias_maps(G1, G2, off, a * 1.05, b * 1.05))
                out.append((r['A1'], r['A2'], r['A3'], r['z_D'], r['A4'], r5['A2'], r5['A4']))
            o = np.array(out)
            print(
                f'  {name:4s} D {D:3.1f}: A1 {o[:, 0].mean():8.3f}  A2 {o[:, 1].mean():7.4f} +- {o[:, 1].std():.4f}'
                f'  A3 {o[:, 2].mean():7.4f}  z_D {o[:, 3].mean():6.1f}  A4 {o[:, 4].mean():7.4f} +- {o[:, 4].std():.4f}'
                f' | model +5 %: A2 {o[:, 5].mean():7.4f}  A4 {o[:, 6].mean():7.4f}'
            )
        # pure noise null (flat scene)
        out = []
        for s in range(4):
            G1, G2, off = bayer_greens(np.ones((n, n)), 1000.0, a, b, rng)
            r = readings(alias_maps(G1, G2, off, a, b))
            out.append((r['A1'], r['z_D']))
        o = np.array(out)
        print(f'  {name:4s} null : A1 {o[:, 0].mean():+.4f} (sd {o[:, 0].std():.4f})  z_D {o[:, 1].mean():+.2f}')
    # in-band only check: a scene band-limited to the plane Nyquist square must read A1 = 0
    scene = synth_scene(n, np.random.default_rng(7))
    F = np.fft.fft2(scene)
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    F[(np.abs(fx) > 0.22) | (np.abs(fy) > 0.22)] = 0
    G1, G2, off = bayer_greens(np.real(np.fft.ifft2(F)), 1000.0, 0.3, 20.0, rng)
    r = readings(alias_maps(G1, G2, off, 0.3, 20.0))
    print(
        f'  in-band-only scene (|f| < 0.22 per axis): A1 {r["A1"]:+.4f}, z_D {r["z_D"]:+.1f} (expect ~0: interpolator error)'
    )
    # corner-only check: content beyond Nyquist on BOTH axes is invisible to D (derived k = (1,1) case)
    F = np.fft.fft2(scene)
    F[~((np.abs(fx) > 0.28) & (np.abs(fy) > 0.28))] = 0
    F[0, 0] = n * n
    G1, G2, off = bayer_greens(np.real(np.fft.ifft2(F)), 1000.0, 0.3, 20.0, rng)
    r = readings(alias_maps(G1, G2, off, 0.3, 20.0))
    print(f'  corner-only scene (|f| > 0.28 both axes): A1 {r["A1"]:+.4f} (expect ~0)')
    F = np.fft.fft2(scene)
    F[~((np.abs(fx) > 0.28) & (np.abs(fy) < 0.2))] = 0
    F[0, 0] = n * n
    G1, G2, off = bayer_greens(np.real(np.fft.ifft2(F)), 1000.0, 0.3, 20.0, rng)
    r = readings(alias_maps(G1, G2, off, 0.3, 20.0))
    print(f'  one-axis-beyond scene (|fx| > 0.28, |fy| < 0.2): A1 {r["A1"]:+.4f} (expect large)')


if __name__ == '__main__':
    synthetic_check()
