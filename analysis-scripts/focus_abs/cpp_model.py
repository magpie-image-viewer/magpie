#!/usr/bin/env python3
"""Choose and check the focus model for the cpp box backend (libsharp features), out of fold.

    python3 analysis-scripts/focus_abs/cpp_model.py [--box FEAT.csv] [--det DET.csv] [--out OOF.csv]

Ground truth: the user's own ratings only (focus_acc/ratings_mapped.csv: field/_viewer/ratings_user.csv
with the rate_fa4 copy paths mapped back to the originals). Last row per path wins, an empty rating is a
cleared one. Pass = 'sharp'; every other rating (slight, soft, motion, wrongpart, nobird) is a fail, as in
the library's README (sharplib), so the figures are comparable with it. The rated frames are joined
to the test selection (testsel_map.csv: link -> original path; 249 frames in 53 bursts).

Inputs besides the ratings (features, never labels):
  --frames  the library's evaluation manifest (tools/make_manifest.py in sharplib): testsel link,
            burst, ISO, AF box and the python/numpy fa_* box features of each single-box frame;
  --box     library features of the same frames (sharp_cli output, or cpp_box_measure's CSV from
            analysis-scripts/viewer/cpp_equiv.py; one row per path);
  --det     detector features of the same frames (fa_s_*, exact mode: testsel_work/det_ncnn32.csv).

Models (every fitted weight is refitted without the held-out burst: leave-one-burst-out, LOBO):
  box only
    fa2           the viewer's box band on the python features (focus_abs.classify without subject
                  features; coefficients fixed, fitted on the anchor rounds, not on these labels)
    fa2 refit     the same specification (tile75, hf, log2 ISO) refitted per fold, same band rules
    legacy lib    fa2's coefficients on the library's version-1 features (sharp_model_legacy)
    contrast      the library's default model (es_c50, es_n50, ob_q25; ob_missing = b_ob x median
                  ob_q25), refitted per fold, with the library's band rules (noedge, wrongpart)
    contrast (shipped)  the library's shipped coefficients: fitted on these labels, in sample
  detector on (focus_abs.classify's fa4 structure: p_bird from the box p, the subject's interior blur and
  its boundary edge fit decides when the subject has >= 50 boundary points; a crisp box with p_bird < 0.5
  is wrongpart; no subject near the box caps a passing box at unsure). p_bird (focus_abs.P_COEF, all
  eight submodels) is refitted per fold on the training frames with a boundary; the box stage is:
    fa4           fa2 box p and band (python features)
    fa4 + legacy lib   legacy-lib box p and band
    fa4 + contrast     contrast box p (per-fold refit) and contrast band
    fa4 + legacy p, contrast band  p_bird from the legacy-lib p, box band from the contrast model
  and, for reference, fa4b as shipped (in sample: fa4b was fitted on these labels).

Reported: accuracy [95 % cluster-bootstrap CI over bursts], AUC of the final p, balanced accuracy,
ISO >= 6400 accuracy, and the paired accuracy difference against a reference model with its CI.
numpy and pandas only (no scipy, no sklearn).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
from field import cppmodel, focus_abs  # noqa: E402

SSD = PATHS.DATA
W = f'{SSD}/sharplib_work'
PASS = ('sharp', 'likely')
LAM_BOX = 1e-2  # the library's fit (tools/hiso/fit_model.py): ridge on standardised features
LAM_BIRD = 1.0  # refit.py's fa4 combiner
rng = np.random.default_rng(20260926)


# ---------------------------------------------------------------- fitting (numpy)
def fit(X, y, lam, it=60):
    """ridge logistic regression by Newton steps on standardised X; -> (b0, b) in raw units"""
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.c_[np.ones(len(X)), (X - mu) / sd]
    w = np.zeros(Z.shape[1])
    R = lam * np.diag(np.r_[0, np.ones(Z.shape[1] - 1)])
    for _ in range(it):
        p = 1 / (1 + np.exp(-Z @ w))
        g = Z.T @ (p - y) + R @ w
        H = (Z * (p * (1 - p))[:, None]).T @ Z + R + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-10:
            break
    b = w[1:] / sd
    return w[0] - (b * mu).sum(), b


def auc(p, y):
    ok = np.isfinite(p)
    p, y = p[ok], y[ok]
    r = pd.Series(p).rank().to_numpy()
    n1, n0 = y.sum(), (1 - y).sum()
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else float('nan')


def boot(stat, groups, n=2000):
    ug = np.unique(groups)
    by = {g: np.nonzero(groups == g)[0] for g in ug}
    v = [stat(np.concatenate([by[g] for g in rng.choice(ug, len(ug))])) for _ in range(n)]
    return float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))


def logit(p):
    p = np.asarray(p, float)
    return np.clip(np.log(np.clip(p, 1e-9, 1) / np.clip(1 - p, 1e-9, 1)), -6, 6)


# ---------------------------------------------------------------- box stages
def fa2_stage(d, b=None):
    """fa2 box p and band from fa_* columns (b: (B0, B_TILE, B_HF, B_ISO), default the shipped ones)"""
    b = b or (focus_abs.B0, focus_abs.B_TILE, focus_abs.B_HF, focus_abs.B_ISO)
    t, n, h, iso = d.t75.to_numpy(float), d.tiles.to_numpy(float), d.hf.to_numpy(float), d.iso.to_numpy(float)
    ob, obn = d.ob.to_numpy(float), d.obn.to_numpy(float)
    ok = np.isfinite(t) & np.isfinite(h) & (iso > 0)
    z = b[0] + b[1] * np.nan_to_num(t) + b[2] * np.nan_to_num(h) + b[3] * np.log2(np.where(iso > 0, iso, 1600) / 1600)
    p = np.where(ok, 1 / (1 + np.exp(-z)), np.nan)
    band = []
    for pi, ni, hi, oi, on in zip(p, n, h, ob, obn):
        if ni == 0 and np.isfinite(hi):
            band.append('noedge')
            continue
        bb = focus_abs.band(pi)
        if bb in PASS and on >= d.attrs['ob_min_n'] and oi >= focus_abs.OB_SOFT:
            bb = 'wrongpart'
        band.append(bb)
    return p, np.array(band, object)


def fa2_refit(d, y, tr):
    X = np.c_[d.t75, d.hf, np.log2(d.iso / 1600)].astype(float)
    m = tr & np.isfinite(X).all(1)
    b0, b = fit(X[m], y[m], LAM_BOX)
    return fa2_stage(d, (b0, *b))


def contrast_coef(d, y, tr):
    """the library's default specification fitted on rows tr -> cppmodel coefficient dict"""
    X = d[['es_c50', 'es_n50', 'ob_q25']].to_numpy(float)
    m = tr & np.isfinite(X).all(1)
    b0, b = fit(X[m], y[m], LAM_BOX)
    return dict(
        cppmodel.DEFAULT, b0=b0, b_es=b[0], b_es2=b[1], b_ob=b[2], ob_missing=b[2] * float(np.nanmedian(d.ob_q25[tr]))
    )


def contrast_stage(d, coef=None):
    pb = [cppmodel.classify(r, coef) for r in d[list(cppmodel.KEYS)].to_dict('records')]
    return np.array([p for p, _ in pb], float), np.array([b for _, b in pb], object)


# ---------------------------------------------------------------- detector stage (fa4 structure)
def fit_sets(lp, ob, bf, bb, y, tr):
    out = {}
    for edge, e in (('bf', bf), ('bb', bb)):
        for hb in (1, 0):
            for ho in (1, 0):
                cols = [x for x, k in ((lp, hb), (ob, ho)) if k] + [e]
                X = np.c_[tuple(cols)]
                m = tr & np.isfinite(X).all(1)
                b0, w = fit(X[m], y[m], LAM_BIRD)
                w = list(w)
                out[(edge, hb, ho)] = (b0, w.pop(0) if hb else 0.0, w.pop(0) if ho else 0.0, w.pop(0))
    return out


def p_sets(P, lp, ob, bf, bb):
    out = np.full(len(lp), np.nan)
    for i in range(len(lp)):
        edge, e = ('bf', bf[i]) if np.isfinite(bf[i]) else ('bb', bb[i])
        if not np.isfinite(e):
            continue
        hb, ho = int(np.isfinite(lp[i])), int(np.isfinite(ob[i]))
        b0, wb, wo, we = P[(edge, hb, ho)]
        out[i] = 1 / (1 + np.exp(-(b0 + (wb * lp[i] if hb else 0) + (wo * ob[i] if ho else 0) + we * e)))
    return out


def det_bands(d, p_box, band_box, pbird):
    """focus_abs.classify's subject rules on a box stage and p_bird -> (final p, final band)"""
    has = (d.fa_s_bbn >= focus_abs.OB_MIN_N).to_numpy()
    nodet = (d.fa_s_conf == 0).to_numpy()
    P, Bd = p_box.copy(), band_box.copy()
    for i in range(len(d)):
        if has[i] and np.isfinite(pbird[i]):
            P[i] = pbird[i]
            Bd[i] = (
                focus_abs.band(pbird[i])
                if pbird[i] >= 0.5
                else ('wrongpart' if band_box[i] in PASS else focus_abs.band(pbird[i]))
            )
        elif nodet[i] and band_box[i] in PASS:
            Bd[i] = 'unsure'
    return P, Bd


# ---------------------------------------------------------------- data
def load(a):
    rt = pd.read_csv(a.ratings, dtype={'rating': str}).fillna({'rating': ''})
    rt = rt.groupby('path').tail(1)
    rt = rt[rt.rating != ''][['path', 'rating']].rename(columns={'path': 'orig'})
    mp = pd.read_csv(a.map)[['link', 'path']].rename(columns={'link': 'path', 'path': 'orig'})
    f = pd.read_csv(a.frames).drop(columns=['rating'])
    b = pd.read_csv(a.box)
    if 'rc' in b:
        b = b[b.rc == 0]
    det = pd.read_csv(a.det)
    det = det[det.error.isna() | (det.error == '')] if 'error' in det else det
    d = f.merge(mp, on='path', how='left').merge(rt, on='orig', how='left')
    d = d.merge(b[['path'] + [c for c in b.columns if c in cppmodel.LIB_COLS]], on='path', how='left')
    d = d.drop(columns=[c for c in focus_abs.SUBJECT_KEYS if c in d]).merge(
        det[['dir', 'file'] + [k for k in focus_abs.SUBJECT_KEYS if k in det]], on=['dir', 'file'], how='left'
    )
    for k in focus_abs.SUBJECT_KEYS:
        d[k] = pd.to_numeric(d.get(k), errors='coerce')
    d['grp'] = d.dir.astype(str) + '/' + d.burst.astype(str)
    return d


def views(d):
    """the fa2 input columns from the python features and from the library's legacy mapping"""
    py = pd.DataFrame(dict(t75=d.fa_tile75, tiles=d.fa_tiles, hf=d.fa_hf, iso=d.iso, ob=d.fa_ob, obn=d.fa_obn))
    py.attrs['ob_min_n'] = focus_abs.OB_MIN_N
    lg = pd.DataFrame(cppmodel.legacy_fa(d))
    lg['iso'] = d.iso.to_numpy()
    lg = lg.rename(columns=dict(fa_tile75='t75', fa_tiles='tiles', fa_hf='hf', fa_ob='ob', fa_obn='obn'))
    lg.attrs['ob_min_n'] = focus_abs.OB_MIN_N
    return py, lg


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--ratings', default=f'{SSD}/focus_acc/ratings_mapped.csv')
    ap.add_argument('--map', default=f'{SSD}/testsel/testsel_map.csv')
    ap.add_argument('--frames', default=f'{W}/frames.csv')
    ap.add_argument('--box', default=f'{W}/hiso/A/a2/g4f_avx512.csv')
    ap.add_argument('--det', default=f'{SSD}/testsel_work/det_ncnn32.csv')
    ap.add_argument('--boot', type=int, default=2000)
    ap.add_argument('--out', help='write the out-of-fold bands and p per rated frame here')
    a = ap.parse_args()
    d = load(a)
    r = d[d.rating.notna()].reset_index(drop=True)
    y = (r.rating == 'sharp').to_numpy(int)
    g = r.grp.to_numpy()
    hi = (r.iso >= 6400).to_numpy()
    print(
        f'{len(d)} frames in the manifest, {len(r)} rated by the user ({y.sum()} sharp) in {len(np.unique(g))} bursts; '
        f'ratings {r.rating.value_counts().to_dict()}'
    )
    print(f'library features: {a.box} ({int(r.es_c50.notna().sum())} rated frames with es_c50)')
    py, lg = views(r)
    folds = [np.nonzero(g == k)[0] for k in np.unique(g)]
    n = len(r)
    has = (r.fa_s_bbn >= focus_abs.OB_MIN_N).to_numpy()
    lpo = lambda p: np.where(np.isfinite(p), logit(p), np.nan)
    ob, bf, bb = (r[k].to_numpy(float) for k in ('fa_s_ob25', 'fa_s_bf25', 'fa_s_bb'))

    res = {}  # name -> (final p, final band)
    res['fa2'] = fa2_stage(py)
    res['legacy lib'] = fa2_stage(lg)
    res['contrast (shipped)'] = contrast_stage(r)
    # out of fold
    oof = {
        k: (np.full(n, np.nan), np.empty(n, object))
        for k in ('fa2 refit', 'contrast', 'fa4', 'fa4 + legacy lib', 'fa4 + contrast', 'fa4 + legacy p, contrast band')
    }

    def put(name, te, pb):
        oof[name][0][te], oof[name][1][te] = pb[0][te], pb[1][te]

    p_fa2, b_fa2 = res['fa2']
    p_lg, b_lg = res['legacy lib']
    for te in folds:
        tr = np.ones(n, bool)
        tr[te] = False
        put('fa2 refit', te, fa2_refit(py, y, tr))
        pc, bc = contrast_stage(r, contrast_coef(r, y, tr))
        put('contrast', te, (pc, bc))
        for name, (pbx, bbx, pin) in {
            'fa4': (p_fa2, b_fa2, p_fa2),
            'fa4 + legacy lib': (p_lg, b_lg, p_lg),
            'fa4 + contrast': (pc, bc, pc),
            'fa4 + legacy p, contrast band': (pc, bc, p_lg),
        }.items():
            lp = lpo(pin)
            P = p_sets(fit_sets(lp, ob, bf, bb, y, tr & has), lp, ob, bf, bb)
            put(name, te, det_bands(r, pbx, bbx, P))
    # in sample: fa4b as shipped
    pb4 = [
        focus_abs.classify(
            t,
            0 if not np.isfinite(k) else int(k),
            h,
            i,
            o,
            0 if not np.isfinite(on) else int(on),
            sbb,
            sbn,
            sc,
            so,
            sf,
            cf,
        )
        for t, k, h, i, o, on, sbb, sbn, sc, so, sf, cf in zip(
            r.fa_tile75,
            r.fa_tiles,
            r.fa_hf,
            r.iso,
            r.fa_ob,
            r.fa_obn,
            r.fa_s_bb,
            r.fa_s_bbn,
            r.fa_s_cov,
            r.fa_s_ob25,
            r.fa_s_bf25,
            r.fa_s_conf,
        )
    ]
    res['fa4b (shipped)'] = (np.array([p for p, _ in pb4], float), np.array([b for _, b in pb4], object))
    res.update(oof)
    # the cpp model as shipped (cppmodel.classify_row: contrast band, focus_abs.P_COEF on the legacy-lib box p);
    # in sample: the contrast coefficients and P_COEF were fitted on these labels
    rows = []
    leg = cppmodel.legacy_fa(r)
    for i, x in enumerate(r.to_dict('records')):
        row = {cppmodel.PREFIX + k: x.get(k) for k in cppmodel.KEYS}
        row.update({k: v[i] for k, v in leg.items()}, iso=x['iso'], **{k: x[k] for k in focus_abs.SUBJECT_KEYS})
        rows.append(row)
    pb = [cppmodel.classify_row(x) for x in rows]
    res['cpp with detector (shipped)'] = (np.array([p for p, _ in pb], float), np.array([b for _, b in pb], object))
    pb = [cppmodel.classify_row({k: v for k, v in x.items() if not k.startswith('fa_s_')}) for x in rows]
    res['cpp box only (shipped)'] = (np.array([p for p, _ in pb], float), np.array([b for _, b in pb], object))

    def line(name, ref=None):
        p, band = res[name]
        pred = np.isin(band, PASS).astype(int)
        acc = (pred == y).mean()
        ci = boot(lambda i: (pred[i] == y[i]).mean(), g, a.boot)
        tp, tn = ((pred == 1) & (y == 1)).sum() / y.sum(), ((pred == 0) & (y == 0)).sum() / (1 - y).sum()
        acch = (pred[hi] == y[hi]).mean()
        s = (
            f'{name:32s} {acc:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]  AUC {auc(p, y):.3f}  bal {0.5 * (tp + tn):.3f}  '
            f'ISO>=6400 {acch:.3f}  pass {pred.mean():.3f}'
        )
        if ref:
            pr = np.isin(res[ref][1], PASS).astype(int)
            dd = acc - (pr == y).mean()
            dci = boot(lambda i: (pred[i] == y[i]).mean() - (pr[i] == y[i]).mean(), g, a.boot)
            s += f'  vs {ref}: {dd:+.3f} [{dci[0]:+.3f}, {dci[1]:+.3f}]'
        print(s)

    print(f'\nall-fail classifier: {1 - y.mean():.3f}; ISO >= 6400: {hi.sum()} rated, all-fail {1 - y[hi].mean():.3f}')
    print(
        f'{int(has.sum())} rated frames have a subject boundary (>= {focus_abs.OB_MIN_N} points), '
        f'{int((r.fa_s_conf == 0).sum())} no subject near the box'
    )
    print('\n== box only (pass = sharp/likely against rating sharp)')
    for name, ref in (
        ('fa2', None),
        ('fa2 refit', None),
        ('legacy lib', 'fa2'),
        ('contrast', 'fa2 refit'),
        ('contrast (shipped)', None),
        ('cpp box only (shipped)', 'contrast (shipped)'),
    ):
        line(name, ref)
    print('\n== with the detector (fa4 structure, p_bird refitted per fold)')
    for name, ref in (
        ('fa4b (shipped)', None),
        ('fa4', None),
        ('fa4 + legacy lib', 'fa4'),
        ('fa4 + contrast', 'fa4'),
        ('fa4 + legacy p, contrast band', 'fa4'),
        ('cpp with detector (shipped)', 'fa4b (shipped)'),
    ):
        line(name, ref)
    ns = (r.rating != 'nobird').to_numpy()
    print(
        f'\nwithout the {int((~ns).sum())} nobird ratings (refit.py part 3 leaves them out), LOBO accuracy: '
        + ', '.join(
            f'{k} {(np.isin(res[k][1][ns], PASS).astype(int) == y[ns]).mean():.3f}'
            for k in (
                'fa2 refit',
                'contrast',
                'fa4',
                'fa4 + legacy lib',
                'fa4 + contrast',
                'fa4 + legacy p, contrast band',
            )
        )
    )
    # full-data fits for the shipped cpp model
    full = np.ones(n, bool)
    cf = contrast_coef(r, y, full)
    print('\ncontrast refit on all rated frames (compare cppmodel.DEFAULT, the library\'s model_default):')
    print('  ' + ', '.join(f'{k} {cf[k]:.5f}' for k in ('b0', 'b_es', 'b_es2', 'b_ob', 'ob_missing')))
    for name, pin in (('legacy lib', p_lg), ('contrast', contrast_stage(r)[0])):
        lp = lpo(pin)
        C = fit_sets(lp, ob, bf, bb, y, has)
        print(f'p_bird refit on all {int(has.sum())} frames with a boundary, box p from {name}:')
        for k, c in C.items():
            print(f"    {k!r}: ({', '.join(f'{x:.4f}' for x in c)}),")
    if a.out:
        o = r[['path', 'orig', 'grp', 'iso', 'rating']].copy()
        for k, (p, b) in res.items():
            o[f'p [{k}]'], o[f'band [{k}]'] = p, b
        o.to_csv(a.out, index=False)
        print(f'\nwrote {a.out}')


if __name__ == '__main__':
    main()
