"""PROTOTYPE, not runtime code. eagle 2026-10-25, content correction round 2: the A4r level with the pre-registered round-2 rules
(notes/eagle/2026-10-25-content-correction.md, section 10). numpy only. Builds on 2026-10-25-content-correction.py (imported).

Per frame (everything from the frame itself):
  u1   v3 posterior (Box Edges + Spectral Cutoff) with the blur-dependent JPEG offset of Box Edges        -> the burst order
  u2   u1 with the cutoff's content-SNR term (coarse-band z of the target's own cross spectrum)
  u_ew RAW Edge Width through its own forward line, only when the fine band is detected (z_f >= 3)
  level u = min(u2, u_ew)          (A4r: the sharper of the content-referenced posterior and the best-feature width)
Rules:
  R1  not measurable: z_f < 3 (so no RAW Edge Width) and z_f_exp < 3, z_f_exp = T_ref (S_c / nb_c) nb_f / sd_f from the Empty Target
      bands (coarse < 0.03, fine 0.08-0.25 cycles per green-plane px; sd_f = kappa sigma^2 sqrt(nb_f) / N, sigma^2 = a m + b from the
      frame's own noise line). T_ref: the 5th percentile of the fine / coarse per-bin power ratio over the u_geo in-focus crops.
  R1b not measurable: z_f < 3, no RAW Edge Width and no cutoff reading (Box Edges alone); a smear-detected frame is rated by R2.
  R2  smear-detected frames (merged.motion_smear): level clamped to [Soft, Probably sharp].
  R5  u_lim = log2 hypot(D_PIX, k_d airy) + BETA Ln when K carries k_d (both terms in the u_geo px of the forward models), else v3's
      log2 max(D_PIX, airy) + BETA Ln.
Units: u in log2 sensor px (u_geo equal-disc scale); S in percent; bands 74 / 45 / 28."""

import importlib.util
import math

import numpy as np

_spec = importlib.util.spec_from_file_location(
    'cc1', __file__.replace('2026-10-25-cc-round2.py', '2026-10-25-content-correction.py')
)
CC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CC)
L = CC.L
BANDS = (74.0, 45.0, 28.0)
LEVELS = ('sharp', 'likely', 'soft', 'vsoft')


def td_z(td, a, b):
    """(z_c, z_m, z_f, per-bin powers p_c, p_f, sd_f, nb_f) of an Empty Target reading td = dict(S, nb, N, kappa, m) under the noise line
    var = a m + b (DN^2 per green plane); None when anything is missing"""
    if not td or a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
        return None
    s2 = a * max(td['m'], 0.0) + b
    sd = [td['kappa'] * s2 * math.sqrt(max(nb, 1)) / td['N'] for nb in td['nb']]
    z = [S / s for S, s in zip(td['S'], sd)]
    p = [S / max(nb, 1) for S, nb in zip(td['S'], td['nb'])]
    return dict(z_c=z[0], z_m=z[1], z_f=z[2], p_c=p[0], p_f=p[2], sd_f=sd[2], nb_f=td['nb'][2])


def zf_expected(tz, t_ref):
    """expected fine-band z of an in-focus frame with this coarse band: T_ref p_c nb_f / sd_f (None without a reading)"""
    if tz is None or tz['p_c'] <= 0:
        return None
    return t_ref * tz['p_c'] * tz['nb_f'] / tz['sd_f']


def u_limit(airy, ln, kd=None):
    """log2 system limit: v3 (max of the floor and the Airy disc) or the units-consistent form hypot(D_PIX, k_d airy)"""
    a = airy or 0.0
    base = math.hypot(L.D_PIX, kd * a) if kd is not None else max(L.D_PIX, a)
    return math.log2(base) + L.BETA * max(0.0, ln)


def u_ew(f, k):
    """RAW Edge Width inverted through its forward line (None when absent or gated out); the 0.40 px floor reads as the floor"""
    x = CC.readings3(f).get('ew')
    if x is None:
        return None
    ln = math.log2(f['sn_ref'] / L.S0)
    return (max(x, CC.EW_PIN) - k['a'] - L.drift(k['c'], ln)) / k['b']


def estimators(f, K):
    """dict(u1, u2, ue, ln) of one frame; K = dict(u1=..., u2=..., ew=...) constant sets of the prototypes"""
    p1 = CC.posterior(f, K['u1'])
    p2 = CC.posterior(f, K['u2'])
    return dict(
        u1=None if p1 is None else p1['u_abs'],
        u2=None if p2 is None else p2['u_abs'],
        ue=u_ew(f, K['ew']),
        ln=math.log2(f['sn_ref'] / L.S0),
    )


def level_of_S(S):
    if S is None:
        return None
    return 'sharp' if S >= BANDS[0] else 'likely' if S >= BANDS[1] else 'soft' if S >= BANDS[2] else 'vsoft'


def level(f, K, rules=(), smear=False, ew=True, content=True):
    """the round-2 level of one frame. f: features (fa_tile75, raw_cut, sn_ref, box_src, airy, tdf, ew_s, c_zc, td, a, b_g, box_mb,
    box_es_dirs); K: constants (u1, u2, ew, t_ref, kd); rules: subset of ('R1', 'R2', 'R5'); smear: merged.motion_smear of the frame.
    -> dict(S, level, u, rank, state)"""
    es = estimators(f, K)
    zf = 10.0 ** f['tdf'] if f.get('tdf') is not None else 0.0
    if zf >= L.Z_F_MIN:
        state = 'measured'
    elif 'R1b' in rules and not smear and es['ue'] is None and f.get('raw_cut') is None:
        state = 'not-measurable'  # R1b: no fine band, no RAW Edge Width, no cutoff: only Box Edges, whose small-box floor is unexplained
    elif 'R1' in rules:
        ze = zf_expected(td_z(f.get('td'), f.get('a'), f.get('b_g')), K['t_ref'])
        state = 'blur-evidenced' if (ze is not None and ze >= L.Z_F_MIN) else 'not-measurable'
    else:
        state = 'noise-limited' if f['sn_ref'] > L.SN_CLIP else 'blur-evidenced'
    base = es['u2'] if content else es['u1']
    vals = [v for v in (base, es['ue'] if ew else None) if v is not None]
    u = min(vals) if vals else None
    ul = u_limit(f.get('airy'), es['ln'], K.get('kd') if 'R5' in rules else None)
    S = None
    if u is not None and state in ('measured', 'blur-evidenced'):
        S = 100.0 * 2.0 ** -max(0.0, u - ul)
        capped = smear or f.get('fa_tile75') is None
        if capped:
            S = min(S, 73.9)
        if smear and 'R2' in rules:
            S = max(S, BANDS[2])  # smear-detected: the widened edges cannot take it below Soft
    return dict(
        S=S, level=level_of_S(S), u=u, rank=es['u1'], state=state, u_lim=ul, **{k: es[k] for k in ('u1', 'u2', 'ue')}
    )


def _check():
    """td_z / zf_expected on a hand-made reading: an in-focus-like spectrum (p_f / p_c = T_ref) must give z_f_exp = its own z_f"""
    td = dict(S=[1.0e6, 2.0e5, 3.0e4], nb=[40, 300, 3000], N=10000.0, kappa=1.0, m=500.0)
    tz = td_z(td, 5.0, 100.0)
    t_self = tz['p_f'] / tz['p_c']
    print(f'check: z_f {tz["z_f"]:.3f}, z_f_exp with T = own ratio {zf_expected(tz, t_self):.3f} (must be equal)')


if __name__ == '__main__':
    _check()
