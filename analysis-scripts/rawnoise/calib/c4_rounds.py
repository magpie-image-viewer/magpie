# THROWAWAY spike code (Fusion calibration, 2026-10-10). Not runtime. numpy only.
"""Step 4: independent checks on the user's round 7 grades (soft / mid / sharp, blind page, picks.csv) and round 6 picks.

Round 7: the items the main model scored (p_m8 finite; the frames are not in the 854 set). Candidates fitted on the 854 set only:
M8 (shipped weights, = p_m8), ART (the round-7 M0r: fit on STORED inputs, scored on the runtime inputs; checked against strata.csv
p_M0), A0 / AC (offset recalibration of M8: logit + a [+ c Ln], fitted on the pooled M8 leave-one-burst-out logits of the 854 set).
Predicted class: soft under 0.31, mid under 0.78, sharp from 0.78 (analyse7). The disagree stratum is SELECTED where F1 and m8 differ
(biased toward frames where a refit raises p); the other scored strata are pulse / control runs. Round 6: pick -> label as analyse6.
Usage: c4_rounds.py   Reads $FUSCAL_OUT/c3.npz, the rater6 / rater7 scratch folders."""

import csv
import os

import numpy as np

import calib as K
import dlib as DL
import t4_fusion as T4
import v3lib as L
from analyse7 import replay as replay7
from analyse6 import floor_value, num, readings, replay as replay6

SC = os.environ.get('MAGPIE_SCRATCH', '.')
OUT = os.environ.get('FUSCAL_OUT', '.')
R6, R7 = os.path.join(SC, 'rater6'), os.path.join(SC, 'rater7')
GR = {'soft': 0, 'mid': 1, 'sharp': 2}


def rd(p):
    return list(csv.DictReader(open(p, newline='')))


def main():
    d = K.load()
    iso, y, lab, ln = d['iso'], d['y'], d['lab'], d['ln']
    fr = iso >= 1600
    c3 = np.load(os.path.join(OUT, 'c3.npz'))
    zo = c3['M8']
    # final fits on the 854 set
    f8 = K.fit_form(d, fr & lab)
    D = DL.load()
    have = {p: i for i, p in enumerate(D['path'])}
    ix = np.array([have[p] for p in d['path']])
    Xs = np.stack([D['fa_p'][ix], D['fa_tile75'][ix], D['lum_r2post'][ix], D['lum_z2_log10'][ix]], 1)
    fart = K.fit_form(d, fr & lab, 5.0, Xs)
    m = fr & lab
    w0 = K.off_fit(zo[m], K.off_design(ln[m], 'const'), y[m])
    wc = K.off_fit(zo[m], K.off_design(ln[m], 'ln'), y[m])
    print('final fits: offset A0 a %.3f; AC a %.3f c %.3f' % (w0[0], *wc))
    pool = {(r['tag'], r['file']): r for r in rd(os.path.join(R7, 'work', 'pool7.csv'))}
    st = rd(os.path.join(R7, 'strata.csv'))
    pk = replay7(os.path.join(R7, 'picks.csv'))
    rows = []
    for r in st:
        g = pk.get(int(r['idx']))
        if g not in GR:
            continue
        o = pool.get((r['tag'], r['file']))
        if o is None or o['scored'] != 'True' or not np.isfinite(num(r['p_m8'])):
            continue
        X = np.array([[num(o['X%d' % j]) for j in range(4)]])
        sn = np.array([num(o['fa_sn'])])
        zz = f8.logit(X, sn)
        lnr = K.ln_of(sn)
        rows.append(
            dict(
                stratum=r['stratum'],
                burst=r['burst'],
                iso=float(r['iso']),
                g=GR[g],
                p_m8=num(r['p_m8']),
                p_M0=num(r['p_M0']),
                M8=float(K.sig(zz)[0]),
                ART=float(K.sig(fart.logit(X, sn))[0]),
                A0=float(K.sig(zz + w0[0])[0]),
                AC=float(K.sig(zz + wc[0] + wc[1] * lnr)[0]),
            )
        )
    n = len(rows)
    a = lambda k: np.array([r[k] for r in rows])  # noqa: E731
    print(
        'round 7 scored, picked items: %d; strata %s'
        % (n, {s: int(sum(r['stratum'] == s for r in rows)) for s in sorted({r['stratum'] for r in rows})})
    )
    print(
        'check: my M8 vs strata p_m8 max abs diff %.2e; my ART vs strata p_M0 max abs diff %.2e (median %.2e)'
        % (
            np.abs(a('M8') - a('p_m8')).max(),
            np.abs(a('ART') - a('p_M0')).max(),
            np.median(np.abs(a('ART') - a('p_M0'))),
        )
    )
    grp, g, isov = np.array([r['burst'] for r in rows]), a('g'), a('iso')
    B = K.Boot(grp)
    RS = L.resamples(grp, 1000)
    sh = (g == 2).astype(float)
    cl = lambda p: (p >= 0.31).astype(int) + (p >= 0.78)  # noqa: E731
    subs = [('all scored items', np.ones(n, bool)), ('ISO >=6400', isov >= 6400), ('ISO <6400', isov < 6400)]
    for s in sorted({r['stratum'] for r in rows}):
        subs.append(('stratum ' + s, np.array([r['stratum'] == s for r in rows])))
    for nm, mk in subs:
        if mk.sum() < 8:
            continue
        print(
            '\nround 7, %s: n %d, bursts %d, graded sharp share %s, mid %.2f, soft %.2f'
            % (
                nm,
                mk.sum(),
                len(np.unique(grp[mk])),
                K.f3(K.ci(*B.mean(sh, mk))),
                (g[mk] == 1).mean(),
                (g[mk] == 0).mean(),
            )
        )
        for k in ('M8', 'ART', 'A0', 'AC'):
            p = a(k)
            mp = B.mean(p, mk)
            gap = (mp[0] - B.mean(sh, mk)[0], mp[1] - B.mean(sh, mk)[1])
            ex = B.mean((cl(p) == g).astype(float), mk)
            w1 = B.mean((np.abs(cl(p) - g) <= 1).astype(float), mk)
            br = B.mean((p - sh) ** 2, mk)
            au = L.auc(p[mk], sh[mk])
            print(
                '  %-4s mean p %s gap %s Brier %s AUC %.3f | 3-class exact %s within1 %s'
                % (k, K.f3(K.ci(*mp)), K.f3(K.ci(*gap), True), K.f3(K.ci(*br)), au, K.f3(K.ci(*ex)), K.f3(K.ci(*w1)))
            )
        for k in ('ART', 'A0', 'AC'):
            ex = B.mean((cl(a(k)) == g).astype(float) - (cl(a('M8')) == g), mk)
            print('  %-4s - M8 exact %s' % (k, K.f3(K.ci(*ex), True)))
    # round 6
    items = rd(os.path.join(R6, 'strata.csv'))
    pool6 = rd(os.path.join(R6, 'work', 'pool.csv'))
    picks = replay6(os.path.join(R6, 'picks.csv'))
    from items5 import pct_rank

    # ranks of the ungated Fusion reading (mg_u) per ISO band vs candidate p of the same frame (pool7 inputs): label by analyse6
    p7 = {}
    for (tag, file), o in pool.items():
        if o['scored'] == 'True':
            X = np.array([[num(o['X%d' % j]) for j in range(4)]])
            sn = np.array([num(o['fa_sn'])])
            zz = f8.logit(X, sn)
            lnr = K.ln_of(sn)
            p7[(file, o['datetime'])] = dict(
                M8=float(K.sig(zz)[0]),
                A0=float(K.sig(zz + w0[0])[0]),
                AC=float(K.sig(zz + wc[0] + wc[1] * lnr)[0]),
                band=o['band'],
                ln=float(lnr[0]),
            )
    tab = {}
    for o in pool6:
        v = num(o['mg_u'])
        if np.isfinite(v):
            tab.setdefault(o['band'], []).append(v)
    out = []
    for o in items:
        pkv = picks.get(int(o['idx']))
        if pkv is None or pkv == 'skip':
            continue
        rv = readings(o)
        shown = {'ungated': 'ungated', 'jpeg': 'jpeg', 'gated': 'gated0.02'}[pkv]
        ref = (
            [num(q['mg_u']) for q in pool6 if q['band'] == o['band'] and np.isfinite(num(q['mg_u']))]
            if shown == 'ungated'
            else None
        )
        # rank of the shown reading in its band table (as analyse6.score)
        tabs = {}
        for q in pool6:
            for kk, vv in readings(q).items():
                if np.isfinite(vv):
                    tabs.setdefault((q['band'], kk), []).append(vv)
        rk = pct_rank(rv[shown], tabs[(o['band'], shown)]) if np.isfinite(rv[shown]) else np.nan
        if not np.isfinite(rk):
            continue
        c = p7.get((o['file'], o['datetime']))
        if c is None:
            continue
        out.append(
            dict(
                label=rk >= 0.5,
                band=o['band'],
                burst=o['burst'],
                stratum=o['stratum'],
                mg_u=num(o['mg_u']),
                **{k: c[k] for k in ('M8', 'A0', 'AC')},
            )
        )
    print(
        '\nround 6: picked items with a label %d, joined to a main-model score %d'
        % (sum(1 for o in items if picks.get(int(o['idx'])) not in (None, 'skip')), len(out))
    )
    if out:
        lab6 = np.array([o['label'] for o in out])
        bu = np.array([o['burst'] for o in out])
        B6 = K.Boot(bu)
        # side agreement: candidate within-band percentile rank of the item among the band's pool candidates vs label
        pool_p = {}
        for (file, dt), c in p7.items():
            pool_p.setdefault(c['band'], {k: [] for k in ('M8', 'A0', 'AC')})
            for k in ('M8', 'A0', 'AC'):
                pool_p[c['band']][k].append(c[k])
        for nm, sel in (('pooled', np.ones(len(out), bool)),) + tuple(
            ('ISO band ' + b, np.array([o['band'] == b for o in out])) for b in ('lt1600', '1600-5000', 'ge6400')
        ):
            if sel.sum() < 6:
                continue
            print(
                ' ',
                nm,
                'n',
                int(sel.sum()),
                'bursts',
                len(np.unique(bu[sel])),
                'label sharp share %.2f' % lab6[sel].mean(),
            )
            res = {}
            for k in ('M8', 'A0', 'AC'):
                ag = np.array([(pct_rank(o[k], pool_p[o['band']][k]) >= 0.5) == o['label'] for o in out], float)
                res[k] = ag
                print('    %-3s rank side agrees with label %s' % (k, K.f3(K.ci(*B6.mean(ag, sel)))))
            for k in ('A0', 'AC'):
                print('    %-3s - M8 %s' % (k, K.f3(K.ci(*B6.mean(res[k] - res['M8'], sel)), True)))


if __name__ == '__main__':
    main()
