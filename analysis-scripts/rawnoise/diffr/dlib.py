# THROWAWAY spike code (diffraction tests T0-T5, 2026-10-07). Not runtime. numpy only.
"""Shared pieces of the diffraction spike (notes/eagle/2026-10-07-diffraction-noise-plan.md, sections 2-5).

Data: the study frames of v3lib.load854() (the 854 set of the plan; rows kept as m854_analyze keeps them, so the count is
smaller), labels are the user's own HUMAN grades (target a: grade sharp), plus the JPEG library features of the box
(r_p_sharp = lib_p, r_es_c50, r_es_n50, r_ob_q25 of merged_v2.csv) and the EXIF table of t0_meta.py.

Physics: the exact polychromatic diffraction MTF is imported from the eagle prototype
(notes/eagle/proto/2026-10-07-diffraction-otf.py), not re-derived. Units as there: pitch in um, frequency in cycles per
sensor px, widths in sensor px (the embedded JPEG is full size, so JPEG px = sensor px; ob_q25 is on the half-resolution
grey, 1 unit = 2 sensor px).

Two correction anchors are always reported:
  abs  the plan's literal form: remove the whole diffraction term of the frame's own N_eff.
  ref  the same, then add back the term of the reference aperture N_REF: a frame is mapped to what it would read at
       f/7.1, the aperture of most of the data the frozen coefficients were fitted on. For a width,
       s_ref^2 = s^2 - s_airy(N)^2 + s_airy(N_REF)^2 ; for r2, r2_ref = r2 - (delta_r2(N) - delta_r2(N_REF)).
"""

import csv
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
for p in (
    HERE,
    os.path.join(HERE, '..', 'v3'),
    os.path.join(HERE, '..', 'v3n'),
    os.path.join(HERE, '..', 'picker'),
    os.path.join(HERE, '..'),
    REPO,
):
    sys.path.insert(0, p)
import v3lib as L  # noqa: E402

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('DIFFR_OUT', os.path.join(SCRATCH, 'rawnoise', 'diffr'))
META = os.path.join(OUT, 'meta_diffr.csv')
NB = int(os.environ.get('DIFFR_NB', '2000'))
N_REF = 7.1  # reference aperture of the 'ref' anchor
S0_PX = float(np.hypot(0.5, 0.29))  # in-focus floor sqrt(OLPF^2 + pixel^2), sensor px (OLPF inferred, plan section 2)
S_MIN = S0_PX  # width floor of the correction
PREFILTER_VAR = 0.25  # the library's Gaussian 0.5 prefilter on steepness readings
LAM = 5.0

_spec = importlib.util.spec_from_file_location(
    'diffraction_otf', os.path.join(REPO, 'notes', 'eagle', 'proto', '2026-10-07-diffraction-otf.py')
)
OTF = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(OTF)

LINES = []


def say(s=''):
    LINES.append(s)
    print(s, flush=True)


def save(name):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), 'w') as f:
        f.write('\n'.join(LINES) + '\n')


# ---- physics -------------------------------------------------------------------------------------------------------
def per_unique(fn, n_eff, pitch_um):
    """fn(n, pitch) mapped over the unique (n_eff, pitch) pairs (rounded to 0.01 and 0.001 um), nan stays nan"""
    n = np.round(np.asarray(n_eff, float), 2)
    p = np.round(np.broadcast_to(np.asarray(pitch_um, float), n.shape), 3)
    out = np.full(len(n), np.nan)
    for a, b in {(x, y) for x, y in zip(n.tolist(), p.tolist()) if np.isfinite(x) and np.isfinite(y)}:
        out[(n == a) & (p == b)] = fn(a, b)
    return out


def delta_r2_of(n_eff, pitch_um):
    return per_unique(lambda n, p: float(OTF.delta_r2(n, p)), n_eff, pitch_um)


def diff_g_of(n_eff, pitch_um):
    """G = log10 <D^2>_B2 (plan section 3): the expected loss of fine-band signal"""
    return per_unique(lambda n, p: float(np.log10(OTF.band_mean_sq(OTF.mtf_poly, 0.15, 0.25, n, p))), n_eff, pitch_um)


def s_airy_of(n_eff, pitch_um):
    return OTF.GAUSS_K * OTF.LAMBDA_MID_UM * np.asarray(n_eff, float) / pitch_um


def width_fix(s, sa, sa_ref=None, s_min=S_MIN):
    """s: width (sensor px); sa: Airy sigma of the frame; sa_ref: Airy sigma added back (None: the 'abs' anchor).
    s_c^2 = max(s^2 - sa^2, min(s, s_min)^2) + sa_ref^2 ; a width already under the floor stays (never raised)."""
    s = np.asarray(s, float)
    s2 = np.maximum(s * s - sa * sa, np.minimum(s, s_min) ** 2)
    if sa_ref is not None:
        s2 = s2 + sa_ref * sa_ref
    return np.sqrt(s2)


def es_to_width(es):
    """steepness max|grad|/range of a Gaussian edge seen through the library's 0.5 prefilter -> sigma (sensor px)"""
    es = np.asarray(es, float)
    return np.sqrt(np.maximum(1.0 / (2 * np.pi * es * es) - PREFILTER_VAR, 1e-6))


def width_to_es(s):
    return 1.0 / np.sqrt(2 * np.pi * (np.asarray(s, float) ** 2 + PREFILTER_VAR))


def es_fix(es, sa, sa_ref=None):
    return width_to_es(width_fix(es_to_width(es), sa, sa_ref))


def ob_fix(ob, sa, sa_ref=None):
    """ob_q25 is in half-resolution px: the Airy sigma and the floor are halved"""
    return width_fix(ob, 0.5 * sa, None if sa_ref is None else 0.5 * sa_ref, 0.5 * S_MIN)


# ---- bands ---------------------------------------------------------------------------------------------------------
ISO_BANDS = L.BANDS
N_BANDS = [
    ('N<=5.6', lambda n: n <= 5.6 + 1e-6),
    ('5.6<N<10', lambda n: (n > 5.6 + 1e-6) & (n < 10 - 1e-6)),
    ('N>=10', lambda n: n >= 10 - 1e-6),
]


def cells(n, iso):
    """[(label, mask)] of the N x ISO cells that hold rows"""
    out = []
    for nl, nf in N_BANDS:
        for il, ifn in ISO_BANDS:
            m = nf(n) & ifn(iso)
            if m.any():
                out.append((f'{nl}, {il}', m))
    return out


# ---- data ----------------------------------------------------------------------------------------------------------
def load():
    """the 854-set dict of v3lib plus box library columns, the meta table and the diffraction terms"""
    D = L.load854()
    mv = {r['path']: r for r in csv.DictReader(open(os.path.join(L.RN, 'merged854', 'merged_v2.csv')))}
    for k in ('r_p_sharp', 'r_es_c50', 'r_es_n50', 'r_ob_q25'):
        D[k] = np.array([L.fnum(mv[p].get(k)) for p in D['path']])
    f3 = {r['path']: r for r in csv.DictReader(open(os.path.join(L.V3, 'feat854_v3.csv')))}
    for k in ['v1_r2_raw', 'v1_r2_hat', 'v1_var_r2', 'v1_post', 'v1_z_REF', 'v1_z_B2'] + [
        f'v1_bin{i}_{s}' for i in range(10) for s in 'xn'
    ]:
        D[k] = np.array([L.fnum(f3[p].get(k)) for p in D['path']])
    if os.path.exists(META):
        M = {r['path']: r for r in csv.DictReader(open(META))}
        for k in ('fnum', 'fl', 'n_eff', 'pitch_um', 'diff_G', 'delta_r2', 's_airy_px', 'm', 'm_flag'):
            D[k] = np.array([L.fnum(M[p].get(k)) for p in D['path']])
        for k in ('extender', 'lens', 'style', 'sharpness', 'nr'):
            D[k] = np.array([M[p].get(k, '') for p in D['path']])
    return D


# ---- scoring with frozen coefficients ------------------------------------------------------------------------------
def zcol(x, med, mu, sd):
    x = np.where(np.isfinite(x), x, med)
    return np.clip((x - mu) / sd, -6, 6)


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def j5_logit(fa_p, fa_tile75):
    from field import merged

    J = merged.J5
    s = J['bias'] * np.ones(len(fa_p))
    for (k, w, med, mu, sd), x in zip(J['terms'], (fa_p, fa_tile75)):
        s = s + w * zcol(x, med, mu, sd)
    return s


def fusion_logit(fa_p, fa_tile75, r2post, z2log, fa_sn):
    """merged5 (frozen) main model on given inputs"""
    from field import merged

    M = merged.MAIN
    Ln = np.clip(np.log2(np.maximum(fa_sn, 1e-6) / M['s0']), M['lo'], M['hi'])
    s = M['bias'] + M['w_noise'] * Ln
    for (k, w, wl, med, mu, sd), x in zip(M['terms'], (fa_p, fa_tile75, r2post, z2log)):
        s = s + (w + wl * Ln) * zcol(x, med, mu, sd)
    return s


def lib_logit(es_c50, es_n50, ob_q25):
    from field import cppmodel

    d = cppmodel.DEFAULT
    ob = np.where(np.isfinite(ob_q25), d['b_ob'] * np.where(np.isfinite(ob_q25), ob_q25, 0.0), d['ob_missing'])
    return d['b0'] + d['b_es'] * es_c50 + d['b_es2'] * es_n50 + ob


def logit_p(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def posterior(rhat, v, prior=-1.5, prior_var=0.25):
    return (rhat / v + prior / prior_var) / (1.0 / v + 1.0 / prior_var)


# ---- bootstrap helpers ---------------------------------------------------------------------------------------------
def boot_stat(fn, RS):
    """fn(idx) over the resamples -> array (nb, k)"""
    return np.array([np.atleast_1d(fn(idx)) for idx in RS], float)


def ci(a):
    a = np.asarray(a, float)
    a = a[np.isfinite(a)]
    if len(a) < 50:
        return float('nan'), float('nan')
    return float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))


def fmt(v, lo=None, hi=None, d=3, sign=False):
    if v is None or not np.isfinite(v):
        return 'n/a'
    s = f'{v:+.{d}f}' if sign else f'{v:.{d}f}'
    if lo is None or not np.isfinite(lo):
        return s
    l, h = (f'{lo:+.{d}f}', f'{hi:+.{d}f}') if sign else (f'{lo:.{d}f}', f'{hi:.{d}f}')
    return f'{s} [{l}, {h}]'


def bursts(group, mask):
    return len(np.unique(group[mask]))
