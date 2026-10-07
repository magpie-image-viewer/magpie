# THROWAWAY spike code (diffraction T1, 2026-10-07). Not runtime. numpy only.
"""T1 of the diffraction plan: the physical band correction of RAW Detail (v1).

lum_r2post is recomputed from the stored r2 (v1_r2_hat) and its variance (v1_var_r2) with r2_c = r2 - delta_r2 before the
posterior (prior -1.5, variance 0.25 unchanged), delta_r2 = log10(<D^2>_B2 / <D^2>_REF) of the exact polychromatic MTF at
the frame's N_eff and pitch (meta_diffr.csv, t0_meta.py). Two anchors (dlib header): abs (the plan) and ref (mapped to
f/7.1). Labels: the user's HUMAN grades, target a (sharp). Statistics: burst bootstrap NB resamples, paired differences
on the same draws; ISO bands <1600, 1600-5000, >=6400; N bands <=5.6, 5.6-10 exclusive, >=10.
Output: $DIFFR_OUT/t1_v1.md. Usage: t1_v1.py"""

import numpy as np

import dlib as DL
import v3lib as L

say = DL.say


def med_diff(x, y, mA, mB, RS):
    """median of x over mB minus median over mA (the sharp frames of two N bands), with a burst-bootstrap CI"""
    sel = lambda idx, m: x[idx][m[idx]]
    obs = np.nanmedian(x[mB]) - np.nanmedian(x[mA])
    bs = []
    for idx in RS:
        a, b = sel(idx, mA), sel(idx, mB)
        if len(a) and len(b):
            bs.append(np.nanmedian(b) - np.nanmedian(a))
    return obs, DL.ci(bs)


def main():
    D = DL.load()
    y = D['y_a']
    n, iso, grp = D['fnum'], D['iso'], D['group']
    RS = L.resamples(grp, DL.NB)
    say(f'# T1: physical band correction of RAW Detail (v1), {DL.NB} burst resamples, seed {L.SEED}')
    say()
    say(
        f'Frames {D["n"]} (graded sharp {int(y.sum())}, not sharp {int((1 - y).sum())}), bursts {len(np.unique(grp))}. Labels: user HUMAN grades.'
    )
    say()
    r2hat, v = D['v1_r2_hat'], D['v1_var_r2']
    fin = np.isfinite(r2hat) & np.isfinite(v)
    post0 = DL.posterior(r2hat, v)
    err = np.abs(post0 - D['v1_post'])
    say(
        f'Reproduction of the stored posterior from r2_hat and var_r2: max |diff| {np.nanmax(err):.2e} on {int(fin.sum())} rows; vs lum_r2post max {np.nanmax(np.abs(post0 - D["lum_r2post"])):.2e}'
    )
    say()
    d_abs = D['delta_r2']
    d_ref = d_abs - DL.delta_r2_of(np.full(len(n), DL.N_REF), D['pitch_um'])
    rawfin = np.isfinite(D['v1_r2_raw'])
    say(
        f'Frames whose r2 is not finite (rhat falls back to -3, prior-dominated): {int((~rawfin).sum())}; the correction is applied to rhat of every row, as the code would.'
    )
    say()
    S = {
        'v1 (stored)': D['lum_r2post'],
        'v1 abs': DL.posterior(r2hat - d_abs, v),
        'v1 ref': DL.posterior(r2hat - d_ref, v),
    }
    say(
        'delta_r2 used (median per N, sensor pitch 4.40 um): '
        + ', '.join(
            f'f/{u:g}: abs {np.median(d_abs[n == u]):+.3f}, ref {np.median(d_ref[n == u]):+.3f}' for u in np.unique(n)
        )
    )
    say()
    names = list(S)
    pairs = [('v1 abs', 'v1 (stored)'), ('v1 ref', 'v1 (stored)')]
    say('## Identity check inside an N band, and pooled paired change (AUC, burst bootstrap CI)')
    say()
    say('| rows | n | pos | neg | bursts | AUC stored | AUC abs | dAUC abs [CI] | AUC ref | dAUC ref [CI] | identity |')
    say('|---|---|---|---|---|---|---|---|---|---|---|')
    masks = [('pooled', np.ones(len(y), bool))]
    masks += [(nl, nf(n)) for nl, nf in DL.N_BANDS if nf(n).any()]
    masks += [
        (f'{nl} & {il}', nf(n) & ifn(iso))
        for nl, nf in DL.N_BANDS
        for il, ifn in DL.ISO_BANDS
        if (nf(n) & ifn(iso)).any()
    ]
    res = {}
    for lab, mk in masks:
        obs, cis, df = L.cond_stats(S, y, mk, RS, names, pairs)
        res[lab] = (obs, cis, df)
        ident = max(abs(df[p][0]) for p in pairs) < 0.002
        tag = (
            ''
            if lab == 'pooled'
            else ('n/a' if not np.isfinite(ident) or np.isnan(df[pairs[0]][0]) else 'ok' if ident else 'above 0.002')
        )
        say(
            f'| {lab} | {int(mk.sum())} | {int((y[mk] == 1).sum())} | {int((y[mk] == 0).sum())} | {DL.bursts(grp, mk)} | '
            f'{L.f3(obs["v1 (stored)"], *cis["v1 (stored)"])} | {L.f3(obs["v1 abs"], *cis["v1 abs"])} | {DL.fmt(*df[pairs[0]], sign=True)} | '
            f'{L.f3(obs["v1 ref"], *cis["v1 ref"])} | {DL.fmt(*df[pairs[1]], sign=True)} | {tag} |'
        )
    say()
    pooled = res['pooled'][2]
    kill_p = {p[0]: pooled[p][0] < -0.005 for p in pairs}
    say(
        f'Pooled paired dAUC: abs {DL.fmt(*pooled[pairs[0]], sign=True)}, ref {DL.fmt(*pooled[pairs[1]], sign=True)}; kill rule (point < -0.005): abs {"KILL" if kill_p["v1 abs"] else "no kill"}, ref {"KILL" if kill_p["v1 ref"] else "no kill"}.'
    )
    say()
    say('## Sharp-frame median shift f/7.1 -> f/10 (graded sharp rows; shift = median at f/10 minus median at f/7.1)')
    say()
    mA = (y == 1) & DL.N_BANDS[1][1](n)
    mB = (y == 1) & DL.N_BANDS[2][1](n)
    say('| rows | sharp n f/7.1 | sharp n f/10 | stored | abs | ref |  r2_hat raw: stored | abs | ref |')
    say('|---|---|---|---|---|---|---|---|---|')
    sets = [('all ISO', np.ones(len(y), bool))] + [(il, ifn(iso)) for il, ifn in DL.ISO_BANDS]
    shifts = {}
    over_lines = []
    for lab, im in sets:
        a, b = mA & im, mB & im
        if not (a.any() and b.any()):
            say(f'| {lab} | {int(a.sum())} | {int(b.sum())} | n/a (one N band empty) |||||')
            continue
        cells_ = []
        for arr in (S['v1 (stored)'], S['v1 abs'], S['v1 ref']):
            o, c = med_diff(arr, y, a, b, RS)
            cells_.append(DL.fmt(o, *c, sign=True))
            shifts[(lab, id(arr))] = (o, c)
        raw = []
        for arr in (r2hat, r2hat - d_abs, r2hat - d_ref):
            o, c = med_diff(arr, y, a, b, RS)
            raw.append(DL.fmt(o, *c, sign=True))
        say(f'| {lab} | {int(a.sum())} | {int(b.sum())} | ' + ' | '.join(cells_) + ' | ' + ' | '.join(raw) + ' |')
        if lab == 'all ISO':
            for nm, arr in (('abs', S['v1 abs']), ('ref', S['v1 ref'])):
                o, c = shifts[(lab, id(arr))]
                over = np.isfinite(c[0]) and c[0] > 0
                over_lines.append(
                    f'Over-correction check (all ISO, {nm}): shift {DL.fmt(o, *c, sign=True)}; sign flipped to positive beyond the CI: {"YES (kill)" if over else "no"}.'
                )
    say()
    for t in over_lines:
        say(t)
        say()
    say(
        'Notes: the plan expects the stored shift near -0.062 and the corrected one near +0.013. f/10 rows come from 11 bursts (one lens + 1.4x extender at 700 mm), so a shift here mixes diffraction, the extender and a higher median ISO.'
    )
    DL.save('t1_v1.md')


if __name__ == '__main__':
    main()
