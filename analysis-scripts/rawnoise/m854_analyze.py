# THROWAWAY spike code (not runtime): AUC of merged-with-v2 against merged-with-v1 on the user's own grades of the
# 854-frame study table (HUMAN grades, the user's). numpy only. Usage:
#   m854_analyze.py <merged_v2.csv> <feat854.csv> <out.md> [resamples (default 2000)] [ridge lambda (default 5)] [nomotion]
# <feat854.csv> is the output of m854_feat.py. Burst unit = the `group` column. Writes <out.md>.
import csv
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import merged

SRC, FEAT, OUTP = sys.argv[1], sys.argv[2], sys.argv[3]
NB = int(sys.argv[4]) if len(sys.argv) > 4 else 2000
LAM = float(sys.argv[5]) if len(sys.argv) > 5 else 5.0  # the merged fit used lambda 5
NOMOTION = len(sys.argv) > 6 and sys.argv[6] == 'nomotion'  # sensitivity: drop the rows tagged motion
SEED = 20261006
JPEG = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
OUT = []


def say(s=''):
    OUT.append(s)
    print(s, flush=True)


def fnum(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float('nan')
    return v if math.isfinite(v) else float('nan')


# ---- statistics ---------------------------------------------------------------------------------------------------
def auc(x, y):
    """Mann-Whitney AUC of x for y == 1, ties count half; nan when a class is empty or x has a non-finite value"""
    pos = x[y == 1]
    neg = np.sort(x[y == 0])
    if len(pos) == 0 or len(neg) == 0:
        return float('nan')
    return float(
        ((np.searchsorted(neg, pos, 'left') + np.searchsorted(neg, pos, 'right')) * 0.5).sum() / (len(pos) * len(neg))
    )


def resamples(groups, nb):
    """nb index arrays: bursts resampled with replacement"""
    rng = np.random.default_rng(SEED)
    ub, inv = np.unique(groups, return_inverse=True)
    gi = [np.where(inv == i)[0] for i in range(len(ub))]
    return [np.concatenate([gi[i] for i in rng.integers(0, len(gi), len(gi))]) for _ in range(nb)]


def pct(v):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return (
        (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) >= 50 else (float('nan'), float('nan'))
    )


def f3(a, lo, hi):
    return 'n/a' if not np.isfinite(a) else f'{a:.3f} [{lo:.3f}, {hi:.3f}]'


def cond_stats(S, y, mask, RS, names, pairs):
    """AUC and burst-bootstrap CI of each score in names, and paired differences (a, b) = AUC(a) - AUC(b), on the rows
    of mask (the same rows for all). Returns (obs dict, ci dict, diff dict (obs, lo, hi))"""
    obs = {n: auc(S[n][mask], y[mask]) for n in names}
    bs = {n: [] for n in names}
    for idx in RS:
        i = idx[mask[idx]]
        yi = y[i]
        for n in names:
            bs[n].append(auc(S[n][i], yi))
    cis = {n: pct(bs[n]) for n in names}
    diffs = {}
    for a, b in pairs:
        d = np.array(bs[a]) - np.array(bs[b])
        lo, hi = pct(d)
        diffs[(a, b)] = (obs[a] - obs[b], lo, hi)
    return obs, cis, diffs


# ---- logistic -----------------------------------------------------------------------------------------------------
def design(Z, Ln, inter):
    """design matrix of standardised features Z (n x p): Z, then Z * Ln and Ln when inter (the merged form)"""
    if not inter:
        return Z
    return np.hstack([Z, Z * Ln[:, None], Ln[:, None]])


def fit(A, y, lam):
    """ridge logistic by Newton, intercept first and unpenalised"""
    n, p = A.shape
    A = np.hstack([np.ones((n, 1)), A])
    w = np.zeros(p + 1)
    R = np.eye(p + 1) * lam
    R[0, 0] = 0.0
    for _ in range(80):
        pr = 1.0 / (1.0 + np.exp(-np.clip(A @ w, -30, 30)))
        g = A.T @ (pr - y) + R @ w
        H = (A * (pr * (1 - pr))[:, None]).T @ A + R + 1e-9 * np.eye(p + 1)
        st = np.linalg.solve(H, g)
        w -= st
        if np.abs(st).max() < 1e-9:
            break
    return w


def zs(Xtr, Xte):
    """median fill of a missing x, standardise on the training rows, clip +-6 (as merged._z)"""
    med = np.nanmedian(Xtr, axis=0)
    Xtr = np.where(np.isfinite(Xtr), Xtr, med)
    Xte = np.where(np.isfinite(Xte), Xte, med)
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd = np.where(sd > 0, sd, 1.0)
    return np.clip((Xtr - mu) / sd, -6, 6), np.clip((Xte - mu) / sd, -6, 6)


def lobo(X, Ln, y, groups, inter, lam):
    """leave-one-burst-out out-of-fold logit"""
    oof = np.full(len(y), np.nan)
    for g in np.unique(groups):
        te = groups == g
        a, b = zs(X[~te], X[te])
        w = fit(design(a, Ln[~te], inter), y[~te], lam)
        oof[te] = w[0] + design(b, Ln[te], inter) @ w[1:]
    return oof


def main():
    rows = list(csv.DictReader(open(SRC)))
    fe = {r['key']: r for r in csv.DictReader(open(FEAT))}
    say('# Rawnoise AUC on the 854-frame study table: merged with v2 against merged with v1')
    say()
    say(
        'Labels: the user\'s own HUMAN grades (column `grade`, scratch copy of the study table). Not agent labels. '
        f'Ridge lambda {LAM:g}, bootstrap resamples {NB}, unit = burst (`group`).'
    )
    say()
    n0 = len(rows)
    miss = [r['path'] for r in rows if r['path'] not in fe]
    say(f'rows in table {n0}; rows without recomputed RAW features (decode failed) {len(miss)}')
    # ---- agreement with the stored values
    stored_r = np.array([fnum(r['n_lum_r2post']) for r in rows])
    stored_z = np.array([fnum(r['n_lum_z2']) for r in rows])
    v1r = np.array([fnum(fe[r['path']]['lum_r2post_v1']) if r['path'] in fe else np.nan for r in rows])
    v1z = np.array([fnum(fe[r['path']]['lum_z2_log10_v1']) if r['path'] in fe else np.nan for r in rows])
    stored_lz = np.log10(np.maximum(stored_z, 0.3))
    ok = np.isfinite(stored_r) & np.isfinite(v1r)
    d = np.abs(stored_r[ok] - v1r[ok])
    say(
        f'agreement with the stored values (n_lum_r2post, log10 max(n_lum_z2, 0.3); the table has no lum_z2_log10 column): '
        f'r2post rows compared {int(ok.sum())}, max abs diff {d.max():.2e}, rows with diff > 1e-3: {int((d > 1e-3).sum())}, '
        f'rows with diff > 1e-2: {int((d > 1e-2).sum())}; stored r2post missing {int(np.isnan(stored_r).sum())}.'
    )
    ok = np.isfinite(stored_lz) & np.isfinite(v1z)
    d = np.abs(stored_lz[ok] - v1z[ok])
    say(
        f'lum_z2_log10: rows compared {int(ok.sum())}, max abs diff {d.max():.2e}, rows with diff > 1e-3: {int((d > 1e-3).sum())}, '
        f'rows with diff > 1e-2: {int((d > 1e-2).sum())}.'
    )
    # ---- arrays
    N = n0
    F = {k: np.array([fnum(r[k]) for r in rows]) for k in JPEG + ('fa_sn', 'iso')}
    grade = np.array([r['grade'] for r in rows])
    tags = np.array([r['tags'] for r in rows])
    groups = np.array([r['group'] for r in rows])
    path = np.array([r['path'] for r in rows])
    has = np.array([r['path'] in fe for r in rows])
    g = lambda k: np.array([fnum(fe[r['path']][k]) if r['path'] in fe else np.nan for r in rows])
    v2r = g('r2post_v2')
    v2z = np.log10(np.maximum(g('z_B2'), 0.3))
    state = np.array([fe[r['path']]['state'] if r['path'] in fe else '' for r in rows])
    # No-Edge Rule rows (fa_tile75 missing) get no p at runtime: dropped from every table
    keep = (
        has
        & (np.array([r['tags'] for r in rows]) != 'motion' if NOMOTION else True)
        & np.isfinite(F['fa_tile75'])
        & np.isfinite(F['fa_sn'])
        & np.isfinite(v1r)
        & np.isfinite(v2r)
    )
    say(
        f'dropped: no recomputed RAW {int((~has).sum())}, no-edge (fa_tile75 missing) {int((has & ~np.isfinite(F["fa_tile75"])).sum())}; '
        f'kept {int(keep.sum())} rows, {len(np.unique(groups[keep]))} bursts.'
    )
    sel = lambda a: a[keep]
    Fk = {k: sel(v) for k, v in F.items()}
    grade, tags, groups, path, state = map(sel, (grade, tags, groups, path, state))
    v1r, v1z, v2r, v2z = map(sel, (v1r, v1z, v2r, v2z))
    n = len(grade)
    iso = Fk['iso']
    say(f'grades kept: ' + ', '.join(f'{k} {int((grade == k).sum())}' for k in ('sharp', 'slight', 'soft', 'verysoft')))
    say(f'rows tagged motion (kept, graded as they are): {int((tags == "motion").sum())}')
    say(
        'v2 states: '
        + ', '.join(f'{k} {int((state == k).sum())}' for k in sorted(set(state)))
        + '; v1 r2post missing 0 (all kept rows finite).'
    )
    s0, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(Fk['fa_sn'], 1e-6) / s0), lo, hi)
    med1600 = float(np.median(Fk['fa_sn'][iso == 1600]))
    say(
        f'fa_sn (stored column, not re-measured): median at ISO 1600 {med1600:.3f} (merged4 s0 {s0:.3f}); Ln range {Ln.min():.2f}..{Ln.max():.2f}'
    )
    say()
    yA = (grade == 'sharp').astype(float)
    yB = np.isin(grade, ('sharp', 'slight')).astype(float)
    # ---- fixed scores (shipped coefficients; fitted on these same rows, so in-sample)
    feats = [
        dict(
            fa_p=Fk['fa_p'][i],
            es=Fk['es'][i],
            fa_tile75=Fk['fa_tile75'][i],
            fa_hf=Fk['fa_hf'][i],
            fa_ob=Fk['fa_ob'][i],
            fa_sn=Fk['fa_sn'][i],
            lum_r2post=v1r[i],
            lum_z2_log10=v1z[i],
        )
        for i in range(n)
    ]
    j5f = np.array([merged.logit({k: f[k] for k in JPEG}) for f in feats])
    m4f = np.array([merged.logit(f) for f in feats])
    m4p = 1 / (1 + np.exp(-m4f))
    S = dict(J5_fixed=j5f, v1_r2post=v1r, v2_r2post=v2r, v1_z2=v1z, v2_z2=v2z, merged4_fixed=m4f)
    # ---- refits, LOBO
    Xj = np.stack([Fk[k] for k in JPEG], 1)
    X1 = np.hstack([Xj, v1r[:, None], v1z[:, None]])
    X2 = np.hstack([Xj, v2r[:, None], v2z[:, None]])
    XB = np.hstack([Xj, v1r[:, None], v1z[:, None], v2r[:, None], v2z[:, None]])
    spec = dict(J5_refit=(Xj, False), M_v1=(X1, True), M_v2=(X2, True), M_both=(XB, True))
    oofs = {}
    for tgt, y in (('A', yA), ('B', yB)):
        for nm, (X, inter) in spec.items():
            oofs[(tgt, nm)] = lobo(X, Ln, y, groups, inter, LAM)
    RS = resamples(groups, NB)
    pairs = [('M_v2', 'M_v1'), ('M_both', 'M_v1'), ('M_v1', 'J5_refit')]
    bands = [
        ('ISO <1600', iso < 1600),
        ('ISO 1600-5000', (iso >= 1600) & (iso <= 5000)),
        ('ISO >=6400', iso >= 6400),
    ]
    allm = np.ones(n, bool)
    states = [
        ('v2 state detail', state == 'detail'),
        ('v2 state lowsnr', state == 'lowsnr'),
        ('v2 state nodetail', state == 'nodetail'),
        ('v2 state lowsnr+nodetail', np.isin(state, ('lowsnr', 'nodetail'))),
    ]
    singles = ['J5_fixed', 'v1_r2post', 'v2_r2post', 'v1_z2', 'v2_z2', 'merged4_fixed']
    models = ['J5_refit', 'M_v1', 'M_v2', 'M_both']

    def table(tgt, y, title, mask_list, names, prs, scores, minneg=5):
        say(f'### {title}')
        say()
        cols = (
            '| condition | rows | pos | neg | bursts | '
            + ' | '.join(names)
            + ' | '
            + ' | '.join(f'{a} - {b}' for a, b in prs)
            + ' |'
        )
        say(cols)
        say('|' + '---|' * (5 + len(names) + len(prs)))
        for lab, mk in mask_list:
            npos, nneg = int((y[mk] == 1).sum()), int((y[mk] == 0).sum())
            nbur = len(np.unique(groups[mk]))
            if npos < 5 or nneg < minneg:
                say(
                    f'| {lab} | {int(mk.sum())} | {npos} | {nneg} | {nbur} | '
                    + ' | '.join(['counts only'] * (len(names) + len(prs)))
                    + ' |'
                )
                continue
            obs, cis, df = cond_stats(scores, y, mk, RS, names, prs)
            say(
                f'| {lab} | {int(mk.sum())} | {npos} | {nneg} | {nbur} | '
                + ' | '.join(f3(obs[k], *cis[k]) for k in names)
                + ' | '
                + ' | '.join(f3(*df[p]) for p in prs)
                + ' |'
            )
        say()

    t_all = [('pooled', allm)] + bands
    for tgt, y, tname in (
        ('A', yA, '(a) sharp vs rest (slight, soft, verysoft)'),
        ('B', yB, '(b) sharp+slight vs soft+verysoft'),
    ):
        say(f'## Target {tname}')
        say()
        table(
            tgt,
            y,
            f'single features (no fit; J5_fixed and merged4_fixed use the shipped coefficients, fitted on these rows: in-sample)',
            t_all,
            singles,
            [('v2_r2post', 'v1_r2post'), ('v2_z2', 'v1_z2'), ('merged4_fixed', 'J5_fixed')],
            S,
        )
        Sm = {nm: oofs[(tgt, nm)] for nm in models}
        table(tgt, y, f'LOBO refits (lambda {LAM:g}), pooled and ISO bands', t_all, models, pairs, Sm)
        table(tgt, y, 'LOBO refits on v2 detail state', states, models, pairs, Sm)
        # discordance: rows where the OOF levels of M_v1 and M_v2 differ
        lv = lambda o: np.array([merged.level(1 / (1 + math.exp(-v))) for v in o])
        l1, l2 = lv(Sm['M_v1']), lv(Sm['M_v2'])
        order = {'soft': 0, 'unsure': 1, 'likely': 2, 'sharp': 3}
        o1, o2 = np.array([order[v] for v in l1]), np.array([order[v] for v in l2])
        dis = o1 != o2
        up = o2 > o1
        say(
            f'### Where v1 and v2 verdicts differ (target {tgt}; level of the OOF merged p of M_v1 and M_v2, thresholds merged.LEVELS 0.90 / 0.70 / 0.40)'
        )
        say()
        say(
            f'rows with a different level: {int(dis.sum())} of {n} ({100 * dis.mean():.1f} %); M_v2 higher {int(up.sum())}, M_v2 lower {int((dis & ~up).sum())}'
        )
        for lab, mk in (('M_v2 higher', up), ('M_v2 lower', dis & ~up)):
            say(
                f'- {lab}: n {int(mk.sum())}, positives (target {tgt}) {int(y[mk].sum())} ({100 * y[mk].mean() if mk.any() else float("nan"):.1f} %), bursts {len(np.unique(groups[mk]))}'
            )
        say(f'- all rows: positives share {100 * y.mean():.1f} %')
        # rank discordance of the raw features: percentile rank differs by > 0.25
        rk = lambda x: np.argsort(np.argsort(x)) / (len(x) - 1.0)
        rd = np.abs(rk(v1r) - rk(v2r)) > 0.25
        say(
            f'- raw r2post: rows whose percentile rank differs by > 0.25 between v1 and v2: {int(rd.sum())} ({100 * rd.mean():.1f} %)'
        )
        dm = dis
        if dm.sum() >= 10 and 0 < y[dm].sum() < dm.sum():
            say(
                f'- AUC on the {int(dm.sum())} level-discordant rows only: M_v1 {auc(Sm["M_v1"][dm], y[dm]):.3f}, M_v2 {auc(Sm["M_v2"][dm], y[dm]):.3f} (no CI, small set)'
            )
        say()
        # cross-tab of v1 and v2 levels by the target
        say(f'Level cross-tab (rows = M_v1 level, columns = M_v2 level; cell = rows, positives):')
        say()
        names = ['soft', 'unsure', 'likely', 'sharp']
        say('| v1 \\ v2 | ' + ' | '.join(names) + ' |')
        say('|---|' + '---|' * 4)
        for a in names:
            say(
                f'| {a} | '
                + ' | '.join(
                    f'{int(((l1 == a) & (l2 == b)).sum())}, {int(y[(l1 == a) & (l2 == b)].sum())}' for b in names
                )
                + ' |'
            )
        say()
    # ---- raw r2post v1 vs v2 relation
    say('## v1 and v2 raw feature relation (kept rows)')
    say()
    say(
        f'- Pearson r(lum_r2post, r2post_v2) {np.corrcoef(v1r, v2r)[0, 1]:.3f}; r(lum_z2_log10, v2 log10 z_B2) {np.corrcoef(v1z, v2z)[0, 1]:.3f}'
    )
    for k in ('detail', 'lowsnr', 'nodetail'):
        m = state == k
        if m.any():
            say(
                f'- state {k}: n {int(m.sum())}, median r2post v1 {np.median(v1r[m]):.3f}, v2 {np.median(v2r[m]):.3f}; sharp share {100 * yA[m].mean():.1f} %; share of the -1.5 prior value in v2 {100 * np.mean(np.abs(v2r[m] + 1.5) < 1e-6):.1f} %'
            )
    say()
    say('## Grade by v2 state')
    say()
    say('| state | sharp | slight | soft | verysoft |')
    say('|---|---|---|---|---|')
    for k in ('detail', 'lowsnr', 'nodetail'):
        say(
            f'| {k} | '
            + ' | '.join(
                str(int(((state == k) & (grade == gg)).sum())) for gg in ('sharp', 'slight', 'soft', 'verysoft')
            )
            + ' |'
        )
    say()
    open(OUTP, 'w').write('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
