# THROWAWAY research code (RAW Edge Width spike, round-7 phone rater analysis, 2026-10-10). Not runtime code. Reads picks.csv,
# strata.csv and work/rescue.txt of the rater folder; writes analyse7.txt there. The picks are the USER's grades of a blind
# page (a human rater), not agent labels. NOT RUN until the user has graded the items.
"""Round-7 analysis: does RAW Edge Width (in the Fusion Score form F1) and the noise-gated No-Edge Rescue agree with the eye?

  analyse7.py [--dir <rater folder>] [--draws 2000]

Grades: soft = 0, mid = 1, sharp = 2; `nosubject` and `skip` are counted but left out of the AUCs and the agreement. Scores
are the Fusion p of merged8 (the runtime model, `p_m8`) and of F1 (the 854-set fit with x_E, `p_F1`), both from strata.csv.
Predicted class of a p: soft under 0.31, mid from 0.31 to under 0.78, sharp from 0.78 (the cuts of the disagreement test).

Sections (each per stratum and pooled over the scored strata unless noted):
  1 labels          counts of every pick per stratum and per ISO
  2 AUC             sharp versus the rest, and soft versus the rest, of p_m8, p_F1 and their paired difference (F1 - m8);
                    burst bootstrap 95 % CI (bursts are resampled, every frame of a drawn burst counts)
  3 agreement       exact and within-one-class agreement of the predicted class with the grade, m8 and F1, paired difference
  4 disagree        items where F1 and m8 sit on different sides of a cut: how often the grade follows F1, m8, or neither
  5 rescue          frames the rescue fired on: grade shares, precision of the rescued-sharp (grade sharp among those the rescue
                    model calls sharp; kill below 0.8), the same for the likely class, and the fire rate of the pool (rescue.txt)
  6 noedge-none     grade shares of the high-noise noedge frames the rescue would not fire on
  7 x_E             AUC of x_E (sharp versus the rest) on state edge items, and the grade shares by state
  8 pulse           per run, the Spearman rank correlation of grade with p_m8 and with p_F1 (mean over runs)
  9 split           F1 - m8 split in two: M0r (`p_M0`, the merged8 form refit by the F1 procedure and rows, without x_E) sits
                    between them. Exact / within-one agreement and AUC (sharp vs rest) of m8, M0r and F1, paired differences
                    F1 - M0r (the x_E part) and M0r - m8 (the refit part), burst bootstrap; mean p shift m8 -> M0r -> F1,
                    per group and per ISO. Groups: disagree, pooled scored items, the state-edge scored items
"""

import argparse
import csv
import os

import numpy as np

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
GRADE = {'soft': 0, 'mid': 1, 'sharp': 2}
CUTS = (0.31, 0.78)  # predicted class cuts
KILL_PREC = 0.8  # rescued-sharp precision below this kills the rescue (eagle design C4)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def replay(path):
    """picks.csv -> {item idx: pick}: a pick row sets the item, an undo row clears it"""
    st = {}
    for r in csv.DictReader(open(path, newline='')):
        if r['undo'] == '1':
            st.pop(int(r['item']), None)
        else:
            st[int(r['item'])] = r['pick']
    return st


def auc(s, pos):
    """P(score of a positive > score of a negative), ties half; nan when a class is empty"""
    s, pos = np.asarray(s, float), np.asarray(pos, bool)
    a, b = s[pos], s[~pos]
    if len(a) == 0 or len(b) == 0:
        return float('nan')
    d = a[:, None] - b[None, :]
    return float(((d > 0).sum() + 0.5 * (d == 0).sum()) / d.size)


def klass(p):
    return np.where(p >= CUTS[1], 2, np.where(p >= CUTS[0], 1, 0))


def rank(x):
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    for v in np.unique(x):  # ties get the mean rank
        m = x == v
        r[m] = r[m].mean()
    return r


def spearman(a, b):
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return float('nan')
    return float(np.corrcoef(rank(a), rank(b))[0, 1])


def boot(fn, burst, rows, rng, draws):
    """burst bootstrap of fn(index array) -> (value, lo, hi); nan draws are skipped"""
    ids = np.unique(burst[rows])
    by = {b: rows[burst[rows] == b] for b in ids}
    v = fn(rows)
    out = []
    for _ in range(draws):
        pick = rng.choice(len(ids), len(ids))
        ix = np.concatenate([by[ids[k]] for k in pick])
        x = fn(ix)
        if np.isfinite(x):
            out.append(x)
    if len(out) < 20:
        return v, float('nan'), float('nan')
    return v, float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def f3(t):
    return '%.3f [%.3f, %.3f]' % t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rater7'))
    ap.add_argument('--draws', type=int, default=2000)
    a = ap.parse_args()
    rng = np.random.default_rng(20261016)
    items = list(csv.DictReader(open(os.path.join(a.dir, 'strata.csv'))))
    picks = replay(os.path.join(a.dir, 'picks.csv'))
    n = len(items)
    pick = np.array([picks.get(int(r['idx']), '') for r in items])
    stra = np.array([r['stratum'] for r in items])
    burst = np.array([r['burst'] for r in items])
    iso = np.array([num(r['iso']) for r in items])
    g = np.array([GRADE.get(p, -1) for p in pick])
    pm, pf, pr = (np.array([num(r[k]) for r in items]) for k in ('p_m8', 'p_F1', 'p_R'))
    xe = np.array([num(r['x_E']) for r in items])
    state = np.array([r['state'] for r in items])
    lvR = np.array([r['level_R'] for r in items])
    out = []

    def P(*t):
        out.append(' '.join(str(x) for x in t))

    P(
        'Round 7 analysis: %d items, %d picked (%d graded, %d no subject, %d skip). Grades are the user\'s (human rater).'
        % (n, (pick != '').sum(), (g >= 0).sum(), (pick == 'nosubject').sum(), (pick == 'skip').sum())
    )
    P('\n1 labels (soft / mid / sharp / nosubject / skip / unpicked)')
    for st in list(dict.fromkeys(stra)) + ['all']:
        m = np.ones(n, bool) if st == 'all' else stra == st
        P(
            '  %-12s n %3d  ' % (st, m.sum())
            + ' / '.join(str((pick[m] == k).sum()) for k in ('soft', 'mid', 'sharp', 'nosubject', 'skip', ''))
        )
    P(
        '  by ISO: '
        + '; '.join(
            '%d: %s'
            % (
                i,
                ' '.join(
                    '%s %d' % (k, ((iso == i) & (pick == k)).sum()) for k in ('soft', 'mid', 'sharp', 'nosubject')
                ),
            )
            for i in np.unique(iso)
        )
    )

    scored = np.isfinite(pm) & np.isfinite(pf) & (g >= 0)
    groups = {st: np.nonzero(scored & (stra == st))[0] for st in ('disagree', 'control', 'pulse')}
    groups['pooled'] = np.nonzero(scored)[0]

    P('\n2 AUC (burst bootstrap 95 %% CI, %d draws; scored items only: disagree, control, pulse)' % a.draws)
    for what, pos in (('sharp vs rest', g == 2), ('soft vs rest (score -p)', g == 0)):
        sign = 1 if what.startswith('sharp') else -1
        for st, rows in groups.items():
            if len(rows) < 8:
                P('  %-14s %-8s n %3d  too few' % (what, st, len(rows)))
                continue
            fm = lambda ix: auc(sign * pm[ix], pos[ix])  # noqa: E731
            ff = lambda ix: auc(sign * pf[ix], pos[ix])  # noqa: E731
            fd = lambda ix: ff(ix) - fm(ix)  # noqa: E731
            P('  %-24s %-8s n %3d (pos %2d)  m8 %s  F1 %s  F1-m8 %s' % (what, st, len(rows), pos[rows].sum(),
              f3(boot(fm, burst, rows, rng, a.draws)), f3(boot(ff, burst, rows, rng, a.draws)), f3(boot(fd, burst, rows, rng, a.draws))))  # fmt: skip

    P('\n3 agreement (predicted class soft < %.2f <= mid < %.2f <= sharp against the grade)' % CUTS)
    for st, rows in groups.items():
        if len(rows) < 8:
            continue
        cm, cf = klass(pm), klass(pf)
        for nm, fn in (
            ('exact', lambda c, ix: float((c[ix] == g[ix]).mean())),
            ('within one', lambda c, ix: float((abs(c[ix] - g[ix]) <= 1).mean())),
        ):
            a1 = lambda ix: fn(cm, ix)  # noqa: E731
            a2 = lambda ix: fn(cf, ix)  # noqa: E731
            a3 = lambda ix: fn(cf, ix) - fn(cm, ix)  # noqa: E731
            P('  %-8s %-10s n %3d  m8 %s  F1 %s  F1-m8 %s' % (st, nm, len(rows), f3(boot(a1, burst, rows, rng, a.draws)),
              f3(boot(a2, burst, rows, rng, a.draws)), f3(boot(a3, burst, rows, rng, a.draws))))  # fmt: skip

    P('\n4 disagree stratum: whom the grade follows (F1 and m8 on different sides of a cut, or p apart by >= 0.25)')
    rows = groups['disagree']
    cm, cf = klass(pm), klass(pf)
    d = rows[cm[rows] != cf[rows]]
    P('  items with different predicted classes: %d of %d graded' % (len(d), len(rows)))
    if len(d):
        P(
            '  grade = F1 class %d, = m8 class %d, neither %d'
            % ((g[d] == cf[d]).sum(), (g[d] == cm[d]).sum(), ((g[d] != cf[d]) & (g[d] != cm[d])).sum())
        )
        for nm, c in (('F1 higher', cf[d] > cm[d]), ('F1 lower', cf[d] < cm[d])):
            dd = d[c]
            P(
                '  %-9s n %2d: grade = F1 %d, = m8 %d, neither %d'
                % (
                    nm,
                    len(dd),
                    (g[dd] == cf[dd]).sum(),
                    (g[dd] == cm[dd]).sum(),
                    ((g[dd] != cf[dd]) & (g[dd] != cm[dd])).sum(),
                )
            )

    P('\n5 rescue (frames of the rescue stratum; JPEG noedge, high noise, RAW state edge, se <= 0.35)')
    r5 = np.nonzero((stra == 'rescue'))[0]
    P(
        '  items %d: grades soft %d mid %d sharp %d, no subject %d, skip %d'
        % (len(r5), *((pick[r5] == k).sum() for k in ('soft', 'mid', 'sharp', 'nosubject', 'skip')))
    )
    for lv, cls in (('sharp', 2), ('likely', 1)):
        m = r5[(lvR[r5] == lv) & (g[r5] >= 0)]
        if len(m):
            pr_ = boot(
                lambda ix: float((g[ix] == 2).mean()) if cls == 2 else float((g[ix] >= 1).mean()),
                burst,
                m,
                rng,
                a.draws,
            )
            P('  rescue model level %-6s n %2d: graded %s %s%s' % (lv, len(m), 'sharp' if cls == 2 else 'mid or sharp', f3(pr_),
              '   KILL (< %.1f)' % KILL_PREC if cls == 2 and pr_[0] < KILL_PREC else ''))  # fmt: skip
    m = r5[(g[r5] >= 0)]
    if len(m):
        P(
            '  rescue p vs grade: AUC sharp vs rest %s'
            % f3(boot(lambda ix: auc(pr[ix], g[ix] == 2), burst, m, rng, a.draws))
        )
    P('  nosubject share of the stratum %.2f' % ((pick[r5] == 'nosubject').mean() if len(r5) else float('nan')))
    rp = os.path.join(a.dir, 'work', 'rescue.txt')
    if os.path.isfile(rp):
        P('  fire rate of the pool (build_rater7.py pick):')
        P('    ' + open(rp).read().replace('\n', '\n    ').rstrip())

    P('\n6 noedge-none (high-noise noedge frames the rescue does not fire on)')
    r6 = np.nonzero(stra == 'noedge_none')[0]
    P(
        '  items %d: grades soft %d mid %d sharp %d, no subject %d, skip %d'
        % (len(r6), *((pick[r6] == k).sum() for k in ('soft', 'mid', 'sharp', 'nosubject', 'skip')))
    )
    P(
        '  by RAW state: '
        + '; '.join(
            '%s: %s'
            % (
                s,
                ' '.join(
                    '%s %d' % (k, ((state[r6] == s) & (pick[r6] == k)).sum())
                    for k in ('soft', 'mid', 'sharp', 'nosubject')
                ),
            )
            for s in np.unique(state[r6])
        )
    )

    P('\n7 x_E (state edge items with a grade)')
    e = np.nonzero((state == 'edge') & (g >= 0))[0]
    if len(e) >= 8:
        P(
            '  n %d  AUC x_E sharp vs rest %s'
            % (len(e), f3(boot(lambda ix: auc(xe[ix], g[ix] == 2), burst, e, rng, a.draws)))
        )
    P(
        '  grade shares by state (all strata): '
        + '; '.join(
            '%s: %s'
            % (
                s,
                ' '.join(
                    '%s %d' % (k, ((state == s) & (pick == k)).sum()) for k in ('soft', 'mid', 'sharp', 'nosubject')
                ),
            )
            for s in np.unique(state)
        )
    )

    P('\n8 pulse runs (consecutive frames of one burst)')
    rr_m, rr_f = [], []
    runs = {}
    for i in np.nonzero((stra == 'pulse') & (g >= 0))[0]:
        runs.setdefault(burst[i], []).append(i)
    for b, ix in runs.items():
        ix = np.array(ix)
        if len(ix) >= 3:
            rr_m.append(spearman(g[ix].astype(float), pm[ix]))
            rr_f.append(spearman(g[ix].astype(float), pf[ix]))
    rr_m, rr_f = np.array(rr_m), np.array(rr_f)
    P('  runs with >= 3 graded frames: %d; mean Spearman grade vs p: m8 %.3f, F1 %.3f (nan runs, flat grades, skipped)'
      % (len(rr_m), np.nanmean(rr_m) if len(rr_m) else float('nan'), np.nanmean(rr_f) if len(rr_f) else float('nan')))  # fmt: skip

    P('\n9 split of F1 - m8 into refit (M0r - m8) and x_E (F1 - M0r); M0r = p_M0, burst bootstrap, %d draws' % a.draws)
    p0 = np.array([num(r['p_M0']) for r in items])
    ok = scored & np.isfinite(p0)
    g9 = {
        'disagree': np.nonzero(ok & (stra == 'disagree'))[0],
        'pooled': np.nonzero(ok)[0],
        'state-edge': np.nonzero(ok & (state == 'edge'))[0],
    }
    cl = {'m8': klass(pm), 'M0r': klass(p0), 'F1': klass(pf)}
    sc = {'m8': pm, 'M0r': p0, 'F1': pf}
    for st, rows in g9.items():
        if len(rows) < 8:
            P('  %-10s n %3d  too few' % (st, len(rows)))
            continue
        for nm, fn in (
            ('exact', lambda c, ix: float((c[ix] == g[ix]).mean())),
            ('within one', lambda c, ix: float((abs(c[ix] - g[ix]) <= 1).mean())),
            ('AUC sharp', None),
        ):
            if fn is None:
                v = {k: (lambda ix, k=k: auc(sc[k][ix], g[ix] == 2)) for k in sc}
            else:
                v = {k: (lambda ix, k=k: fn(cl[k], ix)) for k in sc}
            d1 = lambda ix: v['F1'](ix) - v['M0r'](ix)  # noqa: E731
            d2 = lambda ix: v['M0r'](ix) - v['m8'](ix)  # noqa: E731
            P('  %-10s %-10s n %3d  m8 %s  M0r %s  F1 %s  F1-M0r %s  M0r-m8 %s' % (st, nm, len(rows), *(f3(boot(v[k], burst, rows, rng, a.draws)) for k in sc), f3(boot(d1, burst, rows, rng, a.draws)), f3(boot(d2, burst, rows, rng, a.draws))))  # fmt: skip
        P('  %-10s mean p  m8 %.3f  M0r %.3f  F1 %.3f  (M0r-m8 %+.3f, F1-M0r %+.3f)' % (st, pm[rows].mean(), p0[rows].mean(), pf[rows].mean(), (p0 - pm)[rows].mean(), (pf - p0)[rows].mean()))  # fmt: skip
        for i in (8000, 10000, 12800):
            r = rows[iso[rows] == i]
            if len(r):
                P('    ISO %5d n %3d  mean p  m8 %.3f  M0r %.3f  F1 %.3f  (M0r-m8 %+.3f, F1-M0r %+.3f)' % (i, len(r), pm[r].mean(), p0[r].mean(), pf[r].mean(), (p0 - pm)[r].mean(), (pf - p0)[r].mean()))  # fmt: skip
    txt = '\n'.join(out) + '\n'
    open(os.path.join(a.dir, 'analyse7.txt'), 'w').write(txt)
    print(txt)


if __name__ == '__main__':
    main()
