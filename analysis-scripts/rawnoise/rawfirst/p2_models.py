# THROWAWAY spike code (raw-first, 2026-10-11). Not runtime. numpy only. HUMAN labels (the 854 set, scratch copy via common.load_set).
"""p2: merged form refit leave one burst out (LOBO) with fa_p / fa_tile75 from the RAW-image box variants of p1_feat.py.

Models (logit = merged form, lambda 5, ISO >= 1600 fit rows, Ln of fa_sn; same code as rawonly/m1_models.py):
  J5     frozen J5 logit on the stored (JPEG) fa_p, fa_tile75; the runtime model where the Noise Gate is off
  M9     fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E (merged9 form)
  RF_v   M9 with fa_p / fa_tile75 of RAW variant v (Ln from the JPEG fa_sn)
  RN_v   RF_v with Ln from the RAW image's own noise_sigma (its own s0 and range, refit)
  JR_v   frozen J5 logit on the RAW variant's fa_p, fa_tile75 (no refit)
  R3     lum_r2post, lum_z2_log10, x_E (RAW only, no box features)
  JC     control: the recomputed JPEG box through the same code path as RF (checks the stored columns)
RAW widths get the Diffraction Correction as T4.abs_inputs does (s_airy_px of the frame). Output: stdout + $FUSCAL_OUT/p2_models.txt
Usage: p2_models.py"""

import csv
import math
import os

import numpy as np

import common as C
import dlib as DL
import m1_models as M1
import t4_fusion as T4
import v3lib as L
from field import cppmodel

OUT = os.environ['FUSCAL_OUT']
NB = 1000
CUTS = (0.78, 0.31, 0.14)
VARS = [d + r + t for d in 'FP' for r in 'DH' for t in 'TSM']
RN_VARS = ['FDT', 'FDM', 'PDT', 'PDM']


def p1_rows():
    by = {}
    for r in csv.DictReader(open(os.path.join(OUT, 'p1_feat.csv'))):
        by.setdefault(r['variant'], {})[r['path']] = r
    return by


def corrected(D, rows):
    """fa_p, tile75 (Diffraction Correction as T4.abs_inputs), raw noise sigma, tiles from a p1 variant's rows"""
    n = len(D['path'])
    sa = D['s_airy_px']
    fap0, es75, esc, esn, ob, sg, tl, rcs = (np.full(n, np.nan) for _ in range(8))
    for i, p in enumerate(D['path']):
        r = rows.get(p)
        if r is None:
            continue
        feat = {k: v for k, v in r.items() if k not in ('path', 'variant')}
        row = cppmodel.row_features({k: float(v) for k, v in feat.items() if k in cppmodel.LIB_COLS + ('noise_sigma',)})
        p0, _ = cppmodel.lib_level(row)
        fap0[i] = p0
        es75[i], esc[i], esn[i], ob[i] = (float(feat[k]) for k in ('es_q75', 'es_c50', 'es_n50', 'ob_q25'))
        sg[i], tl[i], rcs[i] = float(feat['noise_sigma']), float(feat['tiles_c']), float(feat['rc'])
    z0 = DL.lib_logit(esc, esn, ob)
    t75, c50, n50 = (DL.es_fix(x, sa, None) for x in (es75, esc, esn))
    o = DL.ob_fix(ob, sa, None)
    zc = DL.lib_logit(c50, n50, o)
    # a frame without tiles (texture fallback or no data): p0 is the library path's own p; correct only when z is finite
    d = np.where(np.isfinite(zc - z0), zc - z0, 0.0)
    fap = DL.sigmoid(DL.logit_p(fap0) + d)
    fap[~np.isfinite(fap0)] = np.nan
    return dict(fa_p=fap, tile75=t75, sn=sg, tiles_c=tl, rc=rcs)


def M1_j2(S, fa_p, t75):
    """J5 form refit LOBO: ridge logistic on z(fa_p), z(fa_tile75) only (no noise term, no RAW noise features), fit rows ISO >= 1600"""
    n = len(fa_p)
    Xj = np.stack([fa_p, t75], 1)
    one = np.ones(n)
    out = np.full(n, np.nan)
    fr = S['iso'] >= 1600
    for g in np.unique(S['grp']):
        te = S['grp'] == g
        f = T4.fit_fus(Xj, np.zeros((n, 0)), one, S['iso'], S['y_a'], fr & ~te)
        out[te] = f.logit(Xj[te], one[te])
    return out


def ba(p, gi, mk):
    lv = (p >= CUTS[0]).astype(int) + (p >= CUTS[1]) + (p >= CUTS[2])
    rec = [(lv[mk & (gi == k)] == k).mean() for k in range(4) if (mk & (gi == k)).any()]
    return float(np.mean(rec))


def main():
    S, X, _ = M1.load()
    n = len(X)
    D = S['D']
    y, gi, grp, iso, sn = S['y_a'], S['ord'], S['grp'], S['iso'], S['sn']
    by = p1_rows()
    out = []
    say = lambda s='': (print(s, flush=True), out.append(s))
    say(
        f'rows {n}, bursts {len(np.unique(grp))}, graded sharp {int(y.sum())}; RAW frames per variant: '
        + ', '.join(f'{v} {len(by.get(v, {}))}' for v in ['J'] + VARS[:1])
    )
    # control: recomputed JPEG vs stored
    jc = corrected(D, by['J'])
    A = T4.abs_inputs(D)
    ok = np.isfinite(jc['fa_p']) & np.isfinite(A['fa_p'])
    say(
        f'control JPEG recompute vs stored (abs): fa_p corr vs stored {np.corrcoef(jc["fa_p"], A["fa_p"])[0, 1]:.2f} n {int(ok.sum())}; '
        f'tile75 max|diff| {np.nanmax(np.abs(jc["tile75"] - A["tile75"])):.2e}; nan fa_p stored {int((~np.isfinite(A["fa_p"])).sum())} recomputed {int((~np.isfinite(jc["fa_p"])).sum())}'
    )
    say(
        'NOTE: stored fa_p of the 854 set is not the current library p (r_p_sharp, which the recompute matches to 1e-6): RF_JC (current library, same code path as the RAW variants) is the like-for-like baseline'
    )
    Z = {}
    P = {}
    Z['M9'] = M1.lobo(S, X, M1.COLS['M9'])
    Z['R3'] = M1.lobo(S, X, M1.COLS['R3'])
    P['J5'] = S['j5']
    info = {}
    feats = {}
    for v in ['J'] + VARS:
        c = corrected(D, by[v]) if v in by else None
        if c is None:
            continue
        Xv = X.copy()
        Xv[:, 0], Xv[:, 1] = c['fa_p'], c['tile75']
        tag = 'JC' if v == 'J' else v
        Z['RF_' + tag] = M1.lobo(S, Xv, M1.COLS['M9'])
        Z['J2_' + tag] = M1_j2(S, c['fa_p'], c['tile75'])
        feats[tag] = c
        P['JR_' + tag] = DL.sigmoid(DL.j5_logit(c['fa_p'], c['tile75']))
        info[tag] = (np.isfinite(c['tile75']).sum(), np.isfinite(c['fa_p']).sum(), np.nanmedian(c['sn']))
        if v in RN_VARS:
            S2 = dict(S, sn=np.where(np.isfinite(c['sn']), c['sn'], np.nanmedian(c['sn'])))
            Z['RN_' + tag] = M1.lobo(S2, Xv, M1.COLS['M9'])
    for k, v in Z.items():
        P[k] = DL.sigmoid(v)
    names = list(P)
    say(
        'RAW-variant inputs: rows with fa_tile75 / fa_p / median RAW noise sigma (JPEG fa_sn median '
        + f'{np.median(sn):.2f}, stored tile75 finite {int(np.isfinite(A["tile75"]).sum())}): '
        + '; '.join(f'{k} {a}/{b}/{c:.1f}' for k, (a, b, c) in info.items())
    )
    say(
        '\nFeature summary per variant (Diffraction-corrected): median fa_p, median fa_tile75, rows without fa_tile75 (noedge), Spearman vs JPEG recompute of fa_p / fa_tile75'
    )
    rk = lambda a: np.argsort(np.argsort(a))
    for tag, c in feats.items():
        ok = np.isfinite(c['fa_p']) & np.isfinite(feats['JC']['fa_p'])
        ok2 = np.isfinite(c['tile75']) & np.isfinite(feats['JC']['tile75'])
        say(
            f'  {tag:3s} fa_p med {np.nanmedian(c["fa_p"]):.3f} tile75 med {np.nanmedian(c["tile75"]):.3f} no-tile {int((~np.isfinite(c["tile75"])).sum())} '
            f'rho fa_p {np.corrcoef(rk(c["fa_p"][ok]), rk(feats["JC"]["fa_p"][ok]))[0, 1]:.3f} rho tile75 {np.corrcoef(rk(c["tile75"][ok2]), rk(feats["JC"]["tile75"][ok2]))[0, 1]:.3f}'
        )
    t1, t2 = np.percentile(sn, [100 / 3, 200 / 3])
    bands = [
        ('all', np.ones(n, bool)),
        (f'JPEG-noise tertile 1 (fa_sn < {t1:.2f})', sn < t1),
        (f'tertile 2 ({t1:.2f}-{t2:.2f})', (sn >= t1) & (sn < t2)),
        (f'tertile 3 (fa_sn >= {t2:.2f})', sn >= t2),
        ('fa_sn < 2.3 (J5 band of the runtime: Noise Gate off)', sn < 2.3),
    ] + [(f'ISO band {b}', f(iso)) for b, f in L.BANDS]
    RS = L.resamples(grp, NB)
    Pr = C.Pairs(gi, grp)
    sc = {
        k: (Z[k] if k in Z else np.log(np.clip(P[k], 1e-9, 1 - 1e-9) / (1 - np.clip(P[k], 1e-9, 1 - 1e-9))))
        for k in names
    }
    lvM = (P['M9'] >= CUTS[2]).astype(int) + (P['M9'] >= CUTS[1]) + (P['M9'] >= CUTS[0])
    res = {}
    for bn, mk in bands:
        say(
            f'\n## {bn}: n {int(mk.sum())}, bursts {len(np.unique(grp[mk]))}, graded sharp {int(y[mk].sum())} ({y[mk].mean():.2f})'
        )
        if y[mk].sum() in (0, mk.sum()):
            say('  one class only')
            continue
        a0 = {k: L.auc(sc[k][mk], y[mk]) for k in names}
        A_ = {k: [] for k in names}
        for idx in RS:
            m = mk[idx]
            yy = y[idx][m]
            if m.sum() < 5 or yy.sum() in (0, len(yy)):
                continue
            for k in names:
                A_[k].append(L.auc(sc[k][idx][m], yy))
        ua = {k: np.array(A_[k]) for k in names}
        obs, cis, diffs, npairs = C.pair_stats(
            Pr,
            sc,
            mk,
            RS,
            names,
            [(k, 'M9') for k in names if k != 'M9'] + [(k, 'RF_JC') for k in names if k != 'RF_JC'],
        )
        say(f'  within-burst pairs {npairs}')
        for k in names:
            lo, hi = L.pct(ua[k])
            dl = L.pct(ua[k] - ua['M9']) if k != 'M9' else (0, 0)
            lvk = (P[k] >= CUTS[0]).astype(int) + (P[k] >= CUTS[1]) + (P[k] >= CUTS[2])
            agree = float((lvk[mk] == lvM[mk]).mean())
            pd = diffs.get((k, 'M9'), (0, 0, 0))
            dj = L.pct(ua[k] - ua['RF_JC']) if k != 'RF_JC' else (0, 0)
            pj = diffs.get((k, 'RF_JC'), (0, 0, 0))
            say(
                f'  {k:8s} AUC {a0[k]:.3f} [{lo:.3f}, {hi:.3f}] vsM9 {a0[k] - a0["M9"]:+.3f} [{dl[0]:+.3f}, {dl[1]:+.3f}] BA {ba(P[k], gi, mk):.3f} lvl-agree-M9 {agree:.2f} pairacc {obs[k]:.3f} [{cis[k][0]:.3f}, {cis[k][1]:.3f}] vsM9 {pd[0]:+.3f} [{pd[1]:+.3f}, {pd[2]:+.3f}] | vsJC AUC {a0[k] - a0["RF_JC"]:+.3f} [{dj[0]:+.3f}, {dj[1]:+.3f}] pair {pj[0]:+.3f} [{pj[1]:+.3f}, {pj[2]:+.3f}]'
            )
    open(os.path.join(OUT, 'p2_models.txt'), 'w').write('\n'.join(out) + '\n')
    np.savez(os.path.join(OUT, 'p2_scores.npz'), **{k: sc[k] for k in names})


if __name__ == '__main__':
    main()
