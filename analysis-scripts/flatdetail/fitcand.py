#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Leave-one-burst-out ratings accuracy of the area-feature candidates against merged3 and J5 (refitted in the same
loop), on the user's ratings as stored in the study table (scratch copy; never the live ratings file).

Candidates (flatlib.CANDS): A main + area features, B the same without es / fa_hf / fa_ob, B2 the same with those and
fa_tile75 penalised 8 x, C / C2 the J5 form with area features (without the peak features). The main form is fitted
on the 804 main-model rows (ISO >= 1600, both RAW features, noise), the J5 form on all 854 rows. With --stk the
with-stack variants are added: the rated rows plus the stack frames at weight 0.05 labelled by the AGENT LABEL
(area curve c >= 0.7) plus the spider pair at weight 1 (the user's statement); the stack labels are agent labels, not
human ratings, and they are in the training of those rows.

Per model: pooled AUC with a burst-bootstrap 95 % CI (2000 resamples, seed 0, shared by every model), the paired
difference to the baseline of its form (merged3 on the 804 rows, J5 on the 854), AUC per ISO band, and the
within-burst pair accuracy (sharp-vs-not pairs inside one burst) with its paired difference.

usage: fitcand.py --table merged_v2.csv --feats feats_full.csv --frames frames_in.csv --frames-b frames_in_b.csv
                  --head feats_head.csv --curves curves.csv --out DIR [--src table|current] [--stk]
"""

import argparse
import json
import os

import numpy as np
import pandas as pd

import flatlib as L

F = L.F
B_BOOT = 2000


def lobo(feats, main, pen, d, y, groups, extra=None):
    """out-of-fold logits, leave one burst out; extra = (DataFrame, y, sw) of rows added to every training fold"""
    oof = np.full(len(d), np.nan)
    for g in np.unique(groups):
        te = groups == g
        dt, yt, sw = d[~te], y[~te], np.ones((~te).sum())
        if extra is not None:
            dt = pd.concat([dt, extra[0]], ignore_index=True)
            yt = np.r_[yt, extra[1]]
            sw = np.r_[sw, extra[2]]
        m = L.Cand(feats, main, pen, dt, yt, sw)
        oof[te] = m.logit(d[te])
    return oof


def pair_counts(s, y, groups):
    """per burst: (correctly ranked, total) sharp-vs-not pairs, ties half"""
    out = {}
    for g in np.unique(groups):
        m = groups == g
        sp, sn = s[m][y[m] == 1], s[m][y[m] == 0]
        if len(sp) and len(sn):
            dd = sp[:, None] - sn[None, :]
            out[g] = ((dd > 0).sum() + 0.5 * (dd == 0).sum(), dd.size)
        else:
            out[g] = (0.0, 0)
    return out


def evaluate(oofs, base, y, iso, groups):
    """dict model -> metrics for the rows given; base = name of the paired reference"""
    rng = np.random.default_rng(0)
    ug = np.unique(groups)
    idx = {g: np.flatnonzero(groups == g) for g in ug}
    draws = [rng.choice(ug, len(ug), replace=True) for _ in range(B_BOOT)]
    boots = [np.concatenate([idx[g] for g in dr]) for dr in draws]
    bands = {
        'pooled': np.ones(len(y), bool),
        '<1600': iso < 1600,
        '1600-5000': (iso >= 1600) & (iso <= 5000),
        '>=6400': iso >= 6400,
    }
    pc = {m: pair_counts(s, y, groups) for m, s in oofs.items()}
    res = {m: {} for m in oofs}
    for nm, mk in bands.items():
        if mk.sum() < 10 or y[mk].min() == y[mk].max():
            continue
        v = {m: [] for m in oofs}
        for b in boots:
            bb = b[mk[b]]
            if y[bb].min() == y[bb].max():
                continue
            for m, s in oofs.items():
                v[m].append(F.auc(s[bb], y[bb]))
        for m, s in oofs.items():
            a = F.auc(s[mk], y[mk])
            dv = np.array(v[m]) - np.array(v[base])
            res[m][nm] = dict(
                auc=a, ci=F.ci(v[m]), n=int(mk.sum()), diff=a - F.auc(oofs[base][mk], y[mk]), diff_ci=F.ci(dv)
            )
    for m in oofs:
        c = sum(v[0] for v in pc[m].values())
        t = sum(v[1] for v in pc[m].values())
        cb = sum(v[0] for v in pc[base].values())
        tb = sum(v[1] for v in pc[base].values())
        dv = []
        for dr in draws:
            ca = ta = cbb = tbb = 0.0
            for g in dr:
                ca += pc[m][g][0]
                ta += pc[m][g][1]
                cbb += pc[base][g][0]
                tbb += pc[base][g][1]
            dv.append(ca / ta - cbb / tbb if ta and tbb else np.nan)
        res[m]['pair'] = dict(acc=c / t, diff=c / t - cb / tb, diff_ci=F.ci(dv), pairs=int(t))
    return res


def line(m, r):
    p = r['pooled']
    s = '%-9s AUC %.4f [%.4f, %.4f]  diff %+.4f [%+.4f, %+.4f]' % (
        m,
        p['auc'],
        p['ci'][0],
        p['ci'][1],
        p['diff'],
        p['diff_ci'][0],
        p['diff_ci'][1],
    )
    for nm in ('<1600', '1600-5000', '>=6400'):
        if nm in r:
            s += ' | %s %.3f [%+.3f]' % (nm, r[nm]['auc'], r[nm]['diff'])
    q = r['pair']
    return s + ' | pair %.4f diff %+.4f [%+.4f, %+.4f]' % (q['acc'], q['diff'], q['diff_ci'][0], q['diff_ci'][1])


def main():
    ap = argparse.ArgumentParser()
    for k in ('table', 'feats', 'frames', 'frames_b', 'head', 'curves', 'out'):
        ap.add_argument('--' + k.replace('_', '-'), required=True)
    ap.add_argument('--src', default='table', choices=('table', 'current'))
    ap.add_argument('--stk', action='store_true', help='add the with-stack variants')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    dr = L.load_rated(a.table, a.feats, a.src)
    y_all = dr['y'].to_numpy()
    mo = L.main_ok(dr)
    print(
        'rated rows', len(dr), 'sharp', int(y_all.sum()), 'bursts', dr['group'].nunique(), '| main rows', int(mo.sum())
    )
    extra_all = None
    if a.stk:
        stk = L.load_stacks(a.frames, a.feats, a.curves, a.frames_b, a.head)
        extra_all = L.stack_train(stk)
        print('with-stack rows', len(extra_all), 'agent-label sharp', int(extra_all['y'].sum()))
    # model list: (name, family, feats, main, pen, stk)
    models = [('M3', 'main', L.BASE['M3'][0], True, {}, False), ('J5', 'j5', L.BASE['M3'][1], False, {}, False)]
    uniq = {}
    for cn, (mf, jf, pen) in L.CANDS.items():
        if mf is not None:
            models.append((cn, 'main', mf, True, pen, False))
        models.append((cn + ('.j5' if mf is not None else ''), 'j5', jf, False, pen, False))
    if a.stk:
        models += [(n + '+stk', f, ft, mn, pn, True) for n, f, ft, mn, pn, s in list(models) if n not in ('M3', 'J5')]
    out = {}
    tables = {}
    for fam, rows in (('main', mo), ('j5', np.ones(len(dr), bool))):
        d = dr[rows].reset_index(drop=True)
        y, iso, groups = d['y'].to_numpy(), d['iso'].to_numpy(float), d['group'].to_numpy()
        oofs = {}
        for name, f, feats, mn, pen, st in models:
            if f != fam:
                continue
            extra = None
            if st:
                e = extra_all[extra_all['route_main']] if fam == 'main' else extra_all
                extra = (e, e['y'].to_numpy(), e['sw'].to_numpy())
            oofs[name] = lobo(feats, mn, pen, d, y, groups, extra)
            print('  fitted', fam, name, flush=True)
        base = 'M3' if fam == 'main' else 'J5'
        res = evaluate(oofs, base, y, iso, groups)
        out[fam] = res
        tables[fam] = pd.DataFrame({k: v for k, v in oofs.items()}).assign(path=d['path'], y=y, group=groups, iso=iso)
        print('\n== %s form, %d rows, %d bursts, baseline %s ==' % (fam, len(d), len(np.unique(groups)), base))
        for m in oofs:
            print(line(m, res[m]))
    json.dump(out, open(os.path.join(a.out, 'lobo_%s%s.json' % (a.src, '_stk' if a.stk else '')), 'w'), indent=1)
    for fam, t in tables.items():
        t.to_csv(os.path.join(a.out, 'oof_%s_%s%s.csv' % (fam, a.src, '_stk' if a.stk else '')), index=False)
    print('\n== full-fit coefficients (standardised features) ==')
    for name, f, feats, mn, pen, st in models:
        if st:
            continue
        rows = mo if f == 'main' else np.ones(len(dr), bool)
        m = L.Cand(feats, mn, pen, dr[rows], dr['y'].to_numpy()[rows])
        nm, w = m.coefs()
        print(name, '(%s)' % f, ' '.join('%s=%+.3f' % (k, v) for k, v in zip(nm, w)))


if __name__ == '__main__':
    main()
