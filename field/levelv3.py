# SPDX-License-Identifier: GPL-3.0-or-later
"""Level v3: the level path of eagle's candidate C4 (notes/eagle/2026-10-25-content-correction.md, notes/eagle/proto/
2026-10-25-cc-round2.py), shipped since merged30 (2026-10-26, owner: merge and enable); MAGPIE_LEVEL=off keeps the old merged27 level as a debug fallback. Everything
is one-shot: a frame's level reads only the frame's own readings, and the burst order is the shown score S (rawgate.score_frames).

    MAGPIE_LEVEL        v3 (default, unset) | off (the merged27 level, debug only)
    MAGPIE_LEVEL_PARTS  comma list of the parts that are on when MAGPIE_LEVEL=v3, default split,content,ew,smear,unmeas,diffr,rd (all)

Parts, one per decision of the owner's sheet (D1 to D6):
  split    D1  Box Edges reads the camera-JPEG box with a blur-dependent offset o_jpeg + o_jpeg1 u (off: v3's one constant offset,
               the 'stored' Box Edges line of magpie-data/eagle-level-v3/constants.json, for both sources)
  content  D2  the Spectral Cutoff's forward line carries the content-to-noise term g (c_zc - C_REF): u2 instead of u1 (off: u1)
  ew       D3  the RAW Edge Width, through its own line and only where the fine band is detected (z_f >= 3), joins the level, censored at the calibration floor u_floor (off the floor u = min(u2, max(u_ew, u_floor)); at the floor ew_s <= 0.40 u = min(u2 posterior pulled to the floor, max(u_ew, u_floor)): since merged37 the floor reading keeps the bound too, so a narrower reading never reads blurrier (no floor cliff)
  smear    D4  a smear-detected frame is held between Soft and Probably sharp: S >= BANDS[2] (the smear cap at likely stays)
  unmeas   D5  no fine band (z_f < 3), no smear and no Spectral Cutoff reading: not measurable, no level and no rank
  diffr    D6  the system limit u_lim = log2 hypot(D_PIX, KD_LIM airy) + BETA Ln (off: log2 max(D_PIX, airy) + BETA Ln)
  rd           RAW Detail (lum_z2_log10, the G x RB cross spectrum in 0.15-0.25 c/px) joins the posterior through its own censored
               line RD on a plain target only (no Box Edges reading, coarse content c_zc < RD_CZC); it never rates a frame alone
               (owner, 2026-10-28: "re-add raw details to the algorithm stack, let it run on plain non textured subjects"; merged37,
               off by default there). On by default since merged38 (owner, 2026-10-28: "Turn on the rest of the rd improvements, turn
               it on in the main score"): RD is a Tobit line fitted on the plain reads the level applies it to, every read entering
               with its value and only a read at the stored floor (z2 0.3) censored, so there is no step at the detection test
Input guards (gate(), merged36): with part content, a Spectral Cutoff at its 1/128 c/px floor with c_zc < 0.5 is left out (PIN guard);
with part ew, a texture-only target (no Box Edges reading) whose cutoff is below the fine band (0.08 c/px) leaves the RAW Edge Width out
(Texture Width Gate).
Estimators: per reading r (be = -log2 fa_tile75, cut = -log2 raw_cut, ew = log2 ew_s) the blur-like value x_r is Normal(a + b u + drift(Ln)
+ offsets, sd(Ln)); the cutoff is censored at the green Nyquist pin 2.0, Box Edges at its ceiling hi. The posterior over u on U_GRID (flat prior)
gives u1 and u2 as the median. Units: u in log2 sensor px (equal-disc diameter), Ln = log2(sn_ref / S0), c_zc in log10, S in percent.
Box Edges is the owner's two-pass reading (merged32, notes/eagle/2026-10-26-box-edges-dof.md): fa_tile75 = 2^mean(log2 q75) of the 120 and 240 px tiles. Its lines BE and BE_ONE
are refitted on it (analysis-scripts/levelcheck/collect_be2p.py, refit_be2p.py: eagle's Tobit protocol, u_geo stacks only, kd 0.6, ladder drift from the card ISO ladder).
The Spectral Cutoff, Edge Width, Edge Steepness and limit constants are eagle's, ported as they are (magpie-data/eagle-content-correction/constants_r2.json 'kd')."""

import math
import os

import numpy as np

from field import cutofflib, emptytarget, rawfeat

PARTS_ALL = (
    'split',
    'content',
    'ew',
    'smear',
    'unmeas',
    'diffr',
    'rd',
)  # the six level parts in the owner's order D1 .. D6, and RAW Detail (rd, merged37)
PARTS_DEFAULT = PARTS_ALL  # every part is on by default; rd since merged38 (it was off in merged37: its line, fitted on detected reads
# only, read a weak detection as blur; the merged38 line is fitted on every plain read with the non-detected ones censored)


def _parse():
    """(mode, parts) from MAGPIE_LEVEL and MAGPIE_LEVEL_PARTS; an unknown value is an error, not a silent default"""
    mode = (os.environ.get('MAGPIE_LEVEL') or 'v3').strip().lower()
    if mode not in ('off', 'v3'):
        raise ValueError(f'MAGPIE_LEVEL={mode!r}: use off or v3')
    raw = os.environ.get('MAGPIE_LEVEL_PARTS')
    parts = (
        PARTS_DEFAULT
        if raw is None or not raw.strip()
        else tuple(x.strip().lower() for x in raw.split(',') if x.strip())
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
# cycles per sensor px: the Spectral Cutoff's floor (cutofflib state 'floor': half the centre of bin K0, = 1/128), the value of a cutoff
# whose first bin already fails; derived from cutofflib's rule so the guard follows any change of BINS, F_MAX or K0
CUT_PIN = cutofflib.F_MAX / cutofflib.BINS * (cutofflib.K0 + 0.5) / 2
CZC_PIN = 0.5  # log10 coarse-band z: below it a cutoff at its floor is left out (PIN guard, merged36). The CUT2 content line was fitted on
# c_zc >= 1.25 (447 u_geo rows, min 1.254); at the pin with c_zc < 0.5 its g (c_zc - C_REF) term is extrapolated and reads the frame
# sharp (u2 near 0) where CUT1 reads blur (KNOWLEDGE 00.6 item 9)
# = 0.08 cycles per sensor px: the fine band's lower edge, where z_f (tdf) and the RAW Edge Width gate start; a texture-only target
# whose cutoff lies below it has no detail in the band the edge width needs (Texture Width Gate, merged36)
F_FINE = emptytarget.F_EDGES[1]
# RAW Detail (part rd, merged37): z2 is the G x RB fine-band cross-spectrum SNR (field/rawfeat.py), stored as log10 max(z2, 0.3); the
# Hann window makes its null sd 1.94 (KNOWLEDGE 5ac), so detection at 3 null sd is z2 >= 5.82
RD_Z = math.log10(3.0 * 1.94)  # log10 z2: the detection test of RAW Detail (0.766)
RD_X_FLOOR = -math.log10(
    rawfeat.Z_FLOOR
)  # -log10 z2 at the stored floor of lum_z2_log10 (0.523): a read there is censored
RD_LN_MAX = 2.0  # Ln: the RD line is read at min(Ln, RD_LN_MAX), the top of the ladders' noise range it was fitted on
RD_CZC = 1.25  # log10 coarse-band z: below it a target with no Box Edges reading is plain (the CUT2 content line is fitted on c_zc >= 1.254)
CAP_S = 73.9  # percent: the cap of a smear-detected frame (at most Probably sharp); since merged35 a frame with no Box Edges reading
# (a texture-only target) is not capped (owner, 2026-10-28: "uncap the texture only frames, let them rise to sharp")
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
RD = {  # RAW Detail (part rd, merged38): x = -lum_z2_log10 = a + b u + c0 min(max(0, Ln), RD_LN_MAX), a Tobit fitted on the 439 plain
    # zone reads of the texture ladders the level applies rd to (no Box Edges reading, c_zc < 1.25, a Spectral Cutoff left after the
    # PIN guard; 6 targets; AGENT labels: u_geo of the thin-lens disc of the focus offset to the zone's valid B peak), each read with its
    # density and only a read at the stored floor (z2 0.3) censored (eagle's review: censoring at the detection test made a step there
    # and the earlier fit population held reads the level never uses). merged37's line, fitted on the 42 detected reads only, had b 0.058
    # and read a just-detected z2 as u 7.7 log2 px. Fit script in the bulk data, merged38/rd/rd_floor_fit.py: leave-one-target-out nll
    # 1.0412 against 1.0429 without u; target-bootstrap 95 % CI of b [-0.003, 0.172] (touches 0: weak evidence, notes/2026-10-28-merged38.md).
    # Its precision in u, sg / b, is 10.6 log2 px: it is in the score as the owner asked, with almost no weight
    'a': -0.2888694650654835,
    'b': 0.06879797989547626,
    'c': [0.09391046608032859, 0.0],
    'sg': [0.7285670898857726, 0.0],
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


def rd_x(f):
    """(x, why) of RAW Detail for ONE frame: x = -lum_z2_log10 (the blur-like value of the RD line) when part rd is on and the target is
    plain (no Box Edges reading, c_zc < RD_CZC or no coarse band), else None with the reason. A read at the stored floor enters censored
    (rd_ll); why then says so, and a read below the detection test says it is not detected. f: dict with fa_tile75, c_zc, lum_z2_log10"""
    if not part('rd'):
        return None, 'part rd off'
    z2 = f.get('lum_z2_log10')
    if z2 is None or z2 != z2:
        return None, 'no RAW Detail reading'
    if _lg(f.get('fa_tile75')) is not None:
        return None, 'not used: the target has edges (Box Edges reads); RAW Detail runs on plain targets only'
    cz = f.get('c_zc')
    if cz is not None and cz >= RD_CZC:
        return (
            None,
            f'not used: the target has coarse content (c_zc {cz:.2f} >= {RD_CZC}); RAW Detail runs on plain targets only',
        )
    if -z2 >= RD_X_FLOOR - 1e-9:
        return -z2, f'at its floor (z2 <= {rawfeat.Z_FLOOR}): enters censored, P(z2 at or below the floor | u)'
    if z2 < RD_Z:
        return -z2, f'not detected (z2 {10.0**z2:.1f} below 3 null sd, {10.0**RD_Z:.2f}): its value still enters'

    return -z2, ''


def rd_ll(x, mu, sd):
    """log p(RAW Detail | u) over the grid: the Gaussian density of a read above the stored floor (x < RD_X_FLOOR), the censored
    log P(X >= RD_X_FLOOR) of a read at the floor. x: -lum_z2_log10; mu, sd: the RD line and scatter at u"""
    if x < RD_X_FLOOR - 1e-9:
        return -0.5 * ((x - mu) / sd) ** 2 - math.log(sd * math.sqrt(2 * math.pi))
    return _norm_logcdf((mu - RD_X_FLOOR) / sd)


def _rd_mu(uu, ln):
    """the RD line at u values uu and noise Ln, read at Ln clamped to RD_LN_MAX (the fit's range)"""
    return RD['a'] + RD['b'] * uu + _drift(RD['c'], min(ln, RD_LN_MAX))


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
    xr = rd_x(f)[0]
    if xr is not None and used:  # RAW Detail refines a posterior, it is not a reading on its own (as the floor term)
        logp = logp + rd_ll(xr, _rd_mu(U_GRID, ln), _sigma(RD['sg'], ln))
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


PIN_WHY = 'left out: the cutoff sits at its lowest-bin floor (1/128 c/px) with too little coarse content (c_zc < 0.5) for the content line'
TWG_WHY = 'left out: a texture-only target whose Spectral Cutoff lies below the fine band (0.08 c/px), where the edge width reads'


def gate(f):
    """the readings of ONE frame that level v3 reads, after the two input guards of merged36 (owner, 2026-10-28: "51200 ISO flips - eh,
    if lower ISO frames turn out better - worth it"; eagle's review notes/eagle/2026-10-28-edge-fourier-review.md). Both only leave a
    reading out, they never add one, and read only the frame's own readings.
      PIN guard (part content): a Spectral Cutoff at its 1/128 c/px floor with c_zc < CZC_PIN (or no coarse band) is left out (raw_cut
        None): the content line would be extrapolated below its fit support and read the frame sharp.
      Texture Width Gate (part ew): on a texture-only target (no Box Edges reading) whose cutoff (after the PIN guard) is below the fine
        band's lower edge F_FINE, the RAW Edge Width is left out (ew_s None): the radial cutoff and a fine-band edge reading disagree,
        and with no Box Edges tile there is no edge to vouch for the width.
    f: dict with fa_tile75, raw_cut, c_zc, ew_s (others pass through). Returns (g, why): g = f itself when nothing was left out, else a
    copy with the reading set to None; why = dict(cut=PIN_WHY or '', ew=TWG_WHY or '') for the Library View"""
    why = dict(cut='', ew='')
    cut = f.get('raw_cut')
    g = f
    if part('content') and cut is not None and cut <= CUT_PIN * (1 + 1e-9):
        cz = f.get('c_zc')
        if cz is None or cz < CZC_PIN:
            g = dict(f, raw_cut=None)
            why['cut'], cut = PIN_WHY, None
    if (
        part('ew')
        and cut is not None
        and cut < F_FINE
        and _lg(f.get('fa_tile75')) is None
        and g.get('ew_s') is not None
    ):
        g = dict(g, ew_s=None)
        why['ew'] = TWG_WHY
    return g, why


def level_of(f, smear):
    """the level v3 of ONE main-model frame from its own readings, the parts of PARTS applied, after the input guards of gate(). f: dict
    with fa_tile75, raw_cut, sn_ref, box_src, airy, tdf, ew_s, c_zc; smear: merged.motion_smear of the frame. Returns dict(state, S, u, u1, u2, ue, u_lim, ln, capped):
    state 'measured' (z_f >= 3), 'blur-evidenced' (z_f < 3 below SN_CLIP), 'noise-limited' (z_f < 3 above it: no S) or 'not-measurable'
    (part unmeas: no S); S (percent) and u are None for the last two and for a frame with no reading at all; u1 is the burst order's
    reading (higher = blurrier); capped True when S was held at most CAP_S (smear only: a frame with no Box Edges reading is not capped
    since merged35)"""
    f = gate(f)[0]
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
        ue = max(ue, uf)  # the reading cannot read below the calibration floor
        if (
            f['ew_s'] <= 0.40 + 1e-9
        ):  # at the floor: the censored term pulls the posterior to the floor, and the floor reading
            # bounds u as a reading just off the floor does (merged37: no floor cliff, a narrower reading never reads blurrier)
            u = ue if u2 is None else min(posterior(f, be, CUT2 if part('content') else CUT1, ln, floor=uf), ue)
        else:  # off the floor: the hard bound
            u = ue if u2 is None else min(u2, ue)
    ul = limit(f.get('airy'), ln)
    S, capped = None, False
    if u is not None and state in ('measured', 'blur-evidenced'):
        S = 100.0 * 2.0 ** -max(0.0, u - ul)
        capped = bool(smear)  # merged35: no Box Edges reading (a texture-only target) no longer caps S
        if capped:
            S = min(S, CAP_S)
        if smear and part('smear'):
            S = max(S, BANDS[2])
    return dict(state=state, S=S, u=u, u1=u1, u2=u2, ue=ue, u_lim=ul, ln=ln, capped=capped)


BAR_LOG2 = 3.0  # log2 px: the reach of the Library View's contribution bars, -3 to +3 on every row and frame (S falls to 12.5 % at -3)


def _line_ll(k, x, ln, f, kind, uu):
    """log p(x | u) of one reading over the u values uu (log2 sensor px), as posterior() and the floor term compute it. k: the line
    (BE / BE_ONE, CUT1 / CUT2, EW); kind 'be', 'cut' or 'floor' (x is then log2 u_floor of the censored RAW Edge Width)"""
    if kind == 'floor':
        return _norm_logcdf(EW['b'] * (x - uu) / _sigma(EW['sg'], ln))
    if kind == 'rd':
        return rd_ll(x, _rd_mu(uu, ln), _sigma(k['sg'], ln))
    mu = k['a'] + k['b'] * uu + _drift(k['c'], ln)
    if kind == 'be' and (f.get('box_src') or 'raw') == 'jpeg':
        mu = mu + k.get('o_jpeg', 0.0) + k.get('o_jpeg1', 0.0) * uu
    if kind == 'cut' and k.get('g'):
        mu = mu + k['g'] * (f['c_zc'] - C_REF)
    sd = _sigma(k['sg'], ln)
    if kind == 'cut':
        return _loglik(x, mu, sd, X_NYQ, None)
    return _loglik(x, mu, sd, None, k.get('hi'))


def breakdown(f, smear):
    """the composition of ONE frame's S for the Library View (display only: it calls level_of unchanged and reads nothing else, so S, the
    level and the rank cannot move). The shown blur u is split into the readings that set it: in the posterior (Box Edges, Spectral
    Cutoff, the censored RAW Edge Width at its floor) each reading r is replaced by its local Gaussian at u, curvature I_r =
    -d2/du2 log p(x_r | u) and centre m_r = u + s_r / I_r (s_r the slope; for an uncensored reading m_r is its own blur estimate
    (x_r - a - drift - content) / b and I_r = (b / sd)^2); its weight is w_r = I_r / sum I and its contribution
    c_r = w_r (base - u) + w_r (ubar - m_r), its share of the gap plus its pull against the readings' centre ubar = sum w m (for Gaussian
    readings at the posterior mode this is w_r (base - m_r) exactly; centring on ubar keeps the sum exact when a reading is censored or the
    median is off the mode), base = the noise-free limit log2 hypot(D_PIX, KD_LIM airy). When the RAW Edge Width reads sharper than the
    posterior (u = ue < u2) it alone sets u: weight 1, c = base - ue, the posterior readings weight 0. RAW Noise adds BETA max(0, Ln) to the
    limit (weight BETA per Ln). So sum c + noise = u_lim - u (rest is the rounding left) and S = 100 * 2^min(0, sum),
    then the cap: smear holds S at most CAP_S and at least BANDS[2] (cap = log2 of that change; no Box Edges reading caps nothing since merged35).
    Units: u, c, base, noise, rest in log2 sensor px (equal-disc diameter); a reading's sd_u = sd / b in log2 px.
    f, smear: as level_of. Returns dict(level (level_of's dict), base, noise, rows {be, cut, ew, rd: dict(w, c, m (the reading's own blur,
    None for a censored one), sd_u, censored, used, why)}, binding ('post', 'ew', 'ew-floor' or None), cap, rest, total) or the same with rows of weight None when the frame has no S"""
    f, gwhy = gate(f)  # the guarded readings: a reading gate() left out shows its reason, not a weight
    r = level_of(f, smear)
    ln = r['ln']
    a = f.get('airy') or 0.0
    base = math.log2(math.hypot(D_PIX, KD_LIM * a)) if part('diffr') else math.log2(max(D_PIX, a))
    noise = BETA * max(0.0, ln)
    be = BE if part('split') else BE_ONE
    cut = CUT2 if part('content') else CUT1
    rows = {
        k: dict(w=None, c=None, m=None, sd_u=None, censored=False, used=False, why='')
        for k in ('be', 'cut', 'ew', 'rd')
    }
    out = dict(level=r, base=base, noise=noise, rows=rows, binding=None, cap=0.0, rest=0.0, total=None)
    xb, xc = _lg(f.get('fa_tile75')), _lg(f.get('raw_cut'))
    if xb is not None:
        rows['be'].update(sd_u=_sigma(be['sg'], ln) / be['b'], censored=xb >= be['hi'] - 1e-9)
    else:
        rows['be']['why'] = 'no Box Edges reading'
    if xc is not None and not (cut.get('g') and f.get('c_zc') is None):
        rows['cut'].update(sd_u=_sigma(cut['sg'], ln) / cut['b'], censored=xc <= X_NYQ + 1e-9)
    else:
        rows['cut']['why'] = gwhy['cut'] or (
            'no Spectral Cutoff reading' if xc is None else 'no coarse band: the cutoff line needs it'
        )
        xc = None
    xr, rwhy = rd_x(f)
    if xr is not None:
        rows['rd'].update(sd_u=_sigma(RD['sg'], ln) / RD['b'], censored=xr >= RD_X_FLOOR - 1e-9, why=rwhy)
    else:
        rows['rd']['why'] = rwhy
    ue = r['ue']
    if ue is None:
        rows['ew']['why'] = gwhy['ew'] or (
            'not used: no reading, or the fine band is not detected (z_f < 3)' if part('ew') else 'part ew off'
        )
    if r['S'] is None or r['u'] is None:
        return out
    u = r['u']
    at_floor = part('ew') and ue is not None and f['ew_s'] <= 0.40 + 1e-9
    if (
        part('ew') and ue is not None and abs(u - ue) <= 1e-12
    ):  # the RAW Edge Width bound sets u (at the floor too, merged37)
        out['binding'] = 'ew'
        rows['ew'].update(w=1.0, c=base - ue, m=ue, sd_u=_sigma(EW['sg'], ln) / EW['b'], censored=at_floor, used=True)
        for k in ('be', 'cut', 'rd'):
            if rows[k]['sd_u'] is not None:
                rows[k].update(w=0.0, c=0.0, why='not used: the RAW Edge Width reads sharper, u = min(u2, ue)')
    else:
        out['binding'] = 'ew-floor' if at_floor else 'post'
        if part('ew') and ue is not None and not at_floor:
            rows['ew'].update(w=0.0, c=0.0, m=ue, why='not used: the posterior u2 reads sharper, u = min(u2, ue)')
        terms = []
        if rows['be']['sd_u'] is not None:
            terms.append(('be', be, xb, 'be'))
        if xc is not None:
            terms.append(('cut', cut, xc, 'cut'))
        if xr is not None and terms:  # with another posterior reading only, as posterior() adds it
            terms.append(('rd', RD, xr, 'rd'))
        if at_floor:
            terms.append(('ew', None, u_floor(f.get('airy')), 'floor'))
            rows['ew'].update(censored=True, sd_u=_sigma(EW['sg'], ln) / EW['b'])
        h = 0.02  # log2 px: the step of the finite differences
        uu = np.array([u - h, u, u + h])
        info = []
        for key, k, x, kind in terms:
            ll = _line_ll(k, x, ln, f, kind, uu)
            s = (ll[2] - ll[0]) / (2 * h)
            i2 = max(1e-6, -(ll[2] - 2 * ll[1] + ll[0]) / (h * h))
            info.append((key, i2, u + s / i2))
        tot = sum(i for _, i, _ in info)
        ws = {key: (i2 / tot if tot > 0 else 0.0) for key, i2, _ in info}
        ubar = sum(
            ws[key] * m for key, _, m in info
        )  # the readings' weighted centre (= u for Gaussian readings at the mode)
        for key, _, m in info:
            w = ws[key]
            cen = rows[key]['censored'] or key == 'ew'
            rows[key].update(w=w, c=w * (base - u) + w * (ubar - m), m=None if cen else m, used=True)
    cs = sum(v['c'] for v in rows.values() if v['c'] is not None)
    out['rest'] = (base - u) - cs  # 0 up to rounding: the pulls are taken about the readings' centre
    out['total'] = base + noise - u  # = -(u - u_lim)
    s_pre = 100.0 * 2.0 ** -max(0.0, u - r['u_lim'])
    if r['S'] != s_pre and r['S'] > 0:
        out['cap'] = math.log2(r['S'] / s_pre)
    return out
