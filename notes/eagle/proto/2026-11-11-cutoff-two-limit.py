# PROTOTYPE, not runtime code. eagle 2026-11-11, level v3 Spectral Cutoff forward model "two-limit" (TL4), as it would port into
# field/levelv3.posterior. Note: notes/eagle/2026-11-11-cutoff-two-limit.md. Fit scripts and data: <magpie-data>/eagle-cutoff2/.
"""The Spectral Cutoff's forward model as the soft upper envelope of two limits (log2 units, x = -log2 raw_cut, raw_cut in cycles per
sensor px; u in log2 sensor px, equal-disc diameter of the u_geo label; c_zc = log10 coarse-band detection z of the G1 x G2 spectrum):

    x_snr(c)  = a_s + g_s (c_zc - C_REF)        the cutoff a frame in focus reaches: where its content sinks into its noise
    x_blur(u) = a_b + b_b u                     the cutoff blur sets
    mu(u, c)  = (1/p) log2(2^(p x_snr) + 2^(p x_blur)),  p = 4 (fixed; p free over-fits per fold, LOSO 0.858 vs 0.679)
    sd        = max(0.05, s0)                   (s1 fitted to 0: no noise growth of the scatter is needed once content enters)

The observation is censored at the green Nyquist pin (x <= 2: log P(X <= 2 | u)), as the shipped CUT1 / CUT2. The content credit
d mu / d c = g_s w(u), w(u) = 2^(p x_snr) / (2^(p x_snr) + 2^(p x_blur)) fades as blur takes over. Constants: Tobit on the 447 u_geo rows
CUT2 was fitted on (labels: u_geo of the focus geometry, k_d 0.6, human-derived), 13 scenes; scene-bootstrap CIs in the note.

eagle's verdict (note, section 6): this form fits the u_geo rows far better than CUT2 (LOSO nll 0.679 vs 0.974) but does NOT restore
the in-burst order, because c_zc itself falls with blur (within-stack slope -0.13 log10 per log2 px at u >= 3; within H bursts
Spearman(c_zc, Burst Octaves) +0.87). The fit uses c_zc as a blur proxy in exactly the regime the fade was meant to switch it off.
`install(levelv3, form)` swaps the candidate in for evaluation only."""

import math

import numpy as np

C_REF = 2.5  # log10 coarse-band z at which a_s is quoted (centring only)

# Tobit fit, all 447 rows (d_fit.py TL4); LOSO nll/row 0.6786 (CUT2 0.9742, CUT1 1.0176)
CUT_TL = {
    'form': 'two-limit',
    'a_s': 2.160758,  # log2: x of the SNR limit at c_zc = C_REF (raw_cut 0.224 c/px)
    'g_s': -3.754742,  # log2 per log10: content slope of the SNR limit
    'a_b': 1.096812,  # log2: x of the blur limit at u = 0
    'b_b': 0.671381,  # log2 per log2 px: blur slope
    'p': 4.0,  # sharpness of the envelope (fixed)
    'sg': [0.416413, 0.0],  # scatter s0, s1 (s1 per max(0, Ln))
}


def smax(a, b, p):
    """(1/p) log2(2^(p a) + 2^(p b)), stable; a, b arrays or floats in log2 units"""
    m = np.maximum(a, b)
    return m + np.log2(2.0 ** (p * (a - m)) + 2.0 ** (p * (b - m))) / p


def mu_cut(u, c_zc, ln, k=CUT_TL):
    """expected x = -log2 raw_cut at blur u (array, log2 sensor px) for content c_zc (log10) and noise ln (unused by TL4: the content
    reading is already noise-referenced)"""
    x_snr = k['a_s'] + k['g_s'] * (c_zc - C_REF)
    x_blur = k['a_b'] + k['b_b'] * np.asarray(u, float)
    return smax(x_snr, x_blur, k['p'])


def sd_cut(ln, k=CUT_TL):
    p = max(0.0, ln)
    return max(0.05, math.sqrt(k['sg'][0] ** 2 + (k['sg'][1] * p) ** 2))


def content_weight(u, c_zc, k=CUT_TL):
    """w(u) = d mu / d x_snr: the share of the content credit still applied at blur u"""
    x_snr = k['a_s'] + k['g_s'] * (c_zc - C_REF)
    x_blur = k['a_b'] + k['b_b'] * np.asarray(u, float)
    e = 2.0 ** (k['p'] * (x_snr - np.maximum(x_snr, x_blur)))
    f = 2.0 ** (k['p'] * (x_blur - np.maximum(x_snr, x_blur)))
    return e / (e + f)


def make_posterior(L, lower='grid'):
    """a replacement for levelv3.posterior (L = the field.levelv3 module) that reads a cut line with 'form': 'two-limit' through mu_cut;
    every other line and term exactly as L.posterior. lower: 'grid' (U_GRID as shipped, from -0.5) or 'floor' (the prior starts at the
    calibration floor u_floor(airy) of the frame: the u_geo label cannot lie below it)"""

    def posterior(f, be, cut, ln, floor=None):
        logp = np.zeros_like(L.U_GRID)
        used = False
        for x, k, is_cut in ((L._lg(f.get('fa_tile75')), be, False), (L._lg(f.get('raw_cut')), cut, True)):
            if x is None:
                continue
            if is_cut and k.get('form') == 'two-limit':
                if f.get('c_zc') is None:
                    continue
                mu = mu_cut(L.U_GRID, f['c_zc'], ln, k)
                sd = sd_cut(ln, k)
            else:
                mu = k['a'] + k['b'] * L.U_GRID + L._drift(k['c'], ln)
                if not is_cut and (f.get('box_src') or 'raw') == 'jpeg':
                    mu = mu + k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * L.U_GRID
                if is_cut and k.get('g'):
                    if f.get('c_zc') is None:
                        continue
                    mu = mu + k['g'] * (f['c_zc'] - L.C_REF)
                sd = L._sigma(k['sg'], ln)
            logp = logp + L._loglik(x, mu, sd, L.X_NYQ if is_cut else None, None if is_cut else k.get('hi'))
            used = True
        if floor is not None:
            logp = logp + L._norm_logcdf(L.EW['b'] * (floor - L.U_GRID) / L._sigma(L.EW['sg'], ln))
        xr = L.rd_x(f)[0]
        if xr is not None and used:
            logp = logp + L.rd_ll(xr, L._rd_mu(L.U_GRID, ln), L._sigma(L.RD['sg'], ln))
        if not used:
            return None
        if lower == 'floor':
            logp = np.where(L.U_GRID >= L.u_floor(f.get('airy')) - 1e-12, logp, -np.inf)
        p = np.exp(logp - logp.max())
        p /= p.sum()
        return float(np.interp(0.5, np.cumsum(p), L.U_GRID))

    return posterior


def install(L, form='TL4', lower='grid'):
    """swap the candidate into a loaded field.levelv3 module (evaluation only). form: 'TL4' (CUT2 replaced by CUT_TL), 'ship' (only the
    lower bound changes), 'nocontent' (part content off: u2 = u1 = CUT1, the PIN guard off with it, as MAGPIE_LEVEL_PARTS without content)"""
    if form == 'JM':
        L.posterior = make_posterior(L, lower)
        return install_joint(L)
    if form == 'TL4':
        L.CUT2 = CUT_TL
    elif form == 'nocontent':
        L.PARTS = frozenset(L.PARTS - {'content'})
    post = make_posterior(L, lower)
    if form == 'G06':
        post = make_gated(L, post)
    L.posterior = post
    return L


# ---- the follow-up form G06 (eagle's recommendation for one more round; note section 7) ----
# The shipped CUT2 line unchanged, but its content term g (c_zc - C_REF) applies only when the frame's OWN Spectral Cutoff is at or above
# F_GATE. Reason (derived, checked numerically in the note): a uniform disc of diameter D (sensor px) has MTF 2 J1(pi D f)/(pi D f), first
# zero 1.22/D. A frame whose cutoff lies below 0.06 c/px carries a disc of D >~ 23 px, whose MTF at the coarse band's top (0.03 c/px) is
# <= 0.52 (0.22 at D 32): c_zc is then a blur reading, not a content reading, and crediting it rewards the blurrier frame. 0.06 = 2 x the
# coarse band top, set once from that, not swept. One-shot: reads only the frame's own raw_cut and c_zc.
F_GATE = 0.06  # cycles per sensor px


def make_gated(L, post):
    """wrap a posterior: CUT2's content term is switched off (g = 0) for a frame with raw_cut < F_GATE"""

    def posterior(f, be, cut, ln, floor=None):
        if cut is L.CUT2 and cut.get('g') and f.get('raw_cut') is not None and f['raw_cut'] < F_GATE:
            cut = dict(cut, g=0.0)
        return post(f, be, cut, ln, floor)

    return posterior


# ---- round 2: the joint model JM, p(x, c | u) with the true content c0 marginalised (note section 9) ----
# u = log2 D, D the equal-disc diameter (sensor px) of the u_geo label; a disc of diameter D has edge (LSF) sigma D/4 (checked numerically
# in o_joint.py: 1.0000/4.0000/16.0000 at D 4/16/64). x = -log2 raw_cut (raw_cut in cycles per sensor px), c = c_zc (log10 z, bins 0-4).
#   c | c0, u ~ N(c0 - kappa(u), s_c)        kappa from the disc MTF (physics, not fitted; amplitude regime: half the log10 power loss)
#   c0 | Ln   ~ N(m0 + beta Ln, sig0)        from the 146 in-focus u_geo rows (u_t < 2)
#   x | u, c0 ~ two-limit smax_4(a_s + g_s (c0 - C_REF), a_b + b_b u), sd s0, censored at the green Nyquist pin x <= 2
# The frame's likelihood at u = N(c; m0 + beta Ln - kappa(u), sqrt(sig0^2 + s_c^2)) * E_{c0 | c, u} p(x | u, c0) (Gauss-Hermite, 24 nodes).
CUT_JM = {
    'form': 'joint',
    'a_s': 2.187850,
    'g_s': -3.890203,
    'a_b': 1.053171,
    'b_b': 0.688647,
    'p': 4.0,
    'sg': [0.416990, 0.0],
    'm0': 2.636952,  # log10: in-focus content at Ln 0
    'beta': -0.062295,  # log10 per Ln (within-scene; physics for an amplitude SNR would be -0.301: c_zc is nearly noise-free)
    'sig0': 0.247898,  # log10: spread of in-focus content between scenes
    's_c': 0.052709,  # log10: within-stack scatter of c at fixed content
    'w': [
        0.336061,
        0.293999,
        0.184919,
        0.112067,
        0.08183,
    ],  # median in-focus power share of coarse bins 0-4 (u_geo rows, u_t < 2)
}
_FB = (np.arange(5) + 0.5) * 0.25 / 40  # coarse bin centres, cycles per sensor px
_GH_T, _GH_W = np.polynomial.hermite.hermgauss(24)


def _j1(x):
    """Bessel J1 by its integral representation (numpy only)"""
    t = np.linspace(0, np.pi, 2001)
    x = np.atleast_1d(np.asarray(x, float))
    return np.trapezoid(np.cos(t[None, :] - x[:, None] * np.sin(t[None, :])), t, axis=1) / np.pi


def _kappa_table(w):
    """kappa(u) = -0.5 log10( sum_b w_b MTF_D(f_b)^2 / sum_b w_b ), D = 2^u, MTF of a uniform disc 2 J1(pi D f) / (pi D f)"""
    uk = np.arange(-1.0, 8.01, 0.05)
    kap = []
    for u in uk:
        x = np.pi * 2.0**u * _FB
        m = np.where(x > 1e-9, 2 * _j1(x) / np.maximum(x, 1e-9), 1.0)
        kap.append(-0.5 * math.log10(max(np.sum(np.asarray(w) * m * m) / np.sum(w), 1e-12)))
    return uk, np.array(kap)


_KU, _KAP = _kappa_table(CUT_JM['w'])


def kappa(u):
    return np.interp(u, _KU, _KAP)


def joint_loglik(u, x, c, ln, k=CUT_JM, x_nyq=2.0):
    """log p(x, c | u) over the array u (the level grid): the content marginal plus the cutoff averaged over c0 | c, u"""
    from math import erfc, sqrt

    ku = kappa(u)
    a, b = k['sig0'] ** 2, k['s_c'] ** 2
    prior = k['m0'] + k['beta'] * ln
    s_m = sqrt(a + b)
    log_c = -0.5 * ((c - (prior - ku)) / s_m) ** 2 - math.log(s_m * sqrt(2 * math.pi))
    mean = (a * (c + ku) + b * prior) / (a + b)
    sdc = sqrt(a * b / (a + b))
    sd = sd_cut(ln, k)
    acc = np.zeros_like(np.asarray(u, float))
    for t, wt in zip(_GH_T, _GH_W):
        c0 = mean + sqrt(2) * sdc * t
        mu = smax(k['a_s'] + k['g_s'] * (c0 - C_REF), k['a_b'] + k['b_b'] * np.asarray(u, float), k['p'])
        if x <= x_nyq + 1e-9:  # censored at the green Nyquist pin: P(X <= 2)
            dens = 0.5 * np.array([erfc(-v / sqrt(2)) for v in (x_nyq - mu) / sd])
        else:
            dens = np.exp(-0.5 * ((x - mu) / sd) ** 2) / (sd * sqrt(2 * math.pi))
        acc = acc + wt / sqrt(math.pi) * dens
    return log_c + np.log(np.maximum(acc, 1e-300))


def make_joint(L, post):
    """wrap a posterior so that a cut line with 'form': 'joint' is read through joint_loglik; Box Edges, the floor term and RAW Detail
    exactly as levelv3.posterior (BE stays its own line, U_GRID from -0.5 is the stated prior)"""

    def posterior(f, be, cut, ln, floor=None):
        if cut.get('form') != 'joint':
            return post(f, be, cut, ln, floor)
        logp = np.zeros_like(L.U_GRID)
        used = False
        xb = L._lg(f.get('fa_tile75'))
        if xb is not None:
            mu = be['a'] + be['b'] * L.U_GRID + L._drift(be['c'], ln)
            if (f.get('box_src') or 'raw') == 'jpeg':
                mu = mu + be.get('o_jpeg', 0.0) + be.get('o_jpeg1', 0.0) * L.U_GRID
            logp = logp + L._loglik(xb, mu, L._sigma(be['sg'], ln), None, be.get('hi'))
            used = True
        xc = L._lg(f.get('raw_cut'))
        if xc is not None and f.get('c_zc') is not None:
            logp = logp + joint_loglik(L.U_GRID, xc, f['c_zc'], ln, cut, L.X_NYQ)
            used = True
        if floor is not None:
            logp = logp + L._norm_logcdf(L.EW['b'] * (floor - L.U_GRID) / L._sigma(L.EW['sg'], ln))
        xr = L.rd_x(f)[0]
        if xr is not None and used:
            logp = logp + L.rd_ll(xr, L._rd_mu(L.U_GRID, ln), L._sigma(L.RD['sg'], ln))
        if not used:
            return None
        p = np.exp(logp - logp.max())
        p /= p.sum()
        return float(np.interp(0.5, np.cumsum(p), L.U_GRID))

    return posterior


def install_joint(L):
    """evaluation only: CUT2 replaced by CUT_JM, read through make_joint"""
    L.CUT2 = CUT_JM
    L.posterior = make_joint(L, L.posterior)
    return L


def _selftest():
    """synthetic checks (numbers quoted in the note): the envelope, the fade of the content credit, and the hidden-prior effect of a
    flat likelihood"""
    u = np.array([-0.5, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    for c in (1.5, 2.0, 2.5, 3.0):
        w = content_weight(u, c)
        print(
            f'c_zc {c}: mu '
            + ' '.join(f'{v:5.2f}' for v in mu_cut(u, c, 0.0))
            + '   w '
            + ' '.join(f'{v:4.2f}' for v in w)
        )
    # crossing point u* where x_blur = x_snr, per c
    for c in (1.5, 2.0, 2.5, 3.0):
        k = CUT_TL
        us = (k['a_s'] + k['g_s'] * (c - C_REF) - k['a_b']) / k['b_b']
        print(
            f'c_zc {c}: SNR limit x_snr {k["a_s"] + k["g_s"] * (c - C_REF):5.2f} (raw_cut {2 ** -(k["a_s"] + k["g_s"] * (c - C_REF)):.4f} c/px), crossing u* {us:5.2f} log2 px'
        )


if __name__ == '__main__':
    _selftest()
