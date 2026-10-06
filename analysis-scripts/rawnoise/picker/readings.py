# THROWAWAY research code (RAW noise spike, reading picker, 2026-10-06). Not runtime code.
"""The three readings of the picker (JPEG J5, RAW v1 proxy, RAW v2) as display dicts, shared by build_picker.py (the AF
box of every frame) and measure.py (a box around a point the user clicked).

A reading is dict(name, verdict, rank, score, p, state, rows, info): rows are the additive terms of the logit
(k, v value text, c contribution, ap True when the value is reused from the AF box, shown with '≈'), info the
other numbers (k, v, ap).
"""

import math

from field import merged

SHARP_RANK, SOFT_RANK = 0.67, 0.33  # verdict rule: rank >= 0.67 SHARP, <= 0.33 SOFT, else MID


def fnum(v, d=float('nan')):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def fin(v):
    return v is not None and math.isfinite(v)


def verdict(rank):
    if not fin(rank):
        return 'n/a'
    return 'SHARP' if rank >= SHARP_RANK else ('SOFT' if rank <= SOFT_RANK else 'MID')


def fmt(v, nd=2):
    return '' if not fin(v) else f'{v:.{nd}f}'


def j5(f, approx=()):
    """J5 decision value of the features f (fa_p, es, fa_tile75, fa_hf, fa_ob) with its terms -> (logit, rows).
    approx: feature names reused from another box (marked)."""
    rows, tot = [], merged.J5['bias']
    for k, w, med, mu, sd in merged.J5['terms']:
        z = merged._z(f[k], med, mu, sd)
        rows.append(dict(k=k, v=fmt(f[k], 3) if fin(f[k]) else 'missing (median)', c=w * z, ap=k in approx))
        tot += w * z
    rows.append(dict(k='bias', v='', c=merged.J5['bias']))
    return tot, rows


def v1(f):
    """RAW proxy of merged4 for the features f (lum_r2post, lum_z2_log10, fa_sn): (proxy or nan, Ln or None, rows);
    each RAW term is split into w z and its Ln interaction wl Ln z"""
    L = merged.noise_term(f)
    if L is None:
        return float('nan'), None, []
    rows, parts, tot = [], [], 0.0
    for k, w, wl, med, mu, sd in merged.MAIN['terms']:
        if k in merged.RAW:
            z = merged._z(f[k], med, mu, sd)
            rows.append(dict(k=k, v=fmt(f[k], 3), c=w * z))
            parts.append(dict(k='Ln x ' + k, v='Ln %s' % fmt(L, 2), c=wl * L * z))
            tot += (w + wl * L) * z
    return tot, L, rows + parts


def v1_info(sigma, pred, ratio, zb2, zref, fa_sn, L):
    return [
        dict(k='noise sigma meas / pred', v='%s / %s DN (ratio %s)' % (fmt(sigma, 0), fmt(pred, 0), fmt(ratio, 2))),
        dict(k='z_B2 / z_REF', v='%s / %s' % (fmt(zb2, 1), fmt(zref, 0))),
        dict(k='JPEG noise fa_sn', v='%s (Ln %s)' % (fmt(fa_sn, 2), fmt(L, 2))),
    ]


def v2_info(v):
    """v: mapping with the v2 columns (r2, r2post_v2, r2post_v2_sd, z_B2, z_REF, raw_tr2, raw_tz, raw_tn, raw_tt,
    raw_sigma*, a_frame, noise_a, noise_nf), numbers or strings"""
    n = lambda k: fnum(v.get(k))
    return [
        dict(k='r2 (measured)', v=fmt(n('r2'), 2)),
        dict(k='r2post_v2 (posterior, prior -1.5)', v='%s  sd %s' % (fmt(n('r2post_v2'), 2), fmt(n('r2post_v2_sd'), 2))),
        dict(k='z_B2_v2 / z_REF_v2', v='%s / %s' % (fmt(n('z_B2'), 1), fmt(n('z_REF'), 0))),
        dict(k='raw_tr2 (T64)', v='%s  (%s of %s tiles, z %s)' % (fmt(n('raw_tr2'), 2), v.get('raw_tn'), v.get('raw_tt'), fmt(n('raw_tz'), 1))),
        dict(k='blur sigma (%s)' % v.get('raw_sigma_state'), v='%s px  [%s, %s]' % (fmt(n('raw_sigma'), 1), fmt(n('raw_sigma_lo'), 1), fmt(n('raw_sigma_hi'), 1))),
        dict(k='a_frame / pooled a', v='%s / %s DN' % (fmt(n('a_frame'), 1), fmt(n('noise_a'), 1))),
        dict(k='noise factor nf', v=fmt(n('noise_nf'), 3)),
    ]  # fmt: skip


def reading(name, rank, score, rows, info, p=None, state=None):
    d = dict(name=name, verdict=verdict(rank), rank=rank, score=score, p=p, rows=rows, info=info)
    if state is not None:
        d['state'] = state
    return d


def clean(o):
    """JSON-safe copy: non-finite floats become None"""
    if isinstance(o, float) and not math.isfinite(o):
        return None
    if isinstance(o, dict):
        return {k: clean(x) for k, x in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(x) for x in o]
    return o
