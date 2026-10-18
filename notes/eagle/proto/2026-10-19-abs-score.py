# PROTOTYPE, not runtime code (eagle 2026-10-19).
"""Absolute sharpness score S (0-100) of every frame of one burst, from the merged12 Fusion Score (field/merged.py), as specified in
notes/eagle/2026-10-19-target-roi-score-spec.md section 3.

Quantities (log2 of a blur disc diameter in sensor px of the frame's own camera):
  u_full(f)   merged.burst_explain u_hat: the shipped estimate, burst-centred (ranking: unchanged)
  u_one(b)    merged.explain of the burst's best frame b ALONE with Green Detail and Burst Octaves left out: a burst of one, so
              C = 0 and its own z values stand in for the burst medians; it depends on no other frame
  u_abs(f)    u_one(b) + (u_full(f) - u_full(b)): the burst's level is anchored at its best frame by u_one, the spread below it is
              the in-burst one (C differences: every burst median cancels, so it is invariant to which other frames are in the burst)
  u_lim(f)    log2 hypot(D_PIX, airy_f) + BETA Ln_f: the system limit. D_PIX = 0.9 sensor px, the in-focus floor of the owner's
              through-focus stacks (geometry fit, HUMAN-derived); airy_f = 0.958 um x N / pitch (merged.airy_px, EXIF); Ln_f the
              frame's noise level (merged.noise_term); BETA = 0.12 log2 per Ln unit, the slope of the best frame of 507 field bursts
              on Ln (no labels)
  e(f)        u_abs(f) - u_lim(f): log2 of the estimated blur over the limit
  S(f)        100 x 2^-max(0, e): 100 at or beyond the limit, 50 at twice the limit blur, 25 at four times

Levels from fixed bands of S (BANDS); a capped frame (no edge tile, noise above SN_MAX) is at most likely, as in merged12.
numpy and field.merged only. Self-test: python 2026-10-19-abs-score.py (run from a magpie checkout)."""

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.environ.get('MAGPIE_REPO', os.getcwd()))
from field import merged  # noqa: E402

D_PIX = 0.9  # sensor px: pixel aperture + low-pass filter + lens at focus, as an equal-disc diameter (stack geometry floor F, median)
BETA = 0.12  # log2 px per Ln unit: the noise term of the limit
BANDS = (
    74,
    45,
    28,
)  # S cuts sharp / likely / soft (fitted on the owner's level words and near-miss grades, section 3.4)
LEVELS = ('sharp', 'likely', 'soft', 'verysoft')


def u_limit(airy_px, ln):
    """log2 of the system limit of a frame: hypot(D_PIX, airy) at the frame's noise level"""
    return math.log2(math.hypot(D_PIX, airy_px)) + BETA * ln


def burst_scores(feats, bands=BANDS):
    """feats: the merged.burst_explain input dicts of one burst (main-model frames). Returns one dict per frame: u_full, u_abs, e, S,
    level, rank_key (sort ascending = sharpest first; it is u_full, so the in-burst order is the shipped one)"""
    res = merged.burst_explain(feats)
    uf = np.array([r['uhat'] for r in res], float)
    b = int(np.argmin(uf))  # the best frame by the shipped estimate
    one = merged.explain(dict(feats[b], gd_z=None, bl_rel=None))  # the best frame alone, burst terms out
    u_abs = one['uhat'] + (uf - uf[b])
    out = []
    for k, r in enumerate(res):
        e = u_abs[k] - u_limit(r['airy'], r['noise']['ln'])
        s = 100.0 * 2.0 ** -max(0.0, e)
        lv = 0 if s >= bands[0] else 1 if s >= bands[1] else 2 if s >= bands[2] else 3
        if r['capped']:
            lv = max(lv, 1)
        out.append(
            dict(u_full=float(uf[k]), u_abs=float(u_abs[k]), e=float(e), S=s, level=LEVELS[lv], rank_key=float(uf[k]))
        )
    return out


# ----------------------------------------------------------------------------------------------------------------------------------
# self-test on synthetic feature dicts (no images: the score is a transform of the Fusion Score's inputs)
# ----------------------------------------------------------------------------------------------------------------------------------
def _synthetic_burst(rng, n, blur_log2, sn_ref=3.0, airy=1.22):
    """feature dicts of a burst whose frames have blur u (log2 px) = blur_log2: readings that fall with blur, plus reading noise"""
    fs = []
    for u in blur_log2:
        sharp = -u  # a sharper frame has steeper edges and more fine detail
        fs.append(
            dict(
                fa_p=float(np.clip(0.3 + 0.15 * sharp + 0.03 * rng.standard_normal(), 0, 1)),
                fa_tile75=float(0.20 + 0.03 * sharp + 0.005 * rng.standard_normal()),
                x_E=float(-0.4 + 0.5 * sharp + 0.05 * rng.standard_normal()),
                es_n50=float(math.exp(-1.5 + 0.3 * sharp)),
                sn_ref=sn_ref,
                gd_z=float(max(0.0, 2.0 * 2**sharp + 0.1 * rng.standard_normal())),
                bl_rel=float(4.0 * sharp),
                airy=airy,
            )
        )
    bl = np.array([f['bl_rel'] for f in fs])
    for f, v in zip(fs, bl - np.median(bl)):
        f['bl_rel'] = float(v)  # Burst Octaves is burst-relative
    return fs


def self_test():
    rng = np.random.default_rng(1)
    u = np.r_[np.linspace(4.0, 0.3, 9), np.linspace(0.6, 4.0, 9)]  # a through-focus stack, best frame at 0.3 log2
    fs = _synthetic_burst(rng, len(u), u)
    full = burst_scores(fs)
    S = np.array([r['S'] for r in full])
    # 1. S is a non-increasing function of the in-burst estimate (the ranking is the shipped one)
    order = np.argsort([r['rank_key'] for r in full])
    assert np.all(np.diff(S[order]) <= 1e-9), 'S must not increase down the ranking'
    # 2. composition: keep only the frames near focus (a field burst) -> the best frame's score does not move
    near = [k for k in range(len(u)) if u[k] <= u.min() + 1.0]
    sub = _synthetic_burst(np.random.default_rng(1), len(u), u)  # same draws
    sub = [sub[k] for k in near]
    bl = np.array([f['bl_rel'] for f in sub])
    for f, v in zip(sub, bl - np.median(bl)):
        f['bl_rel'] = float(v)
    part = burst_scores(sub)
    kb = int(np.argmin([r['rank_key'] for r in full]))
    jb = near.index(kb)
    d_abs = part[jb]['u_abs'] - full[kb]['u_abs']
    d_full = part[jb]['u_full'] - full[kb]['u_full']
    print(f'composition (synthetic): best frame u_abs moves {d_abs:+.3f} log2, shipped u_hat moves {d_full:+.3f} log2')
    assert abs(d_abs) < 1e-9, 'the anchored level must not depend on the other frames'
    # 3. the limit: a frame whose u_abs equals u_lim scores 100; twice the limit blur scores 50
    lim = u_limit(1.22, 0.5)
    for e, want in ((0.0, 100.0), (1.0, 50.0), (2.0, 25.0), (-0.5, 100.0)):
        s = 100.0 * 2.0 ** -max(0.0, (lim + e) - lim)
        assert abs(s - want) < 1e-9
    print('scores:', ' '.join(f'{s:.0f}' for s in S), '| levels:', ' '.join(r['level'][0] for r in full))
    print('self-test passed')


if __name__ == '__main__':
    self_test()
