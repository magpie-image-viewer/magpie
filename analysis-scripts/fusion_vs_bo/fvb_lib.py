# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-23 -- shared code of the Fusion-vs-Burst-Octaves study (notes/eagle/2026-10-23-fusion-vs-bo.md).

Loads the per-item JSON written by extract.py, builds per-frame tables (the shipped Fusion score, its 12 stage-A terms, Burst
Octaves, single-frame octave readings), and holds the rank-agreement statistics. Not runtime code.

Conventions: larger score = sharper for every column. Burst Octaves bl_rel is the target order (a proxy, not ground truth)."""

import glob
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

from field import bandladder, merged  # noqa: E402

TERMS = list(merged.PHI)  # the 12 stage-A terms of merged14n
COMPONENTS = ('z_fa_p', 'z_fa_tile75', 'z_x_E', 'les', 'tdf', 'tdm')  # the six readings behind them


def burst_of(item_id):
    """the focusdb burst id of a pair-set item (sub-bursts __front / __back of one burst share it): CV folds use it"""
    s = item_id[4:] if item_id.startswith('fdb-') else item_id
    for suf in ('__front', '__back'):
        if s.endswith(suf):
            return s[: -len(suf)]
    return s


def octave_readings(bl, ab):
    """single-frame Burst Octaves readings of one frame: per octave k the Region-Balanced mean over the tiles (m > M_MIN) of
    x_k = ln(max(P_k, 2 sd_k)), P_k = (E_k - g_k v) / m^2, v = 2 (a mloc + b) with the frame's OWN noise line (a, b) (the runtime's
    Burst Octaves pools the line over the burst; that is the only burst input it has besides the median). Also the floor flag
    share per octave (P_k at or under 2 sd_k). -> (x (5,), floored (5,)) or (None, None)"""
    if not bl or not ab:
        return None, None
    E = np.asarray(bl['E'], float)  # (tiles, 5)
    mloc, m = np.asarray(bl['mloc'], float), np.asarray(bl['m'], float)
    g = np.asarray(bandladder.G_CAL, float)
    relsd = np.asarray(bandladder.RELSD_CAL, float) * (bandladder.ZONE_PL / bandladder.TILE_PL)
    v = 2.0 * (ab[0] * mloc + ab[1])
    noise = g[None, :] * v[:, None]
    m2 = (np.maximum(m, 1e-6) ** 2)[:, None]
    P = (E - noise) / m2
    sd = noise * relsd[None, :] / m2
    x = np.log(np.maximum(np.maximum(P, 2.0 * sd), 1e-12))
    use = m > bandladder.M_MIN
    if not use.any():
        return None, None
    return x[use].mean(axis=0), (P[use] <= 2.0 * sd[use]).mean(axis=0)


def load(dir_):
    """all extracted items -> list of dict(id, burst, band (n1..n5), iso, n_all, n_withheld, frames: list of dict(name, t (index in
    capture order), F (shipped in-burst Fusion logit, logit_crop), Fnr (logit_crop_nr, no Empty Target withholding), BO (bl_rel),
    phi (12,), Ln, oct (5,), floor (5,), tdf, gd)) with only frames that have F_nr, BO and phi"""
    out = []
    for fn in sorted(glob.glob(os.path.join(dir_, '*.json'))):
        r = json.load(open(fn))
        if 'error' in r:
            continue
        fr = []
        feats = [f['feats'] for f in r['frames'] if f['feats']]
        P, L, _Z, _les = merged.phi_matrix(feats) if feats else (None, None, None, None)
        j = 0
        nw = 0
        for t, f in enumerate(r['frames']):
            s = f['scores']
            if not f['feats']:
                continue
            phi, ln = P[j], L[j]
            j += 1
            if s.get('tg_state'):
                nw += 1
            if s.get('logit_crop_nr') is None or s.get('bl_rel') is None:
                continue
            ox, fl = octave_readings(f.get('bl'), (f.get('bl') or {}).get('ab'))
            fr.append(
                dict(
                    name=f['name'],
                    t=t,
                    F=s.get('logit_crop'),
                    Fnr=s['logit_crop_nr'],
                    BO=s['bl_rel'],
                    phi=np.asarray(phi, float),
                    Ln=float(ln),
                    oct=ox,
                    floor=fl,
                    tdf=f['feats'].get('tdf'),
                    tdm=f['feats'].get('tdm'),
                    gd=s.get('gd_z'),
                    withheld=bool(s.get('tg_state')),
                )
            )
        if len(fr) < 4:
            continue
        out.append(
            dict(
                id=r['id'],
                burst=burst_of(r['id']),
                band=(r.get('band') or 'n?')[:2],
                iso=r.get('iso'),
                n_all=len(r['frames']),
                n_withheld=nw,
                frames=fr,
            )
        )
    return out


# ---------------------------------------------------------------- rank statistics (larger = sharper)


def ranks(x):
    """average ranks, 0 = smallest"""
    x = np.asarray(x, float)
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    for v in np.unique(x):  # ties: average rank
        k = x == v
        if k.sum() > 1:
            r[k] = r[k].mean()
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    if ra.std() == 0 or rb.std() == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def kendall(a, b):
    """Kendall tau-b"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    da = np.sign(a[:, None] - a[None, :])
    db = np.sign(b[:, None] - b[None, :])
    iu = np.triu_indices(len(a), 1)
    da, db = da[iu], db[iu]
    n0 = len(da)
    na, nb = (da != 0).sum(), (db != 0).sum()
    if na == 0 or nb == 0:
        return math.nan
    return float((da * db).sum() / math.sqrt(na * nb)) if n0 else math.nan


def topk_stats(target, score, k):
    """agreement in the target's top k: (Kendall tau-b of score vs target on the target's k best frames, overlap |top_k(target) &
    top_k(score)| / k, 1 if the target's best is the score's best)"""
    target, score = np.asarray(target, float), np.asarray(score, float)
    k = min(k, len(target))
    ti = np.argsort(-target, kind='mergesort')[:k]
    si = np.argsort(-score, kind='mergesort')[:k]
    return kendall(target[ti], score[ti]), len(set(ti) & set(si)) / k, float(ti[0] == si[0])


def burst_metrics(target, score):
    """dict of the per-burst agreements of score with target: rho (Spearman, all frames), tau (Kendall, all), tau3 / tau5 (Kendall
    on the target's top 3 / 5), ov3 / ov5 (top-k overlap), best (same best frame), conc (share of pairs ordered the same way, over
    pairs the target orders)"""
    t3, o3, best = topk_stats(target, score, 3)
    t5, o5, _ = topk_stats(target, score, 5)
    a, b = np.asarray(target, float), np.asarray(score, float)
    iu = np.triu_indices(len(a), 1)
    da = np.sign(a[:, None] - a[None, :])[iu]
    db = np.sign(b[:, None] - b[None, :])[iu]
    m = da != 0
    conc = float(((da * db)[m] > 0).mean() + 0.5 * ((db[m] == 0).mean())) if m.any() else math.nan
    return dict(rho=spearman(a, b), tau=kendall(a, b), tau3=t3, tau5=t5, ov3=o3, ov5=o5, best=best, conc=conc, n=len(a))


def boot_mean(vals, groups, draws=2000, seed=0):
    """mean of per-item values with a cluster bootstrap over groups (the burst): (mean, lo, hi) at 95 %"""
    vals = np.asarray(vals, float)
    groups = np.asarray(groups)
    ok = np.isfinite(vals)
    vals, groups = vals[ok], groups[ok]
    if len(vals) == 0:
        return math.nan, math.nan, math.nan
    ug = np.unique(groups)
    idx = {g: np.where(groups == g)[0] for g in ug}
    rng = np.random.default_rng(seed)
    bs = []
    for _ in range(draws):
        pick = rng.choice(ug, len(ug))
        sel = np.concatenate([idx[g] for g in pick])
        bs.append(vals[sel].mean())
    return float(vals.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def fmt(m, lo, hi, pct=False):
    s = 100.0 if pct else 1.0
    return f'{m * s:+.3f} [{lo * s:+.3f}, {hi * s:+.3f}]' if not pct else f'{m * s:.1f} [{lo * s:.1f}, {hi * s:.1f}]'
