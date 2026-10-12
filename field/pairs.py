# SPDX-License-Identifier: GPL-3.0-or-later
"""Pair Rating (proposed): pairwise sharpness judgements of registered 100 % crops, fitted to defocus px.

The user sees two crops of the same part (the eye, else the head, else the subject's zone, else the AF box patch; the part
used is recorded with every pick) of two frames of one burst, side by side,
and says which is sharper (or that they cannot tell). Known-blur anchors, the burst's best crop blurred by 1, 1.5, 2.1,
3, 4.2 and 6 px, sit in the same comparison graph. A Bradley-Terry fit with ties puts every frame on the anchors' px
scale. Nothing here reads a rating, a score or a verdict of the viewer: the judgement is the only input to the fit.

Crop pipeline (one burst, prepare())
  1  one common window of the sensor around the part, decoded for every frame (rawcrop.sensor, full decode).
  2  registration of every frame to the reference frame (phase correlation of the low-passed G1 plane, whole window,
     then the centre when the content check fails; integer half px, so the Bayer phase is kept) and the content check.
  3  the frame's noise model var = a m + b (Frame Noise a, the green read variance b) of the frame.
  4  anchors: the reference window blurred plane by plane by a disc (FFT, radial OTF table), the lost noise topped up by
     white noise at the model's level.
  5  one cached picture per frame and anchor (build_cache()), deterministic in the burst and the item: exposure scaled to
     the reference's mean, white noise added up to the noisiest item's level (the identical shrink then treats all alike,
     ISO cannot leak into the judgement).
  6  the same a trous B3 Wiener shrink on every Bayer plane (2 levels, strength 0.5; none when the common noise is below
     relative noise 0.02), the RAW view's develop (field/rawrender.py maths: black, white balance, highlight clip, Malvar-He-Cutler, camera matrix),
     its one fixed tone LUT (no per-crop stretch) and, from relative noise 0.06, the View Pass chroma step, no sharpening; stored
     as 8 bit sRGB.
Pair render (render_pair()), every time a pair is shown: the two cached pictures side by side
  7  PNG, lossless (a JPEG adds spurious high-pass energy to edges and texture).

Fit (fit())
  Bradley-Terry with Davidson ties, strengths t with a N(0, 3^2) prior, Newton steps with the exact Hessian. The
  anchors give t = c0 - c1 log2 D (weighted least squares), a frame's log2 D = (c0 - t) / c1. D is the disc diameter
  in sensor px of the blur the frame has beyond the reference crop (D_BASE 0: the reference crop is the origin).

Storage: picks.csv in the viewer state folder, append only, every row flushed and fsync'd; an undo is a row too.
"""

import csv
import io
import math
import os
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np

VERSION = 'pr3-png'  # pipeline version recorded with every pick: bump when a crop, an anchor or the fit changes; '-png' is the lossless transport
CS = 480  # comparison crop side, sensor px (shown 1:1, two side by side)
PAD_R = 96  # registration margin around the crop, sensor px (the largest shift the registration can take is PAD_R - 4)
PAD = 2  # demosaic margin (rawcrop.PAD)
ANCHOR_D = (1.0, 1.5, 2.1, 3.0, 4.2, 6.0)  # known blur of the anchors, disc diameter sensor px
D_BASE = 0.0  # blur of the reference crop itself, px (anchor effective D = hypot(D, D_BASE)); 0: px are relative to the reference
LIMITS = (1.5, 3.0, 6.0)  # the Blur Scale's grade limits, px
NU = 0.5  # Davidson tie parameter
PRIOR_SD = 3.0  # strengths' prior, log units
K_MIN = 4  # judgements every frame gets at least
BUDGET = 10  # judgements per frame at most
STOP_P = 0.9  # a frame is finished when one grade has this posterior probability
MAX_PAIR = 2  # judgements per pair at most (repeats included)
ANCHOR_SHARE = 0.2
REPEAT_SHARE = 0.05
REFIT_EVERY = 5
SHRINK_J, SHRINK_K = 2, 0.5  # a trous levels and strength of the shared Wiener shrink
SHRINK_MIN_R = 0.02  # no shrink below this relative noise
CHROMA_MIN_R = 0.06  # the View Pass chroma step on the crops from this relative noise (about ISO 8000 at mid grey)
NCC_MIN = 0.8  # registration content check
SLOPE = 3.1  # logistic slope per log2 unit for the machine seed of the pairing only (not the fit)
PICK_COLS = ('time', 'burst', 'a', 'b', 'pick', 'crop', 'part', 'reg', 'ms', 'pipeline')
QUEUE = 3  # pairs chosen and rendered ahead of the pair shown
TB = 400  # the page waits at most this long for a render, s

B3 = np.array([1, 4, 6, 4, 1], float) / 16.0


# ---------------------------------------------------------------------------------------------------------------------
# a trous Wiener shrink (the shared denoise of the comparison crops) and noise equalisation
# ---------------------------------------------------------------------------------------------------------------------
def _smooth(x, level):
    """B3-spline smoothing with holes 2^level (separable, reflect padding)"""
    step = 2**level
    r = 2 * step
    out = x
    for axis in (0, 1):
        p = np.pad(out, [(r, r) if ax == axis else (0, 0) for ax in (0, 1)], mode='reflect')
        acc = np.zeros_like(out)
        for t, w in zip(range(-2, 3), B3):
            sl = [slice(None), slice(None)]
            sl[axis] = slice(r + t * step, r + t * step + out.shape[axis])
            acc += w * p[tuple(sl)]
        out = acc
    return out


def atrous(x, J):
    """detail planes d_1..d_J and the coarse approximation c_J (x = sum d + c)"""
    d, c = [], x
    for j in range(J):
        c2 = _smooth(c, j)
        d.append(c - c2)
        c = c2
    return d, c


_GAINS = {}


def level_gains(J):
    """white-noise variance gain of each detail level (numerically, unit white noise)"""
    if J not in _GAINS:
        z = np.random.default_rng(0).standard_normal((512, 512))
        d, _ = atrous(z, J)
        _GAINS[J] = [float(np.var(v[16:-16, 16:-16])) for v in d]
    return _GAINS[J]


def box_mean(x, r):
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def wiener_shrink(x, a, b, J=SHRINK_J, k=SHRINK_K, r=2):
    """noise-model-driven local Wiener shrink in the a trous domain of one plane (DN above black, noise var = a m + b):
    d' = d max(0, 1 - k v_j / E_loc), v_j the level's white-noise gain times the model variance at the coarse level's
    value m, E_loc the 5 x 5 mean of d^2. Returns the shrunk plane"""
    d, c = atrous(x, J)
    m = np.maximum(c, 0.0)
    g = level_gains(J)
    out = c.copy()
    for j in range(J):
        v = g[j] * (a * m + b)
        out += d[j] * np.maximum(0.0, 1.0 - k * v / np.maximum(box_mean(d[j] ** 2, r), 1e-12))
    return out


def noise_var(n, m):
    """variance of the noise model n = (a, b) at the mean level m (DN above black)"""
    return n[0] * m + n[1]


def equalise_to(x, n, m_t, n_t, rng):
    """one crop x (DN above black) with its noise model n = (a, b) brought to the common state: exposure scaled to the mean
    m_t, white noise added up to the model n_t (given in m_t's scale) so that every crop of the burst carries the same
    noise. Returns the crop"""
    g = m_t / max(float(x.mean()), 1e-6)
    x = x * g
    a, b = n[0] * g, n[1] * g * g
    return x + np.sqrt(np.maximum((n_t[0] - a) * np.maximum(x, 0) + (n_t[1] - b), 0)) * rng.standard_normal(x.shape)


def shrink_mosaic(mos, offs, a, b):
    """the Wiener shrink on every Bayer plane of a mosaic. offs: (row, col) of each plane inside a 2 x 2 cell"""
    out = np.empty_like(mos)
    for oy, ox in offs:
        out[oy::2, ox::2] = wiener_shrink(mos[oy::2, ox::2].astype(np.float64), a, b)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# registration, disc blur, Registered Spectral Ratio (machine reading of a frame against the reference)
# ---------------------------------------------------------------------------------------------------------------------
N_BINS = 24  # radial bins of the cross spectrum up to the plane Nyquist
D_GRID = np.arange(0.0, 12.0001, 0.05)
_TAU = np.linspace(0.0, math.pi, 401)


def j1(x):
    """Bessel J1 by its integral (trapezoid, 401 points)"""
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


def hann2(n0, n1=None):
    n1 = n0 if n1 is None else n1
    return np.outer(
        0.5 - 0.5 * np.cos(2 * math.pi * (np.arange(n0) + 0.5) / n0),
        0.5 - 0.5 * np.cos(2 * math.pi * (np.arange(n1) + 0.5) / n1),
    )


def lowpass(P, sigma=2.0):
    fy = np.fft.fftfreq(P.shape[0])[:, None]
    fx = np.fft.fftfreq(P.shape[1])[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(P) * np.exp(-2 * (math.pi * sigma) ** 2 * (fy**2 + fx**2))))


def register(ref, mov, sigma=2.0):
    """integer (dy, dx) such that mov[y + dy, x + dx] ~ ref[y, x] (phase correlation of the low-passed planes) and the
    normalised correlation of the aligned overlap (content check). ref, mov: planes of one shape"""
    A, B = lowpass(ref - ref.mean(), sigma), lowpass(mov - mov.mean(), sigma)
    w = hann2(*A.shape)
    Fa, Fb = np.fft.fft2(A * w), np.fft.fft2(B * w)
    X = Fb * np.conj(Fa)
    X /= np.maximum(np.abs(X), 1e-12)
    c = np.real(np.fft.ifft2(X))
    dy, dx = np.unravel_index(np.argmax(c), c.shape)
    n0, n1 = c.shape
    dy = dy - n0 if dy > n0 // 2 else dy
    dx = dx - n1 if dx > n1 // 2 else dx
    Bs = np.roll(B, (-dy, -dx), axis=(0, 1))
    m = (slice(abs(dy) + 2, n0 - abs(dy) - 2), slice(abs(dx) + 2, n1 - abs(dx) - 2))
    ncc = float(np.corrcoef(A[m].ravel(), Bs[m].ravel())[0, 1])
    return int(dy), int(dx), ncc


def register_robust(ref, mov):
    """register() on the whole window; when the content check fails, once more on the centre half (a background that
    moved no longer drags the peak). Returns (dy, dx, ncc) of the better one"""
    r = register(ref, mov)
    if r[2] >= NCC_MIN:
        return r
    n0, n1 = ref.shape
    sl = (slice(n0 // 4, n0 - n0 // 4), slice(n1 // 4, n1 - n1 // 4))
    r2 = register(ref[sl], mov[sl])
    return r2 if r2[2] > r[2] else r


def cross_radial(G1, G2, off2, n_bins=N_BINS):
    """radial G1 x G2 cross power and its standard error per bin. G1, G2: square patches (half px, DN above black);
    off2: (dy, dx) of G2 relative to G1 in half px. Returns f_mid (cycles per sensor px), C, se, n per bin"""
    n = G1.shape[0]
    w = hann2(n)
    a, b = (G1 - G1.mean()) * w, (G2 - G2.mean()) * w
    F1, F2 = np.fft.fft2(a), np.fft.fft2(b)
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    F2 = F2 * np.exp(2j * math.pi * (fy * off2[0] + fx * off2[1]))
    C = np.real(F1 * np.conj(F2))
    fr = np.hypot(fy, fx) / 2.0
    edges = np.linspace(0.0, 0.25, n_bins + 1)
    idx = np.digitize(fr, edges) - 1
    f_mid, Cm, se, cnt = [], [], [], []
    for k in range(1, n_bins):
        c = C[idx == k]
        if c.size < 8:
            continue
        f_mid.append(0.5 * (edges[k] + edges[k + 1]))
        Cm.append(c.mean())
        se.append(c.std() / math.sqrt(c.size / 2.0))
        cnt.append(c.size)
    return np.array(f_mid), np.array(Cm), np.array(se), np.array(cnt)


def fit_relative_disc(f, CX, seX, CY, seY, z_min=3.0):
    """Registered Spectral Ratio: fit ln(CX / CY) = ln k + 2 ln |OTF_disc(D f)| over the bins where both cross powers are
    positive with z >= z_min (weighted least squares, grid over D). Returns dict(D, k, se_D, n_bins, chi2r) or None"""
    ok = (CX > z_min * seX) & (CY > z_min * seY)
    if ok.sum() < 3:
        return None
    f, lr = f[ok], np.log(CX[ok] / CY[ok])
    wts = 1.0 / ((seX[ok] / CX[ok]) ** 2 + (seY[ok] / CY[ok]) ** 2)
    best = None
    sse = np.full(len(D_GRID), np.inf)
    for i, D in enumerate(D_GRID):
        valid = f < 1.0 / max(D, 1e-6)
        if valid.sum() < 3:
            continue
        r = lr[valid] - 2 * np.log(np.abs(otf_disc(D, f[valid])))
        lk = np.sum(wts[valid] * r) / np.sum(wts[valid])
        sse[i] = np.sum(wts[valid] * (r - lk) ** 2) / valid.sum() * ok.sum()
        if best is None or sse[i] < best[0]:
            best = (sse[i], D, math.exp(lk), int(valid.sum()))
    if best is None:
        return None
    s_min, D, k, nb = best
    chi2r = s_min / max(nb - 2, 1)
    within = D_GRID[sse <= s_min + max(chi2r, 1.0)]
    return dict(D=float(D), k=float(k), se_D=float(0.5 * (within.max() - within.min())), n_bins=nb, chi2r=float(chi2r))


_OTF = {}


def disc_otf_grid(D, n0, n1):
    """the OTF of a disc of D sensor px on the FFT grid of an n0 x n1 Bayer plane (a radial table, interpolated), and the
    white-noise power gain mean(H^2)"""
    fy = np.fft.fftfreq(n0)[:, None] / 2.0
    fx = np.fft.fftfreq(n1)[None, :] / 2.0
    fr = np.hypot(fy, fx)
    key = round(D, 4)
    if key not in _OTF:
        g = np.linspace(0.0, 0.5 * math.sqrt(2) + 1e-3, 1500)
        _OTF[key] = (g, otf_disc(D, g))
    g, h = _OTF[key]
    H = np.interp(fr, g, h)
    return H, float(np.mean(H**2))


# ---------------------------------------------------------------------------------------------------------------------
# Bradley-Terry with Davidson ties, anchor scale, pairing
# ---------------------------------------------------------------------------------------------------------------------
def fit_bt(n, comps, nu=NU, iters=50):
    """comps: list of (i, j, outcome), outcome 1 (i sharper), 0 (j sharper) or 0.5 (tie). Newton steps on the penalised
    log-likelihood with the exact Hessian. Returns t (n,) and cov (n, n), the inverse of the negative Hessian"""
    t = np.zeros(n)
    H = -np.eye(n) / PRIOR_SD**2
    for _ in range(iters):
        g = -t / PRIOR_SD**2
        H = -np.eye(n) / PRIOR_SD**2
        for i, j, o in comps:
            a, b = math.exp(t[i]), math.exp(t[j])
            s = nu * math.sqrt(a * b)
            den = a + b + s
            pi, pj, pt = a / den, b / den, s / den
            dli, dlj = (a + 0.5 * s) / den, (b + 0.5 * s) / den
            if o == 1:
                gi, gj = 1 - dli, -dlj
            elif o == 0:
                gi, gj = -dli, 1 - dlj
            else:
                gi, gj = 0.5 - dli, 0.5 - dlj
            g[i] += gi
            g[j] += gj
            ei, ej = pi + 0.5 * pt, pj + 0.5 * pt
            vii, vjj, vij = pi + 0.25 * pt - ei**2, pj + 0.25 * pt - ej**2, 0.25 * pt - ei * ej
            H[i, i] -= vii
            H[j, j] -= vjj
            H[i, j] -= vij
            H[j, i] -= vij
        step = np.linalg.solve(H, -g)
        t += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return t, np.linalg.inv(-H)


def anchor_scale(t, cov, anchors):
    """anchors: dict item -> log2 D_eff. Weighted fit t = c0 - c1 log2 D (weights 1 / var t). Returns (c0, c1, cov of
    (c0, c1))"""
    idx = list(anchors)
    x = np.array([anchors[i] for i in idx])
    w = 1.0 / np.maximum(np.diag(cov)[idx], 1e-6)
    A = np.stack([np.ones_like(x), -x], 1)
    M = A.T @ (A * w[:, None])
    c = np.linalg.solve(M, A.T @ (w * t[idx]))
    return float(c[0]), float(c[1]), np.linalg.inv(M)


def log2d_of(t, cov, c0, c1, cc):
    """frame log2 D = (c0 - t) / c1 and its standard error by the delta method (the strength's variance and the scale's
    covariance). t, cov: the frames' strengths and covariance; cc: cov of (c0, c1). Returns (u, se)"""
    u = (c0 - t) / c1
    var = (np.diag(cov) + cc[0, 0] + u**2 * cc[1, 1] - 2 * u * cc[0, 1]) / c1**2
    return u, np.sqrt(np.maximum(var, 0))


def grade_probs(u, se, limits=LIMITS, airy=0.0):
    """probability of each grade (below the first limit ... above the last) of a frame with log2 D ~ N(u, se^2)"""
    lim = np.log2(np.hypot(np.asarray(limits, float), airy)) if airy else np.log2(np.asarray(limits, float))
    cdf = [0.5 * (1 + math.erf((v - u) / (max(se, 1e-6) * math.sqrt(2)))) for v in lim]
    return [cdf[0]] + [cdf[k] - cdf[k - 1] for k in range(1, len(cdf))] + [1 - cdf[-1]]


# ---------------------------------------------------------------------------------------------------------------------
# a burst, prepared for rating
# ---------------------------------------------------------------------------------------------------------------------
class Burst:
    """one burst under rating: the registered crops of its frames and the anchors, the noise models, the judgements and
    the fit. Built by prepare(); the picks come from and go to the Manager's picks.csv"""

    def __init__(self, key, label, paths):
        self.key = key
        self.label = label
        self.paths = list(paths)
        self.names = [os.path.basename(p) for p in paths]
        self.state = 'preparing'
        self.progress = 'queued'
        self.why = ''
        self.lock = threading.RLock()
        self.mos = []  # per item: float32 mosaic block (CS + 2 PAD)^2, DN above black; anchors after the frames
        self.noise = []  # per item: (a, b)
        self.reg = []  # per item: (dy, dx) half px, 0, 0 for an anchor
        self.ok = []  # per frame: registered and content-checked
        self.mach = []  # per frame: machine reading against the reference, px, or None
        self.items = []  # item names: file names, then 'anchor:<D>'
        self.crop = ''
        self.part = ''  # the part the crop is centred on: eye, head, zone, af (AF box) or centre
        self.ref = 0  # index of the reference frame
        self.sid = os.urandom(6).hex()  # the page's opaque id of the burst (the page never sees the key or a file name)
        self.fid = [os.urandom(3).hex() for _ in paths]  # the page's opaque ids of the frames (fit table)
        self.pix = []  # per item: the cached picture, uint8 (CS, CS, 3), sRGB, equalised and shrunk
        self.queue = []  # the pairs chosen ahead: dicts(token, i, j, rep, fut, t0); the first one is the pair shown
        self.rng = np.random.default_rng(zlib.crc32(key.encode()))
        self.meta = None
        self.comps = []  # (i, j, outcome, left item)
        self.done_stack = []  # indices into comps of the undoable picks (undo pops the last)
        self.pair_n = {}
        self.t = None
        self.n_picks = 0
        self.rev = 0

    @property
    def pending(self):
        """the pair shown (the head of the queue), or None"""
        return self.queue[0] if self.queue else None

    @property
    def nf(self):
        return len(self.names)

    @property
    def n(self):
        return len(self.items)

    @property
    def anchors(self):
        return {self.nf + k: math.log2(math.hypot(d, D_BASE)) for k, d in enumerate(ANCHOR_D)}

    def counts(self):
        c = np.zeros(self.n, int)
        for i, j, _o, _l in self.comps:
            c[i] += 1
            c[j] += 1
        return c

    def solve(self):
        """the fit of the judgements so far: dict(t, cov, c0, c1, cc, u, se, ok_scale); u, se: per frame log2 D and its se,
        None when the anchors do not fix the scale (c1 <= 0.3 or too few anchor judgements)"""
        out = dict(t=np.zeros(self.n), cov=np.eye(self.n) * PRIOR_SD**2, ok_scale=False, u=None, se=None)
        if not self.comps:
            return out
        t, cov = fit_bt(self.n, [(i, j, o) for i, j, o, _l in self.comps])
        out.update(t=t, cov=cov)
        c = self.counts()
        anc = {i: x for i, x in self.anchors.items() if c[i] > 0}
        if len(anc) >= 3:
            c0, c1, cc = anchor_scale(t, cov, anc)
            out.update(c0=c0, c1=c1, cc=cc)
            if c1 > 0.3:
                u, se = log2d_of(t[: self.nf], cov[: self.nf, : self.nf], c0, c1, cc)
                out.update(u=u, se=se, ok_scale=True)
        return out

    def frame_done(self, i, cnt, sol):
        if cnt[i] >= BUDGET:
            return True
        if cnt[i] < K_MIN or not sol['ok_scale']:
            return False
        return max(grade_probs(sol['u'][i], sol['se'][i])) >= STOP_P

    def next_pair(self, rng, held=()):
        """the next pair (i, j) by expected information p (1 - p) of the current fit; None when every frame is finished.
        At most MAX_PAIR judgements per pair, 20 % of the pairs hold an anchor, 5 % repeat an earlier pair. held: the
        pairs (i, j) already queued: they count as judged for MAX_PAIR, and a pair sharing an item with them is
        weighted down (0.6 per shared item) so that the queue spreads over the frames"""
        used = {}
        for i, j in held:
            k = (min(i, j), max(i, j))
            used[k] = used.get(k, 0) + 1
        inq = {}
        for i, j in held:
            inq[i] = inq.get(i, 0) + 1
            inq[j] = inq.get(j, 0) + 1
        sol = self.solve()
        cnt = self.counts()
        live = [i for i in range(self.nf) if self.ok[i] and not self.frame_done(i, cnt, sol)]
        if not live:
            return None
        if self.comps and rng.random() < REPEAT_SHARE:
            cand = [
                (i, j)
                for i, j, _o, _l in self.comps
                if self.pair_n.get((min(i, j), max(i, j)), 0) + used.get((min(i, j), max(i, j)), 0) < MAX_PAIR
                and (i in live or j in live)
            ]
            if cand:
                return cand[int(rng.integers(len(cand)))]
        seed = np.array(
            [-SLOPE * math.log2(max(m, 0.7)) if m is not None else 0.0 for m in self.mach]
            + [-SLOPE * a for a in self.anchors.values()]
        )
        t = np.where(cnt >= 2, sol['t'], seed)
        anchors = self.anchors
        want_anchor = rng.random() < ANCHOR_SHARE
        need = [i for i in live if cnt[i] < K_MIN]
        cand = []
        for i in range(self.n):
            if (i < self.nf and not self.ok[i]) or (i >= self.nf and i not in anchors):
                continue
            for j in range(i + 1, self.n):
                if (j < self.nf and not self.ok[j]) or (i in anchors and j in anchors):
                    continue
                if i not in live and j not in live:
                    continue
                if self.pair_n.get((i, j), 0) + used.get((i, j), 0) >= MAX_PAIR:
                    continue
                if want_anchor and not (i in anchors or j in anchors):
                    continue
                p = 1 / (1 + math.exp(-(t[i] - t[j])))
                info = p * (1 - p) * 0.6 ** (inq.get(i, 0) + inq.get(j, 0))
                if need and i not in need and j not in need:
                    info *= 0.3
                cand.append((info + 1e-3 * rng.random(), i, j))
        if not cand:
            return None
        cand.sort(reverse=True)
        return cand[0][1], cand[0][2]

    # -- rendering ---------------------------------------------------------------------------------------------------
    def develop(self, mos):
        """a mosaic block (DN above black, equalised and shrunk) -> linear sRGB float32 (3, CS, CS), the RAW view's maths
        (field/rawrender.py): per-colour white balance and 1 / (white - mean black), the highlight clip to 1.0 before
        the demosaic, Malvar-He-Cutler, the camera matrix, a clamp to 0..1"""
        from field import rawcrop

        m = self.meta
        cfa = m['cfa']
        g = m['wb'][cfa] / (m['white'] - float(np.mean(m['black'])))
        w = np.minimum(np.maximum(mos, 0) * g.astype(np.float32), 1.0)
        r, gg, b = rawcrop._demosaic(w, cfa)
        return np.clip(np.einsum('ij,jhw->ihw', m['rgb_cam'], np.stack([r, gg, b])), 0.0, 1.0)

    def tone(self, lin, chroma):
        """linear sRGB (3, CS, CS) -> uint8 (CS, CS, 3) through the RAW view's one fixed tone LUT (rawrender.lut(): gain
        EXPOSURE_K, highlight shoulder, sRGB gamma), the same for every item; chroma: the View Pass chroma step on the
        result (guided filter of Cb, Cr on Y)"""
        from field import rawcrop, rawrender, viewpass

        t = rawrender.lut()
        rgb = np.ascontiguousarray(t[np.rint(lin * (rawrender.LUT_N - 1)).astype(np.intp)].transpose(1, 2, 0))
        if chroma:
            viewpass.apply(rgb, True, self.meta['iso'], rawcrop._crxfast())
        return rgb

    def build_cache(self, say=None, stages=None):
        """the cached picture of every registered frame and every anchor (self.pix, None for an unregistered frame):
        equalise (exposure to the reference's mean, noise up to the noisiest item's level, a seeded draw per item),
        shrink, develop (the RAW view's black, white balance, clip, matrix), the RAW view's one fixed tone, chroma step of
        the View Pass above relative noise CHROMA_MIN_R, sRGB, 8 bit. The pairs then differ only in which two pictures
        meet. stages: a dict that receives {'eq', 'shrunk', 'lin'} per item (a debug hook)"""
        say = say or (lambda s: None)
        items = [i for i in range(self.n) if i >= self.nf or self.ok[i]]
        m_t = max(float(self.mos[self.ref].mean()), 1e-6)
        g = {i: m_t / max(float(self.mos[i].mean()), 1e-6) for i in items}
        scaled = {i: (self.noise[i][0] * g[i], self.noise[i][1] * g[i] ** 2) for i in items}
        n_t = max(scaled.values(), key=lambda n: noise_var(n, m_t))
        r = math.sqrt(max(noise_var(n_t, m_t), 0)) / m_t
        self.pix = [None] * self.n
        for k, i in enumerate(items):
            say(f'crops {k + 1}/{len(items)}')
            rng = np.random.default_rng(zlib.crc32(f'{self.key}|{i}'.encode()))
            x = equalise_to(self.mos[i], self.noise[i], m_t, n_t, rng)
            st = {'eq': x}
            if r >= SHRINK_MIN_R:
                x = shrink_mosaic(x, self.meta['offs'], n_t[0], n_t[1])
            st['shrunk'] = x
            st['lin'] = lin = self.develop(x)
            if stages is not None:
                stages[i] = st
            self.pix[i] = self.tone(lin, r >= CHROMA_MIN_R)

    def render_pair(self, i, j, rep=0):
        """the PNG of the pair (i on the left, j on the right): the two cached pictures side by side, lossless. rep: the
        repeat number of the pair (the pictures are the same: the noise is the item's, not the pair's)"""
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(np.concatenate([self.pix[i], self.pix[j]], axis=1)).save(buf, 'PNG', compress_level=1)
        return buf.getvalue()


def _origin(cx, cy, crop, size):
    """top-left (x, y) of the WS x WS sensor window centred on (cx, cy) sensor px, inside the crop area, multiples of 4"""
    cl, ct, cw, ch = crop
    WS = CS + 2 * PAD_R
    if cw < WS or ch < WS:
        raise ValueError('the frame is smaller than the comparison window')
    x0 = min(max(int(cx - WS / 2) & ~3, (cl + 3) & ~3), (cl + cw - WS) & ~3)
    y0 = min(max(int(cy - WS / 2) & ~3, (ct + 3) & ~3), (ct + ch - WS) & ~3)
    return x0, y0


def prepare(b, ref, part_fn, progress=None):
    """fill the Burst b: window decode, noise model, registration, machine reading and anchors. ref: index of the
    reference frame (the burst's best, whose blurred crops are the anchors); part_fn(path) -> ((x0, y0, x1, y1), name): the box of the
    part in the RAW crop's JPEG px and its name (eye, head, zone, af), or (None, 'centre') (the centre of the frame). Raises on a failure; b.state is set by
    the caller. progress(text) reports"""
    from field import framenoise, rawcrop, rawedge, rawfeat_cpp

    say = progress or (lambda s: None)
    paths = b.paths
    say('part')
    inf0 = rawcrop.info(paths[ref])
    cl, ct, cw, ch = inf0['crop']
    box, b.part = part_fn(paths[ref])
    b.ref = ref
    cx, cy = ((box[0] + box[2]) / 2 + cl, (box[1] + box[3]) / 2 + ct) if box else (cl + cw / 2, ct + ch / 2)
    x0, y0 = _origin(cx, cy, inf0['crop'], inf0['sensor'])
    WS = CS + 2 * PAD_R
    ph = inf0['ph']
    offs_w = rawfeat_cpp.plane_offsets(ph, (x0, y0))
    bx, by = x0 + PAD_R - PAD, y0 + PAD_R - PAD  # the block (crop + demosaic margin) in the reference window
    offs_b = [tuple(int(v) for v in o) for o in rawfeat_cpp.plane_offsets(ph, (bx, by))]
    BS = CS + 2 * PAD
    ys, xs = (by + np.arange(BS)) % 2, (bx + np.arange(BS)) % 2
    cfa = np.asarray(ph)[ys[:, None], xs[None, :]]
    b.meta = dict(
        cfa=cfa,
        wb=np.asarray(inf0['wb'], np.float32),
        white=float(inf0['white']),
        black=tuple(inf0['black']),
        rgb_cam=np.asarray(inf0['rgb_cam'], np.float32),
        offs=offs_b,
        iso=inf0.get('iso'),
    )
    b.crop = f'{x0 + PAD_R},{y0 + PAD_R},{CS}'
    wins, planes, noise, infos = [], [], [], []
    for k, p in enumerate(paths):
        say(f'decode {k + 1}/{len(paths)}')
        inf = inf0 if k == ref else rawcrop.info(p)
        win = rawcrop.sensor(p, x0, y0, x0 + WS, y0 + WS)
        pl, off = rawedge.planes_of(win, inf['ph'], (x0, y0), inf['black'])
        try:
            r = framenoise.measure_file(p, inf)
            ab = (float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None
        except Exception:
            ab = None
        wins.append(win)
        planes.append(pl)
        noise.append(ab)
        infos.append((inf, off))
    got = [x for x in noise if x]
    if not got:
        raise RuntimeError('no frame of the burst has a noise estimate')
    fill = (float(np.median([x[0] for x in got])), float(np.median([x[1] for x in got])))
    noise = [x or fill for x in noise]
    # registration to the reference window, then the aligned blocks
    say('registering')
    G1r = planes[ref]['G1']
    off2 = (infos[ref][1]['G2'][0] - infos[ref][1]['G1'][0], infos[ref][1]['G2'][1] - infos[ref][1]['G1'][1])
    maxs = (PAD_R - 4) // 2
    n_pl = 256
    mach = []
    for k in range(len(paths)):
        if k == ref:
            dy = dx = 0
            ncc = 1.0
        else:
            h = min(G1r.shape[0], planes[k]['G1'].shape[0])
            w = min(G1r.shape[1], planes[k]['G1'].shape[1])
            dy, dx, ncc = register_robust(G1r[:h, :w], planes[k]['G1'][:h, :w])
        good = ncc >= NCC_MIN and abs(dy) <= maxs and abs(dx) <= maxs
        b.reg.append((dy, dx))
        b.ok.append(bool(good))
        mos = None
        if good:
            r0, c0 = PAD_R - PAD + 2 * dy, PAD_R - PAD + 2 * dx
            blk = wins[k][r0 : r0 + BS, c0 : c0 + BS].astype(np.float32)
            for q, (oy, ox) in enumerate(offs_b):
                blk[oy::2, ox::2] -= float(infos[k][0]['black'][q])
            mos = blk
        b.mos.append(mos)
        mach.append(None)
        if good and k != ref:
            try:
                hh, ww = G1r.shape
                cy0, cx0 = (hh - n_pl) // 2, (ww - n_pl) // 2
                sl = lambda P, oy, ox: P[cy0 + oy : cy0 + oy + n_pl, cx0 + ox : cx0 + ox + n_pl]  # noqa: E731
                cY = cross_radial(sl(G1r, 0, 0), sl(planes[ref]['G2'], 0, 0), off2)
                cX = cross_radial(sl(planes[k]['G1'], dy, dx), sl(planes[k]['G2'], dy, dx), off2)
                r1 = fit_relative_disc(cY[0], cX[1], cX[2], cY[1], cY[2])
                r2 = fit_relative_disc(cY[0], cY[1], cY[2], cX[1], cX[2])
                if r1 or r2:
                    mach[k] = float((r1['D'] if r1 else 0.0) - (r2['D'] if r2 else 0.0))
            except Exception:
                pass
        if k == ref:
            mach[k] = 0.0
    b.mach = mach
    b.noise = list(noise)
    # anchors: the reference window blurred plane by plane, noise topped up to the reference's level
    say('anchors')
    a_ref, b_ref = noise[ref]
    base = wins[ref].astype(np.float32)
    for q, (oy, ox) in enumerate(offs_w):
        base[oy::2, ox::2] -= float(inf0['black'][q])
    for k, D in enumerate(ANCHOR_D):
        out = np.empty_like(base)
        gain = 1.0
        for oy, ox in offs_w:
            P = base[oy::2, ox::2].astype(np.float64)
            H, gain = disc_otf_grid(D, *P.shape)
            out[oy::2, ox::2] = np.real(np.fft.ifft2(np.fft.fft2(P) * H))
        blk = out[PAD_R - PAD : PAD_R - PAD + BS, PAD_R - PAD : PAD_R - PAD + BS].copy()
        rng = np.random.default_rng(1000 + k)
        var = (1.0 - gain) * (a_ref * np.maximum(blk, 0) + b_ref)
        b.mos.append((blk + np.sqrt(np.maximum(var, 0)) * rng.standard_normal(blk.shape)).astype(np.float32))
        b.noise.append((a_ref, b_ref))
        b.reg.append((0, 0))
    b.items = list(b.names) + [f'anchor:{d:g}' for d in ANCHOR_D]
    b.build_cache(say)
    say('ready')


# ---------------------------------------------------------------------------------------------------------------------
# the manager: bursts, the pending pair with its prefetch render, the picks file
# ---------------------------------------------------------------------------------------------------------------------
class Manager:
    """the bursts under rating of one viewer and picks.csv. A pick is appended (flushed, fsync'd) before the reply;
    an undo is a row 'undo'. The pairs are held server side under random tokens, the bursts under random ids (sid): the
    page learns no file name, no folder name and no burst key while it rates. Up to QUEUE pairs are chosen and rendered
    ahead, so that a pick shows the next pair at once"""

    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, 'picks.csv')
        self.bursts = {}  # burst key -> Burst
        self.by_sid = {}  # opaque id -> Burst
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.prep = ThreadPoolExecutor(max_workers=1)
        self._migrate()
        self.rows = self._read()
        self.tokens = {}

    def _read(self):
        try:
            with open(self.path, newline='', encoding='utf-8') as f:
                return list(csv.DictReader(f))
        except OSError:
            return []

    def _migrate(self):
        """a picks.csv written before the part column existed gets the column (empty), the file replaced whole"""
        try:
            with open(self.path, newline='', encoding='utf-8') as f:
                rows = list(csv.reader(f))
        except OSError:
            return
        if not rows or tuple(rows[0]) == PICK_COLS:
            return
        old = rows[0]
        tmp = self.path + '.new'
        with open(tmp, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(PICK_COLS)
            for r in rows[1:]:
                d = dict(zip(old, r))
                w.writerow([d.get(c, '') for c in PICK_COLS])
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def _append(self, row):
        new = not os.path.exists(self.path)
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        with self.lock, open(self.path, 'a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new:
                w.writerow(PICK_COLS)
            w.writerow([row.get(c, '') for c in PICK_COLS])
            f.flush()
            os.fsync(f.fileno())
        self.rows.append({c: str(row.get(c, '')) for c in PICK_COLS})

    def judged(self, key):
        """the judgements stored for the burst key in picks.csv: the L, R and T rows less the undo rows (never below 0), so
        the burst list can show where the rating stands without opening the burst -> int"""
        n = 0
        with self.lock:
            for r in self.rows:
                if r.get('burst') != key:
                    continue
                n = max(0, n - 1) if r.get('pick') == 'undo' else n + 1
        return n

    def get(self, sid):
        """the burst of an opaque id, or None"""
        return self.by_sid.get(sid)

    # -- bursts ------------------------------------------------------------------------------------------------------
    def open(self, key, label, paths, ref, part_fn):
        """start (or return) the preparation of a burst in the background; the picks of the file are replayed. Returns the
        Burst; its sid is the id the page uses from then on"""
        with self.lock:
            b = self.bursts.get(key)
            if b is not None and b.state != 'failed':
                return b
            b = Burst(key, label, paths)
            self.bursts[key] = b
            self.by_sid[b.sid] = b

        def work():
            try:
                prepare(b, ref, part_fn, lambda s: setattr(b, 'progress', s))
                self._replay(b)
                b.state = 'ready'
                with b.lock:
                    self._fill(b)
            except Exception as e:  # shown on the page, without the frames' names
                msg = f'{type(e).__name__}: {e}'
                for nm in b.names + [os.path.dirname(p) for p in b.paths]:
                    if nm:
                        msg = msg.replace(nm, '<frame>')
                b.state, b.why = 'failed', msg

        self.prep.submit(work)
        return b

    def _replay(self, b):
        """the burst's judgements from picks.csv (the same pipeline version and the same crop only; an undo drops the
        last pick of the file, whether it was replayed or not)"""
        idx = {nm: i for i, nm in enumerate(b.items)}
        seq = []  # per pick row of the burst: whether it was replayed
        for r in self.rows:
            if r.get('burst') != b.key:
                continue
            if r['pick'] == 'undo':
                if seq and seq.pop():
                    self._drop(b, b.done_stack.pop())
                continue
            ok = (
                r['pipeline'] == VERSION
                and r['a'] in idx
                and r['b'] in idx
                and r.get('crop', '') == b.crop
                and r.get('part', '') == b.part
            )
            seq.append(ok)
            if ok:
                self._add(b, idx[r['a']], idx[r['b']], r['pick'])

    def _add(self, b, i, j, pick):
        o = {'L': 1.0, 'R': 0.0, 'T': 0.5}[pick]
        b.comps.append((i, j, o, i))
        k = (min(i, j), max(i, j))
        b.pair_n[k] = b.pair_n.get(k, 0) + 1
        b.done_stack.append(len(b.comps) - 1)
        b.n_picks += 1

    def _drop(self, b, ci):
        i, j, _o, _l = b.comps.pop(ci)
        k = (min(i, j), max(i, j))
        b.pair_n[k] = max(0, b.pair_n.get(k, 1) - 1)
        b.n_picks -= 1

    def _queue(self, b, i, j, rep):
        """put the pair (i left, j right) at the end of the queue and start its render"""
        tok = os.urandom(8).hex()
        fut = self.pool.submit(self._timed_render, b, i, j, rep)
        b.queue.append(dict(token=tok, i=i, j=j, rep=rep, fut=fut, t0=time.perf_counter()))
        with self.lock:
            self.tokens[tok] = b

    def _fill(self, b):
        """top the queue up to QUEUE pairs (each chosen by the current fit, the queued ones held out); the pairs queued
        whose frames are all finished since are dropped first, the shown one stays"""
        if len(b.queue) > 1:
            sol, cnt = b.solve(), b.counts()
            live = [i for i in range(b.nf) if b.ok[i] and not b.frame_done(i, cnt, sol)]
            keep = [b.queue[0]]
            for p in b.queue[1:]:
                if p['i'] in live or p['j'] in live:
                    keep.append(p)
                else:
                    self.tokens.pop(p['token'], None)
            b.queue = keep
        while len(b.queue) < QUEUE:
            pr = b.next_pair(b.rng, [(p['i'], p['j']) for p in b.queue])
            if pr is None:
                break
            i, j = pr
            if b.rng.random() < 0.5:
                i, j = j, i
            self._queue(b, i, j, b.pair_n.get((min(i, j), max(i, j)), 0))

    @staticmethod
    def _timed_render(b, i, j, rep):
        t0 = time.perf_counter()
        png = b.render_pair(i, j, rep)
        return png, (time.perf_counter() - t0) * 1000

    def status(self, sid):
        b = self.get(sid)
        if b is None:
            return dict(state='none')
        out = dict(state=b.state, progress=b.progress, why=b.why, n_frames=b.nf, picks=b.n_picks, part=b.part)
        if b.state == 'ready':
            cnt = b.counts()
            sol = b.solve()
            fin = sum(1 for i in range(b.nf) if not b.ok[i] or b.frame_done(i, cnt, sol))
            out.update(
                finished=fin,
                unregistered=sum(1 for o in b.ok if not o),
                done=b.pending is None,
                can_undo=bool(b.done_stack),
            )
        return out

    def next(self, sid):
        """the pending pair of a ready burst -> dict(token, n, ...) with no frame identity, or done"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.pending is None:
                return dict(self.status(sid), done=True)
            p = b.pending
            return dict(token=p['token'], w=CS * 2, h=CS, **self.status(sid))

    def image(self, token):
        """PNG of the pending pair of the token, or None; (bytes, render ms)"""
        b = self.tokens.get(token)
        if b is None or b.pending is None or b.pending['token'] != token:
            return None
        return b.pending['fut'].result(timeout=TB)

    def pick(self, sid, token, side, ms=0):
        """record the judgement of the pending pair: side 'L', 'R' or 'T' (cannot tell), the row appended before the
        reply, then the queue shifts and is topped up. Returns the status or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if side not in ('L', 'R', 'T'):
            return dict(error='bad pick')
        with b.lock:
            p = b.pending
            if p is None or p['token'] != token:
                return dict(error='stale pair')
            i, j = p['i'], p['j']
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    a=b.items[i],
                    b=b.items[j],
                    pick=side,
                    crop=b.crop,
                    part=b.part,
                    reg=f'{b.reg[i][0]},{b.reg[i][1]}/{b.reg[j][0]},{b.reg[j][1]}',
                    ms=int(ms),
                    pipeline=VERSION,
                )
            )
            self._add(b, i, j, side)
            self.tokens.pop(token, None)
            b.queue.pop(0)
            self._fill(b)
        return self.next(sid)

    def undo(self, sid):
        """drop the last judgement (a row 'undo' is appended; the file stays append only), show that pair again: the
        queue is thrown away and rebuilt behind it"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if not b.done_stack:
                return dict(error='nothing to undo')
            ci = b.done_stack.pop()
            i, j, _o, _l = b.comps[ci]
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    a=b.items[i],
                    b=b.items[j],
                    pick='undo',
                    pipeline=VERSION,
                )
            )
            self._drop(b, ci)
            for p in b.queue:
                self.tokens.pop(p['token'], None)
            b.queue = []
            self._queue(b, i, j, b.pair_n.get((min(i, j), max(i, j)), 0))
            self._fill(b)
        return self.next(sid)

    def fit(self, sid, names=False):
        """the fit of a burst: per frame the judgement count, strength, log2 D with its se, px with a 95 % band, the
        grade probabilities and the machine reading; the anchors; the scale; the part of the crop. Each frame has its opaque
        id; the file name is in the reply only when names is true (the page asks for it when the burst is finished or the
        user asks: blind rating)"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            sol = b.solve()
            cnt = b.counts()
            rows = []
            for i in range(b.nf):
                r = dict(id=b.fid[i], n=int(cnt[i]), registered=bool(b.ok[i]), machine_px=b.mach[i])
                if names:
                    r['name'] = b.names[i]
                if sol['ok_scale'] and b.ok[i] and cnt[i] > 0:
                    u, se = float(sol['u'][i]), float(sol['se'][i])
                    r.update(
                        px=2**u,
                        lo=2 ** (u - 1.96 * se),
                        hi=2 ** (u + 1.96 * se),
                        log2d=u,
                        se=se,
                        grade=[round(v, 3) for v in grade_probs(u, se)],
                    )
                rows.append(r)
            anc = [
                dict(name=b.items[i], n=int(cnt[i]), t=float(sol['t'][i]), px=ANCHOR_D[i - b.nf])
                for i in range(b.nf, b.n)
            ]
            sc = dict(ok=sol['ok_scale'], c0=sol.get('c0'), c1=sol.get('c1'))
            return dict(
                frames=rows,
                anchors=anc,
                scale=sc,
                limits=list(LIMITS),
                picks=b.n_picks,
                pipeline=VERSION,
                d_base=D_BASE,
                part=b.part,
            )

    def fit_csv(self, sid):
        """the fit as CSV, with the file names (a download the user asks for)"""
        f = self.fit(sid, names=True)
        b = self.get(sid)
        if 'error' in f:
            return None
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(
            [
                'burst',
                'part',
                'frame',
                'judgements',
                'registered',
                'px',
                'px_lo95',
                'px_hi95',
                'machine_px',
                'p_below1.5',
                'p_1.5_3',
                'p_3_6',
                'p_above6',
                'pipeline',
            ]
        )
        for r in f['frames']:
            g = r.get('grade') or [''] * 4
            w.writerow(
                [
                    b.key,
                    b.part,
                    r['name'],
                    r['n'],
                    int(r['registered']),
                    *[('%.3f' % r[k]) if k in r else '' for k in ('px', 'lo', 'hi')],
                    '' if r['machine_px'] is None else '%.3f' % r['machine_px'],
                    *g,
                    VERSION,
                ]
            )
        return out.getvalue()
