#!/usr/bin/env python3
"""Check and refit field/focus_abs.py against the user's own frame ratings.

    python3 analysis-scripts/focus_abs/refit.py [--ratings field/_viewer/ratings_user.csv]

Inputs:
  * the anchor rounds 1 and 2 (park1-work/anchor/focus_abs_rated.csv, written by
    fit_focus_abs.py): blind ratings, the data the current coefficients came from;
  * the ratings the user gives in the viewer (af_viewer.py appends them with a snapshot of the frame's
    focus_abs features). Last row per file wins, an empty rating is a cleared one. Two scales:
    v1 (rows without a `scale` value, keys 1-6: sharp / slight = slightly soft / soft / motion /
    nobird / wrongpart) and v2 (scale = v2): an optional grade by blur size at 100 % (sharp / slight
    / soft / verysoft, keys 1-4) combined with any set of the situation tags motion / wrongpart /
    nosubject (keys 5-7), in the columns grade and tags; v2 rows written before combined ratings
    only have the single `rating` label, which field/blurscale.row_rating turns into a grade or a
    tag. v1 'nobird' is read as 'nosubject'.
    The focus question (is the intended subject in the AF box sharp?) takes the rating's class: a
    tag decides it (nosubject, then wrongpart, then motion), else the grade. Only 'sharp' with no
    tag is a pass in both scales; slight, soft, verysoft, motion and wrongpart are not sharp;
    nosubject is left out, as before. The crosstabs show v1 grades as 'soft(v1)' etc., so v1 soft
    and v2 soft stay apart.

Sharp-detail samples: every current rating with a grade, whatever its tags, as a table for the C++
sharpness library (a wrong-part frame is still a graded sample of the part that is in focus). The
summary is printed after part 1; --samples FILE writes the table (columns in SAMPLE_COLS, see
docs/viewer/FOCUS-MODEL.md#sharp-detail-samples).

Part 1 tests the CURRENT coefficients on the viewer ratings, which the model has
not seen: AUC (sharp vs slight / soft / very soft / motion / wrong part), rating mix per band, split
by whether the bands were visible while rating (shown = 1 may be anchored on the
band) and by ISO, and the frames where band and rating disagree most.
Part 2 refits the same three-feature logistic on anchor + viewer ratings (a viewer
rating replaces an anchor rating of the same file), with out-of-fold AUC and band
purity, and prints the coefficient line for focus_abs.py. It does not edit
focus_abs.py: paste the line, bump MODEL_V, restart the viewer (it rescores the
cached features on load).

Part 3 checks the bird model (fa4: focus_abs.classify with p_bird from the box
p_sharp, the bird's interior blur fa_s_ob25 and the erf edge fit across its outline
fa_s_bf25, field/subject.py) on the viewer ratings next to the always-not-sharp
base rate, the box-only band and the old fa3 threshold rule: accuracy, AUC, passes
per rating class, false flags among the frames rated sharp, the user's reference
frames (the 23 first wrong-part frames, the 4 missed-sharp frames, R52_6682, burst
32; park1 only), all in-sample and leave-one-burst-out (every threshold and weight
fitted without the held-out burst; bursts from the frame cache, keyed by full path).
It prints the refitted P_COEF table for focus_abs.py. Frames are always keyed
by full path: other shoots reuse park1's file names. The subject features come
from --subject (park1_subject.csv of subject_park1.py, with fa_s_bf25 from fa4 on);
rated frames missing there are computed from the raws when this runs under a
Python with the detector (onnxruntime + model), e.g.

    $MAGPIE_DATA/_venv_det/bin/python \
        analysis-scripts/focus_abs/refit.py --subject-save rated_subject.csv

Caveat: viewer ratings are not a random sample. Frames picked because the band
looked wrong improve the fit where it fails, but skew the band purity figures.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
from field import blurscale, focus_abs  # noqa: E402

ANCHOR = f'{PATHS.RAWS}/park1-work/anchor/focus_abs_rated.csv'
RAW = f'{PATHS.RAWS}/shoots/park1'
NEG = ('slight', 'soft', 'verysoft', 'motion', 'wrongpart')  # wrongpart: crisp grass/leaf, soft subject = not sharp
GRADES_V = ('sharp', 'slight', 'soft', 'verysoft')  # the blur grades whose meaning changed from v1 to v2


def fit(X, y, lam=1e-2, it=100):
    """ridge-penalised logistic regression by Newton steps (no scipy); w[0] = intercept"""
    X = np.c_[np.ones(len(X)), X]
    w = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (p - y) + lam * np.r_[0, w[1:]]
        H = (X * (p * (1 - p))[:, None]).T @ X + lam * np.diag(np.r_[0, np.ones(len(w) - 1)])
        w -= np.linalg.solve(H, g)
    return w


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    pos, neg = pos[np.isfinite(pos)], neg[np.isfinite(neg)]
    if not len(pos) or not len(neg):
        return float('nan')
    r = pd.Series(np.r_[pos, neg]).rank().values
    return float((r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def fill_from_cache(v, cache):
    """rating rows without the focus_abs snapshot (fa_hf empty) take the features from the frame cache"""
    import json

    miss = v.fa_hf.isna()
    if not miss.any() or not cache or not os.path.exists(cache):
        return v
    want = set(v.path[miss])
    got = {}
    for k, r in json.load(open(cache)).items():
        path = k.split(':', 1)[1].rsplit(':', 2)[0]
        if path in want and 'error' not in r and r.get('af_mode') == 'single':
            got[path] = r
    n = 0
    for i in v.index[miss]:
        r = got.get(v.at[i, 'path'])
        if r is None:
            continue
        for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'fa_obn', 'iso'):
            v.at[i, c] = np.nan if r.get(c) is None else float(r[c])
        n += 1
    print(f'{int(miss.sum())} rated frames had no feature snapshot in the ratings CSV; {n} filled from {cache}')
    return v


def focus_class(label, scale, grade, tags):
    """the rating's answer to the focus question: v1 its label ('nobird' = 'nosubject'); v2 a tag when there is one
    (nosubject, then wrongpart, then motion), else the grade"""
    if scale == 'v1':
        return 'nosubject' if label == 'nobird' else label
    for t in ('nosubject', 'wrongpart', 'motion'):
        if t in tags:
            return t
    return grade or label


def load_viewer(path, cache=None):
    txt = {c: str for c in ('rating', 'scale', 'grade', 'tags', 'bs_limits', 'bs_ref', 'af_boxes')}
    v = pd.read_csv(path, dtype=txt)
    for c in txt:
        v[c] = v[c].fillna('') if c in v else ''
    v = v.groupby('path').tail(1)
    v = v[v.rating != ''].copy()
    # rating scale: rows written before v2 have no scale value (v1); v2 rows carry grade + tags (combined ratings)
    # or, before those, only the single label (blurscale.row_rating derives grade and tags from it)
    v['scale'] = v['scale'].replace('', 'v1')
    gtf = [
        blurscale.row_rating(dict(rating=r, scale=sc, grade=g, tags=t, focus_x=fx, focus_y=fy))
        for r, sc, g, t, fx, fy in zip(
            v.rating,
            v.scale,
            v.grade,
            v.tags,
            v.get('focus_x', pd.Series('', index=v.index)),
            v.get('focus_y', pd.Series('', index=v.index)),
        )
    ]
    v['label'] = v.rating
    v['grade'] = [g if sc == 'v2' else (r if r in GRADES_V else '') for (g, _, _), r, sc in zip(gtf, v.rating, v.scale)]
    v['tags'] = [';'.join(t) for _, t, _ in gtf]
    v['focus_x'] = [f[0] if f else np.nan for _, _, f in gtf]
    v['focus_y'] = [f[1] if f else np.nan for _, _, f in gtf]
    v['rating'] = [focus_class(r, sc, g, t) for r, sc, (g, t, _) in zip(v.rating, v.scale, gtf)]
    v['rating_lab'] = [f'{r}(v1)' if sc == 'v1' and r in GRADES_V else r for r, sc in zip(v.rating, v.scale)]
    for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'fa_obn', 'iso', 'shown'):
        v[c] = pd.to_numeric(v[c], errors='coerce') if c in v else np.nan
    v = fill_from_cache(v, cache)
    pb = [
        focus_abs.classify(t, 0 if not np.isfinite(n) else int(n), h, i, ob, 0 if not np.isfinite(obn) else int(obn))
        for t, n, h, i, ob, obn in zip(v.fa_tile75, v.fa_tiles, v.fa_hf, v.iso, v.fa_ob, v.fa_obn)
    ]
    v['p_now'], v['band_now'] = [p for p, _ in pb], [b for _, b in pb]
    v['src'] = 'viewer'
    return v


# sharp-detail samples (--samples): one row per current rating with a grade, for the C++ sharpness library
SAMPLE_COLS = [
    'path',
    'dir',
    'file',
    'scale',
    'grade',
    'tags',
    'region',
    'focus_x',
    'focus_y',
    'af_boxes',
    'box_kind',
    'iso',
    'shown',
    'band',
    'fa_p',
    'bs_limits',
    'bs_sharp_eff',
    'bs_airy_px',
    'bs_pitch_um',
    'bs_fl',
    'bs_fnum',
    't',
]


def detail_samples(v):
    """every rating with a grade, with where the graded detail is: region 'point' (the user's focus point, image
    pixels like af_boxes), 'afbox' (no wrongpart / nosubject tag: the grade describes the subject in the AF box; with
    the motion tag it is the size of the motion blur there) or 'unmarked' (wrongpart / nosubject without a point: the
    graded part is somewhere in the frame)"""
    d = v[v.grade != ''].copy()
    tagset = d.tags.str.split(';')
    away = tagset.apply(lambda t: 'wrongpart' in t or 'nosubject' in t)
    d['region'] = np.where(d.focus_x.notna(), 'point', np.where(away, 'unmarked', 'afbox'))
    for c in SAMPLE_COLS:
        if c not in d:
            d[c] = np.nan
    return d[SAMPLE_COLS].reset_index(drop=True)


def print_samples(sm, out=None):
    print(f'\n=== Sharp-detail samples: {len(sm)} ratings with a grade (any tag) ===')
    if len(sm):
        print(pd.crosstab([sm.scale, sm.grade], sm.region).to_string())
        print('tags:', sm.tags.replace('', '(no tag)').value_counts().to_dict())
    if out:
        sm.to_csv(out, index=False)
        print(f'written to {out}')


SUBJECT_DIR = f'{PATHS.RAWS}/park1-work/focus_abs'
# subject features of park1 (subject_park1.py): the f7 backfill has the fa4 edge fit fa_s_bf25; the older
# park1_subject.csv predates fa4, so part 3 cannot use it (it would recompute every frame, which needs the detector)
SUBJECT_CSV = next(
    (p for p in (f'{SUBJECT_DIR}/park1_subject_f7.csv', f'{SUBJECT_DIR}/park1_subject.csv') if os.path.exists(p)),
    f'{SUBJECT_DIR}/park1_subject.csv',
)
PASS = ('sharp', 'likely')
# the user's reference frames (park1/100EOSR5; other shoots reuse these file names): first wrong-part set,
# missed sharp, burst 32 (all rated wrong part)
REF = dict(
    wrong23=[6496, 6497] + list(range(6544, 6552)) + list(range(6572, 6580)) + [6580, 6581, 6583, 6584, 6585],
    missed_sharp=[6490, 6559, 6582, 6605],
    r6682=[6682],
    burst32=list(range(7040, 7054)),
)
REF_DIR = RAW + '/100EOSR5'
BAND_RANK = dict(sharp=5, likely=4, unsure=3, soft=2, noedge=1, wrongpart=0, nodata=-1)
S3 = (1.7, 1.5, 0.9)  # fa3 subject rule (S_SOFT, S_SHARP, S_COV), for the comparison
LAM = 1.0  # ridge penalty of the fa4 combiner (standardised features)
MIN_FIT = 8  # fewest training frames (with both classes) for one P_COEF submodel


def compute_subject(paths):
    """subject features of rated frames straight from the raws (needs the detector); rows keyed by path"""
    from core import af_bird
    from field import frame, meta, subject, tjdec

    if not subject.available():
        return pd.DataFrame()
    if frame._ET is None:
        frame._ET = meta.ExifTool()
    rows = []
    for i, path in enumerate(paths, 1):
        try:
            head, jpg = af_bird.read_cr3(path)
            e = frame._ET.meta(os.path.basename(path), head)
            W, H, _ = tjdec.header(jpg)
            boxes = meta.af_boxes(e, W, H)
            if len(boxes) != 1:
                continue
            d = frame.subject_features(jpg, boxes[0], frame._prev_box(path, e, False), W, H)
            rows.append(dict(path=path, dir=os.path.basename(os.path.dirname(path)), file=os.path.basename(path), **d))
        except Exception as ex:
            print(f'  {path}: {type(ex).__name__}: {ex}')
        if i % 25 == 0:
            print(f'  subject features: {i}/{len(paths)}', flush=True)
    return pd.DataFrame(rows)


def burst_keys(v, cache):
    """leave-one-burst-out groups keyed by full path: the burst of field.burst.group on the frame cache
    (the viewer's bursts; the ratings CSV lacks it for rows without a snapshot), else the CSV's burst,
    else the file itself; prefixed with the frame's folder so shoots that reuse names never merge"""
    import json
    from field import burst as B

    got = {}
    if cache and os.path.exists(cache):
        rows = []
        for k, r in json.load(open(cache)).items():
            if 'error' not in r and r.get('time'):
                rows.append(
                    dict(
                        path=k.split(':', 1)[1].rsplit(':', 2)[0],
                        dir=r.get('dir'),
                        file=r.get('file'),
                        time=r.get('time'),
                        setting=r.get('setting'),
                    )
                )
        if rows:
            g = B.group(pd.DataFrame(rows))
            got = dict(zip(g.path, g.burst))
    out = []
    for p, b in zip(v.path, v.get('burst', pd.Series(np.nan, index=v.index))):
        k = got.get(p, b)
        out.append(os.path.dirname(p) + '/' + (str(int(k)) if pd.notna(k) and str(k) != '' else os.path.basename(p)))
    return pd.Series(out, index=v.index)


def fa3_bands(v, s_soft, s_sharp, s_cov):
    """bands of the fa3 subject rule on top of the box-only band (band_now)"""
    out = []
    for b, sbb, sbn, sc in zip(v.band_now, v.fa_s_bb, v.fa_s_bbn, v.fa_s_cov):
        if np.isfinite(sbn) and sbn >= focus_abs.OB_MIN_N and np.isfinite(sbb):
            if b in PASS and sbb >= s_soft and not sc >= s_cov:
                b = 'wrongpart'
            elif b not in PASS + ('nodata',) and sbb <= s_sharp:
                b = 'likely'
        out.append(b)
    return pd.Series(out, index=v.index)


def fa4_bands(v):
    """(p, band) of the current focus_abs.classify with the subject features"""
    i0 = lambda x: 0 if not np.isfinite(x) else int(x)
    pb = [
        focus_abs.classify(t, i0(n), h, i, ob, i0(obn), sbb, sbn, sc, so, sf, cf)
        for t, n, h, i, ob, obn, sbb, sbn, sc, so, sf, cf in zip(
            v.fa_tile75,
            v.fa_tiles,
            v.fa_hf,
            v.iso,
            v.fa_ob,
            v.fa_obn,
            v.fa_s_bb,
            v.fa_s_bbn,
            v.fa_s_cov,
            v.fa_s_ob25,
            v.fa_s_bf25,
            v.fa_s_conf,
        )
    ]
    return pd.Series([p for p, _ in pb], index=v.index), pd.Series([b for _, b in pb], index=v.index)


def logit_box(p):
    p = np.asarray(p, float)
    return np.clip(np.log(np.clip(p, 1e-9, 1) / np.clip(1 - p, 1e-9, 1)), -6, 6)


def fit_raw(X, y, lam=LAM, med=None):
    """ridge logistic on standardised columns, NaN filled with the column median: (b0, b raw scale, medians)"""
    med = np.nanmedian(X, 0) if med is None else med
    X = np.where(np.isnan(X), med, X)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    w = fit((X - mu) / sd, y, lam)
    b = w[1:] / sd
    return w[0] - (b * mu).sum(), b, med


def fit_sets(lp, ob, bf, bb, y, tr):
    """p_bird coefficient sets as focus_abs.P_COEF: {(edge, has box p, has interior blur): (b0, b_box, b_ob, b_edge)}.
    edge 'bf' is the boundary edge fit fa_s_bf25, 'bb' the fallback fa_s_bb. Each submodel drops the inputs it
    lacks and is fitted on the training frames (tr) that have all of its inputs (complete cases, no fill)"""
    out = {}
    for edge, e in (('bf', bf), ('bb', bb)):
        for hb in (1, 0):
            for ho in (1, 0):
                cols = [x for x, k in ((lp, hb), (ob, ho)) if k] + [e]
                X = np.c_[tuple(cols)]
                m = tr & np.isfinite(X).all(1)
                if m.sum() < MIN_FIT or y[m].all() or not y[m].any():
                    out[(edge, hb, ho)] = None  # too few frames, or one class only: no fit (was a singular matrix)
                    continue
                b0, w, _ = fit_raw(X[m], y[m])
                w = list(w)
                out[(edge, hb, ho)] = (b0, w.pop(0) if hb else 0.0, w.pop(0) if ho else 0.0, w.pop(0))
    return out


def p_sets(P, lp, ob, bf, bb):
    """p_bird from fit_sets coefficients, as focus_abs.p_bird"""
    out = np.full(len(lp), np.nan)
    for i in range(len(lp)):
        edge, e = ('bf', bf[i]) if np.isfinite(bf[i]) else ('bb', bb[i])
        if not np.isfinite(e):
            continue
        hb, ho = int(np.isfinite(lp[i])), int(np.isfinite(ob[i]))
        if P[(edge, hb, ho)] is None:
            continue
        b0, wb, wo, we = P[(edge, hb, ho)]
        z = b0 + (wb * lp[i] if hb else 0) + (wo * ob[i] if ho else 0) + we * e
        out[i] = 1 / (1 + np.exp(-z))
    return out


def fa4_arrays(r):
    p = r.p_now.values.astype(float)
    return (
        np.where(np.isfinite(p), logit_box(p), np.nan),
        r.fa_s_ob25.values.astype(float),
        r.fa_s_bf25.values.astype(float),
        r.fa_s_bb.values.astype(float),
    )


def fa4_lobo(r, y, groups):
    """leave-one-burst-out p_bird: in each fold the coefficient sets of fit_sets (boundary edge fit, else
    fa_s_bb; submodels without the box p or the interior blur for frames that lack them) are fitted on the
    training frames with a bird boundary and applied to the held-out burst"""
    lp, ob, bf, bb = fa4_arrays(r)
    has = (r.fa_s_bbn >= focus_abs.OB_MIN_N).values
    P = np.full(len(r), np.nan)
    for g in np.unique(groups):
        tr, te = (groups != g) & has, (groups == g) & has
        if te.any():
            P[te] = p_sets(fit_sets(lp, ob, bf, bb, y, tr), lp[te], ob[te], bf[te], bb[te])
    return P


def summary(name, r, y, passed, score):
    """one line per model: accuracy, AUC, pass counts per rating class, flags"""
    d = dict(model=name, acc=round(float((passed == y).mean()), 3), auc=round(auc(score[y], score[~y]), 3))
    for c in ('sharp', 'slight', 'soft', 'verysoft', 'motion', 'wrongpart'):
        m = (r.rating == c).values
        if not m.any() and c == 'verysoft':
            continue
        d[f'{c} pass'] = f'{int(passed[m].sum())}/{int(m.sum())}'
    d['sharp flagged'] = int((~passed[y]).sum())
    return d


def part3(v, subject_csv, save, cache):
    v = v.copy()
    s = pd.read_csv(subject_csv) if os.path.exists(subject_csv) else pd.DataFrame(columns=['dir', 'file'])
    if 'error' in s:
        s = s[s.error.isna() | (s.error == '')]
    if 'path' not in s:  # subject_park1.py rows: park1 only, dir/file under RAW
        s['path'] = RAW + '/' + s.dir.astype(str) + '/' + s.file.astype(str)
    if 'fa_s_bf25' not in s:  # made before fa4: the boundary edge fit must be recomputed
        print(f'{subject_csv} has no fa_s_bf25 (pre-fa4): recomputing the rated frames')
        s = s.iloc[0:0]
    keys = ['subj_box'] + list(focus_abs.SUBJECT_KEYS)
    # frames missing from the subject CSV keep the snapshot the viewer stored with the rating (rows rated with the
    # detector on carry the fa4 features)
    snap = v[['path'] + [k for k in keys if k in v]]
    if 'fa_s_conf' in snap:  # detector ran; fa4 edge fit present, or no bird boundary to fit it on
        num = lambda c: pd.to_numeric(snap[c], errors='coerce') if c in snap else pd.Series(np.nan, index=snap.index)
        ok = num('fa_s_conf').notna() & (num('fa_s_bf25').notna() | ~(num('fa_s_bbn') >= focus_abs.OB_MIN_N))
        snap = snap[ok & ~snap.path.isin(set(s.path))]
        if len(snap):
            print(f'{len(snap)} rated frames take the subject features stored with their rating')
            s = pd.concat([s, snap], ignore_index=True)
    have = set(s.path)
    miss = [p for p in v.path if p not in have]
    if miss:
        print(f'{len(miss)} rated frames without subject features in {subject_csv}: computing from the raws')
        c = compute_subject(miss)
        if len(c):
            s = pd.concat([s, c], ignore_index=True)
            if save:
                s.to_csv(save, index=False)
                print(f'  saved {len(s)} rows to {save}')
        else:
            print('  no detector in this Python (onnxruntime / model missing): those frames keep the box-only band')
    s = s.drop_duplicates('path', keep='last')
    v = v.drop(columns=[k for k in keys if k in v]).merge(
        s[['path'] + [k for k in keys if k in s]], on='path', how='left'
    )
    for k in focus_abs.SUBJECT_KEYS:
        v[k] = pd.to_numeric(v[k], errors='coerce') if k in v else np.nan
    v['band_3'] = fa3_bands(v, *S3)
    v['p_4'], v['band_4'] = fa4_bands(v)
    v['n'] = pd.to_numeric(v.file.str.extract(r'_(\d+)')[0], errors='coerce')
    v['bkey'] = burst_keys(v, cache)
    print(
        f'\n=== Part 3: subject context, fa3 rule vs {focus_abs.MODEL_V} bird model on {len(v)} viewer ratings '
        f'({v.bkey.nunique()} bursts) ==='
    )
    print(
        'bird found near the box, share per rating:',
        v.groupby('rating_lab')
        .apply(lambda x: f'{(x.fa_s_conf > 0).mean():.2f} of {len(x)}', include_groups=False)
        .to_dict(),
    )
    order = ['sharp', 'likely', 'wrongpart', 'unsure', 'soft', 'noedge', 'nodata']
    print(f'{focus_abs.MODEL_V} bands vs your ratings (coefficients fitted on these frames: in-sample):')
    print(
        pd.crosstab(
            pd.Categorical(v.band_4, order), v.rating_lab, dropna=False, rownames=['band'], colnames=['your rating']
        ).to_string()
    )
    r = v[v.rating.isin(('sharp',) + NEG)].reset_index(drop=True)
    y = (r.rating == 'sharp').values
    g = r.bkey.values
    rank = lambda b, p: (b.map(BAND_RANK) + p.fillna(0) * 0.5).values
    has = (r.fa_s_bbn >= focus_abs.OB_MIN_N).values
    nodet = (r.fa_s_conf == 0).values
    boxpass = r.band_now.isin(PASS).values
    # fa3 thresholds, leave-one-burst-out
    grid = [
        (a, b, c)
        for a in np.round(np.arange(1.4, 2.61, 0.1), 2)
        for b in (0.0, 1.3, 1.4, 1.5, 1.6)
        for c in (0.7, 0.8, 0.9, 1.01)
        if b < a
    ]
    Bg = {t: fa3_bands(r, *t).isin(PASS).values for t in grid}
    p3 = np.zeros(len(r), bool)
    for bk in np.unique(g):
        tr = g != bk
        t = max(grid, key=lambda t: (float((Bg[t][tr] == y[tr]).mean()), t[0], -t[1]))
        p3[~tr] = Bg[t][~tr]
    # fa4 combiner, leave-one-burst-out
    P = fa4_lobo(r, y, g)
    p4 = np.where(has & np.isfinite(P), P >= 0.5, boxpass & ~nodet)
    s4 = np.where(has & np.isfinite(P), 4 + P, rank(r.band_now, r.p_now) - np.where(nodet & boxpass, 2, 0))
    rows = [
        summary('always not sharp', r, y, np.zeros(len(r), bool), np.zeros(len(r))),
        summary('box only (fa2)', r, y, boxpass, rank(r.band_now, r.p_now)),
        summary('fa3 rule, in-sample', r, y, r.band_3.isin(PASS).values, rank(r.band_3, r.p_now)),
        summary('fa3 rule, LOBO thresholds', r, y, p3, rank(r.band_3, r.p_now)),
        summary(f'{focus_abs.MODEL_V}, in-sample', r, y, r.band_4.isin(PASS).values, rank(r.band_4, r.p_4)),
        summary(f'{focus_abs.MODEL_V}, LOBO', r, y, p4, s4),
    ]
    print(
        f'\nsharp vs not (slight/soft/verysoft/motion/wrongpart); pass = sharp/likely; AUC over band order, p breaks ties:'
    )
    print(pd.DataFrame(rows).set_index('model').to_string())
    r['pass_4cv'] = p4
    r['p_4cv'] = P
    for name, ns in REF.items():
        x = r[r.path.str.startswith(REF_DIR + '/') & r.n.isin(ns)]
        if not len(x):
            continue
        want = (x.rating == 'sharp').values
        print(
            f'\n{name}: {len(x)} rated; agrees with your rating: box {int((x.band_now.isin(PASS).values == want).sum())}, '
            f'fa3 {int((x.band_3.isin(PASS).values == want).sum())}, {focus_abs.MODEL_V} in-sample '
            f'{int((x.band_4.isin(PASS).values == want).sum())}, LOBO {int((x.pass_4cv.values == want).sum())}'
        )
        print(
            x[
                [
                    'file',
                    'rating',
                    'band_now',
                    'band_3',
                    'band_4',
                    'p_4',
                    'p_4cv',
                    'fa_s_conf',
                    'fa_s_ob25',
                    'fa_s_bf25',
                    'fa_s_bb',
                ]
            ]
            .round(2)
            .to_string(index=False)
        )
    bad = r[r.pass_4cv != y]
    print(f'\n{focus_abs.MODEL_V} LOBO disagreements ({len(bad)}):')
    print(
        bad[
            [
                'path',
                'rating',
                'band_now',
                'band_3',
                'band_4',
                'p_4cv',
                'fa_s_conf',
                'fa_s_ob25',
                'fa_s_bf25',
                'fa_s_bb',
            ]
        ]
        .sort_values('path')
        .round(2)
        .to_string(index=False)
    )
    # full-data coefficients for focus_abs.py
    if not has.any():
        print(
            f'\nno rated frame has subject features with a bird boundary: no P_COEF refit. Point --subject at a '
            f'subject CSV with fa_s_bf25 (subject_park1.py with fa4), or run under the detector Python.'
        )
        return
    lp, ob, bf, bb = fa4_arrays(r)
    C = fit_sets(lp, ob, bf, bb, y, has)
    print(
        f'\nrefit on {int(has.sum())} frames with a bird boundary ({int((has & np.isfinite(bf)).sum())} with the edge fit, '
        f'{int((has & np.isfinite(lp)).sum())} with a box p, {int((has & np.isfinite(ob)).sum())} with interior blur); '
        f'paste into field/focus_abs.py and bump MODEL_V:'
    )
    print('P_COEF = {')
    for k, c in C.items():
        print(
            f"    {k!r}: ({', '.join(f'{x:.4f}' for x in c)}),"
            if c
            else f'    # {k!r}: too few frames to fit, keep the current entry'
        )
    print('}')


def features(d):
    return np.c_[d.fa_tile75, d.fa_hf, np.log2(d.iso / 1600)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--ratings', default=os.path.join(REPO, 'field', '_viewer', 'ratings_user.csv'))
    ap.add_argument(
        '--cache',
        default=os.path.join(REPO, 'field', 'park1', 'cache.json'),
        help='frame cache for rated frames whose ratings row has no feature snapshot',
    )
    ap.add_argument('--subject', default=SUBJECT_CSV, help='subject features (subject_park1.py output)')
    ap.add_argument('--subject-save', help='write the subject features incl. the ones computed here to this CSV')
    ap.add_argument('--samples', help='write the sharp-detail samples (every rating with a grade) to this CSV')
    a = ap.parse_args()
    v = load_viewer(a.ratings, a.cache) if os.path.exists(a.ratings) else pd.DataFrame()
    print(
        f'model {focus_abs.MODEL_V}: B0, B_TILE, B_HF, B_ISO = {focus_abs.B0}, {focus_abs.B_TILE}, {focus_abs.B_HF}, {focus_abs.B_ISO}'
    )
    order = ['sharp', 'likely', 'wrongpart', 'unsure', 'soft', 'noedge', 'nodata']
    if len(v):
        print(
            f'\n=== Part 1: current model on {len(v)} viewer ratings '
            f'({int((v.shown == 0).sum())} blind, {int((v.shown == 1).sum())} with bands shown) ==='
        )
        print(f'ratings per scale: {v.scale.value_counts().to_dict()}')
        print(
            pd.crosstab(
                pd.Categorical(v.band_now, order),
                v.rating_lab,
                dropna=False,
                rownames=['band'],
                colnames=['your rating'],
            ).to_string()
        )
        r = v[v.rating.isin(('sharp',) + NEG)]
        for name, m in (
            ('all', r.index == r.index),
            ('blind', r.shown == 0),
            ('shown', r.shown == 1),
            ('ISO <= 3200', r.iso <= 3200),
            ('ISO > 3200', r.iso > 3200),
        ):
            x = r[m]
            print(
                f'AUC {name:12s} {auc(x.p_now[x.rating == "sharp"], x.p_now[x.rating != "sharp"]):.3f}  '
                f'(n sharp {int((x.rating == "sharp").sum())}, not sharp {int((x.rating != "sharp").sum())})'
            )
        # the wrongpart override (outline blur >= OB_SOFT on a sharp/likely frame): your ratings of the flagged
        # frames, and the bands of the frames you rated wrong part sharp; fa_ob of both, to tune OB_SOFT
        f = v[v.band_now == 'wrongpart']
        print(f'\nwrongpart band: {len(f)} frames, your ratings {f.rating.value_counts().to_dict()}')
        w = v[v.rating == 'wrongpart']
        print(f'rated wrong part sharp: {len(w)} frames, bands {w.band_now.value_counts().to_dict()}')
        if len(w):
            print(w[['dir', 'file', 'iso', 'band_now', 'p_now', 'fa_ob', 'fa_obn']].round(3).to_string(index=False))
        bad = r[
            ((r.rating == 'sharp') & r.band_now.isin(['unsure', 'soft', 'noedge', 'wrongpart']))
            | ((r.rating != 'sharp') & (r.band_now == 'sharp'))
        ]
        if len(bad):
            print('\ndisagreements (band vs your rating):')
            print(
                bad[
                    [
                        'dir',
                        'file',
                        'iso',
                        'box_kind',
                        'rating',
                        'band_now',
                        'p_now',
                        'fa_tile75',
                        'fa_tiles',
                        'fa_hf',
                        'fa_ob',
                        'shown',
                    ]
                ]
                .sort_values('p_now')
                .round(3)
                .to_string(index=False)
            )
        v2 = v[v.scale == 'v2']
        if len(v2):
            print('\nscale v2 ratings, grade by tags (combined ratings):')
            print(pd.crosstab(v2.grade.replace('', '(no grade)'), v2.tags.replace('', '(no tag)')).to_string())
        print_samples(detail_samples(v), a.samples)
    else:
        print(f'\nno viewer ratings yet in {a.ratings}')

    an = pd.read_csv(ANCHOR)
    an['path'] = RAW + '/' + an.dir + '/' + an.file
    an['src'] = 'anchor' + an['round'].astype(str)
    cols = ['path', 'dir', 'file', 'iso', 'rating', 'fa_tile75', 'fa_tiles', 'fa_hf', 'src']
    d = pd.concat([an[cols], v[cols]] if len(v) else [an[cols]], ignore_index=True)
    d = d.groupby('path').tail(1)  # the viewer rating replaces an older anchor rating
    d = d[d.rating.isin(('sharp',) + NEG)]
    ok = np.isfinite(d.fa_tile75) & np.isfinite(d.fa_hf) & np.isfinite(d.iso)
    print(
        f'\n=== Part 2: refit on {int(ok.sum())} rated frames with features '
        f'({d[ok].src.value_counts().to_dict()}); without features: '
        f'{d[~ok].rating.value_counts().to_dict()} ==='
    )
    x = d[ok]
    X, y = features(x), (x.rating == 'sharp').values.astype(float)
    mu, sd = X.mean(0), X.std(0)
    w = fit((X - mu) / sd, y)
    b = w[1:] / sd
    b0 = w[0] - (b * mu).sum()
    P = np.zeros(len(x))
    rng = np.random.default_rng(1)
    for _ in range(20):
        fold = rng.permutation(len(x)) % 10
        for k in range(10):
            tr, te = fold != k, fold == k
            m_, s_ = X[tr].mean(0), X[tr].std(0)
            ww = fit((X[tr] - m_) / s_, y[tr])
            P[te] += 1 / (1 + np.exp(-np.c_[np.ones(te.sum()), (X[te] - m_) / s_] @ ww)) / 20
    cur = np.array([focus_abs.p_sharp(t, h, i) for t, h, i in zip(x.fa_tile75, x.fa_hf, x.iso)])
    hi = (x.iso > 3200).values
    print(
        f'out-of-fold AUC all {auc(P[y == 1], P[y == 0]):.3f}  ISO > 3200 {auc(P[hi & (y == 1)], P[hi & (y == 0)]):.3f}'
        f'  (current coefficients, in-sample for the anchor frames: {auc(cur[y == 1], cur[y == 0]):.3f})'
    )
    if len(v):
        vm = (x.src == 'viewer').values
        print(
            f'out-of-fold AUC on the viewer frames only: {auc(P[vm & (y == 1)], P[vm & (y == 0)]):.3f} (n {int(vm.sum())})'
        )
    bands = pd.cut(P, [0, 0.2, 0.5, 0.8, 1], labels=['soft', 'unsure', 'likely', 'sharp'], include_lowest=True)
    print('share rated sharp per out-of-fold band (n):')
    print(
        pd.DataFrame(dict(n=pd.Series(bands).value_counts(), sharp=pd.Series(y).groupby(bands, observed=True).mean()))
        .reindex(['sharp', 'likely', 'unsure', 'soft'])
        .round(2)
        .to_string()
    )
    print(f'\nrefit coefficients (raw feature scale), paste into field/focus_abs.py and bump MODEL_V:')
    print(f'B0, B_TILE, B_HF, B_ISO = {b0:.4f}, {b[0]:.4f}, {b[1]:.4f}, {b[2]:.4f}')
    if len(v):
        part3(v, a.subject, a.subject_save, a.cache)


if __name__ == '__main__':
    main()
