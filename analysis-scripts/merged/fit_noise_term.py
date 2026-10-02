# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY SPIKE (2026-09-30): the Fusion Score's ISO term against measured-noise terms. Not part of the runtime.

Note: the frozen-merged2 comparison calls merged.logit(features, iso) and merged.score(features, iso) of field/merged.py
as of MODEL_V merged2. Since merged3 those take no iso argument and use the noise term, so run this script against the
merged2 commit. The adopted fit is analysis-scripts/merged/fit_merged3.py.

Question: does replacing L = log2(ISO / 1600) in field/merged.py by a measured-noise term keep the ranking quality
on the 854 labelled frames (one body, R5 Mark II), so the weights become portable across bodies?

Inputs
  --table  the study table merged_v2.csv of the merged-model fit (854 frames, 47 bursts; labels: the user's
           ratings as stored in that study, positive = graded sharp, frames tagged no subject / wrong part
           already dropped). Columns used: path, group (burst), iso, y, fa_p, es, fa_tile75, fa_hf, fa_ob, fa_sn,
           n_lum_r2post, n_lum_z2.
  --ref    CSV path,fa_sn,lib_noise_ref (the table has no noise_ref). Made with --measure, which runs the current
           runtime's library measurement (fastframe.analyse with the cpp box backend, no RAW step) on the table's
           CR3 paths (read only) and checks that fa_sn equals the table's value.
Protocol: numpy L2 logistic (lambda 5 on standardised weights, bias unpenalised), z = clip((x - mu) / sd, -6, 6)
with median fill, leave-one-burst-out out-of-fold predictions for every model in one loop, 2000 burst-level
bootstrap resamples (same resamples for every model, paired differences against M0).
  M0  L = log2(ISO / 1600) (today's form, refitted in the loop)
  M1  Ln = log2(fa_sn / s0), s0 = median fa_sn of the ISO 1600 frames (a constant)
  M2  M1 with Ln clipped to the training [p2, p98] of Ln
  M3  M1 with lib_noise_ref in place of fa_sn (own constant s0)
  M4  M0 and M1 terms together (information only)
Usage: fit_noise_term.py --table merged_v2.csv --ref ref.csv --out result.json [--stack cache.json]
       fit_noise_term.py --table merged_v2.csv --ref ref.csv --measure
"""

import argparse
import csv
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

LAM = 5.0  # L2 on the standardised weights
B_BOOT = 2000  # burst-level bootstrap resamples
JPEG = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
RAW = ('lum_r2post', 'lum_z2_log10')
FEATS = JPEG + RAW
MODELS = ('M0', 'M1', 'M2', 'M3', 'M4')


def auc(s, y):
    """pooled AUC by average ranks (ties half); nan when one class is missing"""
    s = np.asarray(s, float)
    y = np.asarray(y, int)
    n1 = int(y.sum())
    n0 = len(y) - n1
    if n1 == 0 or n0 == 0:
        return float('nan')
    ss = np.sort(s)
    rk = (np.searchsorted(ss, s, 'left') + np.searchsorted(ss, s, 'right') + 1) / 2.0
    return float((rk[y == 1].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def fit_logit(X, y, lam=LAM, iters=60):
    """L2 logistic by Newton steps, bias unpenalised; X standardised; returns w with the bias first"""
    n, p = X.shape
    Xa = np.c_[np.ones(n), X]
    w = np.zeros(p + 1)
    reg = lam * np.r_[0.0, np.ones(p)]
    for _ in range(iters):
        pr = 1 / (1 + np.exp(-np.clip(Xa @ w, -30, 30)))
        g = Xa.T @ (pr - y) + reg * w
        H = (Xa * (pr * (1 - pr))[:, None]).T @ Xa + np.diag(reg) + 1e-6 * np.eye(p + 1)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


class Std:
    """median fill then z = clip((x - mu) / sd, -6, 6), as field/merged.py"""

    def __init__(self, X):
        X = np.asarray(X, float)
        self.med = np.nanmedian(X, 0)
        Xf = np.where(np.isfinite(X), X, self.med)
        self.mu = Xf.mean(0)
        self.sd = Xf.std(0) + 1e-9

    def __call__(self, X):
        Xf = np.where(np.isfinite(X), X, self.med)
        return np.clip((Xf - self.mu) / self.sd, -6, 6)


def design(Z, terms):
    """columns: Z, then Z * t for each interaction term t, then the terms themselves; terms: (n, k) array"""
    if terms is None or terms.shape[1] == 0:
        return Z
    return np.c_[Z, np.hstack([Z * terms[:, [j]] for j in range(terms.shape[1])]), terms]


class Model:
    """one fitted model: standardiser, noise-term map, weights"""

    def __init__(self, name, X, y, tdata, s0):
        self.name, self.s0 = name, s0
        self.lo = self.hi = None
        if name == 'M2':
            ln = self.raw_term(tdata)
            self.lo, self.hi = np.percentile(ln, [2, 98])
        self.st = Std(X)
        self.w = fit_logit(design(self.st(X), self.terms(tdata)), y)

    def raw_term(self, t):
        """the unclipped noise term: log2(noise / s0)"""
        return np.log2(t['noise'] / self.s0)

    def terms(self, t):
        """(n, k) array of the model's interaction terms for a data dict t (iso, fa_sn, ref)"""
        L = np.log2(t['iso'] / 1600.0)
        if self.name == 'M0':
            return L[:, None]
        if self.name in ('M1', 'M3'):
            return self.raw_term(t)[:, None]
        if self.name == 'M2':
            return np.clip(self.raw_term(t), self.lo, self.hi)[:, None]
        return np.c_[L, np.log2(t['fa_sn'] / self.s0)]  # M4

    def logit(self, X, t):
        return np.c_[np.ones(len(X)), design(self.st(X), self.terms(t))] @ self.w


def tdict(iso, fa_sn, ref, name):
    """data dict with the noise used by model `name` ('noise': fa_sn, or ref for M3)"""
    return dict(iso=iso, fa_sn=fa_sn, ref=ref, noise=ref if name == 'M3' else fa_sn)


def subset(d, m):
    return {k: v[m] for k, v in d.items()}


def fit_models(X, y, d, consts):
    """all five models on the rows given; d: dict iso, fa_sn, ref arrays; consts: s0 per model"""
    return {m: Model(m, X, y, tdict(d['iso'], d['fa_sn'], d['ref'], m), consts[m]) for m in MODELS}


def predict(models, X, d):
    return {m: models[m].logit(X, tdict(d['iso'], d['fa_sn'], d['ref'], m)) for m in MODELS}


def lobo(X, y, d, groups, consts):
    """out-of-fold logits of every model, leave one burst out"""
    out = {m: np.zeros(len(y)) for m in MODELS}
    for g in np.unique(groups):
        te = groups == g
        ms = fit_models(X[~te], y[~te], subset(d, ~te), consts)
        for m, s in predict(ms, X[te], subset(d, te)).items():
            out[m][te] = s
    return out


def leave_group_out(X, y, d, key, consts, folds):
    """out-of-fold logits, each fold = the rows with key in a held-out set (leave one ISO out, or a high-ISO block)"""
    out = {m: np.full(len(y), np.nan) for m in MODELS}
    for held in folds:
        te = np.isin(key, held)
        ms = fit_models(X[~te], y[~te], subset(d, ~te), consts)
        for m, s in predict(ms, X[te], subset(d, te)).items():
            out[m][te] = s
    return out


def within_burst(s, y, groups):
    """share of (sharp, not sharp) pairs inside one burst ranked right (ties half); pairs counted over all bursts"""
    c = t = 0.0
    for g in np.unique(groups):
        m = groups == g
        sp, sn = s[m][y[m] == 1], s[m][y[m] == 0]
        if len(sp) and len(sn):
            dd = sp[:, None] - sn[None, :]
            c += (dd > 0).sum() + 0.5 * (dd == 0).sum()
            t += dd.size
    return c / t if t else float('nan')


def logloss(s, y):
    p = np.clip(1 / (1 + np.exp(-np.clip(s, -30, 30))), 1e-9, 1 - 1e-9)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def ci(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if len(v) else [float('nan')] * 2


def boot_indices(groups, B, seed=0):
    """B bootstrap resamples over bursts: index arrays"""
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    idx = {g: np.flatnonzero(groups == g) for g in ug}
    return [np.concatenate([idx[g] for g in rng.choice(ug, len(ug), replace=True)]) for _ in range(B)]


def band_masks(iso):
    return {'1600-5000': (iso >= 1600) & (iso <= 5000), '>=6400': iso >= 6400}


def auc_table(oof, y, iso, boots):
    """AUC [CI] pooled and per ISO band, and the paired difference against M0 with the same resamples"""
    bm = band_masks(iso)
    sets = dict(pooled=np.ones(len(y), bool), **bm)
    res = {}
    for m, s in oof.items():
        res[m] = {}
        for nm, mk in sets.items():
            res[m][nm] = dict(auc=auc(s[mk], y[mk]), n=int(mk.sum()), n_sharp=int(y[mk].sum()))
    for nm, mk in sets.items():
        v = {m: [] for m in oof}
        for b in boots:
            bb = b[mk[b]]
            if y[bb].min() == y[bb].max():
                continue
            for m, s in oof.items():
                v[m].append(auc(s[bb], y[bb]))
        for m in oof:
            res[m][nm]['ci'] = ci(v[m])
            diff = np.array(v[m]) - np.array(v['M0'])
            res[m][nm]['diff_vs_M0'] = res[m][nm]['auc'] - res['M0'][nm]['auc']
            res[m][nm]['diff_ci'] = ci(diff)
    return res


def effective_weights(models, name, x, iso_L=None, ln=None):
    """per-feature weight w_i + w'_i * t at the term value t (standardised-feature units), and the intercept
    w0 + w_t * t; the term t is L for M0, Ln (clipped for M2) for the noise models"""
    md = models[name]
    p = len(FEATS)
    w = md.w
    t = x
    return dict(
        term=float(t),
        bias=float(w[0] + w[1 + 2 * p] * t),
        weights={f: float(w[1 + i] + w[1 + p + i] * t) for i, f in enumerate(FEATS)},
    )


def load(args):
    rows = list(csv.DictReader(open(args.table)))
    ref = {r['path']: r for r in csv.DictReader(open(args.ref))} if os.path.exists(args.ref) else {}

    def col(k):
        o = []
        for r in rows:
            try:
                o.append(float(r[k]))
            except (KeyError, ValueError):
                o.append(np.nan)
        return np.array(o)

    return rows, ref, col


def measure(rows, out):
    """write path,fa_sn,lib_noise_ref for the table's frames with the runtime's cpp measurement (CR3s read only)"""
    from multiprocessing import Pool
    from field import boxbackend as bb

    with Pool(6, initializer=bb.worker_init, initargs=('cpp',)) as pl:
        res = pl.map(_one, [r['path'] for r in rows], chunksize=8)
    with open(out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['path', 'fa_sn', 'lib_noise_ref'])
        w.writerows(res)


def _one(p):
    from field import boxbackend as bb, cppmodel, fastframe

    try:
        r = fastframe.analyse(p, None, box_measure=bb.cpp_box_measure, classify=cppmodel.classify_row)
        return p, r.get('fa_sn'), r.get('lib_noise_ref')
    except Exception:
        return p, None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', required=True)
    ap.add_argument('--ref', required=True)
    ap.add_argument('--out')
    ap.add_argument('--stack', help='viewer cache.json holding the case-check rows (R52_9900..9908)')
    ap.add_argument('--measure', action='store_true')
    ap.add_argument(
        '--sn',
        choices=('table', 'remeasured'),
        default='table',
        help='fa_sn from the study table (default) or the --ref remeasurement (same measurement as noise_ref)',
    )
    args = ap.parse_args()
    rows, ref, col = load(args)
    if args.measure:
        measure(rows, args.ref)
        return
    from field import merged

    iso_all, y_all = col('iso'), col('y').astype(int)
    lg = lambda v: np.log10(np.maximum(v, 0.3))
    Xall = np.stack(
        [
            col('fa_p'),
            col('es'),
            col('fa_tile75'),
            col('fa_hf'),
            col('fa_ob'),
            col('n_lum_r2post'),
            lg(col('n_lum_z2')),
        ],
        1,
    )
    sn_all = col('fa_sn')
    rf = np.array(
        [
            float(ref[r['path']]['lib_noise_ref'])
            if r['path'] in ref and ref[r['path']]['lib_noise_ref'] not in ('', 'None')
            else np.nan
            for r in rows
        ]
    )
    rsn = np.array(
        [
            float(ref[r['path']]['fa_sn'])
            if r['path'] in ref and ref[r['path']]['fa_sn'] not in ('', 'None')
            else np.nan
            for r in rows
        ]
    )
    n_diff = int((np.abs(sn_all - rsn) > 1e-4).sum()) if np.isfinite(rsn).any() else None
    mx_diff = float(np.nanmax(np.abs(sn_all - rsn))) if np.isfinite(rsn).any() else None
    if args.sn == 'remeasured':
        sn_all = np.where(np.isfinite(rsn), rsn, sn_all)
    report = dict(
        sn_source=args.sn,
        rows_fa_sn_differs_table_vs_remeasured=n_diff,
        rows_table=len(rows),
        missing_ref=int(np.isnan(rf).sum()),
        fa_sn_table_vs_remeasured_max_abs=mx_diff,
    )
    # the main model's rows: ISO >= 1600 with both RAW features and a noise value
    has_raw = np.isfinite(Xall[:, 5]) & np.isfinite(Xall[:, 6])
    keep = (iso_all >= 1600) & has_raw & np.isfinite(sn_all) & np.isfinite(rf)
    report.update(
        rows_main=int(keep.sum()), rows_below_1600=int((iso_all < 1600).sum()), rows_missing_raw=int((~has_raw).sum())
    )
    X, y, iso = Xall[keep], y_all[keep], iso_all[keep]
    groups = np.array([r['group'] for r in rows])[keep]
    d = dict(iso=iso, fa_sn=sn_all[keep], ref=rf[keep])
    report.update(n=int(len(y)), n_sharp=int(y.sum()), bursts=int(len(np.unique(groups))))
    s0_sn = float(np.median(d['fa_sn'][iso == 1600]))
    s0_ref = float(np.median(d['ref'][iso == 1600]))
    consts = dict(M0=None, M1=s0_sn, M2=s0_sn, M3=s0_ref, M4=s0_sn)
    report.update(s0_fa_sn=s0_sn, s0_noise_ref=s0_ref, n_iso1600=int((iso == 1600).sum()))

    # frozen merged2 coefficients on the same rows (in-sample-ish)
    feats = lambda i: {f: Xall[i, k] for k, f in enumerate(FEATS)}
    idx = np.flatnonzero(keep)
    frozen = np.array([merged.logit(dict(feats(i), lum_z2_log10=Xall[i, 6]), iso_all[i]) for i in idx])
    allfz = np.array([merged.logit(feats(i), iso_all[i]) for i in range(len(rows))])
    report['frozen_merged2'] = dict(
        auc_main_rows=auc(frozen, y),
        auc_all_854=auc(allfz, y_all),
        n_all=len(y_all),
        note='merged.logit; ISO < 1600 rows use J5, as in the runtime',
    )

    oof = lobo(X, y, d, groups, consts)
    boots = boot_indices(groups, B_BOOT)
    tab = auc_table(oof, y, iso, boots)
    fsn = d['fa_sn']
    t_lo, t_hi = np.percentile(fsn, [100 / 3, 200 / 3])
    terc = {'T1 low': fsn <= t_lo, 'T2 mid': (fsn > t_lo) & (fsn <= t_hi), 'T3 high': fsn > t_hi}
    report['fa_sn_tercile_edges'] = [float(t_lo), float(t_hi)]
    models_out = {}
    for m in MODELS:
        s = oof[m]
        p = 1 / (1 + np.exp(-np.clip(s, -30, 30)))
        bands = [
            ('sharp', p >= merged.BANDS[0]),
            ('likely', (p >= merged.BANDS[1]) & (p < merged.BANDS[0])),
            ('unsure', (p >= merged.BANDS[2]) & (p < merged.BANDS[1])),
            ('soft', p < merged.BANDS[2]),
        ]
        models_out[m] = dict(
            auc=tab[m],
            pair_accuracy=within_burst(s, y, groups),
            logloss=logloss(s, y),
            terciles={
                k: dict(
                    auc=auc(s[mk], y[mk]),
                    n=int(mk.sum()),
                    n_sharp=int(y[mk].sum()),
                    diff_vs_M0=auc(s[mk], y[mk]) - auc(oof['M0'][mk], y[mk]),
                )
                for k, mk in terc.items()
            },
            calibration={
                k: dict(n=int(mk.sum()), share_sharp=float(y[mk].mean()) if mk.any() else None) for k, mk in bands
            },
        )
    # paired pair-accuracy difference CI
    pa = {m: [] for m in MODELS}
    for b in boots[:B_BOOT]:
        for m in MODELS:
            pa[m].append(within_burst(oof[m][b], y[b], groups[b]))
    for m in MODELS:
        models_out[m]['pair_accuracy_diff_vs_M0'] = models_out[m]['pair_accuracy'] - models_out['M0']['pair_accuracy']
        models_out[m]['pair_accuracy_diff_ci'] = ci(np.array(pa[m]) - np.array(pa['M0']))
    report['lobo'] = models_out
    report['clip_limits_full_fit'] = None

    # (a) does the test see the benefit: Ln against L, noise spread inside one ISO
    L = np.log2(iso / 1600.0)
    Ln = np.log2(d['fa_sn'] / s0_sn)
    Lr = np.log2(d['ref'] / s0_ref)
    report['corr'] = dict(
        L_vs_Ln=float(np.corrcoef(L, Ln)[0, 1]),
        L_vs_Ln_ref=float(np.corrcoef(L, Lr)[0, 1]),
        Ln_vs_Ln_ref=float(np.corrcoef(Ln, Lr)[0, 1]),
    )
    spread = {}
    for v in np.unique(iso):
        m = iso == v
        q = np.percentile(d['fa_sn'][m], [10, 50, 90])
        spread[int(v)] = dict(
            n=int(m.sum()),
            n_sharp=int(y[m].sum()),
            bursts=int(len(np.unique(groups[m]))),
            fa_sn_p10=float(q[0]),
            fa_sn_med=float(q[1]),
            fa_sn_p90=float(q[2]),
            p90_over_p10=float(q[2] / q[0]),
            cv=float(d['fa_sn'][m].std() / d['fa_sn'][m].mean()),
            ref_med=float(np.median(d['ref'][m])),
        )
    report['spread_by_iso'] = spread
    # log2(fa_sn) against log2(ISO): slope of the noise law on these rows
    report['noise_law'] = dict(
        slope_log2_fa_sn_vs_log2_iso=float(np.polyfit(L, np.log2(d['fa_sn']), 1)[0]),
        slope_log2_ref_vs_log2_iso=float(np.polyfit(L, np.log2(d['ref']), 1)[0]),
    )

    # (b) leave one ISO out, and a high block (fit on <= 5000, predict >= 6400)
    isos = [int(v) for v in np.unique(iso)]
    lo = leave_group_out(X, y, d, iso, consts, [[v] for v in isos])
    hb = leave_group_out(X, y, d, iso, consts, [[v for v in isos if v >= 6400]])
    hb_mask = iso >= 6400
    loio = {}
    for nm, o, mk in (('leave_one_iso_out', lo, np.ones(len(y), bool)), ('hold_out_ge6400', hb, hb_mask)):
        res = {}
        for m in ('M0', 'M1', 'M2', 'M3', 'M4'):
            s = o[m][mk]
            per = {}
            for v in isos:
                mm = iso[mk] == v
                if mm.any() and (nm == 'leave_one_iso_out' or v >= 6400):
                    a = auc(s[mm], y[mk][mm])
                    per[v] = dict(
                        n=int(mm.sum()),
                        n_sharp=int(y[mk][mm].sum()),
                        auc=None if math.isnan(a) else a,
                        logloss=logloss(s[mm], y[mk][mm]),
                    )
            ok = [per[v]['auc'] for v in per if per[v]['auc'] is not None]
            res[m] = dict(
                pooled_auc=auc(s, y[mk]),
                logloss=logloss(s, y[mk]),
                mean_within_iso_auc=float(np.mean(ok)) if ok else None,
                per_iso=per,
                mean_abs_calibration_error=float(abs((1 / (1 + np.exp(-s))).mean() - y[mk].mean())),
            )
        # paired pooled differences vs M0 over bursts
        for m in ('M1', 'M2', 'M3', 'M4'):
            dv = []
            for b in boots:
                bb = b[mk[b]]
                if y[bb].min() == y[bb].max():
                    continue
                dv.append(auc(o[m][bb], y[bb]) - auc(o['M0'][bb], y[bb]))
            res[m]['pooled_diff_vs_M0'] = res[m]['pooled_auc'] - res['M0']['pooled_auc']
            res[m]['pooled_diff_ci'] = ci(dv)
        loio[nm] = res
    report['extrapolation'] = loio

    # (c) effective weights of the full fits
    full = fit_models(X, y, d, consts)
    m2 = full['M2']
    report['clip_limits_full_fit'] = dict(
        lo=float(m2.lo), hi=float(m2.hi), lo_fa_sn=float(s0_sn * 2**m2.lo), hi_fa_sn=float(s0_sn * 2**m2.hi)
    )
    med12800 = float(np.median(d['fa_sn'][iso == 12800]))
    ln12800 = math.log2(med12800 / s0_sn)
    eff = dict(iso12800_median_fa_sn=med12800)
    eff['M0_iso12800'] = effective_weights(full, 'M0', 3.0)
    eff['M0_iso25600_same_as_2x_iso'] = effective_weights(full, 'M0', 4.0)
    eff['M1_median_noise'] = effective_weights(full, 'M1', ln12800)
    eff['M1_2x_noise'] = effective_weights(full, 'M1', ln12800 + 1)
    eff['M2_median_noise'] = effective_weights(full, 'M2', float(np.clip(ln12800, m2.lo, m2.hi)))
    eff['M2_2x_noise'] = effective_weights(full, 'M2', float(np.clip(ln12800 + 1, m2.lo, m2.hi)))
    eff['M2_2x_noise_unclipped_term'] = float(ln12800 + 1)
    report['effective_weights'] = eff

    # case check: stack0929 R52_9900..9908 scored with each model's full fit
    if args.stack and os.path.exists(args.stack):
        cache = json.load(open(args.stack))
        cases = []
        for v in cache.values():
            f = v.get('file', '')
            if f.startswith('R52_990') and f[7] in '012345678' and f.endswith('.CR3') and len(f) == 12:
                cases.append(v)
        cases.sort(key=lambda v: v['file'])
        cm = {k: [] for k in ('file', 'iso', 'fa_sn', 'ref')}
        Xc = np.array(
            [
                [c.get(k) if c.get(k) is not None else np.nan for k in FEATS[:5]]
                + [
                    c.get('lum_r2post') if c.get('lum_r2post') is not None else np.nan,
                    c.get('lum_z2_log10') if c.get('lum_z2_log10') is not None else np.nan,
                ]
                for c in cases
            ],
            float,
        )
        dc = dict(
            iso=np.array([c['iso'] for c in cases], float),
            fa_sn=np.array([c['fa_sn'] for c in cases], float),
            ref=np.array([c['lib_noise_ref'] for c in cases], float),
        )
        sc = predict(full, Xc, dc)
        report['case_check'] = dict(
            note='R52_9900..9908 are not among the 854 table rows; scored with each full fit from the stored row inputs of a scratch analysis (no burst pass, so es is missing and takes the median)',
            frames=[
                dict(
                    file=c['file'],
                    iso=c['iso'],
                    fa_sn=c['fa_sn'],
                    noise_ref=c['lib_noise_ref'],
                    **{m: float(1 / (1 + math.exp(-sc[m][i]))) for m in MODELS},
                    frozen_merged2=float(
                        merged.score({k: (c.get(k) if c.get(k) is not None else None) for k in FEATS}, c['iso'])
                    ),
                )
                for i, c in enumerate(cases)
            ],
        )
    if args.out:
        json.dump(report, open(args.out, 'w'), indent=1)
    print(json.dumps(report, indent=1)[:200000])


if __name__ == '__main__':
    main()
