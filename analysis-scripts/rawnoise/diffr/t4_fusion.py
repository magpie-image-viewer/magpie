# THROWAWAY spike code (diffraction T4, 2026-10-07). Not runtime. numpy only.
"""T4 of the diffraction plan: Fusion refit on the full ("abs") corrected inputs, with an aperture covariate.

Inputs (the user chose the full correction, plan section 8): fa_p, fa_tile75 corrected as in T2 (abs), RAW Detail posterior
corrected as in T1 (abs); lum_z2_log10 and fa_sn as stored (detection SNRs, not corrected). Form of merged5 (MAIN): logit
= b + w_noise Ln + sum_i (w_i + wl_i Ln) z_i, z standardised on the training rows (median fill, clip +-6), Ln = clip(log2(fa_sn
/ s0), p2, p98 of the training rows), L2 logistic lambda 5 on the standardised weights, bias unpenalised, fitted on the
ISO >= 1600 rows (as merged5) and scored on all rows. Fitting is leave-one-burst-out (LOBO); the scores of the refits are
out-of-fold, the frozen baselines are not (their coefficients saw these rows).
Variants: R0 refit on the abs inputs, no new term; R1 + G (plain column, no interaction); R2 + G with G x Ln (G is a
fifth interacting z column); R3 ln z2_expected = ln z2 + G ln 10 (lum_z2_log10 + G replaces lum_z2_log10, no new weight);
R4 = R0 scores with the level threshold chosen per ISO band (LOBO: from the other bursts' out-of-fold R0 scores, smallest
threshold on a 0.90 .. 0.99 grid whose purity in the band is <= 2 %). Extra: R0s = R0 on the stored inputs (LOBO), the like
for like baseline of the refit. G = log10 <D^2>_B2(N_eff, pitch) from meta_diffr.csv (t0_meta.py).
Reports (burst bootstrap, 2000 resamples, paired where a difference is shown): AUC pooled / N band / N x ISO cell, paired
change against stored merged5 and abs-frozen, reach (Fusion >= 0.9, >= 0.7 among graded sharp) and purity (share graded not
sharp among frames >= 0.9, >= 0.7) per cell and pooled, bootstrap CI of every fitted weight (refit on each resample), where
the not-sharp frames at level >= 0.9 sit. Labels: user HUMAN grades, target a.
Output: $DIFFR_OUT/t4_fusion.md. Usage: t4_fusion.py"""

import time

import numpy as np

import dlib as DL
import v3lib as L
from t2_jpeg import ratio, weights

say = DL.say
LAM_R = 5.0  # ridge lambda of merged5
LEVEL = 0.9  # Fusion sharp level
GRID = np.round(np.arange(0.90, 0.9901, 0.005), 3)  # R4 threshold grid
PUR_TARGET = 0.02  # R4 purity target


# ---- the merged5 form, refit --------------------------------------------------------------------------------------
class Fus:
    """one fit of the merged5 form on rows (Xz interacting z columns, Xp plain z columns, fa_sn, iso)"""

    def __init__(self, Xz, Xp, sn, iso, tr):
        self.k = Xz.shape[1]
        X = np.hstack([Xz, Xp])
        self.s0 = float(np.median(sn[tr & (iso == 1600)]))
        ln = np.log2(np.maximum(sn[tr], 1e-6) / self.s0)
        self.lo, self.hi = np.percentile(ln, [2, 98])
        self.med = np.nanmedian(X[tr], 0)
        Xf = np.where(np.isfinite(X[tr]), X[tr], self.med)
        self.mu, self.sd = Xf.mean(0), Xf.std(0) + 1e-9
        A = self.design(X[tr], sn[tr])
        self.w = L.fit(A, self.y_tr, LAM_R)

    def design(self, X, sn):
        Xf = np.where(np.isfinite(X), X, self.med)
        Z = np.clip((Xf - self.mu) / self.sd, -6, 6)
        ln = np.clip(np.log2(np.maximum(sn, 1e-6) / self.s0), self.lo, self.hi)[:, None]
        return np.hstack([Z, Z[:, : self.k] * ln, ln])

    def logit(self, X, sn):
        return self.w[0] + self.design(X, sn) @ self.w[1:]


def fit_fus(Xz, Xp, sn, iso, y, tr):
    """fit on the rows tr (ISO >= 1600 mask applied by the caller) -> Fus"""
    f = Fus.__new__(Fus)
    f.y_tr = y[tr]
    Fus.__init__(f, Xz, Xp, sn, iso, tr)
    return f


def lobo_fus(Xz, Xp, sn, iso, y, grp, fitrows):
    oof = np.full(len(y), np.nan)
    X = np.hstack([Xz, Xp])
    for g in np.unique(grp):
        te = grp == g
        f = fit_fus(Xz, Xp, sn, iso, y, fitrows & ~te)
        oof[te] = f.logit(X[te], sn[te])
    return oof


def weight_names(zn, pn):
    return ['bias'] + zn + pn + [f'{k} x Ln' for k in zn] + ['Ln']


def boot_weights(Xz, Xp, sn, iso, y, fitrows, RS):
    out = []
    for idx in RS:
        i = idx[fitrows[idx]]
        f = Fus.__new__(Fus)
        f.y_tr = y[i]
        Fus.__init__(f, Xz[i], Xp[i], sn[i], iso[i], np.ones(len(i), bool))
        out.append(f.w)
    return np.array(out)


# ---- data ----------------------------------------------------------------------------------------------------------
def abs_inputs(D):
    """T2 / T1 abs corrections -> dict fa_p, tile75, r2post (abs) and the stored ones"""
    n, pitch, sa = D['fnum'], D['pitch_um'], D['s_airy_px']
    es75, esc, esn, ob = D['fa_tile75'], D['r_es_c50'], D['r_es_n50'], D['r_ob_q25']
    z0 = DL.lib_logit(esc, esn, ob)
    t75, c50, n50 = (DL.es_fix(x, sa, None) for x in (es75, esc, esn))
    o = DL.ob_fix(ob, sa, None)
    zc = DL.lib_logit(c50, n50, o)
    fap = DL.sigmoid(DL.logit_p(D['fa_p']) + (zc - z0))
    r2c = DL.posterior(D['v1_r2_hat'] - D['delta_r2'], D['v1_var_r2'])
    return dict(fa_p=fap, tile75=t75, r2post=r2c)


def level_stats(W, mk, key_lvl, sharp, soft):
    """reach (among sharp in mk) and purity (not sharp among at level in mk): (o, draws, n) each"""
    ro, rd = ratio(W, mk & sharp & key_lvl, mk & sharp)
    po, pd_ = ratio(W, mk & soft & key_lvl, mk & key_lvl)
    return (ro, rd, int((mk & sharp).sum())), (po, pd_, int((mk & key_lvl).sum()))


def main():
    t_start = time.time()
    D = DL.load()
    y = D['y_a']
    n, iso, grp, sn = D['fnum'], D['iso'], D['group'], D['fa_sn']
    RS = L.resamples(grp, DL.NB)
    W = weights(RS, len(y))
    A = abs_inputs(D)
    G = D['diff_G']
    fitrows = iso >= 1600
    sharp, soft = y == 1, y == 0
    say(f'# T4: Fusion refit on the abs-corrected inputs, {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Frames {D["n"]} (graded sharp {int(y.sum())}, not sharp {int((1 - y).sum())}), bursts {len(np.unique(grp))}. '
        f'Labels: user HUMAN grades. Fit rows (ISO >= 1600, as merged5): {int(fitrows.sum())}, '
        f'sharp {int(y[fitrows].sum())}, bursts {len(np.unique(grp[fitrows]))}; all {D["n"]} rows are scored.'
    )
    say(f'G = log10 <D^2>_B2: median per N: ' + ', '.join(f'f/{u:g} {np.median(G[n == u]):.3f}' for u in np.unique(n)))
    chk = np.nanmax(np.abs(G - DL.diff_g_of(D['n_eff'], D['pitch_um'])))
    say(f'Check: diff_G of the table vs dlib.diff_g_of(n_eff, pitch): max |diff| {chk:.2e}')
    say()

    # ---- inputs per variant -----------------------------------------------------------------------------------------
    z2 = D['lum_z2_log10']
    st_in = (D['fa_p'], D['fa_tile75'], D['lum_r2post'], z2)
    ab_in = (A['fa_p'], A['tile75'], A['r2post'], z2)
    zn = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10']
    none = np.zeros((len(y), 0))
    stack = lambda t: np.stack(t, 1)
    spec = {
        'R0': (stack(ab_in), none, zn, []),
        'R1': (stack(ab_in), G[:, None], zn, ['G']),
        'R2': (np.c_[stack(ab_in), G], none, zn + ['G'], []),
        'R3': (stack(ab_in[:3] + (z2 + G,)), none, zn[:3] + ['ln z2_exp'], []),
        'R0s': (stack(st_in), none, zn, []),
    }
    res, oofs = {}, {}
    for k, (Xz, Xp, znm, pnm) in spec.items():
        t0 = time.time()
        oofs[k] = lobo_fus(Xz, Xp, sn, iso, y, grp, fitrows)
        say(f'LOBO {k}: {time.time() - t0:.1f} s')
    # frozen baselines
    fro_stored = DL.sigmoid(DL.fusion_logit(*st_in[:3], z2, sn))
    fro_abs = DL.sigmoid(DL.fusion_logit(*ab_in[:3], z2, sn))
    P = {'stored': fro_stored, 'abs-frozen': fro_abs}
    for k in ('R0', 'R1', 'R2', 'R3', 'R0s'):
        P[k] = DL.sigmoid(oofs[k])

    # ---- R4: per-ISO-band threshold, LOBO ---------------------------------------------------------------------------
    r0 = P['R0']
    thr = np.full(len(y), LEVEL)
    isob = [ifn(iso) for _, ifn in DL.ISO_BANDS]
    for g in np.unique(grp):
        te = grp == g
        for bm in isob:
            m = bm & ~te
            t_best = GRID[-1]
            for t in GRID:
                at = m & (r0 >= t)
                if at.sum() >= 5 and (soft & at).sum() / at.sum() <= PUR_TARGET:
                    t_best = t
                    break
            thr[te & bm] = t_best
    say(
        'R4 thresholds (LOBO, per ISO band): '
        + '; '.join(f'{lab} median {np.median(thr[bm]):.3f}' for (lab, _), bm in zip(DL.ISO_BANDS, isob))
    )
    say()
    LV = {k: P[k] >= LEVEL for k in P}
    LV['R4'] = r0 >= thr
    LV7 = {k: P[k] >= 0.7 for k in P}
    LV7['R4'] = r0 >= 0.7  # R4 changes only the 0.9 level
    P['R4'] = r0
    order = ['stored', 'abs-frozen', 'R0s', 'R0', 'R1', 'R2', 'R3', 'R4']

    # ---- weights ----------------------------------------------------------------------------------------------------
    say(
        '## Fitted weights (standardised units; full fit on all ISO >= 1600 rows; burst-bootstrap 95 % CI of a refit on each resample)'
    )
    say()
    WB = {}
    for k in ('R0', 'R1', 'R2', 'R3'):
        Xz, Xp, znm, pnm = spec[k]
        t0 = time.time()
        f = fit_fus(Xz, Xp, sn, iso, y, fitrows)
        B = boot_weights(Xz, Xp, sn, iso, y, fitrows, RS)
        nm = weight_names(znm, pnm)
        WB[k] = (nm, f.w, B)
        say(f'### {k} (s0 {f.s0:.3f}, Ln clip [{f.lo:.3f}, {f.hi:.3f}]); bootstrap {time.time() - t0:.1f} s')
        say()
        say('| weight | value | 95 % CI | CI excludes 0 |')
        say('|---|---|---|---|')
        for j, name in enumerate(nm):
            lo, hi = DL.ci(B[:, j])
            say(f'| {name} | {f.w[j]:+.3f} | [{lo:+.3f}, {hi:+.3f}] | {"yes" if (lo > 0 or hi < 0) else "no"} |')
        say()

    # ---- AUC --------------------------------------------------------------------------------------------------------
    S = {k: P[k] for k in order[:-1]}
    names = list(S)
    pairs = [(k, 'stored') for k in names[1:]] + [(k, 'abs-frozen') for k in names[2:]]
    masks = [('pooled', np.ones(len(y), bool))] + [(nl, nf(n)) for nl, nf in DL.N_BANDS if nf(n).any()]
    cl = DL.cells(n, iso)
    masks += [(lab, mk) for lab, mk in cl]
    t0 = time.time()
    st = {lab: L.cond_stats(S, y, mk, RS, names, pairs) for lab, mk in masks}
    say(f'AUC bootstrap: {time.time() - t0:.1f} s')
    say()
    say('## AUC: value [CI] (R4 has the AUC of R0); rows, graded sharp / not sharp, bursts per column set')
    say()
    say('| set | rows (pos/neg, bursts) | ' + ' | '.join(names) + ' |')
    say('|' + '---|' * (2 + len(names)))
    for lab, mk in masks:
        obs, cis, _ = st[lab]
        say(
            f'| {lab} | {int(mk.sum())} ({int((y[mk] == 1).sum())}/{int((y[mk] == 0).sum())}, {DL.bursts(grp, mk)}) | '
            + ' | '.join(L.f3(obs[k], *cis[k]) for k in names)
            + ' |'
        )
    say()
    for base in ('stored', 'abs-frozen'):
        say(f'## AUC paired change against {base} (burst bootstrap CI)')
        say()
        ks = [k for k in names if k != base and (base == 'stored' or k not in ('stored',))]
        say('| set | ' + ' | '.join(ks) + ' |')
        say('|' + '---|' * (1 + len(ks)))
        for lab, mk in masks:
            _, _, df = st[lab]
            say(f'| {lab} | ' + ' | '.join(DL.fmt(*df[(k, base)], sign=True) for k in ks) + ' |')
        say()

    # ---- reach / purity ---------------------------------------------------------------------------------------------
    rows = cl + [
        ('N>=10 (all ISO)', DL.N_BANDS[2][1](n)),
        ('5.6<N<10 (all ISO)', DL.N_BANDS[1][1](n)),
        ('pooled', np.ones(len(y), bool)),
    ]
    LVL = {'0.9': LV, '0.7': LV7}
    for lvl_name, lvmap in LVL.items():
        for kind, ix in (
            ('Reach: share of graded-sharp frames', 0),
            ('Purity: share graded not sharp among frames', 1),
        ):
            say(
                f'## {kind} at Fusion >= {lvl_name} (value [CI] (n); paired change vs stored, vs abs-frozen in the CI columns below the value)'
            )
            say()
            say('| cell | ' + ' | '.join(order) + ' |')
            say('|' + '---|' * (1 + len(order)))
            for lab, mk in rows:
                cellv = []
                base_st = level_stats(W, mk, lvmap['stored'], sharp, soft)[ix]
                base_ab = level_stats(W, mk, lvmap['abs-frozen'], sharp, soft)[ix]
                for k in order:
                    o, d, c = level_stats(W, mk, lvmap[k], sharp, soft)[ix]
                    s = f'{DL.fmt(o, *DL.ci(d), d=2)} (n {c})'
                    if k not in ('stored',):
                        s += f'; {DL.fmt(o - base_st[0], *DL.ci(d - base_st[1]), d=2, sign=True)}'
                    if k not in ('stored', 'abs-frozen'):
                        s += f'; {DL.fmt(o - base_ab[0], *DL.ci(d - base_ab[1]), d=2, sign=True)}'
                    cellv.append(s)
                say(f'| {lab} | ' + ' | '.join(cellv) + ' |')
            say()
            if ix == 1 and lvl_name == '0.9':
                say(
                    '(each cell: stored; abs-frozen with change vs stored; others with change vs stored; change vs abs-frozen)'
                )
                say()

    # ---- where the not-sharp frames at level >= 0.9 sit -----------------------------------------------------------
    say(
        '## Graded-not-sharp frames at Fusion >= 0.9: count per N x ISO cell and per burst (variants that put them there)'
    )
    say()
    say('| variant | total at level | not sharp at level | by cell (count) | by burst (count) |')
    say('|---|---|---|---|---|')
    for k in order:
        bad = LV[k] & soft
        bc = ', '.join(f'{lab}: {int((mk & bad).sum())}' for lab, mk in cl if (mk & bad).any())
        bb = ', '.join(f'{g}: {int(((grp == g) & bad).sum())}' for g in np.unique(grp[bad]))
        say(f'| {k} | {int(LV[k].sum())} | {int(bad.sum())} | {bc or "-"} | {bb or "-"} |')
    say()
    anybad = np.zeros(len(y), bool)
    for k in order:
        anybad |= LV[k] & soft
    ln_all = np.log2(np.maximum(sn, 1e-6) / 2.658925771713257)
    say(
        'Frames graded not sharp that reach >= 0.9 in any variant (Ln = log2(fa_sn / 2.659), unclipped; scores shown for each variant, * = at level)'
    )
    say()
    say('| burst | N | ISO | fa_sn | Ln | ' + ' | '.join(order) + ' |')
    say('|' + '---|' * (5 + len(order)))
    for i in np.where(anybad)[0][np.argsort(np.where(anybad)[0])]:
        say(
            f'| {grp[i]} | {n[i]:g} | {int(iso[i])} | {sn[i]:.2f} | {ln_all[i]:+.2f} | '
            + ' | '.join(f'{P[k][i]:.2f}{"*" if LV[k][i] else ""}' for k in order)
            + ' |'
        )
    say()
    say(
        'Median Ln and fa_sn of the graded-sharp frames at f/10 ISO >= 6400, of the not-sharp frames there, and of the not-sharp frames at level in abs-frozen:'
    )
    c10 = (n >= 10 - 1e-6) & (iso >= 6400)
    say(f'- sharp in cell: Ln {np.median(ln_all[c10 & sharp]):+.2f}, fa_sn {np.median(sn[c10 & sharp]):.2f}')
    say(f'- not sharp in cell: Ln {np.median(ln_all[c10 & soft]):+.2f}, fa_sn {np.median(sn[c10 & soft]):.2f}')
    bad = LV['abs-frozen'] & soft
    if bad.any():
        say(
            f'- not sharp at level (abs-frozen, {int(bad.sum())} frames): Ln {np.median(ln_all[bad]):+.2f}, fa_sn {np.median(sn[bad]):.2f}'
        )
    say()

    # ---- operating point: reach at the threshold that gives purity <= 2 % at N >= 10 ---------------------------------
    say(
        '## Operating point: smallest Fusion threshold (grid step 0.005, 0.50 .. 0.995) with purity <= 2 % among the N >= 10 frames at or above it (>= 10 frames)'
    )
    say()
    say(
        'Descriptive: the threshold is chosen on these rows (in-sample), reach and purity are then read with it fixed (CI over burst resamples). It shows how much reach each score keeps at the purity target, whatever its calibration.'
    )
    say()
    say('| score | threshold | reach N>=10 | purity N>=10 (n) | reach pooled | purity pooled (n) |')
    say('|---|---|---|---|---|---|')
    m10 = n >= 10 - 1e-6
    allm = np.ones(len(y), bool)
    for k in order[:-1]:
        t_op = None
        for t in np.arange(0.5, 0.9951, 0.005):
            at = m10 & (P[k] >= t)
            if at.sum() >= 10 and (soft & at).sum() / at.sum() <= PUR_TARGET:
                t_op = t
                break
        if t_op is None:
            say(f'| {k} | none | n/a | n/a | n/a | n/a |')
            continue
        lvl = P[k] >= t_op
        r10, p10 = level_stats(W, m10, lvl, sharp, soft)
        rp, pp = level_stats(W, allm, lvl, sharp, soft)
        f = lambda s, d_=2: f'{DL.fmt(s[0], *DL.ci(s[1]), d=d_)}'
        say(f'| {k} | {t_op:.3f} | {f(r10)} | {f(p10)} (n {p10[2]}) | {f(rp)} | {f(pp)} (n {pp[2]}) |')
    say()

    # ---- keep rules -----------------------------------------------------------------------------------------------
    say('## Keep rules of plan T4 and the purity rule (against stored merged5; also against abs-frozen)')
    say()
    m710 = DL.N_BANDS[1][1](n)
    c10h = [mk for lab, mk in cl if lab == 'N>=10, ISO >=6400'][0]
    for k in ('R0', 'R1', 'R2', 'R3'):
        _, _, dfp = st['pooled']
        _, _, dfm = st['5.6<N<10']
        c10lab = 'N>=10, ISO >=6400'
        _, _, dfc = st[c10lab]
        nm, w, B = WB[k]
        newj = [j for j, nmj in enumerate(nm) if nmj in ('G', 'G x Ln')]
        wi = ', '.join(
            f'{nm[j]} {w[j]:+.3f} CI [{DL.ci(B[:, j])[0]:+.3f}, {DL.ci(B[:, j])[1]:+.3f}] excludes 0: {"yes" if (DL.ci(B[:, j])[0] > 0 or DL.ci(B[:, j])[1] < 0) else "no"}'
            for j in newj
        ) or ('no new weight' + (' (the ln z2_exp weights are in its table)' if k == 'R3' else ''))
        o, _, c = level_stats(W, m10, LV[k], sharp, soft)[1]
        pur_ref = level_stats(W, m10, LV['abs-frozen'], sharp, soft)[1]
        say(
            f'- {k}: pooled dAUC vs stored {DL.fmt(*dfp[(k, "stored")], sign=True)} (rule: CI lower >= -0.003); f/10 ISO>=6400 dAUC vs stored {DL.fmt(*dfc[(k, "stored")], sign=True)} (rule: > 0); 5.6<N<10 dAUC vs stored {DL.fmt(*dfm[(k, "stored")], sign=True)} (rule: drop <= 0.005); purity at N>=10, level >= 0.9: {o * 100:.1f} % (n {c}; abs-frozen {pur_ref[0] * 100:.1f} %; rule <= 2 %); {wi}'
        )
    say()
    say(
        'Flag: the f/10, ISO >= 6400 cell has few graded-not-sharp frames (18, 4 bursts); every AUC and purity there is wide.'
    )
    say(
        'Flag: the refits are out-of-fold, the frozen baselines (stored, abs-frozen) are not (coefficients fitted on these rows); R0s is the like-for-like refit baseline.'
    )
    say(
        'Flag: every f/10 row carries the extender, so G is confounded with the extender and with N (one N value above 7.1).'
    )
    say(f'Total run time {time.time() - t_start:.0f} s')
    DL.save('t4_fusion.md')


if __name__ == '__main__':
    main()
