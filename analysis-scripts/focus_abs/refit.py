#!/usr/bin/env python3
"""Check and refit field/focus_abs.py against the user's own frame ratings.

    python3 analysis-scripts/focus_abs/refit.py [--ratings field/_viewer/ratings_user.csv]

Inputs:
  * the anchor rounds 1 and 2 (park1-work/anchor/focus_abs_rated.csv, written by
    fit_focus_abs.py): blind ratings, the data the current coefficients came from;
  * the ratings the user gives in the viewer (keys 1-6, 6 = wrong part sharp; af_viewer.py appends them
    with a snapshot of the frame's focus_abs features). Last row per file wins, an
    empty rating is a cleared one.

Part 1 tests the CURRENT coefficients on the viewer ratings, which the model has
not seen: AUC (sharp vs slightly soft / soft / motion), rating mix per band, split
by whether the bands were visible while rating (shown = 1 may be anchored on the
band) and by ISO, and the frames where band and rating disagree most.
Part 2 refits the same three-feature logistic on anchor + viewer ratings (a viewer
rating replaces an anchor rating of the same file), with out-of-fold AUC and band
purity, and prints the coefficient line for focus_abs.py. It does not edit
focus_abs.py: paste the line, bump MODEL_V, restart the viewer (it rescores the
cached features on load).

Part 3 checks the subject-context rule (fa3: focus_abs.classify with the bird's
boundary blur fa_s_bb, field/subject.py) on the viewer ratings: coverage, the new
bands against the ratings, AUC before/after, the user's reference frames (the 23
first wrong-part frames, the 4 missed-sharp frames, R52_6682, burst 32), false flags
among the frames rated sharp, and a leave-one-burst-out sweep of S_SOFT / S_SHARP /
S_COV. The subject features come from --subject (park1_subject.csv of
subject_park1.py); rated frames missing there are computed from the raws when this
runs under a Python with the detector (onnxruntime + model), e.g.

    $R52_DATA/_venv_det/bin/python \
        analysis-scripts/focus_abs/refit.py --subject-save rated_subject.csv

Caveat: viewer ratings are not a random sample. Frames picked because the band
looked wrong improve the fit where it fails, but skew the band purity figures.
"""
import argparse, os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
from field import focus_abs  # noqa: E402

ANCHOR = $R52_RAWS/park1-work/anchor/focus_abs_rated.csv'
RAW = $R52_RAWS/park1'
NEG = ('slight', 'soft', 'motion', 'wrongpart')      # wrongpart: crisp grass/leaf, soft bird = not sharp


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
    return float((r[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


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


def load_viewer(path, cache=None):
    v = pd.read_csv(path, dtype={'rating': str}).fillna({'rating': ''})
    v = v.groupby('path').tail(1)
    v = v[v.rating != ''].copy()
    for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'fa_obn', 'iso', 'shown'):
        v[c] = pd.to_numeric(v[c], errors='coerce') if c in v else np.nan
    v = fill_from_cache(v, cache)
    pb = [focus_abs.classify(t, 0 if not np.isfinite(n) else int(n), h, i, ob, 0 if not np.isfinite(obn) else int(obn))
          for t, n, h, i, ob, obn in zip(v.fa_tile75, v.fa_tiles, v.fa_hf, v.iso, v.fa_ob, v.fa_obn)]
    v['p_now'], v['band_now'] = [p for p, _ in pb], [b for _, b in pb]
    v['src'] = 'viewer'
    return v


SUBJECT_CSV = $R52_RAWS/park1-work/focus_abs/park1_subject.csv'
PASS = ('sharp', 'likely')
# the user's reference frames (100EOSR5): first wrong-part set, missed sharp, burst 32 (all rated wrong part)
REF = dict(wrong23=[6496, 6497] + list(range(6544, 6552)) + list(range(6572, 6580)) + [6580, 6581, 6583, 6584, 6585],
           missed_sharp=[6490, 6559, 6582, 6605], r6682=[6682], burst32=list(range(7040, 7054)))
BAND_RANK = dict(sharp=5, likely=4, unsure=3, soft=2, noedge=1, wrongpart=0, nodata=-1)


def compute_subject(paths):
    """subject features of rated frames straight from the raws (needs the detector); dir/file rows"""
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
            rows.append(dict(dir=os.path.basename(os.path.dirname(path)), file=os.path.basename(path), **d))
        except Exception as ex:
            print(f'  {path}: {type(ex).__name__}: {ex}')
        if i % 25 == 0:
            print(f'  subject features: {i}/{len(paths)}', flush=True)
    return pd.DataFrame(rows)


def subject_bands(v, s_soft, s_sharp, s_cov):
    """bands of the viewer rows with the subject rule at the given thresholds"""
    keep = focus_abs.S_SOFT, focus_abs.S_SHARP, focus_abs.S_COV
    focus_abs.S_SOFT, focus_abs.S_SHARP, focus_abs.S_COV = s_soft, s_sharp, s_cov
    try:
        return pd.Series([focus_abs.classify(t, 0 if not np.isfinite(n) else int(n), h, i, ob,
                                             0 if not np.isfinite(obn) else int(obn), sbb, sbn, sc)[1]
                          for t, n, h, i, ob, obn, sbb, sbn, sc in zip(v.fa_tile75, v.fa_tiles, v.fa_hf, v.iso, v.fa_ob,
                                                                       v.fa_obn, v.fa_s_bb, v.fa_s_bbn, v.fa_s_cov)],
                         index=v.index)
    finally:
        focus_abs.S_SOFT, focus_abs.S_SHARP, focus_abs.S_COV = keep


def part3(v, subject_csv, save):
    v = v.copy()
    s = pd.read_csv(subject_csv) if os.path.exists(subject_csv) else pd.DataFrame(columns=['dir', 'file'])
    if 'error' in s:
        s = s[s.error.isna() | (s.error == '')]
    have = set(zip(s.dir, s.file))
    miss = [p for p, d, f in zip(v.path, v.dir, v.file) if (d, f) not in have]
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
    s = s.drop_duplicates(['dir', 'file'], keep='last')
    keys = ['subj_box'] + list(focus_abs.SUBJECT_KEYS)
    v = v.drop(columns=[k for k in keys if k in v]).merge(s[['dir', 'file'] + [k for k in keys if k in s]],
                                                          on=['dir', 'file'], how='left')
    for k in focus_abs.SUBJECT_KEYS:
        v[k] = pd.to_numeric(v[k], errors='coerce') if k in v else np.nan
    v['band_s'] = subject_bands(v, focus_abs.S_SOFT, focus_abs.S_SHARP, focus_abs.S_COV)
    v['n'] = pd.to_numeric(v.file.str.extract(r'_(\d+)')[0], errors='coerce')
    found = v.fa_s_conf > 0
    print(f'\n=== Part 3: subject context (S_SOFT {focus_abs.S_SOFT}, S_SHARP {focus_abs.S_SHARP}, '
          f'S_COV {focus_abs.S_COV}) on {len(v)} viewer ratings ===')
    print('bird found near the box, share per rating:', v.groupby('rating').apply(
        lambda x: f'{(x.fa_s_conf > 0).mean():.2f} of {len(x)}', include_groups=False).to_dict())
    order = ['sharp', 'likely', 'wrongpart', 'unsure', 'soft', 'noedge', 'nodata']
    print('new bands vs your ratings:')
    print(pd.crosstab(pd.Categorical(v.band_s, order), v.rating, dropna=False, rownames=['band'], colnames=['your rating']).to_string())
    r = v[v.rating.isin(('sharp',) + NEG)]
    y = (r.rating == 'sharp').values
    rank = lambda b: b.map(BAND_RANK) + r.p_now.fillna(0) * 0.5
    print(f'AUC sharp vs not (band order, p breaks ties): before {auc(rank(r.band_now)[y], rank(r.band_now)[~y]):.3f}'
          f'  after {auc(rank(r.band_s)[y], rank(r.band_s)[~y]):.3f}')
    f = r[r.fa_s_conf > 0]
    yf = (f.rating == 'sharp').values
    print(f'AUC on frames with a bird found (n {len(f)}): box p_sharp {auc(f.p_now[yf], f.p_now[~yf]):.3f}, '
          f'bird boundary blur (lower = sharper) {auc(-f.fa_s_bb[yf], -f.fa_s_bb[~yf]):.3f}, '
          f'bird interior blur {auc(-f.fa_s_ob[yf], -f.fa_s_ob[~yf]):.3f}')
    acc = lambda b: float((b.isin(PASS).values == y).mean())
    print(f'accuracy (sharp/likely = rated sharp): before {acc(r.band_now):.3f}  after {acc(r.band_s):.3f}')
    for name, col in (('before', 'band_now'), ('after', 'band_s')):
        sh = r[r.rating == 'sharp']
        print(f'false flags {name}: rated sharp but not sharp/likely {int((~sh[col].isin(PASS)).sum())} of {len(sh)}'
              f' (of them wrongpart {int((sh[col] == "wrongpart").sum())})')
    for name, ns in REF.items():
        x = v[(v.dir == '100EOSR5') & v.n.isin(ns)]
        if not len(x):
            continue
        want_pass = x.rating == 'sharp'
        ok0 = (x.band_now.isin(PASS) == want_pass).sum()
        ok1 = (x.band_s.isin(PASS) == want_pass).sum()
        print(f'\n{name}: {len(x)} rated; band agrees with your rating before {ok0}, after {ok1}')
        print(x[['file', 'rating', 'band_now', 'band_s', 'p_now', 'fa_ob', 'fa_s_conf', 'fa_s_cov', 'fa_s_bb', 'fa_s_bbn',
                 'fa_s_ob']].round(2).to_string(index=False))
    ch = r[r.band_now != r.band_s]
    print(f'\nall band changes ({len(ch)}):')
    print(pd.crosstab(ch.band_now + ' > ' + ch.band_s, ch.rating).to_string())
    # leave-one-burst-out sweep of the three thresholds
    r = r.copy()
    r['bkey'] = r.dir.astype(str) + '/' + r.burst.astype(str)
    grid = [(a, b, c) for a in np.round(np.arange(1.4, 2.61, 0.1), 2) for b in (0.0, 1.3, 1.4, 1.5, 1.6)
            for c in (0.7, 0.8, 0.9, 1.01) if b < a]
    B = {g: subject_bands(r, *g) for g in grid}
    yy = pd.Series(y, index=r.index)
    score = lambda g, m: float((B[g][m].isin(PASS) == yy[m]).mean())
    pred, picks = pd.Series(index=r.index, dtype=object), []
    for bk in r.bkey.unique():
        tr = r.bkey != bk
        g = max(grid, key=lambda g: (score(g, tr), g[0], -g[1]))
        picks.append(g)
        pred[~tr] = B[g][~tr]
    print(f'\nleave-one-burst-out ({r.bkey.nunique()} bursts): accuracy {float((pred.isin(PASS) == yy).mean()):.3f} '
          f'(box-only {acc(r.band_now):.3f}); rated sharp but flagged {int(((r.rating == "sharp") & ~pred.isin(PASS)).sum())}')
    print('thresholds picked (S_SOFT, S_SHARP, S_COV):', pd.Series([str(p) for p in picks]).value_counts().head(4).to_dict())
    print(f'in-sample best: {max(grid, key=lambda g: score(g, r.index == r.index))}')


def features(d):
    return np.c_[d.fa_tile75, d.fa_hf, np.log2(d.iso / 1600)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--ratings', default=os.path.join(REPO, 'field', '_viewer', 'ratings_user.csv'))
    ap.add_argument('--cache', default=os.path.join(REPO, 'field', 'park1', 'cache.json'),
                    help='frame cache for rated frames whose ratings row has no feature snapshot')
    ap.add_argument('--subject', default=SUBJECT_CSV, help='subject features (subject_park1.py output)')
    ap.add_argument('--subject-save', help='write the subject features incl. the ones computed here to this CSV')
    a = ap.parse_args()
    v = load_viewer(a.ratings, a.cache) if os.path.exists(a.ratings) else pd.DataFrame()
    print(f'model {focus_abs.MODEL_V}: B0, B_TILE, B_HF, B_ISO = {focus_abs.B0}, {focus_abs.B_TILE}, {focus_abs.B_HF}, {focus_abs.B_ISO}')
    order = ['sharp', 'likely', 'wrongpart', 'unsure', 'soft', 'noedge', 'nodata']
    if len(v):
        print(f'\n=== Part 1: current model on {len(v)} viewer ratings '
              f'({int((v.shown == 0).sum())} blind, {int((v.shown == 1).sum())} with bands shown) ===')
        print(pd.crosstab(pd.Categorical(v.band_now, order), v.rating, dropna=False, rownames=['band'], colnames=['your rating']).to_string())
        r = v[v.rating.isin(('sharp',) + NEG)]
        for name, m in (('all', r.index == r.index), ('blind', r.shown == 0), ('shown', r.shown == 1),
                        ('ISO <= 3200', r.iso <= 3200), ('ISO > 3200', r.iso > 3200)):
            x = r[m]
            print(f'AUC {name:12s} {auc(x.p_now[x.rating == "sharp"], x.p_now[x.rating != "sharp"]):.3f}  '
                  f'(n sharp {int((x.rating == "sharp").sum())}, not sharp {int((x.rating != "sharp").sum())})')
        # the wrongpart override (outline blur >= OB_SOFT on a sharp/likely frame): your ratings of the flagged
        # frames, and the bands of the frames you rated wrong part sharp; fa_ob of both, to tune OB_SOFT
        f = v[v.band_now == 'wrongpart']
        print(f'\nwrongpart band: {len(f)} frames, your ratings {f.rating.value_counts().to_dict()}')
        w = v[v.rating == 'wrongpart']
        print(f'rated wrong part sharp: {len(w)} frames, bands {w.band_now.value_counts().to_dict()}')
        if len(w):
            print(w[['dir', 'file', 'iso', 'band_now', 'p_now', 'fa_ob', 'fa_obn']].round(3).to_string(index=False))
        bad = r[((r.rating == 'sharp') & r.band_now.isin(['unsure', 'soft', 'noedge', 'wrongpart'])) |
                ((r.rating != 'sharp') & (r.band_now == 'sharp'))]
        if len(bad):
            print('\ndisagreements (band vs your rating):')
            print(bad[['dir', 'file', 'iso', 'box_kind', 'rating', 'band_now', 'p_now', 'fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'shown']]
                  .sort_values('p_now').round(3).to_string(index=False))
    else:
        print(f'\nno viewer ratings yet in {a.ratings}')

    an = pd.read_csv(ANCHOR)
    an['path'] = RAW + '/' + an.dir + '/' + an.file
    an['src'] = 'anchor' + an['round'].astype(str)
    cols = ['path', 'dir', 'file', 'iso', 'rating', 'fa_tile75', 'fa_tiles', 'fa_hf', 'src']
    d = pd.concat([an[cols], v[cols]] if len(v) else [an[cols]], ignore_index=True)
    d = d.groupby('path').tail(1)                      # the viewer rating replaces an older anchor rating
    d = d[d.rating.isin(('sharp',) + NEG)]
    ok = np.isfinite(d.fa_tile75) & np.isfinite(d.fa_hf) & np.isfinite(d.iso)
    print(f'\n=== Part 2: refit on {int(ok.sum())} rated frames with features '
          f'({d[ok].src.value_counts().to_dict()}); without features: '
          f'{d[~ok].rating.value_counts().to_dict()} ===')
    x = d[ok]
    X, y = features(x), (x.rating == 'sharp').values.astype(float)
    mu, sd = X.mean(0), X.std(0)
    w = fit((X - mu) / sd, y)
    b = w[1:] / sd
    b0 = w[0] - (b * mu).sum()
    P = np.zeros(len(x)); rng = np.random.default_rng(1)
    for _ in range(20):
        fold = rng.permutation(len(x)) % 10
        for k in range(10):
            tr, te = fold != k, fold == k
            m_, s_ = X[tr].mean(0), X[tr].std(0)
            ww = fit((X[tr] - m_) / s_, y[tr])
            P[te] += 1 / (1 + np.exp(-np.c_[np.ones(te.sum()), (X[te] - m_) / s_] @ ww)) / 20
    cur = np.array([focus_abs.p_sharp(t, h, i) for t, h, i in zip(x.fa_tile75, x.fa_hf, x.iso)])
    hi = (x.iso > 3200).values
    print(f'out-of-fold AUC all {auc(P[y == 1], P[y == 0]):.3f}  ISO > 3200 {auc(P[hi & (y == 1)], P[hi & (y == 0)]):.3f}'
          f'  (current coefficients, in-sample for the anchor frames: {auc(cur[y == 1], cur[y == 0]):.3f})')
    if len(v):
        vm = (x.src == 'viewer').values
        print(f'out-of-fold AUC on the viewer frames only: {auc(P[vm & (y == 1)], P[vm & (y == 0)]):.3f} (n {int(vm.sum())})')
    bands = pd.cut(P, [0, .2, .5, .8, 1], labels=['soft', 'unsure', 'likely', 'sharp'], include_lowest=True)
    print('share rated sharp per out-of-fold band (n):')
    print(pd.DataFrame(dict(n=pd.Series(bands).value_counts(), sharp=pd.Series(y).groupby(bands, observed=True).mean()))
          .reindex(['sharp', 'likely', 'unsure', 'soft']).round(2).to_string())
    print(f'\nrefit coefficients (raw feature scale), paste into field/focus_abs.py and bump MODEL_V:')
    print(f'B0, B_TILE, B_HF, B_ISO = {b0:.4f}, {b[0]:.4f}, {b[1]:.4f}, {b[2]:.4f}')
    if len(v):
        part3(v, a.subject, a.subject_save)


if __name__ == '__main__':
    main()
