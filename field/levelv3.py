# SPDX-License-Identifier: GPL-3.0-or-later
"""Level v3: the level path of eagle's candidate C4 (notes/eagle/2026-10-25-content-correction.md, notes/eagle/proto/
2026-10-25-cc-round2.py), shipped since merged30 (2026-10-26, owner: merge and enable); MAGPIE_LEVEL=off keeps the old merged27 level as a debug fallback. Everything
is one-shot: a frame's level reads only the frame's own readings, and the burst order is the shown score S (rawgate.score_frames).

    MAGPIE_LEVEL        v3 (default, unset) | off (the merged27 level, debug only)
    MAGPIE_LEVEL_PARTS  comma list of the parts that are on when MAGPIE_LEVEL=v3, default all of split,content,ew,smear,unmeas,diffr

Parts, one per decision of the owner's sheet (D1 to D6):
  split    D1  Box Edges reads the camera-JPEG box with a blur-dependent offset o_jpeg + o_jpeg1 u (off: v3's one constant offset,
               the 'stored' Box Edges line of magpie-data/eagle-level-v3/constants.json, for both sources)
  content  D2  the Spectral Cutoff's forward line carries the content-to-noise term g (c_zc - C_REF): u2 instead of u1 (off: u1)
  ew       D3  the RAW Edge Width, through its own line and only where the fine band is detected (z_f >= 3), joins the level, censored at the calibration floor u_floor (off the floor u = min(u2, max(u_ew, u_floor)); at the floor ew_s <= 0.40 u is the u2 posterior pulled to the floor, no min)
  smear    D4  a smear-detected frame is held between Soft and Probably sharp: S >= BANDS[2] (the smear cap at likely stays)
  unmeas   D5  no fine band (z_f < 3), no smear and no Spectral Cutoff reading: not measurable, no level and no rank
  diffr    D6  the system limit u_lim = log2 hypot(D_PIX, KD_LIM airy) + BETA Ln (off: log2 max(D_PIX, airy) + BETA Ln)
Estimators: per reading r (be = -log2 fa_tile75, cut = -log2 raw_cut, ew = log2 ew_s) the blur-like value x_r is Normal(a + b u + drift(Ln)
+ offsets, sd(Ln)); the cutoff is censored at the green Nyquist pin 2.0, Box Edges at its ceiling hi. The posterior over u on U_GRID (flat prior)
gives u1 and u2 as the median. Units: u in log2 sensor px (equal-disc diameter), Ln = log2(sn_ref / S0), c_zc in log10, S in percent.
Box Edges is the owner's two-pass reading (merged32, notes/eagle/2026-10-26-box-edges-dof.md): fa_tile75 = 2^mean(log2 q75) of the 120 and 240 px tiles. Its lines BE and BE_ONE
are refitted on it (analysis-scripts/levelcheck/collect_be2p.py, refit_be2p.py: eagle's Tobit protocol, u_geo stacks only, kd 0.6, ladder drift from the card ISO ladder).
The Spectral Cutoff, Edge Width, Edge Steepness and limit constants are eagle's, ported as they are (magpie-data/eagle-content-correction/constants_r2.json 'kd')."""

import math
import os

import numpy as np

PARTS_ALL = (
    'split',
    'content',
    'ew',
    'smear',
    'unmeas',
    'diffr',
)  # the six level parts in the owner's order D1 .. D6


def _parse():
    """(mode, parts) from MAGPIE_LEVEL and MAGPIE_LEVEL_PARTS; an unknown value is an error, not a silent default"""
    mode = (os.environ.get('MAGPIE_LEVEL') or 'v3').strip().lower()
    if mode not in ('off', 'v3'):
        raise ValueError(f'MAGPIE_LEVEL={mode!r}: use off or v3')
    raw = os.environ.get('MAGPIE_LEVEL_PARTS')
    parts = (
        PARTS_ALL if raw is None or not raw.strip() else tuple(x.strip().lower() for x in raw.split(',') if x.strip())
    )
    bad = [x for x in parts if x not in PARTS_ALL]
    if bad:
        raise ValueError(f'MAGPIE_LEVEL_PARTS: unknown part {bad}; the parts are {",".join(PARTS_ALL)}')
    return mode, frozenset(parts)


MODE, PARTS = _parse()
ON = MODE == 'v3'  # the switch: True (default) = level v3; False = the merged27 level (MAGPIE_LEVEL=off, debug)
TAG = (
    '+v3:' + ','.join(p for p in PARTS_ALL if p in PARTS) if ON else ''
)  # appended to merged.MODEL_V: every cache key carries the switch


def part(name):
    """True when the switch is v3 and the part `name` (one of PARTS_ALL) is on"""
    return ON and name in PARTS


D_PIX = 0.9  # sensor px: the body / lens floor (equal to merged.D_PIX; merged passes its own to limit())
BETA = 0.12  # log2 px per Ln unit: the noise term of the limit (equal to merged.BETA)
KD = 0.6  # calibration floor of the forward lines: the diffraction disc's scale in the u_geo px label of the owner's through-focus stacks (eagle's fit; barely identified, flat over 0.3-0.8)
KD_LIM = (
    0.80 / 1.9
)  # = 0.42: the diffraction scale of the system limit, from physics. The Airy core is a Gaussian of sigma airy / 4; the LSF peak of a Gaussian equals that
# of a uniform disc of D = 3.19 sigma, so D = 0.80 airy in spectral px; the u_geo px scale is D_spec / D_geo = 1.9 (KNOWLEDGE 5bm, within-stack spectral ratio)
BANDS = (74.0, 45.0, 28.0)  # percent: the level cuts Sharp / Probably sharp / Soft (equal to merged.BANDS)
S0 = 2.10038161277771  # merged MAIN s0: the noise level Ln = log2(sn_ref / S0) is measured from
SN_CLIP = (
    2.10038161277771 * 2**2.0894913287535988
)  # = 8.94: above it a frame without a fine band is noise-limited, not blur-evidenced
Z_F_MIN = 3.0  # fine-band detection SNR (z_f = 10^tdf) of a measured frame, and the gate of the RAW Edge Width
X_NYQ = 2.0  # -log2(0.25): the Spectral Cutoff pin at the green Nyquist (a censored reading)
C_REF = 2.5  # log10 coarse-band z at which the cutoff's content line is quoted
EW_PIN = math.log2(0.40)  # RAW Edge Width floor (sensor px): a reading at the floor reads 'at or below'
CAP_S = 73.9  # percent: the cap of a smear-detected frame or one with no Box Edges reading (at most Probably sharp)
U_GRID = np.arange(-0.5, 7.0, 0.01)  # log2 sensor px: the grid of the posterior

# forward lines per reading: x = a + b u + c0 max(0,Ln) + c1 max(0,Ln)^2 [+ o_jpeg + o_jpeg1 u (Box Edges, JPEG box)] [+ g (c_zc - C_REF) (cutoff)].
# The JPEG offsets o_jpeg, o_jpeg1 apply only to box_src 'jpeg', which no CR3 frame has since merged33 (the JPEG Box Switch is retired:
# the RAW Box at every noise level); they stay with the fit they came from (a and b are set by the RAW rows alone, the JPEG rows
# having their own free intercept and slope; only the shared scatter sg saw JPEG rows);
# sg: scatter sqrt(sg0^2 + (sg1 max(0,Ln))^2); hi: Box Edges ceiling. BE, BE_ONE: refit on the two-pass Box Edges (merged32); the others: eagle's 'kd' constant set of constants_r2.json
BE = {
    'a': 1.995354544212438,
    'b': 0.29642256825403074,
    'c': [-0.1982728679403048, 0.0],
    'o_jpeg': -0.6521104017286029,
    'o_jpeg1': 0.3691365458811672,
    'sg': [0.32436398517133147, 0.05035188373333874],
    'hi': 3.4990682074917903,
}
BE_ONE = {  # the split off: v3's one constant JPEG offset (a refit of the same two-pass readings without o_jpeg1)
    'a': 1.78241054911225,
    'b': 0.3805986917475488,
    'c': [-0.1982728679403048, 0.0],
    'o_jpeg': -0.07374358479037374,
    'sg': [0.3714049351179203, 0.048887666565066004],
    'hi': 3.4990682074917903,
}
CUT1 = {
    'a': 1.4697853917434913,
    'b': 0.48438870402318834,
    'c': [0.0, 0.21842788413508704],
    'sg': [0.42541337696687614, 0.20519755110294405],
}  # u1
CUT2 = {  # u2: the content term replaces the ladder drift
    'a': 2.1842671950672043,
    'b': 0.34715979833584454,
    'c': [0.0, 0.0],
    'g': -1.9132511340355833,
    'sg': [0.4098379109983509, 0.10459470308609604],
}
EW = {
    'a': 0.08759491878892721,
    'b': 0.458163977485303,
    'c': [0.0, 0.0],
    'sg': [0.6233578431992038, 0.06940540096546366],
}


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


def _norm_logcdf(z):
    """log Phi(z), numerically safe for very negative z (asymptotic tail); z: array"""
    z = np.asarray(z, float)
    out = np.empty_like(z)
    lo = z < -5
    out[~lo] = np.log(np.maximum(0.5 * (1 + _erf(z[~lo] / math.sqrt(2))), 1e-300))
    zl = z[lo]
    out[lo] = -0.5 * zl * zl - np.log(-zl) - 0.5 * math.log(2 * math.pi)
    return out


def _drift(c, ln):
    """the label-free noise drift of a reading at noise Ln (ladder fit): c[0] max(0, Ln) + c[1] max(0, Ln)^2 (log2 units)"""
    p = max(0.0, ln)
    return c[0] * p + c[1] * p * p


def _sigma(sg, ln):
    """the scatter of a reading around its line at noise Ln: sqrt(sg0^2 + (sg1 max(0, Ln))^2), floored at 0.05"""
    p = max(0.0, ln)
    return max(0.05, math.sqrt(sg[0] ** 2 + (sg[1] * p) ** 2))


def _loglik(x, mu, sd, lo=None, hi=None):
    """log p(x | u) over the grid: Gaussian, with a censored observation at the pins (x <= lo: the cutoff's Nyquist pin, log P(X <= lo);
    x >= hi: Box Edges' ceiling, log P(X >= hi))"""
    if lo is not None and x <= lo + 1e-9:
        return _norm_logcdf((lo - mu) / sd)
    if hi is not None and x >= hi - 1e-9:
        return _norm_logcdf((mu - hi) / sd)
    return -0.5 * ((x - mu) / sd) ** 2 - math.log(sd * math.sqrt(2 * math.pi))


def _lg(v):
    """-log2 of a positive finite reading, else None"""
    return -math.log2(v) if (v is not None and v == v and v > 0) else None


def posterior(f, be, cut, ln, floor=None):
    """the posterior median u (log2 sensor px) of one frame from Box Edges (fa_tile75) and the Spectral Cutoff (raw_cut), None with no
    reading. be, cut: forward lines (BE / BE_ONE, CUT1 / CUT2); ln: Ln of the frame. A cutoff line with a content term g needs
    f['c_zc'] (no coarse band: the cutoff is left out). floor: log2 u_floor of a frame whose RAW Edge Width reads at its floor; it adds the
    censored term P(x_ew <= line at floor | u) = Phi(b_ew (floor - u) / sd_ew) to the log posterior (the caller passes it only when the frame
    has a Box Edges or cutoff reading, a floor term alone is not a reading). f: dict with fa_tile75, raw_cut, box_src, c_zc"""
    logp = np.zeros_like(U_GRID)
    used = False
    for x, k, is_cut in ((_lg(f.get('fa_tile75')), be, False), (_lg(f.get('raw_cut')), cut, True)):
        if x is None:
            continue
        mu = k['a'] + k['b'] * U_GRID + _drift(k['c'], ln)
        if not is_cut and (f.get('box_src') or 'raw') == 'jpeg':
            mu = mu + k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * U_GRID
        if is_cut and k.get('g'):
            if f.get('c_zc') is None:
                continue
            mu = mu + k['g'] * (f['c_zc'] - C_REF)
        logp = logp + _loglik(x, mu, _sigma(k['sg'], ln), X_NYQ if is_cut else None, None if is_cut else k.get('hi'))
        used = True
    if floor is not None:
        logp = logp + _norm_logcdf(EW['b'] * (floor - U_GRID) / _sigma(EW['sg'], ln))
    if not used:
        return None
    p = np.exp(logp - logp.max())
    p /= p.sum()
    return float(np.interp(0.5, np.cumsum(p), U_GRID))


def edge_width_u(f, ln):
    """u of the RAW Edge Width through its own line, None when absent or gated out (the fine band must be detected: z_f = 10^tdf >= Z_F_MIN);
    the 0.40 px floor reads as the floor. f: dict with ew_s, tdf"""
    ew, tdf = f.get('ew_s'), f.get('tdf')
    if not (ew and ew > 0 and tdf is not None and 10.0**tdf >= Z_F_MIN):
        return None
    return (max(math.log2(ew), EW_PIN) - EW['a'] - _drift(EW['c'], ln)) / EW['b']


def u_floor(airy):
    """log2 calibration floor of the forward lines at aperture airy (sensor px): the u_geo label of a frame in perfect focus,
    log2 hypot(D_PIX, KD airy). It is the floor the RAW Edge Width is censored at (KD, not KD_LIM: the lines were fitted on this label)"""
    return math.log2(math.hypot(D_PIX, KD * (airy or 0.0)))


def limit(airy, ln):
    """log2 system limit of a frame at aperture airy (equal-disc diameter of the diffraction blur in sensor px) and noise ln: the diffraction
    units part (hypot(D_PIX, KD_LIM airy), else max(D_PIX, airy)) plus BETA Ln"""
    a = airy or 0.0
    base = math.hypot(D_PIX, KD_LIM * a) if part('diffr') else max(D_PIX, a)
    return math.log2(base) + BETA * max(0.0, ln)


def level_of(f, smear):
    """the level v3 of ONE main-model frame from its own readings, the parts of PARTS applied. f: dict with fa_tile75, raw_cut, sn_ref,
    box_src, airy, tdf, ew_s, c_zc; smear: merged.motion_smear of the frame. Returns dict(state, S, u, u1, u2, ue, u_lim, ln, capped):
    state 'measured' (z_f >= 3), 'blur-evidenced' (z_f < 3 below SN_CLIP), 'noise-limited' (z_f < 3 above it: no S) or 'not-measurable'
    (part unmeas: no S); S (percent) and u are None for the last two and for a frame with no reading at all; u1 is the burst order's
    reading (higher = blurrier); capped True when S was held at most CAP_S (smear, or no Box Edges reading)"""
    ln = math.log2(f['sn_ref'] / S0)
    be = BE if part('split') else BE_ONE
    u1 = posterior(f, be, CUT1, ln)
    u2 = posterior(f, be, CUT2, ln) if part('content') else u1
    ue = edge_width_u(f, ln)
    zf = 10.0 ** f['tdf'] if f.get('tdf') is not None else 0.0
    if zf >= Z_F_MIN:
        state = 'measured'
    elif part('unmeas') and not smear and ue is None and f.get('raw_cut') is None:
        state = 'not-measurable'
    else:
        state = 'noise-limited' if f['sn_ref'] > SN_CLIP else 'blur-evidenced'
    u = u2
    if part('ew') and ue is not None:
        uf = u_floor(f.get('airy'))
        if f['ew_s'] <= 0.40 + 1e-9:  # at the floor: censored reading, the posterior is pulled to the floor, no min
            u = uf if u2 is None else posterior(f, be, CUT2 if part('content') else CUT1, ln, floor=uf)
        else:  # off the floor: the reading cannot read below the calibration floor
            ue = max(ue, uf)
            u = ue if u2 is None else min(u2, ue)
    ul = limit(f.get('airy'), ln)
    S, capped = None, False
    if u is not None and state in ('measured', 'blur-evidenced'):
        S = 100.0 * 2.0 ** -max(0.0, u - ul)
        capped = bool(smear) or _lg(f.get('fa_tile75')) is None
        if capped:
            S = min(S, CAP_S)
        if smear and part('smear'):
            S = max(S, BANDS[2])
    return dict(state=state, S=S, u=u, u1=u1, u2=u2, ue=ue, u_lim=ul, ln=ln, capped=capped)
