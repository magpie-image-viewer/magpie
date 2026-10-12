# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. HUMAN grades (the 854 set, 835 usable rows).
"""RAW Box shrink refit, step 2 on the 854 set: the merged10 Fusion form refitted on the RAW Box features of the runtime
(f854.csv of 2026-10-12-shrink-refit-run.py: rb0_* shrink off, rb1_* shrink on), leave one burst out for the evaluation,
then the final fit on all rows (the constants to ship: MAIN of field/merged.py and the Noise Ceiling s0 * 2^hi).

Models (all scored on the same 835 rows):
  ship      the shipped MAIN constants (merged10b) on the runtime pruned inputs rb0 (not out of fold: they saw these rows)
  feat      LOBO refit on rb_feat.csv (the box rows merged10 was fitted on; reproduces the merged10 note)
  old       LOBO refit on rb0 (the runtime's pruned RAW Box as af_field computes it today)
  new       LOBO refit on rb1 (RAW Box shrink, k 1)
  new_ship  the final all-row fit on rb1 (in sample, the constants to ship; the like-for-like of 'ship')
Metrics (qlib, merged10-fix protocol): pooled AUC sharp vs rest, within-burst binary / ordinal pair accuracy, top-1;
bootstrap over bursts, 1000 draws, seed 20261006, paired differences. ISO bands < 1600 / 1600-5000 / >= 6400.
Usage: py.sh 2026-10-12-shrink-refit-fit.py f854.csv OUTDIR"""

import csv
import json
import os
import sys

import numpy as np

import m1_models as M1
import p1_fit as P1
import qlib as Q
import t4_fusion as T4
import v3lib as L
from field import cppmodel, merged

KEYS = cppmodel.KEYS + ('es_q75', 'noise_sigma')


def rows_of(path, pre):
    out = {}
    for r in csv.DictReader(open(path)):
        if r['err']:
            continue
        d = {'rc': r[pre + 'rc']}
        d.update({k: r[pre + k] for k in KEYS})
        out[r['path']] = d
    return out


def inputs(S, X, rows):
    fap, t75, sg = P1.corrected(S['D'], rows, 1.0)
    Xv = X.copy()
    Xv[:, 0], Xv[:, 1] = fap, t75
    return Xv, sg


def fixed_logit(Xv, sg, M):
    """merged.logit of the main model in numpy for constants M (MAIN form); rows without a RAW sigma get the median sigma,
    as the fit does"""
    sn = np.where(np.isfinite(sg), sg, np.nanmedian(sg))
    ln = np.clip(np.log2(np.maximum(sn, 1e-6) / M['s0']), M['lo'], M['hi'])
    s = M['bias'] + M['w_noise'] * ln
    for j, (k, w, wl, med, mu, sd) in enumerate(M['terms']):
        x = np.where(np.isfinite(Xv[:, j]), Xv[:, j], med)
        z = np.clip((x - mu) / sd, -6, 6)
        s = s + (w + wl * ln) * z
    return s


def main_dict(f):
    terms = tuple(
        (nm, float(f.w[1 + j]), float(f.w[1 + f.k + j]), float(f.med[j]), float(f.mu[j]), float(f.sd[j]))
        for j, nm in enumerate(P1.NAMES)
    )
    return dict(bias=float(f.w[0]), w_noise=float(f.w[-1]), s0=f.s0, lo=float(f.lo), hi=float(f.hi), terms=terms)


def levels(p, cuts=merged.LEVELS):
    return (p >= cuts[2]).astype(int) + (p >= cuts[1]) + (p >= cuts[0])


def main():
    src, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    lines = []
    say = lambda s='': (print(s, flush=True), lines.append(s))
    S, X, _ = M1.load()
    n = len(X)
    iso, y, grp = S['iso'], S['y_a'], S['grp']
    r_feat = P1.rb_rows()
    r0, r1 = rows_of(src, 'rb0_'), rows_of(src, 'rb1_')
    fr = iso >= 1600
    data = {}
    for nm, rows in (('feat', r_feat), ('old', r0), ('new', r1)):
        Xv, sg = inputs(S, X, rows)
        sn = np.where(np.isfinite(sg), sg, np.nanmedian(sg))
        data[nm] = (Xv, sg, sn)
        say(
            f'{nm}: rows with a RAW Box {int(np.isfinite(sg).sum())}/{n}; no edge tile (fa_tile75 NaN) '
            f'{int((~np.isfinite(Xv[:, 1])).sum())}; no box p {int((~np.isfinite(Xv[:, 0])).sum())}; '
            f'sigma median {np.nanmedian(sg):.3f} p98 {np.nanpercentile(sg, 98):.3f} max {np.nanmax(sg):.3f}; '
            f'fa_p median {np.nanmedian(Xv[:, 0]):.3f}; tile75 median {np.nanmedian(Xv[:, 1]):.3f}'
        )
    # final fits on all rows (ISO >= 1600 fit rows), the constants
    fits = {}
    for nm in ('feat', 'old', 'new'):
        Xv, sg, sn = data[nm]
        fits[nm] = T4.fit_fus(Xv, np.zeros((n, 0)), sn, iso, y, fr)
    M_ship = merged.MAIN
    M_feat = main_dict(fits['feat'])
    dev = max(
        [abs(M_feat[k] - M_ship[k]) for k in ('bias', 'w_noise', 's0', 'lo', 'hi')]
        + [abs(a - b) for t1, t2 in zip(M_feat['terms'], M_ship['terms']) for a, b in zip(t1[1:], t2[1:])]
    )
    say(f'\nprocedure check: final fit on rb_feat.csv vs shipped MAIN, max |difference| of any constant {dev:.3g}')
    M_new = main_dict(fits['new'])
    M_old = main_dict(fits['old'])
    json.dump(dict(new=M_new, old=M_old, feat=M_feat), open(os.path.join(outdir, 'main_fits.json'), 'w'), indent=1)
    for nm, M in (('old (rb0, pruned, runtime path)', M_old), ('new (rb1, shrink k 1)', M_new)):
        say(
            f'\nfinal fit {nm}: s0 {M["s0"]!r} lo {M["lo"]!r} hi {M["hi"]!r}; Noise Ceiling s0*2^hi = {M["s0"] * 2.0 ** M["hi"]!r}'
        )
        say(f'  bias {M["bias"]!r} w_noise {M["w_noise"]!r}')
        for t in M['terms']:
            say(f'  {t!r}')
    ship_nmax = M_ship['s0'] * 2.0 ** M_ship['hi']
    new_nmax = M_new['s0'] * 2.0 ** M_new['hi']
    for nm, nmax in (('old', ship_nmax), ('new', new_nmax)):
        sg = data[nm][1]
        t75 = data[nm][0][:, 1]
        say(
            f'Noise Ceiling {nm} ({nmax:.3f}): rows above {int((sg > nmax).sum())}; no-edge rows above (overnoise) '
            f'{int(((sg > nmax) & ~np.isfinite(t75)).sum())}; ISO >= 1600 fit rows above {int((sg[fr] > nmax).sum())}/{int(fr.sum())}'
        )

    # LOBO logits
    Z = {}
    Z['ship'] = fixed_logit(data['old'][0], data['old'][1], M_ship)
    for nm in ('feat', 'old', 'new'):
        Xv, sg, sn = data[nm]
        Z[nm] = Q.lobo(S, Xv, sn)
    Z['new_ship'] = fixed_logit(data['new'][0], data['new'][1], M_new)
    np.savez(os.path.join(outdir, 'z854.npz'), path=np.array(S['D']['path']), **Z)
    res = Q.evaluate(Z, S, ['old', 'ship'])
    Q.show(res, ['old', 'ship'], f'all rows (n {n}, {len(np.unique(grp))} bursts)')
    for bn, f in L.BANDS:
        mk = f(iso)
        if y[mk].sum() in (0, mk.sum()):
            say(f'\n## {bn}: one class only (n {int(mk.sum())})')
            continue
        r = Q.evaluate(Z, S, ['old', 'ship'], mask=mk)
        Q.show(r, ['old', 'ship'], f'{bn} (n {int(mk.sum())}, {len(np.unique(grp[mk]))} bursts)')
    # levels: LOBO p with the shipped cuts
    g = S['ord']
    say('\nlevels (LEVELS 0.67 / 0.34 / 0.10), LOBO p; grade order ord 0..3 vs level 0..3')
    for nm in ('ship', 'old', 'new', 'new_ship'):
        p = 1 / (1 + np.exp(-np.clip(Z[nm], -30, 30)))
        lv = levels(p)
        ok = g >= 0
        rec = [(lv[ok & (g == k)] == k).mean() for k in range(4) if (ok & (g == k)).any()]
        say(
            f'  {nm:9s} level counts soft..sharp {np.bincount(lv, minlength=4).tolist()}; balanced accuracy {np.mean(rec):.3f}; exact {(lv[ok] == g[ok]).mean():.3f}'
        )
    open(os.path.join(outdir, 'fit854.txt'), 'w').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
