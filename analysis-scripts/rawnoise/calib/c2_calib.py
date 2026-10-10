# THROWAWAY spike code (Fusion calibration, 2026-10-10). Not runtime. numpy only.
"""Steps 2 and 3: calibration of the Fusion Score on the user's HUMAN four-grade labels of the 854 set (835 decoded rows),
leave one burst out, burst bootstrap 2000 draws (seed 20261006), paired differences.

Scores (all out of fold except SHIP):
  SHIP    merged8 as shipped (frozen MAIN weights; its fit rows are these rows, so it is in-sample)
  M8      the merged8 form refit leave one burst out (lambda 5, ISO >= 1600 rows): the honest version of SHIP
  ART     the round-7 "M0r" artefact: fit on the STORED (old table, no Diffraction Correction) inputs, scored on the corrected ones
  L1      M8 with ridge lambda 1
  ALL     M8 fitted on all rows (not only ISO >= 1600)
  PLATT   M8 recalibrated, logit' = a + b logit + c Ln, nested leave one burst out
  PLATT0  as PLATT without the Ln term
Levels: shipped cuts 0.78 / 0.31 / 0.14 on every score; cuts refitted leave one burst out (balanced accuracy over the grades);
noise-dependent cuts (cut_k(Ln) = a_k + b Ln on the logit scale, b picked per fold on a grid, a_k fitted) on M8 and PLATT0.
Usage: c2_calib.py   Output: stdout (and $FUSCAL_OUT/c2.npz with the scores)"""

import os
import time

import numpy as np

import calib as K
import dlib as DL
import v3lib as L

OUT = os.environ.get('FUSCAL_OUT', '.')
SLOPES = np.round(np.arange(-0.8, 0.81, 0.2), 2)


def main():
    t0 = time.time()
    d = K.load()
    n, iso, y, gi, lab, grp, sn, ln = (len(d['y']), d['iso'], d['y'], d['gi'], d['lab'], d['grp'], d['sn'], d['ln'])
    print(
        'rows %d, graded %d, sharp %d, bursts %d; grades: %s'
        % (
            n,
            lab.sum(),
            int(y[lab].sum()),
            len(np.unique(grp[lab])),
            {k: int((gi == i).sum()) for i, k in enumerate(['verysoft', 'soft', 'slight', 'sharp'])},
        )
    )
    fr = iso >= 1600
    X = d['X']
    print('NaN input rows: %d' % int((~np.isfinite(X).all(1)).sum()))
    z = {}
    z['SHIP'] = DL.fusion_logit(X[:, 0], X[:, 1], X[:, 2], X[:, 3], sn)
    z['M8'] = K.lobo_logit(d, fr)
    print('M8 %.0f s' % (time.time() - t0), flush=True)
    # ART: the inputs the round-7 fit saw
    D = DL.load()
    have = {p: i for i, p in enumerate(D['path'])}
    ix = np.array([have[p] for p in d['path']])
    Xs = np.stack([D['fa_p'][ix], D['fa_tile75'][ix], D['lum_r2post'][ix], D['lum_z2_log10'][ix]], 1)
    z['ART'] = K.lobo_logit(d, fr, 5.0, Xs)
    z['L1'] = K.lobo_logit(d, fr, 1.0)
    z['ALL'] = K.lobo_logit(d, np.ones(n, bool))
    print('variants %.0f s' % (time.time() - t0), flush=True)
    z['PLATT'] = K.platt_nested(d, fr, 5.0, True)
    z['PLATT0'] = K.platt_nested(d, fr, 5.0, False)
    print('platt %.0f s' % (time.time() - t0), flush=True)
    P = {k: K.sig(v) for k, v in z.items()}
    np.savez(os.path.join(OUT, 'c2.npz'), **{k: v for k, v in z.items()})
    B = K.Boot(grp)
    RS = L.resamples(grp, K.NB)
    lnr = d['lnraw']
    t1, t2 = np.nanpercentile(lnr[lab], [100 / 3, 200 / 3])
    subs = (
        [('pooled', lab)]
        + [(nm, lab & fn(iso)) for nm, fn in K.BANDS]
        + [
            ('Ln tertile 1 (quiet, <%.2f)' % t1, lab & (lnr < t1)),
            ('Ln tertile 2', lab & (lnr >= t1) & (lnr < t2)),
            ('Ln tertile 3 (noisy, >=%.2f)' % t2, lab & (lnr >= t2)),
        ]
    )
    print('Ln (unclipped log2(fa_sn / s0)) tertile cuts %.3f %.3f' % (t1, t2))
    sc = ['SHIP', 'M8', 'ART', 'L1', 'ALL', 'PLATT', 'PLATT0']
    # levels at the shipped cuts
    LV = {k: K.level(P[k], K.SHIPPED_CUTS) for k in sc}
    # refitted cuts and noise-dependent cuts, on the logit scale of the score
    for k in ('M8', 'PLATT0'):
        c = K.cuts_lobo(z[k], d)
        LV[k + '-refit'] = K.levels_cuts(z[k], c)
        lv, bs = K.noise_cuts_lobo(z[k], d, SLOPES)
        LV[k + '-noise'] = lv
        vals, cnt = np.unique(bs[lab], return_counts=True)
        print(
            '%s noise-dependent cuts: chosen slope b (logit per Ln unit) over folds: %s'
            % (k, dict(zip(vals.tolist(), (cnt / cnt.sum()).round(2).tolist())))
        )
    # also refit cuts for SHIP-comparable: shipped cuts are the cuts fitted on these rows (in-sample)
    print(
        'cuts refitted per fold (M8, in probability scale mean): %s'
        % np.round(K.sig(np.array([np.mean([c for c in K.cuts_lobo(z['M8'], d)[:, j]]) for j in range(3)])), 3)
    )
    rows_ = {}
    gm = lambda a: a  # noqa: E731
    row = dict(brier=lambda k: (P[k] - y) ** 2, p=lambda k: P[k], share=lambda k: y)
    print(
        '\n## A. calibration of target a (sharp): mean p, observed sharp share, gap = mean p - share, Brier, AUC; burst bootstrap 95 % CI'
    )
    for nm, m in subs:
        nb = len(np.unique(grp[m]))
        print('\n%s: n %d, bursts %d, observed sharp share %s' % (nm, m.sum(), nb, K.f3(K.ci(*B.mean(y, m)))))
        for k in sc:
            mp = B.mean(P[k], m)
            gap = (mp[0] - B.mean(y, m)[0], mp[1] - B.mean(y, m)[1])
            br = B.mean((P[k] - y) ** 2, m)
            au = [L.auc(P[k][idx][m[idx]], y[idx][m[idx]]) for idx in RS[:400]]
            print(
                '  %-7s mean p %s  gap %s  Brier %s  AUC %.3f [%.3f, %.3f]'
                % (
                    k,
                    K.f3(K.ci(*mp)),
                    K.f3(K.ci(*gap), True),
                    K.f3(K.ci(*br)),
                    L.auc(P[k][m], y[m]),
                    *np.percentile(au, [2.5, 97.5]),
                )
            )
    print('\n## B. reliability bins (mean p, observed sharp share, n) for M8 and SHIP; pooled and ISO >= 6400')
    edges = [0, 0.2, 0.4, 0.6, 0.8, 1.0001]
    for nm, m in (subs[0], subs[3]):
        for k in ('SHIP', 'M8', 'PLATT'):
            s = []
            for a, b in zip(edges[:-1], edges[1:]):
                q = m & (P[k] >= a) & (P[k] < b)
                s.append(
                    '[%.1f,%.1f) n %3d p %.2f obs %.2f'
                    % (a, min(b, 1), q.sum(), P[k][q].mean() if q.any() else np.nan, y[q].mean() if q.any() else np.nan)
                )
            print('%s %-6s | ' % (nm, k) + ' | '.join(s))
    print(
        '\n## C. level agreement with the four grades (exact = level equals grade; within one), burst bootstrap 95 % CI'
    )
    lvn = list(LV)
    for nm, m in subs:
        print('\n%s: n %d' % (nm, m.sum()))
        for k in lvn:
            ex = B.mean((LV[k] == gi).astype(float), m)
            w1 = B.mean((np.abs(LV[k] - gi) <= 1).astype(float), m)
            ba = np.mean([(LV[k][m & (gi == g)] == g).mean() for g in range(4) if (m & (gi == g)).any()])
            print('  %-14s exact %s  within1 %s  BA %.3f' % (k, K.f3(K.ci(*ex)), K.f3(K.ci(*w1)), ba))
    print('\n## D. paired differences (A - B), burst bootstrap 95 % CI')
    pairs = [('M8', 'SHIP'), ('ART', 'M8'), ('L1', 'M8'), ('ALL', 'M8'), ('PLATT', 'M8'), ('PLATT0', 'M8')]
    for nm, m in subs:
        print('\n%s' % nm)
        for a, b in pairs:
            ex = B.mean((LV[a] == gi).astype(float) - (LV[b] == gi), m)
            w1 = B.mean((np.abs(LV[a] - gi) <= 1).astype(float) - (np.abs(LV[b] - gi) <= 1), m)
            br = B.mean((P[a] - y) ** 2 - (P[b] - y) ** 2, m)
            gp = B.mean(P[a] - P[b], m)
            au = np.array(
                [
                    L.auc(P[a][idx][m[idx]], y[idx][m[idx]]) - L.auc(P[b][idx][m[idx]], y[idx][m[idx]])
                    for idx in RS[:400]
                ]
            )
            print(
                '  %-6s - %-5s exact %s  within1 %s  Brier %s  mean p %s  AUC %s'
                % (
                    a,
                    b,
                    K.f3(K.ci(*ex), True),
                    K.f3(K.ci(*w1), True),
                    K.f3(K.ci(*br), True),
                    K.f3(K.ci(*gp), True),
                    '%+.3f [%+.3f, %+.3f]'
                    % (L.auc(P[a][m], y[m]) - L.auc(P[b][m], y[m]), *np.percentile(au, [2.5, 97.5])),
                )
            )
        for a, b in (
            ('M8-refit', 'M8'),
            ('M8-noise', 'M8'),
            ('M8-noise', 'M8-refit'),
            ('PLATT0-refit', 'M8-refit'),
            ('PLATT0-noise', 'M8-refit'),
            ('PLATT0-noise', 'PLATT0-refit'),
        ):
            ex = B.mean((LV[a] == gi).astype(float) - (LV[b] == gi), m)
            w1 = B.mean((np.abs(LV[a] - gi) <= 1).astype(float) - (np.abs(LV[b] - gi) <= 1), m)
            print('  %-12s - %-9s (levels) exact %s  within1 %s' % (a, b, K.f3(K.ci(*ex), True), K.f3(K.ci(*w1), True)))
    print(
        '\n## E. level x grade counts (rows level, columns grade verysoft/soft/slight/sharp) for ISO >= 6400, M8 shipped cuts, M8-noise, PLATT shipped cuts'
    )
    m = subs[3][1]
    for k in ('M8', 'M8-noise', 'PLATT'):
        c = np.zeros((4, 4), int)
        for l in range(4):
            for g in range(4):
                c[l, g] = int((m & (LV[k] == l) & (gi == g)).sum())
        print(k, '(levels soft, unsure, likely, sharp):')
        print(c)
    # fresh-copy grades: level agreement
    gf = d['gf']
    mf = gf >= 0
    print('\n## F. fresh ratings copy (2026-10-07), n graded %d: exact agreement per score' % mf.sum())
    for nm, mk in (('pooled', mf), ('ISO >=6400', mf & (iso >= 6400))):
        print(nm, 'n', int(mk.sum()), ' '.join('%s %.3f' % (k, (LV[k][mk] == gf[mk]).mean()) for k in lvn))
    # final fits for the proposal
    f = K.fit_form(d, fr & lab)
    wp = K.platt_fit(z['M8'][lab], d['ln'][lab], y[lab])
    wp0 = K.platt_fit(z['M8'][lab], d['ln'][lab], y[lab], use_ln=False)
    print(
        '\n## G. final Platt on the pooled M8 LOBO logits (all graded rows): PLATT a %.3f b %.3f c(Ln) %.3f; PLATT0 a %.3f b %.3f'
        % (*wp, *wp0[:2])
    )
    print('total %.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
