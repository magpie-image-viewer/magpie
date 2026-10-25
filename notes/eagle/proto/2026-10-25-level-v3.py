"""PROTOTYPE, not runtime code. eagle 2026-10-25, level v3: one-shot blur u_abs from Box Edges + Spectral Cutoff (+ Edge Steepness
at low noise), a per-frame uncertainty, the Level Evidence state and the score S. numpy only.

Design note: notes/eagle/2026-10-25-level-v3-design.md. Fitted constants: <magpie-data>/eagle-level-v3/constants.json (e_fit.py).

Observation model (per frame, everything from the frame itself)
---------------------------------------------------------------
u      = log2 of the frame's total blur as an equal-disc diameter in sensor px: u = log2 hypot(D_lim, D_def), D_lim = max(D_PIX, airy)
         (the body/lens floor at this aperture; diffraction only past the DLA) and D_def the defocus (or other) blur disc.
Ln     = log2(sn_ref / s0): the frame's own Exposure Noise (Frame Noise line at the reference exposure), s0 = 2.10 (merged MAIN s0).
Readings, all as 'blur-like' log2 numbers (larger = blurrier):
  x_be  = -log2(fa_tile75)  Box Edges, two-pass tiles (120 + 240 px grids, median of the per-scale es_q75); steepness ~ 1 / edge width
  x_es  = -log2(es_n50)     Edge Steepness (noise-subtracted steepness, same grids)
  x_cut = -log2(raw_cut)    Spectral Cutoff: highest frequency (cycles per sensor px) where the G1 x G2 cross spectrum still has z >= 3;
                            capped at the green Nyquist 0.25 -> x_cut >= 2 exactly (a censored observation)
Forward model of reading r (fitted on the u_geo stacks; noise drift d_r measured label-free on the card ISO ladder):
  mu_r(u, Ln, src) = a_r + b_r u + d_r(Ln) + o_r[src],   x_r ~ Normal(mu_r, sigma_r(Ln)^2)
  censoring: x_cut at 2.0 means 'at or below the Nyquist pin'; x_be / x_es at or above their ceiling hi_r mean 'at or above'
  (no steep tile left to read: the reading stops responding).
Recommended inputs: Box Edges + Spectral Cutoff (use_es=False; Edge Steepness added no information on the stacks).
Posterior on a grid of u with a flat prior, each reading's log-likelihood times a gate w_r(sn_ref) in [0, 1] (w = 1 for Box Edges and
the cutoff; for Edge Steepness a smooth logistic switch-off around sn_ref 4, where its ladder bias explodes).
  u_abs   = posterior median;  sigma_u = posterior sd x K_SIG (K_SIG calibrates the independence assumption, measured LOSO)
  S       = 100 x 2^-max(0, u_abs - u_lim),  u_lim = log2 max(D_PIX, airy) + BETA Ln   (BETA 0.12 shipped, the noise ceiling)
Level Evidence (one state per frame):
  measured        z_f = 10^tdf >= 3 (fine-band G1 x G2 detection SNR; null N(0, 1), notes/eagle 5bx)
  blur-evidenced  z_f < 3 and sn_ref <= SN_CLIP (8.94, the stage-B Ln clip; owner option A): soft with confidence, S shown with its range
  noise-limited   z_f < 3 and sn_ref > SN_CLIP: no S, no level ('not measurable at this noise'); ranked only
A frame with no reading at all (no RAW) is not handled here (J5 path unchanged)."""

import math

import numpy as np

D_PIX = 0.9  # sensor px, field/merged.py (median in-focus floor of the owner's through-focus stacks)
BETA = 0.12  # log2 px per Ln, field/merged.py (the shipped noise term of the limit)
S0 = 2.10038161277771  # field/merged.py MAIN s0
SN_CLIP = 2.10038161277771 * 2**2.0894913287535988  # = 8.94, the stage-B Ln clip (merged MAIN hi)
Z_F_MIN = 3.0  # fine-band detection SNR for 'measured' (signal gate, 5bx)
X_NYQ = 2.0  # -log2(0.25): the Spectral Cutoff pin at the green Nyquist
U_GRID = np.arange(-0.5, 7.0, 0.01)  # log2 sensor px


def norm_logpdf(x, mu, sd):
    return -0.5 * ((x - mu) / sd) ** 2 - math.log(sd * math.sqrt(2 * math.pi))


def norm_logcdf(z):
    """log Phi(z), numerically safe for very negative z (asymptotic tail)"""
    z = np.asarray(z, float)
    out = np.empty_like(z)
    lo = z < -5
    out[~lo] = np.log(np.maximum(0.5 * (1 + _erf(z[~lo] / math.sqrt(2))), 1e-300))
    zl = z[lo]
    out[lo] = -0.5 * zl * zl - np.log(-zl) - 0.5 * math.log(2 * math.pi)
    return out


def _erf(x):
    """erf without scipy (Abramowitz-Stegun 7.1.26, |error| < 1.5e-7)"""
    x = np.asarray(x, float)
    s = np.sign(x)
    a = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * a)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(
        -a * a
    )
    return s * y


def drift(c, ln):
    """the label-free noise drift of a reading at noise Ln (ladder fit): c[0] max(0, Ln) + c[1] max(0, Ln)^2 (log2 units)"""
    p = max(0.0, ln)
    return c[0] * p + c[1] * p * p


def sigma_of(sg, ln):
    """the reading's scatter around its forward model at noise Ln: sqrt(s0^2 + (s1 max(0, Ln))^2), floored"""
    p = max(0.0, ln)
    return max(0.05, math.sqrt(sg[0] ** 2 + (sg[1] * p) ** 2))


def es_gate(sn_ref, centre=4.0, width_oct=0.15):
    """weight of Edge Steepness in [0, 1]: logistic in log2 sn_ref around `centre` (sn_ref 4: its ladder bias reaches -0.3 log2 at far
    frames by sn 3.8 and -2 at 12.8); 0.9 at 3.5, 0.1 at 4.6 with width 0.15 octave"""
    if sn_ref is None or not (sn_ref > 0):
        return 0.0
    return 1.0 / (1.0 + math.exp((math.log2(sn_ref) - math.log2(centre)) / width_oct))


def loglik_reading(x, mu, sd, lo=None, hi=None):
    """log p(x | u) over the grid: Gaussian, with a censored observation at the pins: x <= lo (Nyquist pin of the cutoff) -> log P(X <= lo),
    x >= hi (ceiling of a steepness reading) -> log P(X >= hi)"""
    if lo is not None and x <= lo + 1e-9:
        return norm_logcdf((lo - mu) / sd)
    if hi is not None and x >= hi - 1e-9:
        return norm_logcdf((mu - hi) / sd)
    return norm_logpdf(x, mu, sd)


def readings_of(f, arm='two'):
    """blur-like readings of a frame dict (feature names as in the runtime rows); None when missing"""

    def lg(v):
        return -math.log2(v) if (v is not None and v == v and v > 0) else None

    return dict(be=lg(f.get('fa_tile75')), es=lg(f.get('es_n50')), cut=lg(f.get('raw_cut')))


def posterior(f, K, use_es=False):
    """-> dict(u_abs, sigma_u, post (grid), used) for one frame. f: dict with fa_tile75, es_n50, raw_cut, sn_ref, box_src, airy.
    K: the constants (constants.json): per reading a, b, drift c, sigma sg, ceiling hi, src offset o_jpeg."""
    ln = math.log2(f['sn_ref'] / S0)
    x = readings_of(f)
    src = f.get('box_src') or 'raw'
    logp = np.zeros_like(U_GRID)
    used = []
    for r in ('be', 'es', 'cut'):
        if x[r] is None or (r == 'es' and not use_es):
            continue
        k = K[r]
        w = es_gate(f['sn_ref']) if r == 'es' else 1.0
        if w < 1e-3:
            continue
        mu = k['a'] + k['b'] * U_GRID + drift(k['c'], ln) + (k.get('o_jpeg', 0.0) if src == 'jpeg' else 0.0)
        sd = sigma_of(k['sg'], ln)
        lo = X_NYQ if r == 'cut' else None
        hi = k.get('hi')
        logp = logp + w * loglik_reading(x[r], mu, sd, lo, hi)
        used.append(r)
    if not used:
        return None
    p = np.exp(logp - logp.max())
    p /= p.sum()
    cdf = np.cumsum(p)
    u_med = float(np.interp(0.5, cdf, U_GRID))
    mean = float((p * U_GRID).sum())
    sd = float(math.sqrt(max((p * (U_GRID - mean) ** 2).sum(), 1e-12)))
    return dict(u_abs=u_med, sigma_u=sd * K.get('k_sig', 1.0), post=p, used=used, ln=ln)


def u_limit(airy, ln):
    """log2 of the system limit: body floor D_PIX, diffraction past the DLA (airy > D_PIX), the shipped noise ceiling BETA Ln"""
    return math.log2(max(D_PIX, airy or 0.0)) + BETA * max(0.0, ln)


def evidence(f):
    """Level Evidence state of a frame from its own fine-band detection SNR and its own noise"""
    tdf = f.get('tdf')
    zf = 10.0**tdf if tdf is not None else 0.0
    if zf >= Z_F_MIN:
        return 'measured'
    return 'noise-limited' if f['sn_ref'] > SN_CLIP else 'blur-evidenced'


def level_v3(f, K, use_es=False):
    """-> dict(state, S (None when noise-limited), u_abs, sigma_u, u_lim, S_lo, S_hi (the 90 % range of S))"""
    st = evidence(f)
    po = posterior(f, K, use_es)
    if po is None:
        return dict(state='none', S=None)
    ul = u_limit(f.get('airy'), po['ln'])

    def s_of(u):
        return 100.0 * 2.0 ** -max(0.0, u - ul)

    out = dict(state=st, u_abs=po['u_abs'], sigma_u=po['sigma_u'], u_lim=ul, used=po['used'])
    if st == 'noise-limited':
        out.update(S=None, S_lo=None, S_hi=None)
    else:
        out.update(
            S=s_of(po['u_abs']),
            S_lo=s_of(po['u_abs'] + 1.645 * po['sigma_u']),
            S_hi=s_of(po['u_abs'] - 1.645 * po['sigma_u']),
        )
    return out


# ------------------------------------------------------------------------------------------------------------------------------
# synthetic self-test: readings drawn from the forward model at known u, with the Nyquist pin and the steepness ceiling; the posterior
# median must recover u where the readings respond, and widen (not bias) where they are pinned.
def _synthetic_test(seed=1):
    rng = np.random.default_rng(seed)
    K = dict(
        be=dict(a=1.35, b=0.55, c=(-0.10, 0.0), sg=(0.25, 0.05), hi=3.5, o_jpeg=0.0),
        es=dict(a=1.70, b=0.50, c=(0.0, -0.08), sg=(0.30, 0.10), hi=3.8, o_jpeg=0.0),
        cut=dict(a=0.60, b=0.75, c=(0.0, 0.17), sg=(0.30, 0.15)),
        k_sig=1.0,
    )
    rows = []
    for sn in (2.0, 6.0, 12.0):
        ln = math.log2(sn / S0)
        for u in (0.3, 1.0, 2.0, 3.0, 4.5):
            est = []
            for _ in range(200):
                f = dict(sn_ref=sn, airy=0.87, box_src='raw')
                for r, name in (('be', 'fa_tile75'), ('es', 'es_n50'), ('cut', 'raw_cut')):
                    k = K[r]
                    x = k['a'] + k['b'] * u + drift(k['c'], ln) + rng.normal(0, sigma_of(k['sg'], ln))
                    if r == 'cut':
                        x = max(X_NYQ, x)  # the Nyquist pin
                    if r in ('be', 'es'):
                        x = min(k['hi'], x)  # the ceiling
                    f[name] = 2.0**-x
                po = posterior(f, K)
                est.append((po['u_abs'], po['sigma_u']))
            e = np.array(est)
            rows.append((sn, u, e[:, 0].mean() - u, e[:, 0].std(), e[:, 1].mean()))
    print('synthetic: sn_ref, true u, bias of u_abs, sd of u_abs, mean posterior sd')
    for r in rows:
        print('  sn %5.1f  u %4.1f  bias %+5.2f  sd %4.2f  post sd %4.2f' % r)
    return rows


if __name__ == '__main__':
    _synthetic_test()
