"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): shared helpers of the fallback recalibration scripts.

Copies the u_abs -> S -> level chain of field/merged.py burst_explain (merged23 Continuous Physical Blur) as pure functions so a
script can swap ONLY the fallback branch (the frame has no in-focus edge proof, u_one = the stage-B u_hat). The copy is checked against
the runtime: collect.py asserts that the baseline reproduces mg_uabs, mg_p and mg_level of the viewer's own scoring, frame by frame.
Not imported by the runtime."""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from field import merged  # noqa: E402

LEVELS = merged.LEVELS


def num(v):
    """float or None (NaN and non-numbers are None)"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def edge_path(f):
    """(has_in_focus_edge, s_eff) of one feats dict, the condition and the scale of merged.burst_explain's edge path; s_eff is the
    jackknife-corrected edge width in sensor px (None when there is no edge reading at all)"""
    ew_s, ew_se, x_e = num(f.get('ew_s')), num(f.get('ew_se')), num(f.get('x_E'))
    st = f.get('ew_state')
    has_edge = (st in ('edge', 'texture')) if st else False
    s_edge = None
    if ew_s is not None and ew_s > 0:
        s_edge = ew_s
    elif x_e is not None:
        s_edge = 2.0 ** (-x_e)
    t75, tiles = num(f.get('fa_tile75')), num(f.get('fa_tiles'))
    ok = (
        has_edge
        and s_edge is not None
        and (
            (tiles is not None and tiles > 0)
            or (t75 is not None and t75 > 0)
            or (x_e is not None and x_e >= 0.70)
            or st == 'texture'
        )
    )
    se = min(ew_se, 0.50) if (ew_se is not None and ew_se > 0) else 0.0
    return ok, (None if s_edge is None else s_edge * 2.0**-se)


def u_edge(f, airy, l_lens):
    """the edge-path u_one of a frame (log2 sensor px): log2 max(D_PIX, airy, s_eff) + l_lens"""
    _ok, s = edge_path(f)
    if s is None:
        return math.nan
    return math.log2(max(merged.D_PIX, airy, s)) + l_lens


def levels_of(u_abs, feats, L, airy, l_lens):
    """(S, level index, e) of frames from their u_abs, as burst_explain after the u_one loop: u_lim, the score, the caps (motion smear,
    no edge, over noise) and the fixed bands. feats: list of feats dicts; the others (n,) arrays"""
    u_lim = np.array([float(merged.u_limit(a, l, ll)) for a, l, ll in zip(airy, L, l_lens)])
    e = np.asarray(u_abs, float) - u_lim
    sc = np.array(merged.score_of(e), dtype=float)
    capped = np.array([bool(merged.cap_why(f)) for f in feats])
    for k, f in enumerate(feats):
        if not capped[k]:
            continue
        ceil = merged.BANDS[0] - 0.1
        if merged.motion_smear(f):
            mb, bp = num(f.get('box_mb')), num(f.get('blur_px'))
            if mb is not None and mb >= 0.20:
                sev = min(1.0, max(0.0, (mb - 0.20) / 0.25))
            elif bp is not None and bp >= 15.0:
                sev = min(1.0, max(0.0, (bp - 15.0) / 45.0))
            else:
                sev = 0.0
            sc[k] = min(float(sc[k]), ceil) * (1.0 - sev * 0.25)
        else:
            sc[k] = min(float(sc[k]), ceil)
    return sc, merged.level_index(sc, capped), e
