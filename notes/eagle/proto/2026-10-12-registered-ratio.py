# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. Read only on every CR3.
"""Registered Spectral Ratio: the blur of frame X relative to frame Y on the SAME registered patch, in disc px.

Why
  An absolute width from one frame needs a scene model (a step, a line, a power-law texture). Feathers are band-limited
  fine texture: off every model (2026-10-12 probe, notes/2026-10-12-sharpest-region.md section 3). With two frames of
  the same patch the scene cancels:
      C_X(f) = |S(f)|^2 |H_X(f)|^2 k_X,   C_Y(f) = |S(f)|^2 |H_Y(f)|^2 k_Y
      R(f) = C_X(f) / C_Y(f) = k |H_X(f) / H_Y(f)|^2
  C is the G1 x G2 cross power spectrum (G2 phase-shifted onto the G1 positions): its noise term has zero mean, so R is
  free of the noise bias that makes a noisier frame look 'sharper' in an auto spectrum. A shift of the patch multiplies
  F[G1] and F[G2] by the same phase, which cancels in F[G1] conj(F[G2]): registration only has to put the same content
  inside the window (integer half px is enough; the Hann window absorbs the rest).

Model
  H_X = H_Y x OTF_disc(D) (X is Y plus a defocus disc of diameter D sensor px; exact when Y is the sharper frame and
  the extra blur is defocus). OTF_disc(f) = 2 J1(pi D f) / (pi D f) (f in cycles per sensor px).
  ln R(f) = ln k + 2 ln |OTF_disc(D f)|; fit D and k by weighted least squares over the radial bins with signal (z >= 3)
  and before the first zero of the disc (f < 1.0 / D), grid over D (0-12 px, 0.05 steps) then k in closed form.
  k carries exposure, contrast and motion-free brightness changes; it is not blur.

Usage
  self test (synthetic): python 2026-10-12-registered-ratio.py
  real pairs:            py.sh 2026-10-12-registered-ratio.py --real Y.CR3 X.CR3 x0,y0,x1,y1 [--blur D]
    x0..y1: the patch in JPEG px of frame Y (e.g. the head); X is registered to it by phase correlation.
    --blur D: X = Y blurred in every plane by a disc of D sensor px (known-blur check on real data).
"""

import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))

N_BINS = 24  # radial bins up to the plane Nyquist (0.25 cycles per sensor px along an axis)
D_GRID = np.arange(0.0, 12.0001, 0.05)


# ---------------------------------------------------------------------------------------------------------------------
# the disc transfer function (numpy only: J1 by quadrature)
# ---------------------------------------------------------------------------------------------------------------------
_TAU = np.linspace(0.0, math.pi, 401)


def j1(x):
    """Bessel J1 by its integral (1/pi) int_0^pi cos(tau - x sin tau) d tau (trapezoid, 401 points: error < 1e-9 for
    x < 40)"""
    x = np.asarray(x, float)
    v = np.cos(_TAU[None, :] - x.reshape(-1, 1) * np.sin(_TAU[None, :]))
    return (np.trapezoid(v, _TAU, axis=1) / math.pi).reshape(x.shape)


def otf_disc(D, f):
    """OTF of a uniform disc of diameter D (sensor px) at radial frequency f (cycles per sensor px)"""
    x = math.pi * D * np.asarray(f, float)
    out = np.ones_like(x)
    nz = x > 1e-9
    out[nz] = 2 * j1(x[nz]) / x[nz]
    return out


# ---------------------------------------------------------------------------------------------------------------------
# cross power spectrum of the green pair
# ---------------------------------------------------------------------------------------------------------------------
def hann2(n):
    w = 0.5 - 0.5 * np.cos(2 * math.pi * (np.arange(n) + 0.5) / n)
    return np.outer(w, w)


def cross_radial(G1, G2, off2, n_bins=N_BINS):
    """radial G1 x G2 cross power and its noise-only standard error per bin.
    G1, G2: square patches (half px, DN above black, same plane grid); off2: (dy, dx) of G2 relative to G1 in half px.
    The cross power Re(F1 conj(F2 e^{+i 2 pi f.off2})) has the noise term at zero mean (independent plane noise).
    -> f_mid (cycles per SENSOR px), C (mean per bin), se (per bin, from the products' own scatter), n per bin"""
    n = G1.shape[0]
    w = hann2(n)
    a, b = (G1 - G1.mean()) * w, (G2 - G2.mean()) * w
    F1, F2 = np.fft.fft2(a), np.fft.fft2(b)
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    F2 = F2 * np.exp(2j * math.pi * (fy * off2[0] + fx * off2[1]))  # move G2 onto the G1 positions
    C = np.real(F1 * np.conj(F2))
    fr = np.hypot(fy, fx) / 2.0  # cycles per half px -> per sensor px
    edges = np.linspace(0.0, 0.25, n_bins + 1)
    idx = np.digitize(fr, edges) - 1
    f_mid, Cm, se, cnt = [], [], [], []
    for k in range(1, n_bins):  # bin 0 (DC and the window's leak) left out
        m = idx == k
        c = C[m]
        if c.size < 8:
            continue
        f_mid.append(0.5 * (edges[k] + edges[k + 1]))
        Cm.append(c.mean())
        se.append(c.std() / math.sqrt(c.size / 2.0))  # conjugate-symmetric bins: half are independent
        cnt.append(c.size)
    return np.array(f_mid), np.array(Cm), np.array(se), np.array(cnt)


def fit_relative_disc(f, CX, seX, CY, seY, z_min=3.0):
    """fit ln(CX / CY) = ln k + 2 ln |OTF_disc(D f)| over bins where both cross powers are positive with z >= z_min.
    Weighted least squares with the delta-method variance of the log ratio. Returns dict(D, k, se_D (from the curvature
    of the weighted SSE: the 1-sigma width where SSE rises by 1 x the reduced chi2), n_bins, chi2r) or None"""
    ok = (CX > z_min * seX) & (CY > z_min * seY)
    if ok.sum() < 3:
        return None
    f, lr = f[ok], np.log(CX[ok] / CY[ok])
    var = (seX[ok] / CX[ok]) ** 2 + (seY[ok] / CY[ok]) ** 2
    wts = 1.0 / var
    best = None
    sse = np.full(len(D_GRID), np.inf)
    for i, D in enumerate(D_GRID):
        valid = f < 1.0 / max(D, 1e-6)  # before the disc's first zero (1.22 / D) with a margin
        if valid.sum() < 3:
            continue
        g = 2 * np.log(np.abs(otf_disc(D, f[valid])))
        r = lr[valid] - g
        lk = np.sum(wts[valid] * r) / np.sum(wts[valid])
        sse[i] = np.sum(wts[valid] * (r - lk) ** 2) / valid.sum() * ok.sum()  # per-bin normalised, comparable across D
        if best is None or sse[i] < best[0]:
            best = (sse[i], D, math.exp(lk), int(valid.sum()))
    if best is None:
        return None
    s_min, D, k, nb = best
    chi2r = s_min / max(nb - 2, 1)
    within = D_GRID[sse <= s_min + max(chi2r, 1.0)]
    se_D = 0.5 * (within.max() - within.min()) if within.size else math.nan
    return dict(D=float(D), k=float(k), se_D=float(se_D), n_bins=nb, chi2r=float(chi2r))


# ---------------------------------------------------------------------------------------------------------------------
# registration (integer half px, phase correlation on low-passed G1)
# ---------------------------------------------------------------------------------------------------------------------
def lowpass(P, sigma=2.0):
    n0, n1 = P.shape
    fy = np.fft.fftfreq(n0)[:, None]
    fx = np.fft.fftfreq(n1)[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(P) * np.exp(-2 * (math.pi * sigma) ** 2 * (fy**2 + fx**2))))


def register(ref, mov, sigma=2.0):
    """integer (dy, dx) such that mov[y + dy, x + dx] ~ ref[y, x], by phase correlation of the low-passed planes (the
    low pass makes the peak insensitive to the blur difference being measured), and the normalised correlation of the
    aligned low-passed overlap (content check: below 0.6 the patch changed, e.g. the bird turned)"""
    A, B = lowpass(ref - ref.mean(), sigma), lowpass(mov - mov.mean(), sigma)
    w = hann2(A.shape[0]) if A.shape[0] == A.shape[1] else 1.0
    Fa, Fb = np.fft.fft2(A * w), np.fft.fft2(B * w)
    X = Fb * np.conj(Fa)
    X /= np.maximum(np.abs(X), 1e-12)
    c = np.real(np.fft.ifft2(X))
    dy, dx = np.unravel_index(np.argmax(c), c.shape)
    n0, n1 = c.shape
    dy = dy - n0 if dy > n0 // 2 else dy
    dx = dx - n1 if dx > n1 // 2 else dx
    Bs = np.roll(B, (-dy, -dx), axis=(0, 1))
    m = slice(abs(dy) + 2, n0 - abs(dy) - 2), slice(abs(dx) + 2, n1 - abs(dx) - 2)
    ncc = float(np.corrcoef(A[m].ravel(), Bs[m].ravel())[0, 1])
    return int(dy), int(dx), ncc


# ---------------------------------------------------------------------------------------------------------------------
# synthetic self test
# ---------------------------------------------------------------------------------------------------------------------
def self_test():
    import importlib.util

    spec = importlib.util.spec_from_file_location('sr', os.path.join(HERE, '2026-10-12-sharpest-region.py'))
    SR = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(SR)
    print(
        'Registered Spectral Ratio, synthetic: dead leaves, physical PSF, R5 Mark II noise, Y at D 0, patch 256 half px'
    )
    off2 = (0.5, -0.5)  # G2 relative to G1 in the renderer (sensor (2i+1, 2j) vs (2i, 2j+1))
    for scene in ('deadleaves', 'fine-texture'):
        for iso in (400, 3200, 12800):
            line = []
            for D in (1.5, 3.0, 4.5, 6.0):
                est = []
                for seed in range(4):
                    rng = np.random.default_rng(10 + seed)
                    nf = 512 * 4
                    if scene == 'deadleaves':
                        S = SR.dead_leaves(nf, rng, 200, 1400, 3.2, nf / 6, 4000)
                    else:  # band-limited fine texture (feather-like barbs, period 3-5 sensor px) on a grey level
                        yy, xx = np.mgrid[0:nf, 0:nf] / 4.0
                        S = (
                            800
                            + 300
                            * np.sin(2 * math.pi * (xx * np.cos(0.5) + yy * np.sin(0.5)) / 3.6)
                            * (0.6 + 0.4 * np.sin(2 * math.pi * yy / 41.0))
                            + 200 * np.sin(2 * math.pi * (xx * np.cos(2.0) + yy * np.sin(2.0)) / 4.8)
                        )
                    a, bg = SR.r5m2_noise(iso)
                    PY = SR.render_planes(S, 4, SR.psf_otf(nf, 4, 0.0, 0.45, 1.0), a, bg, rng)
                    PX = SR.render_planes(S, 4, SR.psf_otf(nf, 4, D, 0.45, 1.0), a, bg, rng)
                    cy = cross_radial(PY['G1'][:255, :255], PY['G2'][:255, :255], off2)
                    cx = cross_radial(PX['G1'][:255, :255], PX['G2'][:255, :255], off2)
                    r = fit_relative_disc(cy[0], cx[1], cx[2], cy[1], cy[2])
                    est.append(r['D'] if r else math.nan)
                e = np.array(est)
                line.append(f'D {D}: {np.nanmean(e):4.2f} +- {np.nanstd(e):4.2f} ({np.isfinite(e).sum()}/4)')
            print(f'  {scene:12s} ISO {iso:5d}  ' + '  '.join(line), flush=True)


# ---------------------------------------------------------------------------------------------------------------------
# real frames
# ---------------------------------------------------------------------------------------------------------------------
def planes_of_patch(path, box_jpeg, pad=64):
    """green planes (half px) of the JPEG-px box grown by pad sensor px, with the frame's black levels; and the G2
    offset relative to G1 (half px)"""
    from field import rawcrop, rawedge as RE

    inf = rawcrop.info(path)
    cl, ct = inf['crop'][0], inf['crop'][1]
    x0, y0 = (box_jpeg[0] + cl - pad) & ~3, (box_jpeg[1] + ct - pad) & ~3
    x1, y1 = (box_jpeg[2] + cl + pad) & ~3, (box_jpeg[3] + ct + pad) & ~3
    win = rawcrop.sensor(path, x0, y0, x1, y1)
    planes, off = RE.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    return planes, (off['G2'][0] - off['G1'][0], off['G2'][1] - off['G1'][1]), inf


def disc_blur_plane(P, D_sensor):
    """blur one Bayer plane by a disc of D sensor px (D / 2 plane px), FFT, reflect-free (periodic; the caller crops)"""
    if D_sensor <= 0:
        return P
    n0, n1 = P.shape
    fy = np.fft.fftfreq(n0)[:, None] / 2.0  # cycles per sensor px
    fx = np.fft.fftfreq(n1)[None, :] / 2.0
    H = otf_disc(D_sensor, np.hypot(fy, fx).ravel()).reshape(n0, n1)
    return np.real(np.fft.ifft2(np.fft.fft2(P) * H))


def real_pair(pathY, pathX, box, blur=0.0, n=None):
    n = n or min(256, ((box[2] - box[0]) // 2) & ~1)  # patch side in half px: the box's size, at most 256
    PY, off2, infY = planes_of_patch(pathY, box)
    PX, _, _ = planes_of_patch(pathX, box) if pathX != pathY else (PY, None, None)
    if blur > 0:
        PX = {k: disc_blur_plane(v, blur) for k, v in PX.items()}
    h = min(PY['G1'].shape[0], PX['G1'].shape[0]) & ~1
    w = min(PY['G1'].shape[1], PX['G1'].shape[1]) & ~1
    dy, dx, ncc = register(PY['G1'][:h, :w], PX['G1'][:h, :w])
    cy0, cx0 = (h - n) // 2, (w - n) // 2
    sl = lambda P, oy, ox: P[cy0 + oy : cy0 + oy + n, cx0 + ox : cx0 + ox + n]  # noqa: E731
    cY = cross_radial(sl(PY['G1'], 0, 0), sl(PY['G2'], 0, 0), off2)
    cX = cross_radial(sl(PX['G1'], dy, dx), sl(PX['G2'], dy, dx), off2)
    r = fit_relative_disc(cY[0], cX[1], cX[2], cY[1], cY[2])
    rr = fit_relative_disc(cY[0], cY[1], cY[2], cX[1], cX[2])  # the other direction: Y relative to X
    return dict(shift=(dy, dx), ncc=ncc, X_vs_Y=r, Y_vs_X=rr, iso=infY['iso'])


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--real':
        box = tuple(int(v) for v in sys.argv[4].split(','))
        blur = float(sys.argv[6]) if len(sys.argv) > 6 and sys.argv[5] == '--blur' else 0.0
        print(real_pair(sys.argv[2], sys.argv[3], box, blur))
    else:
        self_test()
