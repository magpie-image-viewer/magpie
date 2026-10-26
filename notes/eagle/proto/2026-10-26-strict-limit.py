# PROTOTYPE, not runtime code (eagle, 2026-10-26). Strict system limit for level v3 and the censored RAW Edge Width floor.
"""Strict limit candidates for field/levelv3.py (merged30), applied to ONE frame's own readings (one-shot, as level_of).

Units: u, u_lim, u_c in log2 sensor px (equal-disc diameter on the u_geo scale of the forward lines); airy in sensor px (equal-variance
disc of the Airy core, merged.AIRY_UM x N / pitch); Ln = log2(sn_ref / S0); S in percent.

Observation model (shipped): each reading r gives x_r = a_r + b_r u + drift_r(Ln) + scatter; the forward lines were fitted on the u_geo
stacks with the label u_t = log2 hypot(D_PIX, KD airy, D_def). So a frame in perfect focus (D_def = 0) has u_t = u_c,

    u_c = log2 hypot(D_PIX, KD airy)        (D_PIX 0.9, KD 0.6: the calibration floor of every forward line)

and the shipped limit is u_lim = u_c + BETA max(0, Ln): the limit IS the calibration floor. Two consequences (derived; checked in
selftest() below and on the reference stacks in the note):
  1. An unbiased reading of an in-focus frame lands below u_c half the time, so about half of the in-focus frames read S = 100; the min of
     two readings (u2, u_ew) lands below more often (0.75 for two equal-weight readings at the floor).
  2. The RAW Edge Width line x_ew = 0.088 + 0.458 u was fitted on u_t >= u_c. Its value at u_c is about 1 px; every ew_s below that is an
     extrapolation below the calibrated support, and the 0.40 px table end maps to u_ew = -3.08, about three octaves under u_c.

Censored floor (task 3). A RAW Edge Width reading cannot certify a blur below the calibration floor:
    min form:        u_ew_c = max(u_ew, u_c);  u = min(u2, u_ew_c)
    posterior form:  a floor reading (ew_s <= 0.40 px) enters the u2 posterior as the censored observation x_ew <= x_ew(u_c), i.e. the
                     factor Phi(b_ew (u_c - u) / sd_ew(Ln)); off the floor the min form is used.
The brief's literal point (where the line meets the reading's resolution floor, s ~0.45 px) is u = (log2 0.45 - 0.088) / 0.458 = -2.71:
still 2.7 octaves under every candidate limit, so it would change no S. The physically consistent meeting point is u_c: the reading's
resolution floor (0.45 px optical sigma) lies below the system's own optical floor (pixel + low-pass + diffraction), so a floor reading
says 'at the system floor', which is u_c on the label scale.

Limit candidates (all keep BETA = 0.12 and the separate noise term):
    L0   shipped           u_c + BETA Ln+
    LK   derived KD        log2 hypot(D_PIX, 0.42 airy) + BETA Ln+  (0.42 = 0.80 LSF-peak equivalence of a Gaussian core / u_geo scale 1.9)
    LP   derived system    log2 hypot(0.97, 0.42 airy) + BETA Ln+   (pixel box + OLPF sigma 0.5 (inferred) in LSF-peak discs / 1.9)
    LQ   strict floor      u_c + DQ + BETA Ln+, DQ = q16 of e over the best-focus reference frames (-0.19 [-0.24, -0.07], 77 stacks)
    LQK  LQ with derived KD
Each limit below u_c caps a censored floor frame at S = 100 2^-(u_c - u_lim)."""

import math

import numpy as np

try:  # the shipped level, when run inside the repository
    from field import levelv3 as LV
except ImportError:  # selftest only
    LV = None

KD_DERIVED = (
    0.80 / 1.9
)  # LSF-peak equivalence of a Gaussian core (3.19 sigma / 4 sigma) over the u_geo px scale D_spec / D_geo
D_PIX_DERIVED = (
    3.19 * math.sqrt(1.0 / 12.0 + 0.5**2) / 1.9
)  # pixel box (sigma 1/sqrt 12) + OLPF sigma 0.5 px (inferred), LSF-peak disc
DQ = (
    -0.192
)  # q16 of e (censored u) over 77 best-focus reference frames (33 u_geo stack best + 44 card peaks); note section 3


def u_c(airy):
    """the calibration floor of the forward lines (log2 px): the u_geo label of a frame in perfect focus"""
    return math.log2(math.hypot(LV.D_PIX, LV.KD * (airy or 0.0)))


def limit(name, airy, ln):
    """log2 system limit of candidate `name` at aperture airy (px) and noise ln"""
    a = airy or 0.0
    lp = max(0.0, ln)
    if name == 'L0':
        return LV.limit(a, ln)
    if name == 'LK':
        return math.log2(math.hypot(LV.D_PIX, KD_DERIVED * a)) + LV.BETA * lp
    if name == 'LP':
        return math.log2(math.hypot(D_PIX_DERIVED, KD_DERIVED * a)) + LV.BETA * lp
    if name == 'LQ':
        return u_c(a) + DQ + LV.BETA * lp
    if name == 'LQK':
        return math.log2(math.hypot(LV.D_PIX, KD_DERIVED * a)) + DQ + LV.BETA * lp
    raise ValueError(name)


X_RES = math.log2(
    0.45
)  # sensor px: the RAW Edge Width resolution floor (s <= ~0.45 px; notes/eagle/2026-10-26-ew-floor.md section 2)


def posterior_with_floor(f, ln, uc, at='uc'):
    """u2's posterior (Box Edges + content cutoff, as levelv3.posterior) times the censored floor term P(x_ew <= x_c | u):
    at='uc':  x_c = the line's value at the calibration floor u_c  -> Phi(b_ew (uc - u) / sd_ew)  (50 % at u_c, gentle)
    at='res': x_c = log2 0.45 px, the reading's own resolution floor -> Phi((X_RES - a_ew - b_ew u) / sd_ew)  (the line and its
              scatter as calibrated; the steepest legitimate pull)"""
    logp = np.zeros_like(LV.U_GRID)
    be = LV.BE if LV.part('split') else LV.BE_ONE
    cut = LV.CUT2 if LV.part('content') else LV.CUT1
    used = False
    for x, k, is_cut in ((LV._lg(f.get('fa_tile75')), be, False), (LV._lg(f.get('raw_cut')), cut, True)):
        if x is None:
            continue
        mu = k['a'] + k['b'] * LV.U_GRID + LV._drift(k['c'], ln)
        if not is_cut and (f.get('box_src') or 'raw') == 'jpeg':
            mu = mu + k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * LV.U_GRID
        if is_cut and k.get('g'):
            if f.get('c_zc') is None:
                continue
            mu = mu + k['g'] * (f['c_zc'] - LV.C_REF)
        logp = logp + LV._loglik(
            x, mu, LV._sigma(k['sg'], ln), LV.X_NYQ if is_cut else None, None if is_cut else k.get('hi')
        )
        used = True
    sd = LV._sigma(LV.EW['sg'], ln)
    if at == 'uc':
        logp = logp + LV._norm_logcdf(LV.EW['b'] * (uc - LV.U_GRID) / sd)
    else:
        logp = logp + LV._norm_logcdf((X_RES - LV.EW['a'] - LV._drift(LV.EW['c'], ln) - LV.EW['b'] * LV.U_GRID) / sd)
    p = np.exp(logp - logp.max())
    p /= p.sum()
    return float(np.interp(0.5, np.cumsum(p), LV.U_GRID)), used


def level(f, smear, lim='L0', floor='min'):
    """the level v3 record of one frame under limit `lim` and floor rule `floor` ('none' = shipped extrapolation, 'min', 'post',
    'post45' (posterior, censored at the 0.45 px resolution floor)).
    Same states, caps and smear clamp as levelv3.level_of; only u (the RAW Edge Width floor) and u_lim change."""
    base = LV.level_of(f, smear)
    ln, u2, ue = base['ln'], base['u2'], base['ue']
    uc = u_c(f.get('airy'))
    if LV.part('ew') and ue is not None and floor != 'none':
        at_floor = (f.get('ew_s') or 9.0) <= 0.40 + 1e-9
        if floor in ('post', 'post45') and at_floor:
            u_post, used = posterior_with_floor(f, ln, uc, 'uc' if floor == 'post' else 'res')
            vals = [u_post if used else uc]
        else:
            vals = [v for v in (u2, max(ue, uc)) if v is not None]
        u = min(vals)
    else:
        u = base['u']
    ul = limit(lim, f.get('airy'), ln)
    S, capped = None, False
    if u is not None and base['state'] in ('measured', 'blur-evidenced'):
        S = 100.0 * 2.0 ** -max(0.0, u - ul)
        capped = bool(smear) or f.get('fa_tile75') is None
        if capped:
            S = min(S, LV.CAP_S)
        if smear and LV.part('smear'):
            S = max(S, LV.BANDS[2])
    return dict(base, S=S, u=u, u_lim=ul, capped=capped, u_c=uc)


def selftest(seed=1):
    """synthetic check of the two derived consequences: share of in-focus frames at S 100 under the shipped limit for one reading, for
    min(two readings) (shipped) and after censoring; and S of an in-focus frame under a limit DQ below the floor"""
    rng = np.random.default_rng(seed)
    n = 200000
    uc0 = 0.0  # in-focus frame, true u = u_c
    sd2, sde = (
        0.30,
        0.623 / 0.458,
    )  # u2 posterior scatter near focus (robust sd of e2 on the stack best: 0.23-0.34); RAW Edge Width
    u2 = uc0 + sd2 * rng.standard_normal(n)
    ue = uc0 + sde * rng.standard_normal(n)
    share = lambda u, lim: float(np.mean(u <= lim + 1e-12))  # noqa: E731
    out = dict(
        one=share(u2, uc0),
        min_shipped=share(np.minimum(u2, ue), uc0),
        min_censored=share(np.minimum(u2, np.maximum(ue, uc0)), uc0),
    )
    u_cen = np.minimum(u2, np.maximum(ue, uc0))
    out['strict_share_at_100'] = share(u_cen, uc0 + DQ)
    out['strict_median_S'] = float(np.median(100 * 2.0 ** -np.maximum(0.0, u_cen - (uc0 + DQ))))
    # the brief's literal meeting point of the line with the 0.45 px resolution floor
    out['u_meet_045'] = (math.log2(0.45) - 0.08759491878892721) / 0.458163977485303
    return out


if __name__ == '__main__':
    r = selftest()
    for k, v in r.items():
        print(f'{k}: {v:.3f}')
    print(
        'derived D_PIX (pixel + OLPF 0.5, LSF-peak, /1.9):',
        round(D_PIX_DERIVED, 3),
        ' derived KD:',
        round(KD_DERIVED, 3),
    )
