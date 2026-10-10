# THROWAWAY spike code (RAW Edge Width, proposed; 2026-10-10). Not runtime. numpy only.
"""D1 (mask census), D2-D3 (univariate AUC and within-burst pair accuracy), D5 (LOBO Fusion fits M0 / F1 / F2) and D6 (the
FB-like subset) of the RAW Edge Width spike on the 854 set (835 usable rows, human grades, target a = sharp, target b =
sharp or slight). Burst bootstrap 2000, seed 20261006. Needs ew_854.csv of extract.py.

Usage: analyze854.py   Output: $EW_OUT/analyze854.txt and analyze854.json (numbers for checklist.py)."""

import json
import os

import numpy as np

import common as C
import dlib as DL
import v3lib as L

OUT = C.OUT
LINES = []
RES = {}


def say(s=''):
    print(s, flush=True)
    LINES.append(str(s))


def f3(o, lo, hi, d=3):
    return 'n/a' if not np.isfinite(o) else f'{o:.{d}f} [{lo:.{d}f}, {hi:.{d}f}]'


def fd(t, d=3):
    o, lo, hi = t
    return 'n/a' if not np.isfinite(o) else f'{o:+.{d}f} [{lo:+.{d}f}, {hi:+.{d}f}]'


def masks(S, sets):
    """(label, mask) list: for each set name the pooled rows and the ISO bands that hold both classes"""
    iso = S['iso']
    out = []
    for nm, base in sets:
        out.append((f'{nm} pooled', base))
        for lab, fn in L.BANDS:
            m = base & fn(iso)
            if m.sum():
                out.append((f'{nm} {lab}', m))
    return out


# ---- D1 -----------------------------------------------------------------------------------------------------------
def d1(S, E):
    iso = S['iso']
    say('## D1 Mask census, 854 set (835 usable rows), zone = AF box window\n')
    say(
        'states of the zone mask per ISO band (edge: core share <= 0.5; texture: core share > 0.5; none: no core or too few'
    )
    say('blocks; lowsnr: inversion failed; missing: no reading):\n')
    for lab, fn in L.BANDS:
        m = fn(iso)
        c = {k: int((E['state'][m] == k).sum()) for k in ('none', 'texture', 'edge', 'lowsnr', 'missing')}
        say(f'- {lab}: n {int(m.sum())}: ' + ', '.join(f'{k} {v}' for k, v in c.items()))
    say('\nfalse share of the confirmed pixels (opposed pairs / aligned pairs at the chosen t) and core size:\n')
    for lab, fn in L.BANDS:
        m = fn(iso) & np.isfinite(E['fdr'])
        f, nc, sh = E['fdr'][m], E['n_core'][m], E['share'][m]
        say(
            f'- {lab}: fdr median {np.median(f):.4f}, p95 {np.percentile(f, 95):.4f}, max {f.max():.4f}; core px median '
            f'{np.median(nc):.0f} [p5 {np.percentile(nc, 5):.0f}, p95 {np.percentile(nc, 95):.0f}]; core share median '
            f'{np.median(sh):.3f}'
        )
    say(
        '\norientation of the core gradient axis (18 bins of 10 degrees; vertical axis = gradient across rows, the signature'
    )
    say(
        'of row pattern noise, bins 8-10; horizontal axis bins 17, 0, 1; uniform expectation 0.167 each), share of core px,'
    )
    say('summed over zones; weak-core zones (core < 500 px) apart:\n')
    for lab, fn in L.BANDS:
        for nm, mm in (('all', fn(iso)), ('core<500', fn(iso) & (E['n_core'] < 500))):
            if not mm.sum():
                continue
            a = np.nansum(E['ang'][mm], 0)
            t = a.sum()
            if t <= 0:
                continue
            say(
                f'- {lab} {nm} (zones {int(mm.sum())}, core px {int(t)}): vertical-axis {a[[8, 9, 10]].sum() / t:.3f}, '
                f'horizontal-axis {a[[17, 0, 1]].sum() / t:.3f}'
            )
    say()


# ---- D2 / D3 ------------------------------------------------------------------------------------------------------
def d23(S, E, mu0, tau0, RS, P):
    iso = S['iso']
    n = S['n']
    sc = {
        'xE_eb': C.xe(E['y'], E['se'], mu0, tau0),
        'xE_p0': C.xe(E['y'], E['se'], ew_mu(), ew_tau()),
        'v1': S['D']['lum_r2post'],
        'tile75': S['D']['fa_tile75'],
    }
    RES['scores'] = list(sc)
    say('## D2-D3 Univariate AUC and within-burst pair accuracy, 854 set\n')
    say(f'EB prior (mu0 = median y of the readings, tau0^2 = var(y) - mean(se^2)): mu0 {mu0:.3f}, tau0 {tau0:.3f}')
    say('(log2 sensor px). p0 prior: the prototype constants mu0 log2 1.6, tau0 1. x_E = minus the posterior mean.')
    say(
        'v1 = stored lum_r2post, tile75 = fa_tile75 (JPEG edge). Higher = sharper for all four. Rows without a finite score'
    )
    say('are dropped from that score only; counts below are rows with all four finite.\n')
    ok = np.all([np.isfinite(v) for v in sc.values()], 0)
    S2 = {k: np.where(ok, v, np.nan) for k, v in sc.items()}
    # univariate AUC: AUC of nan rows is wrong; use finite rows
    base = ok.copy()
    for tgt in ('y_a', 'y_b'):
        y = S[tgt]
        say(
            f'### target {"a (sharp)" if tgt == "y_a" else "b (sharp or slight)"}, AUC [95 % CI], bursts bootstrapped\n'
        )
        for lab, mk in masks(S, [('854', base)]):
            if len(np.unique(y[mk])) < 2:
                say(f'- {lab}: rows {int(mk.sum())}: one class only')
                continue
            obs, cis, df = L.cond_stats(
                sc, y, mk, RS, list(sc), [('xE_eb', 'v1'), ('xE_eb', 'tile75'), ('xE_eb', 'xE_p0')]
            )
            say(f'- {lab}: rows {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, bursts {DL.bursts(S["grp"], mk)})')
            for k in sc:
                say(f'    {k}: {f3(obs[k], *cis[k])}')
            for pr, d in df.items():
                say(f'    {pr[0]} - {pr[1]}: {fd(d)}')
            if tgt == 'y_a':
                RES.setdefault('auc_a', {})[lab] = {k: [obs[k], *cis[k]] for k in sc}
                RES['auc_a'][lab]['d_v1'] = list(df[('xE_eb', 'v1')])
                RES['auc_a'][lab]['d_tile75'] = list(df[('xE_eb', 'tile75')])
        say()
    # edge state only
    say('### x_E AUC (target a) by state, rows with state edge only (reading from a real edge mask)\n')
    for lab, mk in masks(S, [('edge-state', base & (E['state'] == 'edge'))]):
        y = S['y_a']
        if len(np.unique(y[mk])) < 2:
            continue
        obs, cis, df = L.cond_stats(sc, y, mk, RS, ['xE_eb', 'v1', 'tile75'], [('xE_eb', 'v1')])
        say(
            f'- {lab}: rows {int(mk.sum())}: xE_eb {f3(obs["xE_eb"], *cis["xE_eb"])}; v1 {f3(obs["v1"], *cis["v1"])}; '
            f'tile75 {f3(obs["tile75"], *cis["tile75"])}'
        )
    say()
    # coverage
    say(
        '### Coverage (share of rows with state edge or texture, a finite reading) and the share of state edge, per ISO band\n'
    )
    for lab, fn in L.BANDS:
        m = fn(iso)
        cov = np.isfinite(E['y'][m]).mean()
        say(f'- {lab}: rows {int(m.sum())}: coverage {cov:.3f}, state edge {np.mean(E["state"][m] == "edge"):.3f}')
    say()
    # pair accuracy
    say(
        '### Within-burst pair accuracy (pairs of different human grade in one burst; a pair is right when the sharper grade'
    )
    say('has the higher score; ties count half), [95 % CI] burst bootstrap\n')
    for lab, mk in masks(S, [('854', base)]):
        obs, cis, df, npr = C.pair_stats(
            P, S2, mk, RS, list(sc), [('xE_eb', 'v1'), ('xE_eb', 'tile75'), ('xE_eb', 'xE_p0')]
        )
        if npr == 0:
            continue
        say(f'- {lab}: pairs {npr}')
        for k in sc:
            say(f'    {k}: {f3(obs[k], *cis[k])}')
        for pr, d in df.items():
            say(f'    {pr[0]} - {pr[1]}: {fd(d)}')
        RES.setdefault('pairacc', {})[lab] = dict(n=npr, **{k: [obs[k], *cis[k]] for k in sc})
    say()


def ew_mu():
    import ew

    return ew.MU0


def ew_tau():
    import ew

    return ew.TAU0


# ---- D5 -----------------------------------------------------------------------------------------------------------
def d5(S, E, mu0, tau0, RS, P):
    iso = S['iso']
    fitrows = iso >= 1600
    xe_col = C.xe(E['y'], E['se'], mu0, tau0)
    say('## D5 Leave-one-burst-out Fusion fits (ridge lambda 5, fitted on ISO >= 1600 rows, scored on all rows)\n')
    say(
        'M0 = the merged8 form (fa_p, fa_tile75, lum_r2post, lum_z2_log10 x (1, Ln), Ln) refit on the Frame Noise inputs of'
    )
    say(
        'refit_fusion.py. F1 = M0 + x_E with its own Ln interaction. F2 = one edge slot, alpha(Ln) = sigmoid((Ln - L0) / D) blends'
    )
    say(
        f'z_fa_tile75 -> z_E; L0 over {C.F2_NL0} points of the Ln range [p2, p98] of the fitted rows, D in {C.F2_D}, picked inside'
    )
    say(f'each fold by {C.F2_INNER}-fold (by burst) out-of-fold log loss. Target a. EB prior for x_E.\n')
    lg, W = C.lobo_models(S, xe_col, fitrows)
    f0, f1, f2 = C.final_models(S, xe_col, fitrows)
    S2 = {k: v for k, v in lg.items()}
    for k, v in lg.items():
        S2[k + '_p'] = C.with_j5(S, v)
    names = ['M0', 'F1', 'F2']
    pairs = [('F1', 'M0'), ('F2', 'M0'), ('F1', 'F2')]
    y = S['y_a']
    sets = [('785 (ISO >= 1600)', fitrows), ('835 (all)', np.ones(S['n'], bool))]
    RES['d5'] = {}
    for tgt in ('y_a', 'y_b'):
        y = S[tgt]
        say(f'### AUC, target {"a" if tgt == "y_a" else "b"}, [95 % CI]; paired differences, burst bootstrap\n')
        for lab, mk in masks(S, sets):
            if len(np.unique(y[mk])) < 2:
                continue
            obs, cis, df = L.cond_stats(S2, y, mk, RS, names, pairs)
            say(f'- {lab}: rows {int(mk.sum())} (pos {int((y[mk] == 1).sum())}, bursts {DL.bursts(S["grp"], mk)})')
            for k in names:
                say(f'    {k}: {f3(obs[k], *cis[k])}')
            for pr, d in df.items():
                say(f'    {pr[0]} - {pr[1]}: {fd(d)}')
            if tgt == 'y_a':
                RES['d5'][lab] = {k: [obs[k], *cis[k]] for k in names}
                for pr, d in df.items():
                    RES['d5'][lab][f'{pr[0]}-{pr[1]}'] = list(d)
        say()
    say('### Within-burst pair accuracy, [95 % CI]\n')
    for lab, mk in masks(S, sets):
        obs, cis, df, npr = C.pair_stats(P, S2, mk, RS, names, pairs)
        if npr == 0:
            continue
        say(f'- {lab}: pairs {npr}')
        for k in names:
            say(f'    {k}: {f3(obs[k], *cis[k])}')
        for pr, d in df.items():
            say(f'    {pr[0]} - {pr[1]}: {fd(d)}')
        RES['d5'].setdefault(lab, {})['pair'] = dict(n=npr, **{k: [obs[k], *cis[k]] for k in names})
    say()
    say(
        f'### Balanced accuracy over the four human grades at the level cuts {C.LEVELS} (rows scored with the p of the model), [95 % CI]\n'
    )
    for lab, mk in masks(S, sets):
        row = []
        for k in names:
            p = S2[k + '_p']
            o = C.balanced_acc(p, S['ord'], mk)
            ci = C.boot_stat(lambda i, p=p: C.balanced_acc(p[i], S['ord'][i], np.ones(len(i), bool)), RS, mk)
            row.append(f'{k} {f3(o, *ci)}')
        say(f'- {lab}: ' + '; '.join(row))
    say()
    say(
        '### Effective weights (w + w\' x Ln in z units) at Ln = lo and hi of each fold, median [min, max] over the folds'
    )
    say(f'(folds {len(W["M0"])})\n')
    nm5 = ['fa_p', 'fa_tile75', 'lum_r2post', 'lum_z2_log10', 'x_E']
    for key, nms in (('M0', nm5[:4]), ('F1', nm5), ('F2', ['fa_p', 'edge slot', 'lum_r2post', 'lum_z2_log10'])):
        say(f'{key}:')
        for i, nm in enumerate(nms):
            lo, hi = W[key][:, i, 0], W[key][:, i, 1]
            say(
                f'  - {nm}: at lo {np.median(lo):+.3f} [{lo.min():+.3f}, {lo.max():+.3f}], at hi {np.median(hi):+.3f} '
                f'[{hi.min():+.3f}, {hi.max():+.3f}], hi - lo {np.median(hi - lo):+.3f}, sign(hi - lo > 0) in '
                f'{int(np.sum(hi - lo > 0))} of {len(lo)} folds'
            )
    say(
        '\nF2 picks per fold (L0, D): D counts '
        + ', '.join(f'{d}: {int(np.sum(np.isclose(W["F2_pick"][:, 1], d)))}' for d in C.F2_D)
        + f'; L0 median {np.median(W["F2_pick"][:, 0]):.2f} [{W["F2_pick"][:, 0].min():.2f}, {W["F2_pick"][:, 0].max():.2f}] (Ln range of the folds: lo {np.median(W["F2_pick"][:, 2]):.2f}, hi {np.median(W["F2_pick"][:, 3]):.2f})'
    )
    say(
        '\nfits on all ISO >= 1600 rows (in-sample): '
        + ', '.join(f'{nm} bias {f.w[0]:+.3f}' for nm, f in (('M0', f0), ('F1', f1)))
        + f'; F2 L0 {f2.L0:.2f}, D {f2.D}'
    )
    RES['W'] = {
        k: [np.median(W[k][:, :, 0], 0).tolist(), np.median(W[k][:, :, 1], 0).tolist()] for k in ('M0', 'F1', 'F2')
    }
    say()
    return S2, lg, f1


# ---- D6 -----------------------------------------------------------------------------------------------------------
def d6(S, E, S2, sc_extra, RS, P):
    iso = S['iso']
    n = S['n']
    t75, v1 = S['D']['fa_tile75'], S['D']['lum_r2post']
    r_t, r_v = np.full(n, np.nan), np.full(n, np.nan)
    for lab, fn in L.BANDS:
        m = np.where(fn(iso))[0]
        for i in m:
            r_t[i] = L.rank_in(t75[m], t75[i])
            r_v[i] = L.rank_in(v1[m], v1[i])
    fb = (r_t >= 0.67) & (r_v < 0.30)
    say(
        '## D6 FB-like subset of the 854 set (defined before scoring: fa_tile75 rank >= 0.67 and lum_r2post rank < 0.30 within the ISO band)\n'
    )
    say(
        f'size {int(fb.sum())} of {n} rows, bursts {DL.bursts(S["grp"], fb)}; grade mix: '
        + ', '.join(f'{g} {int((S["grade"][fb] == g).sum())}' for g in ('sharp', 'slight', 'soft', 'verysoft'))
    )
    for lab, fn in L.BANDS:
        m = fb & fn(iso)
        say(
            f'- {lab}: {int(m.sum())} rows: '
            + ', '.join(f'{g} {int((S["grade"][m] == g).sum())}' for g in ('sharp', 'slight', 'soft', 'verysoft'))
        )
    nonsharp = int((S['y_a'][fb] == 0).sum())
    if nonsharp < 15:
        say(
            f'\nWARNING: only {nonsharp} non-sharp frames in the subset (< 15): the AUC and pair accuracy below are weak evidence.'
        )
    RES['d6'] = dict(size=int(fb.sum()), nonsharp=nonsharp)
    names = ['M0', 'F1', 'F2']
    pairs = [('F1', 'M0'), ('F2', 'M0')]
    SS = dict(S2)
    SS.update(sc_extra)
    say(
        '\nAUC target a, [95 % CI] (scores: LOBO models; xE_eb and v1 univariate), the subset in the ISO >= 1600 and the ISO < 1600 parts together:\n'
    )
    for lab, mk in (
        ('FB-like pooled', fb),
        ('FB-like ISO >= 1600', fb & (iso >= 1600)),
        ('FB-like ISO >= 6400', fb & (iso >= 6400)),
    ):
        y = S['y_a']
        if len(np.unique(y[mk])) < 2:
            say(f'- {lab}: rows {int(mk.sum())}: one class only')
            continue
        obs, cis, df = L.cond_stats(SS, y, mk, RS, names + ['xE_eb', 'v1'], pairs)
        say(f'- {lab}: rows {int(mk.sum())} (pos {int((y[mk] == 1).sum())})')
        for k in names + ['xE_eb', 'v1']:
            say(f'    {k}: {f3(obs[k], *cis[k])}')
        for pr, d in df.items():
            say(f'    {pr[0]} - {pr[1]}: {fd(d)}')
        RES['d6'][lab] = {k: [obs[k], *cis[k]] for k in names + ['xE_eb', 'v1']}
        for pr, d in df.items():
            RES['d6'][lab][f'{pr[0]}-{pr[1]}'] = list(d)
    say('\nwithin-burst pair accuracy in the subset:\n')
    for lab, mk in (('FB-like pooled', fb), ('FB-like ISO >= 6400', fb & (iso >= 6400))):
        obs, cis, df, npr = C.pair_stats(P, SS, mk, RS, names + ['xE_eb', 'v1'], pairs)
        if npr == 0:
            say(f'- {lab}: no pairs')
            continue
        say(f'- {lab}: pairs {npr}')
        for k in names + ['xE_eb', 'v1']:
            say(f'    {k}: {f3(obs[k], *cis[k])}')
        for pr, d in df.items():
            say(f'    {pr[0]} - {pr[1]}: {fd(d)}')
    say()
    say(
        'x_E (EB) by grade in the subset: median '
        + ', '.join(
            f'{g} {np.nanmedian(sc_extra["xE_eb"][fb & (S["grade"] == g)]):.3f} (n {int((fb & (S["grade"] == g)).sum())})'
            for g in ('sharp', 'slight', 'soft', 'verysoft')
            if (fb & (S['grade'] == g)).any()
        )
    )
    say()


def main():
    os.makedirs(OUT, exist_ok=True)
    S = C.load_set()
    rows = C.read_ew('854')
    E = C.join_ew(S, rows)
    mu0, tau0 = C.eb_prior(rows)
    RS = L.resamples(S['grp'], DL.NB)
    P = C.Pairs(S['ord'], S['grp'])
    say(
        '# RAW Edge Width spike, 854 set (human grades); rows %d, bursts %d, bootstrap %d, seed %d\n'
        % (S['n'], len(np.unique(S['grp'])), len(RS), L.SEED)
    )
    d1(S, E)
    d23(S, E, mu0, tau0, RS, P)
    S2, lg, f1 = d5(S, E, mu0, tau0, RS, P)
    sc_extra = {'xE_eb': C.xe(E['y'], E['se'], mu0, tau0), 'v1': S['D']['lum_r2post']}
    d6(S, E, S2, sc_extra, RS, P)
    RES['eb'] = [mu0, tau0]
    open(os.path.join(OUT, 'analyze854.txt'), 'w').write('\n'.join(LINES) + '\n')
    json.dump(RES, open(os.path.join(OUT, 'analyze854.json'), 'w'), indent=1)
    # keep the final F1 inputs for D7
    import pickle

    pickle.dump(dict(mu0=mu0, tau0=tau0), open(os.path.join(OUT, 'eb.pkl'), 'wb'))


if __name__ == '__main__':
    main()
