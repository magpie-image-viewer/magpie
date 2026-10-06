# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Step 2: RAW-only candidates v3a, v3b, v3c, v3s against the baselines v1 total, r2post_v2 alone, J5 (shipped) and J5
refit, AUC with a burst bootstrap, paired differences, pooled and per ISO band.

Usage: step2.py <domain> <lambda> [resamples]
  domain  d854       fit and test LOBO on the 854 study frames, target a (sharp vs rest)
          dtile      fit and test LOBO on the labelled round-2 tiles (sharp 1 / soft 0, mid dropped)
          x854tile   fit on all 854 frames (target a), score the labelled tiles
          xtile854   fit on all labelled tiles, score the 854 frames (target a)
Writes $V3_OUT/step2_<domain>_l<lambda>.md and .npz (scores). Labels are the user's own human grades / picks."""

import os
import sys
import time

import numpy as np

import v3lib as L

DOM, LAM = sys.argv[1], float(sys.argv[2])
NB = int(sys.argv[3]) if len(sys.argv) > 3 else 2000
OUT = []


def say(s=''):
    OUT.append(s)
    print(s, flush=True)


def jx(D):
    return np.stack([D[k] for k in L.JPEG], 1)


def main():
    t0 = time.time()
    D8, T = L.load854(), L.loadtiles()
    le0 = float(np.nanmedian(D8['sig_log2_el']))
    tl = np.isfinite(T['y'])
    if DOM in ('d854', 'xtile854'):
        E, y, lab = D8, D8['y_a'], np.ones(D8['n'], bool)
    else:
        E, y, lab = T, T['y'], tl
    grp = E['group']
    iso = E['iso']
    S = {}
    S['v1_tot'] = E['v1_tot']
    S['v2_r2post'] = E['r2post_v2']
    S['J5_fixed'] = E['j5_tot']
    S['v2m1'] = E['v2m1_post']  # v2 with the documented bands (REF 3-6, B2 11-18), separate column, v2 unchanged
    ref1, ref2 = E['lum_r2post'][lab], E['r2post_v2'][lab]
    S['v3s'] = L.switch_v3s(E, ref1, ref2)
    designs = {nm: L.design_v3(E, nm, le0) for nm in ('v3a', 'v3b', 'v3c')}
    if DOM in ('d854', 'dtile'):
        S['J5_refit'] = L.lobo(jx(E), y, grp, LAM, lab)
        for nm, (X, _) in designs.items():
            S[nm] = L.lobo(X, y, grp, LAM, lab)
    else:
        src = D8 if DOM == 'x854tile' else T
        ysrc = src['y_a'] if DOM == 'x854tile' else src['y']
        msrc = np.ones(src['n'], bool) if DOM == 'x854tile' else np.isfinite(src['y'])
        S['J5_refit'] = L.fit_score(jx(src)[msrc], ysrc[msrc], jx(E), LAM)
        for nm in designs:
            Xs, _ = L.design_v3(src, nm, le0)
            S[nm] = L.fit_score(Xs[msrc], ysrc[msrc], designs[nm][0], LAM)
    names = ['J5_fixed', 'J5_refit', 'v1_tot', 'v2_r2post', 'v2m1', 'v3s', 'v3a', 'v3b', 'v3c']
    pairs = []
    for x in ('v3a', 'v3b', 'v3c', 'v3s'):
        pairs += [(x, 'v1_tot'), (x, 'v2_r2post'), (x, 'J5_refit')]
    pairs += [(x, 'J5_fixed') for x in ('v3a', 'v3c')] + [
        ('v3b', 'v3a'),
        ('v3c', 'v3a'),
        ('v3c', 'v3b'),
        ('v2_r2post', 'v1_tot'),
        ('v2m1', 'v1_tot'),
        ('v2m1', 'v2_r2post'),
    ]
    say(
        f'# step 2, domain {DOM}, ridge lambda {LAM:g}, bootstrap {NB} burst resamples, LE0 (log2 electrons centre) {le0:.3f}'
    )
    say()
    desc = {
        'd854': 'LOBO fit and test on the 854 study frames, target a (sharp vs rest), the user\'s grades (human)',
        'dtile': 'LOBO fit and test on the labelled round-2 tiles (sharp 1 / soft 0), the user\'s picks (human). CIRCULAR secondary: the label is the verdict of the picked reading own rank, 22 of 27 soft labels come from JPEG picks',
        'x854tile': 'fit on all 854 frames (target a), scored on the labelled round-2 tiles (human labels both sides)',
        'xtile854': 'fit on all labelled round-2 tiles, scored on the 854 frames (target a)',
    }[DOM]
    say(
        desc
        + '. Rows: '
        + str(int(lab.sum()))
        + f', positives {int((y[lab] == 1).sum())}, negatives {int((y[lab] == 0).sum())}, bursts {len(np.unique(grp[lab]))}.'
    )
    say(
        'J5_fixed: shipped coefficients (fitted on the 854 rows, so in-sample there; out of sample on tiles). J5_refit: J5 inputs refit like the candidates. v1_tot: merged4 RAW proxy (uses the JPEG fa_sn through Ln). v3s: v2 where state detail and ISO >= 6400, else v1 lum_r2post, each as a percentile within the scored rows. Candidates v3a-c use no JPEG input.'
    )
    say()
    RS = L.resamples(grp[lab], NB)
    masks = [('pooled', np.ones(int(lab.sum()), bool))] + [(n, f(iso[lab])) for n, f in L.BANDS]
    Sl = {k: v[lab] for k, v in S.items()}
    yl, gl = y[lab], grp[lab]
    say('| condition | rows | pos | neg | bursts | ' + ' | '.join(names) + ' |')
    say('|' + '---|' * (5 + len(names)))
    allst = []
    for lbl, mk in masks:
        npos, nneg = int((yl[mk] == 1).sum()), int((yl[mk] == 0).sum())
        if npos < 5 or nneg < 3:
            say(
                f'| {lbl} | {int(mk.sum())} | {npos} | {nneg} | {len(np.unique(gl[mk]))} | '
                + ' | '.join(['counts only'] * len(names))
                + ' |'
            )
            allst.append(None)
            continue
        st = L.cond_stats(Sl, yl, mk, RS, names, pairs)
        allst.append(st)
        obs, cis, _ = st
        say(
            f'| {lbl} | {int(mk.sum())} | {npos} | {nneg} | {len(np.unique(gl[mk]))} | '
            + ' | '.join(L.f3(obs[k], *cis[k]) for k in names)
            + ' |'
        )
    say()
    say('Paired AUC differences (a - b, same rows, burst bootstrap 95 % CI)')
    say()
    say('| condition | ' + ' | '.join(f'{a} - {b}' for a, b in pairs) + ' |')
    say('|' + '---|' * (1 + len(pairs)))
    for (lbl, mk), st in zip(masks, allst):
        if st is None:
            say(f'| {lbl} | ' + ' | '.join(['counts only'] * len(pairs)) + ' |')
        else:
            say(f'| {lbl} | ' + ' | '.join(L.f3(*st[2][p]) for p in pairs) + ' |')
    say()
    if DOM in ('d854', 'dtile'):
        say('Standardised weights of the full-data fit (all labelled rows, same lambda; weights per sd of the input):')
        say()
        for nm, (X, cn) in designs.items():
            a, _ = L.zs(X[lab], X[lab])
            w = L.fit(a, y[lab], LAM)
            say(f'- {nm}: bias {w[0]:+.2f}; ' + ', '.join(f'{c} {v:+.2f}' for c, v in zip(cn, w[1:])))
        say()
    np.savez(os.path.join(L.V3, f'step2_{DOM}_l{LAM:g}.npz'), lab=lab, y=y, **S)
    open(os.path.join(L.V3, f'step2_{DOM}_l{LAM:g}.md'), 'w').write('\n'.join(OUT) + '\n')
    say(f'time {time.time() - t0:.0f} s')


if __name__ == '__main__':
    main()
