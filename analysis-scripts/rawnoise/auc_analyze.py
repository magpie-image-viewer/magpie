# THROWAWAY spike code (not runtime): AUC of focus features against the user's own ratings on the 360-frame
# JPEG-vs-RAW disagreement base. HUMAN ratings (the user's), SELECTED set (frames picked for disagreement), so no AUC
# here is a population AUC. numpy only. Usage: auc_analyze.py [bootstrap resamples, default 2000]
# Reads $MAGPIE_SCRATCH/rawnoise/{base/selected.csv, auc/ratings_frozen_2026-10-06.csv, auc/v2feat.csv}; writes
# $MAGPIE_SCRATCH/rawnoise/auc/{results.md, auc_strata.csv, lobo_oof.csv}.
import csv
import os
import sys

import numpy as np

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
AUCD = RN + '/auc'
NB = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
SEED = 20261006
RIDGE = 1.0  # L2 lambda on standardised weights (intercept free)
NEG = ('slight', 'soft', 'verysoft')
ORD = {
    'sharp': 3,
    'slight': 2,
    'soft': 1,
    'verysoft': 1,
}  # sharp > slight > soft = verysoft (">=": tie, the conservative reading)
MIN_CLASS = 5  # fewer rows of a class: no AUC
MIN_NEG = 30  # kill check: fewer negatives in a stratum: counts only
OUT = []


def say(s=''):
    OUT.append(s)
    print(s, flush=True)


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


# ---- data -------------------------------------------------------------------------------------------------------
def load():
    sel = list(csv.DictReader(open(RN + '/base/selected.csv')))
    last = {}
    for r in csv.DictReader(open(AUCD + '/ratings_frozen_2026-10-06.csv')):
        last[r['file']] = r['rating']  # file order = time order: the last row wins
    v2 = {r['key']: r for r in csv.DictReader(open(AUCD + '/v2feat.csv'))}
    rows = []
    for r in sel:
        k = r['folder'] + '_' + r['file']
        if k not in last or k not in v2:
            continue
        d = dict(r)
        d['key'] = k
        d['rating'] = last[k]
        for c, v in v2[k].items():
            d['v2_' + c] = v
        rows.append(d)
    return rows


def col(rows, name):
    return np.array([fnum(r[name]) for r in rows], float)


def build(rows):
    """feature matrix dict: name -> array, sign = higher is sharper (a priori), noise features as-is"""
    F = {}
    for n in (
        'j5_logit',
        'lib_p',
        'fa_p',
        'es',
        'fa_tile75',
        'fa_hf',
        'fa_ob',
        'mg_p_all',
        'raw_proxy',
        'lum_r2post',
        'lum_z2_log10',
        'z_B2',
        'z_REF',
        'r2',
    ):
        F[n] = col(rows, n)
    F['r2post_v2'] = col(rows, 'v2_r2post_v2')
    F['z_B2_v2'] = col(rows, 'v2_z_B2')
    F['z_REF_v2'] = col(rows, 'v2_z_REF')
    F['raw_tr2'] = col(rows, 'v2_raw_tr2')
    st = np.array([r['v2_raw_sigma_state'] for r in rows])
    sg = col(rows, 'v2_raw_sigma')
    F['neg_raw_sigma'] = np.where(np.isin(st, ('measured', 'lowerbound')), -sg, np.nan)
    # noise features, as-is (higher = noisier)
    for n in ('fa_sn', 'noise_sigma', 'noise_pred', 'noise_ratio', 'iso', 'box_w'):
        F[n] = col(rows, n)
    F['a_frame'] = col(rows, 'v2_a_frame')
    F['_state'] = np.array([r['v2_state'] for r in rows])
    F['_sstate'] = st
    return F


SHARP_FEATS = [
    'j5_logit',
    'lib_p',
    'fa_tile75',
    'fa_hf',
    'fa_ob',
    'es',
    'mg_p_all',
    'raw_proxy',
    'lum_r2post',
    'lum_z2_log10',
    'z_B2',
    'z_REF',
    'r2',
    'r2post_v2',
    'z_B2_v2',
    'z_REF_v2',
]
NOISE_FEATS = ['fa_sn', 'noise_sigma', 'noise_ratio', 'a_frame', 'iso', 'box_w']
EXTRA_FEATS = ['raw_tr2', 'neg_raw_sigma']  # partial coverage: own table on covered rows


# ---- statistics --------------------------------------------------------------------------------------------------
def auc(x, y):
    """Mann-Whitney AUC of x for y == 1 (ties count half); nan when a class is empty"""
    pos = x[y == 1]
    neg = np.sort(x[y == 0])
    if len(pos) == 0 or len(neg) == 0:
        return float('nan')
    lo = np.searchsorted(neg, pos, 'left')
    hi = np.searchsorted(neg, pos, 'right')
    return float(((lo + hi) * 0.5).sum() / (len(pos) * len(neg)))


def boot_idx(bid, nb, seed=SEED):
    """list of nb index arrays: bursts resampled with replacement (unit = bid)"""
    rng = np.random.default_rng(seed)
    ub, inv = np.unique(bid, return_inverse=True)
    groups = [np.where(inv == i)[0] for i in range(len(ub))]
    out = []
    for _ in range(nb):
        pick = rng.integers(0, len(groups), len(groups))
        out.append(np.concatenate([groups[i] for i in pick]))
    return out


def ci(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if len(v) < 20:
        return float('nan'), float('nan')
    return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))


def fmt(a, lo, hi, d=3):
    if not np.isfinite(a):
        return 'n/a'
    return f'{a:.{d}f} [{lo:.{d}f}, {hi:.{d}f}]'


def auc_table(F, names, y, bid, mask, base_names=('j5_logit', 'lum_r2post'), nb=NB):
    """AUC (+ burst bootstrap CI) of each feature on the rows of mask where every feature (and base) is finite and y
    is 0/1. Returns (rows_used, list of dict(name, auc, lo, hi, d_<base>, ...)); paired differences use the same
    resamples."""
    allnames = list(dict.fromkeys(list(names) + list(base_names)))
    ok = mask & np.isfinite(y)
    for n in allnames:
        ok &= np.isfinite(F[n])
    idx = np.where(ok)[0]
    yy, bb = y[idx], bid[idx]
    X = {n: F[n][idx] for n in allnames}
    bi = boot_idx(bb, nb)
    point = {n: auc(X[n], yy) for n in allnames}
    bs = {n: np.array([auc(X[n][i], yy[i]) for i in bi]) for n in allnames}
    res = []
    for n in names:
        r = dict(name=n, auc=point[n])
        r['lo'], r['hi'] = ci(bs[n])
        for b in base_names:
            if n == b:
                continue
            dd = point[n] - point[b]
            dl, dh = ci(bs[n] - bs[b])
            r['d_' + b] = (dd, dl, dh)
        res.append(r)
    return idx, res


def auc_cell(F, names, y, bid, mask, nb=NB):
    """AUC with CI only (no paired differences), for strata tables; counts and the kill check handled here"""
    idx = np.where(mask & np.isfinite(y))[0]
    npos = int((y[idx] == 1).sum())
    nneg = int((y[idx] == 0).sum())
    cell = dict(n=len(idx), pos=npos, neg=nneg, res=None)
    if npos < MIN_CLASS or nneg < MIN_CLASS or nneg < MIN_NEG:
        return cell
    bi = boot_idx(bid[idx], nb)
    res = {}
    for n in names:
        x = F[n][idx]
        okk = np.isfinite(x)
        if okk.sum() < len(x):  # feature missing in this stratum: AUC on the rows that have it
            x = np.where(okk, x, np.nanmedian(x) if okk.any() else 0.0)
        a = auc(x, y[idx])
        b = np.array([auc(x[i], y[idx][i]) for i in bi])
        res[n] = (a,) + ci(b)
    cell['res'] = res
    return cell


def rank(x):
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    xs = x[o]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and xs[j + 1] == xs[i]:
            j += 1
        r[o[i : j + 1]] = 0.5 * (i + j)
        i = j + 1
    return r


def spearman(x, y):
    rx, ry = rank(x), rank(y)
    if rx.std() == 0 or ry.std() == 0:
        return float('nan')
    return float(np.corrcoef(rx, ry)[0, 1])


def kendall(x, y):
    """tau-b"""
    dx = np.sign(x[:, None] - x[None, :])
    dy = np.sign(y[:, None] - y[None, :])
    num = (dx * dy).sum()
    den = np.sqrt((dx != 0).sum() * (dy != 0).sum())
    return float(num / den) if den else float('nan')


# ---- logistic ----------------------------------------------------------------------------------------------------
def fit_logit(X, y, lam=RIDGE, it=60):
    """ridge logistic by Newton; X already standardised. Returns weights with the intercept first"""
    n, p = X.shape
    A = np.hstack([np.ones((n, 1)), X])
    w = np.zeros(p + 1)
    R = np.eye(p + 1) * lam
    R[0, 0] = 0.0
    for _ in range(it):
        z = A @ w
        pr = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = A.T @ (pr - y) + R @ w
        H = (A * (pr * (1 - pr))[:, None]).T @ A + R + 1e-9 * np.eye(p + 1)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def prep_train(Xtr, Xte):
    med = np.nanmedian(Xtr, axis=0)
    Xtr = np.where(np.isfinite(Xtr), Xtr, med)
    Xte = np.where(np.isfinite(Xte), Xte, med)
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd = np.where(sd > 0, sd, 1.0)
    return np.clip((Xtr - mu) / sd, -6, 6), np.clip((Xte - mu) / sd, -6, 6)


def lobo(X, y, bid, lam=RIDGE):
    """leave-one-burst-out out-of-fold logit of a ridge logistic on X"""
    oof = np.full(len(y), np.nan)
    for b in np.unique(bid):
        te = bid == b
        tr = ~te
        a, c = prep_train(X[tr], X[te])
        w = fit_logit(a, y[tr], lam)
        oof[te] = w[0] + c @ w[1:]
    return oof


def models(F):
    Ln = np.clip(np.log2(np.maximum(F['fa_sn'], 1e-6) / 2.658925771713257), -0.3949097835889463, 1.3192532084901671)
    lz2 = np.log10(np.maximum(F['z_B2_v2'], 0.3))
    M = {}
    M['a: lum_r2post + lum_z2_log10'] = np.c_[F['lum_r2post'], F['lum_z2_log10']]
    M['b: a + log noise_sigma'] = np.c_[F['lum_r2post'], F['lum_z2_log10'], np.log(F['noise_sigma'])]
    M['c: r2post_v2 + log10 z_B2_v2 + raw_tr2 + log a_frame'] = np.c_[
        F['r2post_v2'], lz2, F['raw_tr2'], np.log(np.maximum(F['a_frame'], 1e-6))
    ]
    j5 = np.c_[F['fa_p'], F['es'], F['fa_tile75'], F['fa_hf'], F['fa_ob']]
    M['d: J5 (fa_p, es, fa_tile75, fa_hf, fa_ob)'] = j5
    e = np.c_[j5, F['lum_r2post'], F['lum_z2_log10']]
    M['e: J5 + v1 RAW'] = e
    M['e2: J5 + v1 RAW + Ln interactions (merged-like)'] = np.c_[e, Ln, e * Ln[:, None]]
    return M


# ---- main --------------------------------------------------------------------------------------------------------
def main():
    rows = load()
    F = build(rows)
    rating = np.array([r['rating'] for r in rows])
    bid = np.array([r['bid'] for r in rows])
    direction = np.array([r['direction'] for r in rows])
    isob = np.array([r['isoband'] for r in rows])
    boxw = F['box_w']
    say('# Rawnoise AUC on user ratings (selected disagreement base)')
    say()
    say(
        'HUMAN ratings (the user\'s own), frozen copy, last row per file. SELECTED set: frames picked for JPEG/RAW disagreement, so'
    )
    say(
        'AUCs are not population AUCs. Bootstrap unit = bid (burst), %d resamples, percentile 95 %% CI. Sign a priori: higher = sharper'
        % NB
    )
    say(
        'for every sharpness feature (es and fa_ob included, observed AUC < 0.5 means the opposite sign); noise features as-is (higher = noisier).'
    )
    say()
    say('n rows joined: %d of %d base frames; bursts: %d' % (len(rows), len(rows), len(np.unique(bid))))
    cnt = {
        k: int((rating == k).sum()) for k in ('sharp', 'slight', 'soft', 'verysoft', 'motion', 'nosubject', 'wrongpart')
    }
    say('ratings: ' + ', '.join(f'{k} {v}' for k, v in cnt.items()) + '; other: %d' % (len(rating) - sum(cnt.values())))
    say()
    yP = np.where(rating == 'sharp', 1.0, np.where(np.isin(rating, NEG), 0.0, np.nan))
    yA = np.where(rating == 'sharp', 1.0, np.where(np.isin(rating, NEG + ('motion',)), 0.0, np.nan))
    allmask = np.ones(len(rows), bool)
    say('v2 states (all rows): ' + ', '.join(f'{k} {int((F["_state"] == k).sum())}' for k in np.unique(F['_state'])))
    say('blur sigma states: ' + ', '.join(f'{k} {int((F["_sstate"] == k).sum())}' for k in np.unique(F['_sstate'])))
    say(
        'raw_tr2 finite: %d; missing values per feature: ' % np.isfinite(F['raw_tr2']).sum()
        + ', '.join(
            f'{n} {int((~np.isfinite(F[n])).sum())}' for n in SHARP_FEATS + NOISE_FEATS if (~np.isfinite(F[n])).any()
        )
    )
    say()
    strata_csv = []

    # ---- pooled AUC, primary and secondary A
    for lab, y in (
        ('PRIMARY: sharp vs slight+soft+verysoft', yP),
        ('SECONDARY A: sharp vs slight+soft+verysoft+motion', yA),
    ):
        idx, res = auc_table(F, SHARP_FEATS + NOISE_FEATS, y, bid, allmask)
        say(f'## Pooled AUC, {lab}')
        say(
            f'rows {len(idx)}, positives {int((y[idx] == 1).sum())}, negatives {int((y[idx] == 0).sum())}, same rows for every feature'
        )
        say()
        say('| feature | AUC [95% CI] | d vs j5_logit [CI] | d vs lum_r2post [CI] |')
        say('|---|---|---|---|')
        for r in res:
            dj = r.get('d_j5_logit')
            dl = r.get('d_lum_r2post')
            nm = r['name'] + (' (as-is, higher = noisier)' if r['name'] in NOISE_FEATS else '')
            say(f"| {nm} | {fmt(r['auc'], r['lo'], r['hi'])} | {fmt(*dj) if dj else '-'} | {fmt(*dl) if dl else '-'} |")
            strata_csv.append(['pooled', lab[:9], r['name'], len(idx), r['auc'], r['lo'], r['hi']])
        say()
    # partial-coverage features
    for lab, y in (('PRIMARY', yP),):
        idx, res = auc_table(F, EXTRA_FEATS + ['j5_logit', 'lum_r2post', 'r2post_v2', 'raw_proxy'], y, bid, allmask)
        say(
            f'## Partial-coverage features (raw_tr2, -blur sigma; blur state measured or lowerbound only), {lab}, covered rows only'
        )
        say(
            f'rows {len(idx)} (pos {int((y[idx] == 1).sum())}, neg {int((y[idx] == 0).sum())}); reference features on the same rows'
        )
        say()
        say('| feature | AUC [95% CI] | d vs j5_logit [CI] | d vs lum_r2post [CI] |')
        say('|---|---|---|---|')
        for r in res:
            dj, dl = r.get('d_j5_logit'), r.get('d_lum_r2post')
            say(
                f"| {r['name']} | {fmt(r['auc'], r['lo'], r['hi'])} | {fmt(*dj) if dj else '-'} | {fmt(*dl) if dl else '-'} |"
            )
        say()
        for f in EXTRA_FEATS:
            m = np.isfinite(F[f])
            idx2, res2 = auc_table(F, [f, 'j5_logit', 'lum_r2post'], y, bid, m)
            r = res2[0]
            say(
                f'- {f} alone covered rows {len(idx2)} (pos {int((y[idx2] == 1).sum())}, neg {int((y[idx2] == 0).sum())}): AUC {fmt(r["auc"], r["lo"], r["hi"])}; j5_logit {fmt(res2[1]["auc"], res2[1]["lo"], res2[1]["hi"])} on the same rows'
            )
        say()

    # ---- strata
    say(
        '## Strata, PRIMARY labels (AUC only when >= %d negatives and >= %d of each class; else counts only)'
        % (MIN_NEG, MIN_CLASS)
    )
    say()
    show = [
        'j5_logit',
        'fa_tile75',
        'mg_p_all',
        'raw_proxy',
        'lum_r2post',
        'lum_z2_log10',
        'r2post_v2',
        'z_B2_v2',
        'fa_sn',
        'noise_sigma',
        'a_frame',
    ]
    ctrl = np.isin(direction, ('agree_sharp', 'agree_soft'))
    strata = [('pooled', allmask)]
    for b in ('lt1600', '1600-5000', 'ge6400'):
        strata.append((f'ISO {b}', isob == b))
    strata += [('box_w <= 300', boxw <= 300), ('box_w > 300', boxw > 300)]
    for d in ('raw_sharp_jpeg_soft', 'jpeg_sharp_raw_soft'):
        strata.append((f'direction {d}', direction == d))
    strata.append(('direction controls', ctrl))
    # fill NaN rows with feature median inside auc_cell is not used for the main set; use rows finite for the shown features
    fin = np.ones(len(rows), bool)
    for n in show:
        fin &= np.isfinite(F[n])
    say('rows finite for all shown features: %d of %d' % (fin.sum(), len(rows)))
    say()
    say('| stratum | rows | pos | neg | ' + ' | '.join(show) + ' |')
    say('|---|---|---|---|' + '---|' * len(show))
    for nm, m in strata:
        c = auc_cell(F, show, yP, bid, m & fin)
        if c['res'] is None:
            say(f"| {nm} | {c['n']} | {c['pos']} | {c['neg']} | " + ' | '.join(['counts only'] * len(show)) + ' |')
        else:
            say(
                f"| {nm} | {c['n']} | {c['pos']} | {c['neg']} | "
                + ' | '.join(fmt(*c['res'][n], d=2) for n in show)
                + ' |'
            )
            for n in show:
                strata_csv.append([nm, 'primary', n, c['n'], *c['res'][n]])
    say()
    # secondary A strata (counts + AUC)
    say('Strata, SECONDARY A (motion counted negative):')
    say()
    say('| stratum | rows | pos | neg | ' + ' | '.join(show) + ' |')
    say('|---|---|---|---|' + '---|' * len(show))
    for nm, m in strata:
        c = auc_cell(F, show, yA, bid, m & fin)
        if c['res'] is None:
            say(f"| {nm} | {c['n']} | {c['pos']} | {c['neg']} | " + ' | '.join(['counts only'] * len(show)) + ' |')
        else:
            say(
                f"| {nm} | {c['n']} | {c['pos']} | {c['neg']} | "
                + ' | '.join(fmt(*c['res'][n], d=2) for n in show)
                + ' |'
            )
    say()
    # ratings per stratum
    say('Rating counts per stratum (all seven classes):')
    say()
    cl = ('sharp', 'slight', 'soft', 'verysoft', 'motion', 'nosubject', 'wrongpart')
    say('| stratum | rows | ' + ' | '.join(cl) + ' |')
    say('|---|---|' + '---|' * len(cl))
    for nm, m in strata:
        say(f'| {nm} | {int(m.sum())} | ' + ' | '.join(str(int(((rating == k) & m).sum())) for k in cl) + ' |')
    say()
    # direction x ISO band counts
    say('Rating counts by direction (rows):')
    say()
    say('| direction | rows | ' + ' | '.join(cl) + ' |')
    say('|---|---|' + '---|' * len(cl))
    for d in ('raw_sharp_jpeg_soft', 'jpeg_sharp_raw_soft', 'agree_sharp', 'agree_soft'):
        m = direction == d
        say(f'| {d} | {int(m.sum())} | ' + ' | '.join(str(int(((rating == k) & m).sum())) for k in cl) + ' |')
    say()

    # ---- secondary B ordinal
    om = np.isin(rating, list(ORD))
    yo = np.array([ORD.get(r, np.nan) for r in rating])
    names = SHARP_FEATS + NOISE_FEATS + EXTRA_FEATS
    idx0 = np.where(om)[0]
    say(
        '## SECONDARY B: ordinal sharp > slight > soft = verysoft (scores 3 / 2 / 1 / 1; tie for soft and verysoft), Spearman and Kendall tau-b, burst bootstrap CI'
    )
    say(f'rows {len(idx0)} (rows finite per feature; partial-coverage features on their covered rows, n in the table)')
    say()
    say('| feature | n | Spearman [CI] | Kendall tau-b [CI] |')
    say('|---|---|---|---|')
    bi_cache = {}
    for n in names:
        ii = np.array([i for i in idx0 if np.isfinite(F[n][i])])
        x, yy, bb = F[n][ii], yo[ii], bid[ii]
        sp = spearman(x, yy)
        kd = kendall(x, yy)
        key = tuple(ii)
        if key not in bi_cache:
            bi_cache[key] = boot_idx(bb, NB)
        bi = bi_cache[key]
        sps = [spearman(x[i], yy[i]) for i in bi]
        kds = [kendall(x[i], yy[i]) for i in bi[:500]]  # Kendall CI from the first 500 resamples (cost)
        say(f"| {n} | {len(ii)} | {fmt(sp, *ci(sps))} | {fmt(kd, *ci(kds))} |")
        strata_csv.append(['ordinal', 'spearman', n, len(ii), sp, *ci(sps)])
    say()
    say('(Kendall CI: first 500 of the %d resamples.)' % NB)
    say()

    # ---- direction accuracy
    say('## Direction accuracy: share of rows where the rating sides with RAW')
    say(
        'raw_sharp_jpeg_soft: sharp = RAW right, slight/soft/verysoft = JPEG right. jpeg_sharp_raw_soft: slight/soft/verysoft = RAW right, sharp = JPEG right.'
    )
    say('motion, nosubject, wrongpart rows are excluded (counted separately). CI: burst bootstrap of the share.')
    say()
    for d in ('raw_sharp_jpeg_soft', 'jpeg_sharp_raw_soft'):
        raw_right = np.where(d == 'raw_sharp_jpeg_soft', rating == 'sharp', np.isin(rating, NEG)).astype(float)
        usable = np.isin(rating, ('sharp',) + NEG)
        say(f'### {d}')
        say()
        say('| stratum | rows | other rated (excluded) | usable | RAW right | share [CI] |')
        say('|---|---|---|---|---|---|')
        for nm, m in strata:
            if nm.startswith('direction'):
                continue
            mm = m & (direction == d)
            u = mm & usable
            if u.sum() == 0:
                say(f'| {nm} | {int(mm.sum())} | {int((mm & ~usable).sum())} | 0 | - | - |')
                continue
            ii = np.where(u)[0]
            sh = raw_right[ii].mean()
            bs = [raw_right[ii][i].mean() for i in boot_idx(bid[ii], NB)]
            say(
                f'| {nm} | {int(mm.sum())} | {int((mm & ~usable).sum())} | {len(ii)} | {int(raw_right[ii].sum())} | {fmt(sh, *ci(bs), d=2)} |'
            )
        say()

    # ---- noise trap
    say('## Noise trap check: raw_sharp_jpeg_soft frames, rated NOT sharp (slight+soft+verysoft) vs rated sharp')
    m = (direction == 'raw_sharp_jpeg_soft') & np.isin(rating, ('sharp',) + NEG)
    ns = m & np.isin(rating, NEG)
    sh = m & (rating == 'sharp')
    mo = (direction == 'raw_sharp_jpeg_soft') & np.isin(rating, ('motion', 'nosubject', 'wrongpart'))
    say(
        f'not sharp {int(ns.sum())}, sharp {int(sh.sum())}, other (motion/nosubject/wrongpart) {int(mo.sum())}. MW AUC = P(feature of a not-sharp frame > feature of a sharp frame), burst bootstrap CI; 0.5 = no difference.'
    )
    say()
    tf = [
        'fa_sn',
        'noise_sigma',
        'noise_pred',
        'noise_ratio',
        'iso',
        'box_w',
        'z_B2',
        'z_REF',
        'a_frame',
        'lum_r2post',
        'r2post_v2',
        'lum_z2_log10',
        'j5_logit',
        'raw_proxy',
    ]
    say('| feature | median not sharp | median sharp | MW AUC (not sharp > sharp) [CI] |')
    say('|---|---|---|---|')
    ii = np.where(m)[0]
    yn = ns[ii].astype(float)
    bi = boot_idx(bid[ii], NB)
    for n in tf:
        x = F[n][ii]
        ok = np.isfinite(x)
        a = auc(np.where(ok, x, np.nanmedian(x)), yn)
        bs = [auc(np.where(ok, x, np.nanmedian(x))[i], yn[i]) for i in bi]
        say(f'| {n} | {np.nanmedian(x[yn == 1]):.4g} | {np.nanmedian(x[yn == 0]):.4g} | {fmt(a, *ci(bs), d=2)} |')
        strata_csv.append(['noise_trap', 'mw', n, len(ii), a, *ci(bs)])
    say()
    # same within ISO band
    for b in ('1600-5000', 'ge6400'):
        mb = m & (isob == b)
        say(f'- ISO {b}: not sharp {int((mb & ns).sum())}, sharp {int((mb & sh).sum())}')
    say()

    # ---- LOBO models
    say('## RAW-only models (idea 1) and J5, leave-one-burst-out, PRIMARY labels')
    say(
        f'numpy ridge logistic, L2 lambda {RIDGE} on standardised features (clip +-6, train-median fill, intercept free); feature sets: raw_tr2 median-filled when missing (coverage low).'
    )
    ok = np.isfinite(yP)
    for n in (
        'lum_r2post',
        'lum_z2_log10',
        'noise_sigma',
        'r2post_v2',
        'z_B2_v2',
        'a_frame',
        'fa_p',
        'es',
        'fa_tile75',
        'fa_hf',
        'fa_ob',
        'fa_sn',
    ):
        ok &= np.isfinite(F[n])
    idx = np.where(ok)[0]
    y = yP[idx]
    bb = bid[idx]
    M = models({k: v for k, v in F.items()})
    oof = {}
    for k, X in M.items():
        oof[k] = lobo(X[idx], y, bb)
    bi = boot_idx(bb, NB)
    dkey = [k for k in M if k.startswith('d:')][0]
    pt = {k: auc(v, y) for k, v in oof.items()}
    bs = {k: np.array([auc(v[i], y[i]) for i in bi]) for k, v in oof.items()}
    say(f'rows {len(idx)}, positives {int(y.sum())}, negatives {int((1 - y).sum())}, bursts {len(np.unique(bb))}')
    say()
    say('| model | LOBO AUC [CI] | d vs d (J5) [CI] |')
    say('|---|---|---|')
    for k in M:
        dd = (pt[k] - pt[dkey], *ci(bs[k] - bs[dkey])) if k != dkey else None
        say(f"| {k} | {fmt(pt[k], *ci(bs[k]))} | {fmt(*dd) if dd else '-'} |")
        strata_csv.append(['lobo', 'pooled', k, len(idx), pt[k], *ci(bs[k])])
    say()
    # reference single features on the same rows
    say(
        'Reference single features on the same rows: '
        + '; '.join(
            f"{n} {fmt(auc(F[n][idx], y), *ci([auc(F[n][idx][i], y[i]) for i in bi]))}"
            for n in ('j5_logit', 'lum_r2post', 'mg_p_all')
        )
    )
    say()
    say('LOBO AUC by stratum (OOF scores of the pooled fit; counts-only when < %d negatives):' % MIN_NEG)
    say()
    mk = list(M)
    say('| stratum | rows | pos | neg | ' + ' | '.join(k.split(':')[0] for k in mk) + ' |')
    say('|---|---|---|---|' + '---|' * len(mk))
    for nm, m in strata:
        mi = m[idx]
        yy = y[mi]
        npos, nneg = int(yy.sum()), int((1 - yy).sum())
        if npos < MIN_CLASS or nneg < MIN_NEG:
            say(f'| {nm} | {int(mi.sum())} | {npos} | {nneg} | ' + ' | '.join(['counts only'] * len(mk)) + ' |')
            continue
        sbi = boot_idx(bb[mi], NB)
        cells = []
        for k in mk:
            v = oof[k][mi]
            a = auc(v, yy)
            b = [auc(v[i], yy[i]) for i in sbi]
            cells.append(fmt(a, *ci(b), d=2))
            strata_csv.append(['lobo ' + nm, 'primary', k, int(mi.sum()), a, *ci(b)])
        say(f'| {nm} | {int(mi.sum())} | {npos} | {nneg} | ' + ' | '.join(cells) + ' |')
    say()
    with open(AUCD + '/lobo_oof.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['key', 'bid', 'y'] + [k.split(':')[0] for k in M])
        for j, i in enumerate(idx):
            w.writerow([rows[i]['key'], bid[i], int(y[j])] + [f'{oof[k][j]:.5f}' for k in M])
    with open(AUCD + '/auc_strata.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['stratum', 'labelset', 'feature', 'n', 'auc_or_stat', 'lo', 'hi'])
        w.writerows(strata_csv)
    with open(AUCD + '/results.md', 'w') as f:
        f.write('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
