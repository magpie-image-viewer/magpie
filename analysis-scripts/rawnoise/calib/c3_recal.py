# THROWAWAY spike code (Fusion calibration, 2026-10-10). Not runtime. numpy only.
"""Step 3 extras: noise-dependent offset recalibration of the merged8 logit (b fixed 1: logit' = z + a + c Ln, or a hinge at Ln
0.475), nested leave one burst out, and cuts fitted for exact agreement with the four grades (leave one burst out).
Scores: M8 (honest refit), ART (round-7 artefact), AC (offset a + c Ln), AH (offset a + c max(Ln - 0.475, 0)), A0 (offset a only).
Usage: c3_recal.py   Reads $FUSCAL_OUT/c2.npz"""

import os

import numpy as np

import calib as K
import v3lib as L

OUT = os.environ.get('FUSCAL_OUT', '.')


def main():
    d = K.load()
    iso, y, gi, lab, grp, ln = d['iso'], d['y'], d['gi'], d['lab'], d['grp'], d['ln']
    c2 = np.load(os.path.join(OUT, 'c2.npz'))
    fr = iso >= 1600
    z = {'M8': c2['M8'], 'ART': c2['ART'], 'SHIP': c2['SHIP']}
    for nm, kind in (('A0', 'const'), ('AC', 'ln'), ('AH', 'hinge')):
        z[nm] = K.offset_nested(d, fr, kind)
    P = {k: K.sig(v) for k, v in z.items()}
    B = K.Boot(grp)
    RS = L.resamples(grp, 600)
    lv = {k: K.level(P[k], K.SHIPPED_CUTS) for k in P}
    for k in ('M8', 'ART', 'AC', 'AH'):
        lv[k + '-ex'] = K.levels_cuts(z[k], K.cuts_lobo_exact(z[k], d))
    lnr = d['lnraw']
    t2 = np.nanpercentile(lnr[lab], 200 / 3)
    subs = (
        [('pooled', lab)]
        + [(nm, lab & f(iso)) for nm, f in K.BANDS[1:]]
        + [('Ln tertile 3 (>=%.2f)' % t2, lab & (lnr >= t2))]
    )
    sc = ['SHIP', 'M8', 'ART', 'A0', 'AC', 'AH']
    print('## H. offset recalibration (nested LOBO) and exact-agreement cuts; burst bootstrap 95 % CI')
    for nm, m in subs:
        print('\n%s: n %d, observed sharp share %s' % (nm, m.sum(), K.f3(K.ci(*B.mean(y, m)))))
        for k in sc:
            mp = B.mean(P[k], m)
            gap = (mp[0] - B.mean(y, m)[0], mp[1] - B.mean(y, m)[1])
            br = B.mean((P[k] - y) ** 2, m)
            ex = B.mean((lv[k] == gi).astype(float), m)
            w1 = B.mean((np.abs(lv[k] - gi) <= 1).astype(float), m)
            line = '  %-5s mean p %s gap %s Brier %s AUC %.3f | shipped cuts exact %s within1 %s' % (
                k,
                K.f3(K.ci(*mp)),
                K.f3(K.ci(*gap), True),
                K.f3(K.ci(*br)),
                L.auc(P[k][m], y[m]),
                K.f3(K.ci(*ex)),
                K.f3(K.ci(*w1)),
            )
            if k + '-ex' in lv:
                e2 = B.mean((lv[k + '-ex'] == gi).astype(float), m)
                line += ' | exact-fit cuts exact %s' % K.f3(K.ci(*e2))
            print(line)
        for a, b in (('A0', 'M8'), ('AC', 'M8'), ('AH', 'M8'), ('AC', 'ART'), ('AH', 'ART')):
            ex = B.mean((lv[a] == gi).astype(float) - (lv[b] == gi), m)
            br = B.mean((P[a] - y) ** 2 - (P[b] - y) ** 2, m)
            au = np.array([L.auc(P[a][i][m[i]], y[i][m[i]]) - L.auc(P[b][i][m[i]], y[i][m[i]]) for i in RS])
            print(
                '  %-3s - %-4s exact %s Brier %s AUC %+.3f [%+.3f, %+.3f]'
                % (
                    a,
                    b,
                    K.f3(K.ci(*ex), True),
                    K.f3(K.ci(*br), True),
                    L.auc(P[a][m], y[m]) - L.auc(P[b][m], y[m]),
                    *np.percentile(au, [2.5, 97.5]),
                )
            )
        for a, b in (('M8-ex', 'M8'), ('AC-ex', 'M8'), ('ART-ex', 'ART'), ('AC-ex', 'AC')):
            ex = B.mean((lv[a] == gi).astype(float) - (lv[b] == gi), m)
            print('  %-6s - %-4s (levels) exact %s' % (a, b, K.f3(K.ci(*ex), True)))
    # final fits on all graded ISO >= 1600 rows for the proposal
    f = K.fit_form(d, fr & lab)
    zo = z['M8']
    for nm, kind in (('A0', 'const'), ('AC', 'ln'), ('AH', 'hinge')):
        m = fr & lab
        w = K.off_fit(zo[m], K.off_design(ln[m], kind), y[m])
        print(
            'final offset %s on pooled M8 LOBO logits (ISO >= 1600 rows): a %.3f%s'
            % (nm, w[0], (' c %.3f' % w[1]) if len(w) > 1 else '')
        )
    # ISO share of Ln
    print(
        'Ln of ISO >= 6400 rows: median %.2f, p5 %.2f, p95 %.2f; clip hi %.2f'
        % (*np.percentile(ln[lab & (iso >= 6400)], [50, 5, 95]), K.HI)
    )
    # the cuts the exact-agreement fit picks on all rows
    for k in ('M8', 'AC'):
        c = K.fit_cuts_exact(z[k][lab], gi[lab])
        print(
            'exact-agreement cuts on all rows, %s (probability scale, ascending unsure/likely/sharp): %s'
            % (k, np.round(K.sig(np.array(c)), 3))
        )
        c = K.M.fit_cuts(z[k][lab], gi[lab], 'ba')
        print('balanced-accuracy cuts on all rows, %s: %s' % (k, np.round(K.sig(np.array(c)), 3)))
    np.savez(os.path.join(OUT, 'c3.npz'), **{k: v for k, v in z.items()})


if __name__ == '__main__':
    main()
