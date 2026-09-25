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


def load_viewer(path):
    v = pd.read_csv(path, dtype={'rating': str}).fillna({'rating': ''})
    v = v.groupby('path').tail(1)
    v = v[v.rating != ''].copy()
    for c in ('fa_tile75', 'fa_tiles', 'fa_hf', 'fa_ob', 'fa_obn', 'iso', 'shown'):
        v[c] = pd.to_numeric(v[c], errors='coerce') if c in v else np.nan
    pb = [focus_abs.classify(t, 0 if not np.isfinite(n) else int(n), h, i, ob, 0 if not np.isfinite(obn) else int(obn))
          for t, n, h, i, ob, obn in zip(v.fa_tile75, v.fa_tiles, v.fa_hf, v.iso, v.fa_ob, v.fa_obn)]
    v['p_now'], v['band_now'] = [p for p, _ in pb], [b for _, b in pb]
    v['src'] = 'viewer'
    return v


def features(d):
    return np.c_[d.fa_tile75, d.fa_hf, np.log2(d.iso / 1600)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--ratings', default=os.path.join(REPO, 'field', '_viewer', 'ratings_user.csv'))
    a = ap.parse_args()
    v = load_viewer(a.ratings) if os.path.exists(a.ratings) else pd.DataFrame()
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


if __name__ == '__main__':
    main()
