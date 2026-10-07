# THROWAWAY spike code (diffraction T2, 2026-10-07). Not runtime. numpy only.
"""T2 of the diffraction plan: width correction of the JPEG readings, coefficients frozen.

Corrected inputs (dlib.py: width_fix, es_fix, ob_fix; steepness -> width -> quadrature -> steepness, plan section 2):
  fa_tile75 (the box steepness), r_es_c50 and r_es_n50 (both, because lib_p's two steepness weights nearly cancel),
  r_ob_q25 (half-resolution px, Airy sigma and floor halved).
Frozen scores recomputed: lib_p (cppmodel DEFAULT on the corrected r_ features), fa_p (its stored logit plus the lib-model
logit increment of the correction: fa_p cannot be rebuilt from its parts, which are not in the table), J5 (merged.J5 on
fa_p_c and fa_tile75_c), the Fusion (merged5 MAIN, frozen) with JPEG inputs corrected (F jpeg), RAW Detail corrected as in
T1 (F raw) or both (F all). hf_snr / lum_z2_log10 are not corrected (detection SNRs, plan section 2); the DoG-band offset of
fa_p is not applied (band unknown here). Anchors: abs (plan) and ref (mapped to f/7.1), see dlib.py.
Reports: pooled and banded AUC with paired differences vs the stored reading, the N x ISO cell tables (reach among sharp of
J5 >= 0.9, J5 >= 0.7, Fusion >= 0.9, lib_p >= 0.80 (library sharp), and level purity = share graded not sharp among frames
at the level), all with burst-bootstrap CIs (paired where a difference is shown). Labels: user HUMAN grades, target a.
Kill: purity at N >= 10 drops more than 5 points, or the pooled AUC falls.
Output: $DIFFR_OUT/t2_jpeg.md. Usage: t2_jpeg.py"""

import numpy as np

import dlib as DL
import v3lib as L

say = DL.say


def weights(RS, n):
    return np.array([np.bincount(idx, minlength=n) for idx in RS], float)


def ratio(W, num_mask, den_mask):
    """per-draw ratio sum(w num) / sum(w den) -> (observed, draws)"""
    num, den = W @ num_mask.astype(float), W @ den_mask.astype(float)
    with np.errstate(invalid='ignore', divide='ignore'):
        d = np.where(den > 0, num / den, np.nan)
    o = num_mask.sum() / den_mask.sum() if den_mask.sum() else float('nan')
    return o, d


def main():
    D = DL.load()
    y = D['y_a']
    n, iso, grp = D['fnum'], D['iso'], D['group']
    RS = L.resamples(grp, DL.NB)
    W = weights(RS, len(y))
    pitch = D['pitch_um']
    sa = D['s_airy_px']
    sa_ref = DL.s_airy_of(np.full(len(n), DL.N_REF), pitch)
    say(f'# T2: width correction of the JPEG readings, frozen coefficients, {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Frames {D["n"]} (graded sharp {int(y.sum())}, not sharp {int((1 - y).sum())}), bursts {len(np.unique(grp))}. Labels: user HUMAN grades.'
    )
    say(
        f'Floor s_min {DL.S_MIN:.3f} sensor px (OLPF 0.5 inferred + pixel 0.29). s_airy (median): '
        + ', '.join(f'f/{u:g} {np.median(sa[n == u]):.3f} px' for u in np.unique(n))
    )
    say()

    es75, esc, esn, ob = D['fa_tile75'], D['r_es_c50'], D['r_es_n50'], D['r_ob_q25']
    z0 = DL.lib_logit(esc, esn, ob)
    chk = np.abs(DL.sigmoid(z0) - D['r_p_sharp']).max()
    say(f'Check: lib_p rebuilt from r_es_c50, r_es_n50, r_ob_q25 vs stored r_p_sharp: max |diff| {chk:.2e}')

    V = {}  # variant -> dict of readings
    for name, ref in (('base', None), ('abs', 'abs'), ('ref', 'ref')):
        if ref is None:
            t75, c50, n50, o = es75, esc, esn, ob
        else:
            sr = sa_ref if ref == 'ref' else None
            t75, c50, n50 = (DL.es_fix(x, sa, sr) for x in (es75, esc, esn))
            o = DL.ob_fix(ob, sa, sr)
        zc = DL.lib_logit(c50, n50, o)
        libp = DL.sigmoid(zc)
        fap = DL.sigmoid(DL.logit_p(D['fa_p']) + (zc - z0))
        j5 = DL.sigmoid(DL.j5_logit(fap, t75))
        if ref is None:
            r2c = D['lum_r2post']
        else:
            d_abs = D['delta_r2']
            d = d_abs if ref == 'abs' else d_abs - DL.delta_r2_of(np.full(len(n), DL.N_REF), pitch)
            r2c = DL.posterior(D['v1_r2_hat'] - d, D['v1_var_r2'])
        fus = lambda p_, t_, r_: DL.sigmoid(DL.fusion_logit(p_, t_, r_, D['lum_z2_log10'], D['fa_sn']))
        V[name] = dict(
            tile75=t75, es_c50=c50, es_n50=n50, ob_q25=o, lib_p=libp, fa_p=fap, J5=j5,
            v1=r2c,
            F_jpeg=fus(fap, t75, D['lum_r2post']),
            F_raw=fus(D['fa_p'], es75, r2c),
            F_all=fus(fap, t75, r2c),
        )  # fmt: skip
    # sanity: base Fusion equals merged5 on stored inputs
    from field import merged

    ch = max(
        abs(
            V['base']['F_all'][i]
            - merged.score({k: D[k][i] for k in ('fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'fa_sn')})
        )
        for i in range(0, len(y), 17)
    )
    say(f'Check: frozen Fusion rebuilt vs field.merged.score on every 17th row: max |diff| {ch:.2e}')
    say()
    say(
        'Median of the readings per N (all rows): tile75, es_c50, ob_q25 (half px), lib_p, J5, Fusion (stored / abs / ref)'
    )
    for u in np.unique(n):
        m = n == u
        say(
            f'- f/{u:g} ({int(m.sum())}): '
            + '; '.join(
                f'{k} ' + ' / '.join(f'{np.nanmedian(V[v][k][m]):.3f}' for v in ('base', 'abs', 'ref'))
                for k in ('tile75', 'es_c50', 'ob_q25', 'lib_p', 'J5', 'F_all')
            )
        )
    say()

    # ---- AUC ------------------------------------------------------------------------------------------------------
    def sc(arr, neg=False):
        a = -arr if neg else arr
        return np.where(np.isfinite(a), a, np.nanmin(a) - 1.0)

    S, pairs = {}, []
    order = ('tile75', 'es_c50', 'ob_q25', 'lib_p', 'fa_p', 'J5', 'v1', 'F_jpeg', 'F_raw', 'F_all')
    for k in order:
        for v in ('base', 'abs', 'ref'):
            S[f'{k} {v}'] = sc(V[v][k], neg=(k == 'ob_q25'))
        pairs += [(f'{k} abs', f'{k} base'), (f'{k} ref', f'{k} base')]
    names = list(S)
    masks = [('pooled', np.ones(len(y), bool))] + [(nl, nf(n)) for nl, nf in DL.N_BANDS if nf(n).any()]
    masks += [(il, ifn(iso)) for il, ifn in DL.ISO_BANDS]
    st = {lab: L.cond_stats(S, y, mk, RS, names, pairs) for lab, mk in masks}
    for form, ks in (('Single readings', order[:7]), ('Fusion (frozen merged5)', order[7:])):
        say(f'## AUC, {form}: stored, and paired change of abs / ref against stored (burst bootstrap CI)')
        say()
        say('| reading | ' + ' | '.join(f'{lab} stored | abs - stored | ref - stored' for lab, _ in masks) + ' |')
        say('|' + '---|' * (1 + 3 * len(masks)))
        for k in ks:
            cs = []
            for lab, _ in masks:
                obs, cis, df = st[lab]
                cs += [
                    L.f3(obs[f'{k} base'], *cis[f'{k} base']),
                    DL.fmt(*df[(f'{k} abs', f'{k} base')], sign=True),
                    DL.fmt(*df[(f'{k} ref', f'{k} base')], sign=True),
                ]
            say(f'| {k} | ' + ' | '.join(cs) + ' |')
        say()
    say(
        'Rows per column: '
        + ', '.join(
            f'{lab} {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, neg {int((y[mk] == 0).sum())}, bursts {DL.bursts(grp, mk)})'
            for lab, mk in masks
        )
    )
    say()

    # ---- cell tables ----------------------------------------------------------------------------------------------
    cl = DL.cells(n, iso)
    meas = [
        ('J5 >= 0.9', 'J5', 0.9),
        ('J5 >= 0.7', 'J5', 0.7),
        ('Fusion >= 0.9', 'F_all', 0.9),
        ('lib_p >= 0.80', 'lib_p', 0.80),
    ]
    say('## Cells (N band x ISO band): rows, sharp, not sharp, bursts')
    say()
    say('| cell | rows | sharp | not sharp | bursts |')
    say('|---|---|---|---|---|')
    for lab, mk in cl:
        say(
            f'| {lab} | {int(mk.sum())} | {int((y[mk] == 1).sum())} | {int((y[mk] == 0).sum())} | {DL.bursts(grp, mk)} |'
        )
    say()
    sharp, soft = y == 1, y == 0
    purity_drop = {}
    for title, kind in (
        ('Reach: share of the graded-sharp frames at the level', 'reach'),
        ('Purity: share graded not sharp among the frames at the level (n at level in brackets)', 'purity'),
    ):
        for mlab, key, thr in meas:
            say(f'## {title}: {mlab}')
            say()
            say('| cell | stored | abs [paired change CI] | ref [paired change CI] |')
            say('|---|---|---|---|')
            for lab, mk in cl + [
                ('N>=10 (all ISO)', DL.N_BANDS[2][1](n)),
                ('5.6<N<10 (all ISO)', DL.N_BANDS[1][1](n)),
                ('pooled', np.ones(len(y), bool)),
            ]:
                row, base = [], None
                for v in ('base', 'abs', 'ref'):
                    lvl = V[v][key] >= thr
                    if kind == 'reach':
                        o, d = ratio(W, mk & sharp & lvl, mk & sharp)
                        cnt = int((mk & sharp).sum())
                    else:
                        o, d = ratio(W, mk & soft & lvl, mk & lvl)
                        cnt = int((mk & lvl).sum())
                    if v == 'base':
                        base = (o, d)
                        row.append(f'{DL.fmt(o, *DL.ci(d), d=2)} (n {cnt})')
                    else:
                        diff = d - base[1]
                        row.append(
                            f'{DL.fmt(o, *DL.ci(d), d=2)} (n {cnt}); {DL.fmt(o - base[0], *DL.ci(diff), d=2, sign=True)}'
                        )
                        if kind == 'purity' and lab == 'N>=10 (all ISO)' and key in ('J5', 'F_all') and thr == 0.9:
                            purity_drop[(key, v)] = (o - base[0], DL.ci(diff))
                say(f'| {lab} | ' + ' | '.join(row) + ' |')
            say()
    say('## Kill rules')
    say()
    for v in ('abs', 'ref'):
        o, c, df = st['pooled'][0], st['pooled'][1], st['pooled'][2]
        for k in ('J5', 'F_all', 'lib_p'):
            d = df[(f'{k} {v}', f'{k} base')]
            say(
                f'- {v}: pooled AUC {k} change {DL.fmt(*d, sign=True)} -> {("falls beyond the CI" if d[2] < 0 else "point < 0 but CI includes 0") if d[0] < 0 else "does not fall"}'
            )
        for key in ('J5', 'F_all'):
            if (key, v) in purity_drop:
                d, c = purity_drop[(key, v)]
                say(
                    f'- {v}: purity of {key} >= 0.9 at N >= 10 (all ISO) (share graded not sharp) changes {d * 100:+.1f} points (CI {c[0] * 100:+.1f}, {c[1] * 100:+.1f}) -> {"PURITY DROP > 5 points" if d > 0.05 else "no purity drop beyond 5 points"}'
                )
    say()
    say(
        'Flag: the f/10, ISO >= 6400 cell has few graded-not-sharp frames (18, 4 bursts); every purity and AUC there is wide.'
    )
    DL.save('t2_jpeg.md')


if __name__ == '__main__':
    main()
