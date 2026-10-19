#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Level target (i): frame level from the readings, owner grades (HUMAN).
"""Frames: the owner-graded frames laid out by 2026-10-20-tabicl-levelprep.py and scored by cgd-score. Labels: N (the 2026-10-12
near-miss grades, human) and G (the revived 854-frame set, park1 era, human; only the local part is used). Grade mapping (levelprep stores 0 = very soft .. 3 = sharp; flipped here to merged's order 0 = Sharp), an
ASSUMPTION flagged in the report: sharp 0 = Sharp, slight 1 = Probably sharp, soft 2 = Soft, verysoft 3 = Very soft.

Row = the single-frame readings (z_fa_p, z_fa_tile75, z_x_E, les, tdf, tdm, Ln, cut, gd_z, bl_rel), the same minus the burst
median (burst-relative), and the file's own context (log2 ISO, f-number, focal length, log2 exposure, Airy px, box size).
Arms, leave one BURST out (the scene is not recoverable from the graded tables; bursts of one scene can share a fold's context):
  m14     the merged14 level of the all-rows pair fit (stage A + B on the owner's pair picks; NOT clean: those bursts can include
          the graded ones) -- a one-hot probability
  np4     numpy multinomial ridge logistic (4 classes), lambda by grouped CV
  tabicl  TabICLClassifier v2 (4 classes)
Prints accuracy, within one level, MAE of the expected level, AUC of P(Sharp), calibration of P(Sharp), confidence vs correctness.

usage: levels.py --scores S --levels L.json --pair-scores S2 --exif X --picks-dir D --live D --frames-u F --rate-set F --ugeo F --out O"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EE = _load('eteval', os.path.join(HERE, '2026-10-20-et-eval.py'))
PR = _load('tpairs', os.path.join(HERE, '2026-10-20-tabicl-pairs.py'))
E, L, NAMES = EE.E, EE.L, EE.NAMES
READ = ['z_fa_p', 'z_fa_tile75', 'z_x_E', 'les', 'tdf', 'tdm', 'Ln', 'cut', 'gd_z', 'bl_rel']
CTX = ['log_iso', 'fnum', 'fl', 'log_exp', 'airy', 'box_w', 'box_h']


def num(x):
    return float('nan') if x is None or not math.isfinite(float(x)) else float(x)


def all_fit(a):
    """(w, b) of merged14 (T8+td) fitted on all fit-set pairs: the 'm14' level arm"""
    a.prune = None
    D = E.Data(a)
    arm = E.Arm(D, NAMES, E.src_rule(EE.CUT, 'jpg'))
    fit_recs = [r for r in D.recs if r['set'] in E.FIT_SETS]
    fit_cks = [ck for ck in D.cache if ck.split('|')[0] in E.FIT_SETS]
    w, b, _ = arm.fit(fit_recs, fit_cks)
    return w, b


def table(a, w, b):
    cache = json.load(open(a.scores))
    lv = json.load(open(a.levels))
    grade = {(m['ck'], m['name']): m for m in lv}
    rows, m14 = [], []
    for ck, e in cache.items():
        src = 'jpg' if (e['iso'] is not None and 0 <= e['iso'] < EE.CUT) else 'raw'
        B = L.Burst(e['frames'], NAMES, src, E.extra_of)
        if not B.n:
            continue
        _uh, _ua, _e, S, lvl, _cap = B.levels(w, b)
        col = {n: NAMES.index(n) for n in NAMES}
        feats = np.full((B.n, len(READ)), np.nan)
        for j, k in enumerate(B.idx):
            fr = e['frames'][k]
            cut = (fr.get('xs') or {}).get('cut') if isinstance(fr.get('xs'), dict) else None
            f = (cut or {}).get('f_run')
            vals = [B.P[j, col[n]] for n in READ[:6]] + [
                B.L[j],
                math.log2(f) if f and f > 0 else None,
                fr.get('gd_z'),
                fr.get('bl_rel'),
            ]
            feats[j] = [num(v) for v in vals]
        med = np.nanmedian(feats, axis=0)
        for j, k in enumerate(B.idx):
            g = grade.get((ck, e['names'][k]))
            if not g:
                continue
            ex = e['frames'][k].get('exif') or {}
            iso = ex.get('iso') or e['iso'] or 100
            ctx = [
                math.log2(iso),
                num(ex.get('fnum')),
                num(ex.get('fl')),
                math.log2(ex['exp_s']) if ex.get('exp_s') else float('nan'),
                num(e['frames'][k]['raw'].get('airy')),
                num(g['box_w']),
                num(g['box_h']),
            ]
            rows.append(
                dict(
                    set=g['set'],
                    ck=ck,
                    level=3 - g['level'],
                    iso=iso,
                    x=np.concatenate([feats[j], feats[j] - med, ctx]),
                    m14=int(lvl[j]),
                    S=float(S[j]),
                )
            )
    return rows


def fillnan(X, ref):
    """NaN -> the reference column median (training rows), 0 when a column is empty"""
    med = np.nanmedian(ref, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    return np.where(np.isfinite(X), X, med)


def np4_fit_predict(Xtr, Ytr, gtr, Xte):
    best, bl = 10.0, 1e9
    ug = sorted(set(gtr))
    for lam in (1.0, 10.0, 100.0):
        ll = []
        for k in range(5):
            te = np.array([ug.index(g) % 5 == k for g in gtr])
            if not te.any() or te.all():
                continue
            m = PR.RidgeMultinomial(lam).fit(Xtr[~te], Ytr[~te], K=4)
            P = m.predict_proba(Xtr[te])
            ll.append(PR.logloss(P, Ytr[te]))
        if np.mean(ll) < bl:
            bl, best = np.mean(ll), lam
    return PR.RidgeMultinomial(best).fit(Xtr, Ytr, K=4).predict_proba(Xte)


def tabicl_predict(Xtr, Ytr, Xte, ne=4):
    from tabicl import TabICLClassifier

    ck = [
        os.path.join(r, f)
        for r, _, fs in os.walk(os.environ['HF_HOME'])
        for f in fs
        if f == 'tabicl-classifier-v2-20260212.ckpt'
    ][0]
    clf = TabICLClassifier(model_path=ck, allow_auto_download=False, n_estimators=ne, device='cpu', random_state=0)
    t0 = time.time()
    clf.fit(Xtr, Ytr)
    P = clf.predict_proba(Xte)
    full = np.zeros((len(Xte), 4))
    full[:, clf.classes_.astype(int)] = P
    return full, time.time() - t0


def auc(score, pos):
    s, p = np.asarray(score), np.asarray(pos, bool)
    if p.all() or (~p).all():
        return float('nan')
    r = np.argsort(np.argsort(s)) + 1.0
    return (r[p].sum() - p.sum() * (p.sum() + 1) / 2) / (p.sum() * (~p).sum())


def report(name, P, y, cks):
    pred = P.argmax(1)
    exp = P @ np.arange(4)
    acc = (pred == y).mean()
    w1 = (np.abs(pred - y) <= 1).mean()
    mae = np.abs(exp - y).mean()
    ps = P[:, 0]
    ys = (y == 0).astype(float)
    brier = np.mean((ps - ys) ** 2)
    order = np.argsort(ps)
    bins = np.array_split(order, 5)
    ece = sum(len(b) / len(y) * abs(ps[b].mean() - ys[b].mean()) for b in bins)
    ll = -np.mean(np.log(np.clip(P[np.arange(len(y)), y], 1e-4, 1)))
    conf = P.max(1)
    ok = pred == y
    o = np.argsort(-conf)
    cov = ' '.join(f'{int(100 * c)}%:{100 * ok[o[: int(c * len(o))]].mean():.0f}' for c in (1, 0.8, 0.6, 0.4))
    print(
        f'{name:7s} acc {100 * acc:.1f} within-1 {100 * w1:.1f} MAE(E[level]) {mae:.2f} AUC(P sharp) {auc(ps, ys):.3f} Brier(P sharp) {brier:.3f} '
        f'ECE(P sharp,5 bins) {100 * ece:.1f}% logloss {ll:.2f} | acc at coverage {cov} | mean top-prob {conf.mean():.2f} (acc {100 * acc:.0f}%)'
    )
    return ok


def boot(ok1, ok2, cks, nb=2000):
    ug = sorted(set(cks))
    gi = {g: np.flatnonzero(cks == g) for g in ug}
    rng = np.random.default_rng(1)
    d = []
    for _ in range(nb):
        pick = rng.integers(0, len(ug), len(ug))
        ii = np.concatenate([gi[ug[i]] for i in pick])
        d.append(ok1[ii].mean() - ok2[ii].mean())
    return ok1.mean() - ok2.mean(), np.percentile(d, 2.5), np.percentile(d, 97.5)


def main():
    ap = argparse.ArgumentParser()
    for k in ('scores', 'levels', 'pair-scores', 'exif', 'picks-dir', 'live', 'frames-u', 'rate-set', 'ugeo', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    pa = argparse.Namespace(**{k.replace('-', '_'): v for k, v in vars(a).items()})
    pa.scores = a.pair_scores
    w, b = all_fit(pa)
    rows = table(a, w, b)
    X = np.array([r['x'] for r in rows])
    y = np.array([r['level'] for r in rows])
    cks = np.array([r['ck'] for r in rows])
    sets = np.array([r['set'] for r in rows])
    print(
        'frames',
        len(y),
        'bursts',
        len(set(cks)),
        'by set',
        {s: int((sets == s).sum()) for s in ('N', 'G')},
        'levels',
        np.bincount(y, minlength=4).tolist(),
    )
    m14 = np.array([r['m14'] for r in rows])
    P14 = np.eye(4)[m14]
    Pn, Pt = np.zeros((len(y), 4)), np.zeros((len(y), 4))
    tf = []
    for ck in sorted(set(cks)):
        te = cks == ck
        tr = ~te
        Xtr, Xte = fillnan(X[tr], X[tr]), fillnan(X[te], X[tr])
        Pn[te] = np4_fit_predict(Xtr, y[tr], cks[tr], Xte)
        Pt[te], t = tabicl_predict(Xtr, y[tr], Xte)
        tf.append(t / max(te.sum(), 1))
        print('burst', ck, int(te.sum()), flush=True)
    json.dump(
        dict(
            y=y.tolist(),
            sets=sets.tolist(),
            cks=cks.tolist(),
            iso=[r['iso'] for r in rows],
            m14=m14.tolist(),
            np4=Pn.tolist(),
            tabicl=Pt.tolist(),
            S14=[r['S'] for r in rows],
        ),
        open(a.out, 'w'),
    )
    print('\n## level target, leave one burst out (labels: owner grades, human)')
    for grp, sel in (('N+G', np.ones(len(y), bool)), ('N', sets == 'N'), ('G (local part)', sets == 'G')):
        print(f'-- {grp}: {int(sel.sum())} frames, levels {np.bincount(y[sel], minlength=4).tolist()}')
        oks = {n: report(n, P[sel], y[sel], cks[sel]) for n, P in (('m14', P14), ('np4', Pn), ('tabicl', Pt))}
        for p, q in (('tabicl', 'm14'), ('tabicl', 'np4'), ('np4', 'm14')):
            d = boot(oks[p].astype(float), oks[q].astype(float), cks[sel])
            print(
                f'   accuracy {p} minus {q}: {100 * d[0]:+.1f} [{100 * d[1]:+.1f}, {100 * d[2]:+.1f}] (burst bootstrap)'
            )
    print('majority-class accuracy', 100 * np.bincount(y).max() / len(y))
    print('tabicl ms per frame (fit+predict, burst fold, contended cores):', 1000 * np.mean(tf))


if __name__ == '__main__':
    main()
