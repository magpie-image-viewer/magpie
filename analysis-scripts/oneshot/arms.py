# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research module 2026-10-25 (one-shot refit spike) -- the arms of the one-shot Fusion level, as pure functions of
the merged inputs (the `feats` dicts field/pairscore.score_burst and the viewer pass produce).

A frame's level reads its own readings only. The edge path (an in-focus edge reading) already does: u_one = log2(max(D_PIX, airy,
s_eff)) + l_lens. The fallback path (no in-focus edge) is where the arms differ, in the blur u_fb that stands for u_one:
  A0  main (merged26): merged.burst_explain, u_fb = u_hat of the BURST (burst-median z and les, burst-centred C). Not one-shot.
  A1  fallback one-shot: u_fb = b0 + bN Ln + w . z_own (STAGE_B, C = 0, own z). Equals merged.explain([f]) on fallback frames.
  A2  one-shot refit: u_fb = b0 + bN Ln + bC SA_own + w . z_own, SA_own = STAGE_A . phi(own readings), no centring; the coefficients
      come from ridge (fit_a2) on the frames of the shipped stage-B fit, leave one burst out.
  A3  A1 or A2 with one of Gemini's hand switches off: the lum_z2 fill ('fill'), the ramp on fa_tile75 ('ramp_t'), the ramp on z_x_E
      ('ramp_z'), both ramps ('ramp'), the +0.05 on STAGE_A[2] ('xe_plus').
Everything else (cap, u_lim, bands) is merged's own, so the arms differ in u_fb only. numpy only.
Not imported by the runtime."""

import math

import numpy as np

from field import merged

SWITCHES = ('fill', 'ramp_t', 'ramp_z', 'ramp', 'xe_plus')  # the A3 switches, one off at a time
STAGE_A_OLD = merged.STAGE_A.copy()
STAGE_A_OLD[2] -= 0.05  # merged18's STAGE_A[2] (-0.0148588), before the merged19 rebalance
CAP_CEIL = merged.BANDS[0] - 0.1  # a capped frame's score ceiling, as burst_explain


def _off(sw, name):
    """True when the switch `name` is turned off in the set sw (a name or None)"""
    return sw == name or (sw == 'ramp' and name in ('ramp_t', 'ramp_z'))


def box_z(f, sw=None):
    """merged._box_z with the switches of A3: the three standardised box inputs (z_fa_p, z_fa_tile75, z_x_E). sw: None (shipped) or one
    switch name; with sw None the result equals merged._box_z(f) (checked by check_clone)"""
    jp = f.get('box_src') == 'jpeg'
    j5 = {k: (mu, sd) for k, _w, _med, mu, sd in merged.J5['terms']}
    num = merged._num
    xe, z2, fcut = num(f.get('x_E')), num(f.get('lum_z2_log10')), num(f.get('raw_cut'))
    sn = num(f.get('sn_ref')) or num(f.get('rb_sn'))
    clean = sn is not None and sn <= 5.0
    ramp = min(1.0, max(0.0, (xe - 1.0) / 0.32)) if (xe is not None and xe >= 1.0 and clean) else 0.0
    z = []
    for k, med, mu, sd in merged.MAIN['z']:
        if jp and k in j5 and num(f.get(k)) is not None:
            z.append(min(6.0, max(-6.0, (num(f.get(k)) - j5[k][0]) / j5[k][1])))
        elif k == 'fa_tile75':
            zt = merged._z(f.get(k), med, mu, sd)
            if ramp > 0.0 and not _off(sw, 'ramp_t'):
                zt *= 1.0 - 0.35 * ramp
            z.append(zt)
        elif k == 'x_E':
            if xe is None and z2 is not None and not _off(sw, 'fill'):
                z.append(min(3.0, max(-2.0, (z2 - 0.80) / 0.46)))
            elif xe is not None:
                zx = merged._z(xe, med, mu, sd)
                if ramp > 0.0 and not _off(sw, 'ramp_z'):
                    if z2 is not None:
                        zx = min(6.0, max(-6.0, zx + 0.15 * ramp * (z2 - 0.80) / 0.46))
                    elif fcut is not None and fcut > 0:
                        zx = min(6.0, max(-6.0, zx + 0.15 * ramp * (math.log2(fcut) + 3.0) / 0.5))
                z.append(zx)
            else:
                z.append(merged._z(f.get(k), med, mu, sd))
        else:
            z.append(merged._z(f.get(k), med, mu, sd))
    return z


def check_clone(feats):
    """largest |box_z(f) - merged._box_z(f)| over feats (0 when the clone is exact)"""
    return max((abs(a - b) for f in feats for a, b in zip(box_z(f), merged._box_z(f))), default=0.0)


def edge_u(f):
    """the edge-path blur u_one of a frame with an in-focus edge reading (merged.burst_explain's rule), else None"""
    num = merged._num
    s_k, se_k, xe, st = num(f.get('ew_s')), num(f.get('ew_se')), num(f.get('x_E')), f.get('ew_state')
    if st not in ('edge', 'texture'):
        return None
    if s_k is not None and math.isfinite(s_k) and s_k > 0:
        s_edge = s_k
    elif xe is not None and math.isfinite(xe):
        s_edge = 2.0 ** (-xe)
    else:
        return None
    t75, tiles = num(f.get('fa_tile75')), num(f.get('fa_tiles'))
    if not (
        (tiles is not None and tiles > 0)
        or (t75 is not None and t75 > 0)
        or (xe is not None and xe >= 0.70)
        or st == 'texture'
    ):
        return None
    se = min(float(se_k), 0.50) if (se_k is not None and math.isfinite(se_k) and se_k > 0) else 0.0
    airy = num(f.get('airy')) or 0.0
    return math.log2(max(merged.D_PIX, airy, s_edge * 2.0**-se)) + (num(f.get('l_lens')) or 0.0)


def own_terms(f, sw=None):
    """a frame's own terms: dict(L (Ln), z (3), les, tdf, tdm (NaN missing)), or None when the frame has no noise term (J5)"""
    L = merged.noise_term(f)
    if L is None:
        return None
    num = merged._num
    e, tf, tm = num(f.get('es_n50')), num(f.get('tdf')), num(f.get('tdm'))
    return dict(
        L=L,
        z=box_z(f, sw),
        les=math.nan if e is None or e <= 0 else math.log(e),
        tdf=math.nan if tf is None else tf,
        tdm=math.nan if tm is None else tm,
    )


def phi_own(t, fill):
    """the 12 stage-A terms of one frame's own readings (merged.PHI order), a missing les, tdf or tdm at the fill value (fill: les, tdf,
    tdm) -> (12,) array"""
    les = t['les'] if math.isfinite(t['les']) else fill[0]
    tf = t['tdf'] if math.isfinite(t['tdf']) else fill[1]
    tm = t['tdm'] if math.isfinite(t['tdm']) else fill[2]
    L, z = t['L'], t['z']
    return np.array([z[0], z[1], z[2], L * z[0], L * z[1], L * z[2], les, L * les, tf, L * tf, tm, L * tm])


def a2_row(t, fill, sw=None):
    """the A2 regressors of a frame: [1, Ln, SA_own, z_fa_tile75, z_x_E]; SA_own = STAGE_A . phi_own (the weights of the A3 switch 'xe_plus')"""
    wa = STAGE_A_OLD if sw == 'xe_plus' else merged.STAGE_A
    return np.array([1.0, t['L'], float(phi_own(t, fill) @ wa), t['z'][1], t['z'][2]])


def u_fb(f, arm, coef=None, fill=None, sw=None):
    """the fallback blur u_fb (log2 sensor px) of one frame under arm 'A1' or 'A2', NaN for a frame with no noise term. coef: the A2 fit (5,)"""
    t = own_terms(f, sw)
    if t is None:
        return math.nan
    if arm == 'A1':
        b = merged.STAGE_B
        return float(b[0] + b[1] * t['L'] + b[3] * t['z'][0] + b[4] * t['z'][1] + b[5] * t['z'][2])
    return float(a2_row(t, fill, sw) @ coef)


def levels(feats, arm, coef=None, fill=None, sw=None):
    """the one-shot level of every frame of feats under an arm -> dict of arrays: u_fb, u_one (the level's blur: the edge path where the frame has
    an in-focus edge, else u_fb), edge (bool), e, S, lv (index 0..3), capped (bool). A frame that is None or has no noise term is NaN / -1"""
    n = len(feats)
    out = dict(
        u_fb=np.full(n, np.nan),
        u_one=np.full(n, np.nan),
        edge=np.zeros(n, bool),
        e=np.full(n, np.nan),
        S=np.full(n, np.nan),
        lv=np.full(n, -1),
        capped=np.zeros(n, bool),
    )
    for k, f in enumerate(feats):
        if f is None:
            continue
        u = u_fb(f, arm, coef, fill, sw)
        if not math.isfinite(u):
            continue
        ue = edge_u(f)
        uo = u if ue is None else ue
        L = merged.noise_term(f)
        lim = float(merged.u_limit(merged._num(f.get('airy')) or 0.0, L, merged._num(f.get('l_lens')) or 0.0))
        e = uo - lim
        s = float(merged.score_of(e))
        cap = bool(merged.cap_why(f))
        if cap:
            s = min(s, CAP_CEIL)
        out['u_fb'][k], out['u_one'][k], out['edge'][k], out['e'][k], out['S'][k], out['capped'][k] = (
            u,
            uo,
            ue is not None,
            e,
            s,
            cap,
        )
        out['lv'][k] = int(merged.level_index(np.array([s]), np.array([cap]))[0])
    return out


def a0_levels(feats):
    """A0 = merged.burst_explain on the burst's feats (frames that are None are left out) -> the same dict as levels(), plus logit"""
    n = len(feats)
    idx = [k for k, f in enumerate(feats) if f is not None]
    ex = merged.burst_explain([feats[k] for k in idx]) if idx else []
    out = dict(
        u_fb=np.full(n, np.nan),
        u_one=np.full(n, np.nan),
        edge=np.zeros(n, bool),
        e=np.full(n, np.nan),
        S=np.full(n, np.nan),
        lv=np.full(n, -1),
        capped=np.zeros(n, bool),
        logit=np.full(n, np.nan),
    )
    for k, x in zip(idx, ex):
        if x['model'] != 'main':
            continue
        out['u_fb'][k] = x['uhat']
        out['u_one'][k] = x['u_one']
        out['edge'][k] = edge_u(feats[k]) is not None
        out['e'][k], out['S'][k] = x['e'], x['score']
        out['lv'][k] = merged.LEVELS.index(x['level'])
        out['capped'][k] = bool(x['capped'])
        out['logit'][k] = x['logit']
    return out


def fit_ridge(X, y, lam):
    """ridge least squares of y on X (n, p) with an unpenalised intercept in column 0 -> (p,) coefficients"""
    X, y = np.asarray(X, float), np.asarray(y, float)
    P = np.eye(X.shape[1]) * lam
    P[0, 0] = 0.0
    return np.linalg.solve(X.T @ X + P, X.T @ y)
