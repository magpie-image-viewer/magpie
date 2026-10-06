# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime. numpy only.
"""Step 3: JPEG scorer slim-down. LOBO ridge refit (lambda 5) of every non-empty subset (31) of the five J5 inputs
(fa_p, es, fa_tile75, fa_hf, fa_ob), AUC with a burst bootstrap and the paired difference against the full five-input refit
on the same rows, pooled and per ISO band.

Usage: step3.py <set> <kind> [resamples]
  set   a      854 frames, target a (sharp vs rest)
        b      854 frames, target b (sharp+slight vs soft+verysoft)
        tile   labelled round-2 tiles (sharp 1 / soft 0); CIRCULAR secondary (label = verdict of the picked reading's own rank)
        tilepick  all round-2 tiles, outcome = user picked a RAW reading (v1/v2) vs the JPEG reading (not circular)
  kind  j5     JPEG-only logistic on the subset (the J5 form)
        m4     Fusion Score form (merged4): the subset plus lum_r2post and lum_z2_log10, with the Ln interaction
               terms (Ln = clipped log2 of fa_sn over the median fa_sn at ISO 1600, merged.MAIN), fa_sn is kept for Ln
Labels are the user's own human grades and picks. Writes $V3_OUT/step3_<set>_<kind>.md."""

import itertools
import os
import sys

import numpy as np

import v3lib as L

SET, KIND = sys.argv[1], sys.argv[2]
NB = int(sys.argv[3]) if len(sys.argv) > 3 else 2000
LAM = 5.0


def lobo_m4(X, Ln, y, groups, lam, rows):
    """leave-one-burst-out logit of the merged form: standardise X on the training rows, add Z * Ln and Ln"""
    oof = np.full(len(y), np.nan)
    for g in np.unique(groups[rows]):
        te = rows & (groups == g)
        tr = rows & ~te
        a, b = L.zs(X[tr], X[te])
        A = np.hstack([a, a * Ln[tr][:, None], Ln[tr][:, None]])
        B = np.hstack([b, b * Ln[te][:, None], Ln[te][:, None]])
        w = L.fit(A, y[tr], lam)
        oof[te] = w[0] + B @ w[1:]
    return oof


def main():
    from field import merged

    if SET in ('a', 'b'):
        E = L.load854()
        y = E['y_a'] if SET == 'a' else E['y_b']
        lab = np.ones(E['n'], bool)
    else:
        E = L.loadtiles()
        if SET == 'tilepick':
            y = np.where(E['pick'] >= 2, 1.0, 0.0)
            lab = np.isin(E['pick'], (1, 2, 3))
        else:
            y = E['y']
            lab = np.isfinite(y)
    grp, iso = E['group'], E['iso']
    s0, lo, hi = merged.MAIN['s0'], merged.MAIN['lo'], merged.MAIN['hi']
    Ln = np.clip(np.log2(np.maximum(E['fa_sn'], 1e-6) / s0), lo, hi)
    Ln = np.where(np.isfinite(Ln), Ln, 0.0)
    v1 = np.stack([E['lum_r2post'], E['lum_z2_log10']], 1)
    subsets = [c for r in range(1, 6) for c in itertools.combinations(range(5), r)]
    S, names = {}, []
    for sub in subsets:
        nm = '+'.join(L.JPEG[i] for i in sub)
        Xj = np.stack([E[L.JPEG[i]] for i in sub], 1)
        if KIND == 'j5':
            S[nm] = L.lobo(Xj, y, grp, LAM, lab)
        else:
            S[nm] = lobo_m4(np.hstack([Xj, v1]), Ln, y, grp, LAM, lab)
        names.append(nm)
    full = '+'.join(L.JPEG)
    Sl = {k: v[lab] for k, v in S.items()}
    yl, gl = y[lab], grp[lab]
    RS = L.resamples(gl, NB)
    pairs = [(n, full) for n in names if n != full]
    masks = [('pooled', np.ones(int(lab.sum()), bool))] + [(n, f(iso[lab])) for n, f in L.BANDS]
    out = [
        f'# step 3, set {SET} ({"854 frames" if SET in ("a", "b") else ("round-2 tiles, outcome RAW picked vs JPEG picked" if SET == "tilepick" else "round-2 tiles, CIRCULAR label")}), form {KIND}, LOBO ridge lambda {LAM:g}, {NB} burst resamples',
        '',
    ]
    out.append(
        f'Rows {int(lab.sum())}, positives {int((yl == 1).sum())}, negatives {int((yl == 0).sum())}, bursts {len(np.unique(gl))}. Subset = which of the five J5 inputs the model uses; full = all five (the reference of every difference).'
    )
    if KIND == 'm4':
        out.append(
            'Fusion Score form: subset + lum_r2post + lum_z2_log10, each with its Ln interaction, plus Ln (fa_sn is always measured for Ln).'
        )
    out.append('')
    stats = []
    for lbl, mk in masks:
        npos, nneg = int((yl[mk] == 1).sum()), int((yl[mk] == 0).sum())
        if npos < 5 or nneg < 3:
            stats.append(None)
            continue
        stats.append(L.cond_stats(Sl, yl, mk, RS, names, pairs))
    hdr = '| subset (size) | ' + ' | '.join(f'{l} AUC | {l} - full' for l, _ in masks) + ' |'
    out += [
        'Rows per condition: '
        + ', '.join(
            f'{l} {int(m.sum())} (pos {int((yl[m] == 1).sum())}, neg {int((yl[m] == 0).sum())})' for l, m in masks
        ),
        '',
        hdr,
        '|' + '---|' * (1 + 2 * len(masks)),
    ]
    order = sorted(range(len(names)), key=lambda i: (-len(subsets[i]), names[i]))
    for i in order:
        nm = names[i]
        cells = []
        for st in stats:
            if st is None:
                cells += ['counts only', 'counts only']
                continue
            obs, cis, df = st
            cells.append(L.f3(obs[nm], *cis[nm]))
            cells.append('(full)' if nm == full else L.f3(*df[(nm, full)]))
        out.append(f'| {nm} ({len(subsets[i])}) | ' + ' | '.join(cells) + ' |')
    out.append('')
    open(os.path.join(L.V3, f'step3_{SET}_{KIND}.md'), 'w').write('\n'.join(out) + '\n')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
