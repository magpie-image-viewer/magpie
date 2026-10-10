# THROWAWAY research code (spot check 8, 2026-10-10). Not runtime. The grades are the user's (human rater), not agent labels.
"""Analysis of the spot-check-8 round (run it only after the user has graded): merged8 (shipped, p8) against merged9 (proposed,
p9) on the graded frames. Needs the round folder (picks.csv, strata.csv) and the raterkit helpers (bursts are the bootstrap unit,
2000 resamples, seed 20261014; the same resamples serve every paired difference).

Grades: soft, mid, sharp (No subject and Skip are left out). A level is soft / unsure / likely / sharp (index 0..3 at the cuts
0.14 / 0.31 / 0.78); the grade sits at level index soft 0, mid 1.5, sharp 3.
  exact match     soft = level soft; mid = level unsure or likely; sharp = level sharp
  within one      the level index is within 1 of the grade's index (soft: soft or unsure; mid: unsure or likely; sharp: likely
                  or sharp)
  AUC             p against the label sharp (vs soft and mid), graded items only
  direction       per graded disagree item (strata p9_higher / p9_lower): the grade follows p9 when its level is closer to the
                  grade's index than the merged8 level is, follows p8 when the merged8 level is closer; when the two levels
                  are equally far the p values to the target (soft 0, mid 0.5, sharp 1) decide; a tie remains 'neither'.

Usage: analyse8.py <round folder> [out text file]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'rater'))
from raterkit import analysis as A  # noqa: E402

IDX = dict(soft=0, unsure=1, likely=2, sharp=3)
GRADE_IDX = dict(soft=0.0, mid=1.5, sharp=3.0)
GRADE_P = dict(soft=0.0, mid=0.5, sharp=1.0)


def f3(t, sign=False):
    e, lo, hi = t
    s = '%+.3f [%+.3f, %+.3f]' if sign else '%.3f [%.3f, %.3f]'
    return s % (e, lo, hi)


def exact(r, lv):
    g = GRADE_IDX[r['pick']]
    return float(abs(IDX[r[lv]] - g) < 1.0)


def within1(r, lv):
    return float(abs(IDX[r[lv]] - GRADE_IDX[r['pick']]) <= 1.0)


def follows(r):
    g, p = GRADE_IDX[r['pick']], GRADE_P[r['pick']]
    d8, d9 = abs(IDX[r['level_m8']] - g), abs(IDX[r['level_m9']] - g)
    if d9 != d8:
        return 'p9' if d9 < d8 else 'p8'
    d8, d9 = abs(r['p8'] - p), abs(r['p9'] - p)
    return 'neither' if d8 == d9 else ('p9' if d9 < d8 else 'p8')


def report(d, log=print):
    rows = A.load_rows(d)
    g = [r for r in rows if r['pick'] in GRADE_IDX]
    log('round %s: %d items, graded soft/mid/sharp %d, no subject %d, skip %d, open %d' % (
        d, len(rows), len(g), sum(r['pick'] == 'nosubject' for r in rows), sum(r['pick'] == 'skip' for r in rows),
        sum(r['pick'] == '' for r in rows)))  # fmt: skip
    log('grades: ' + ', '.join('%s %d' % (k, sum(r['pick'] == k for r in g)) for k in GRADE_IDX))
    for nm, rs in (('all graded', g), ('disagree items', [r for r in g if r['stratum'] != 'control']),
                   ('controls', [r for r in g if r['stratum'] == 'control'])):  # fmt: skip
        if not rs:
            continue
        log('\n### %s (n %d, bursts %d)' % (nm, len(rs), len({r['burst'] for r in rs})))
        for lab, fn in (('exact match', exact), ('within one', within1)):
            a8 = A.bootstrap(rs, A.mean_of(lambda r: fn(r, 'level_m8')))
            a9 = A.bootstrap(rs, A.mean_of(lambda r: fn(r, 'level_m9')))
            df = A.paired_diff(rs, lambda r: fn(r, 'level_m9'), lambda r: fn(r, 'level_m8'))
            log('- %s: merged8 %s; merged9 %s; merged9 - merged8 %s' % (lab, f3(a8), f3(a9), f3(df, True)))
        lab = lambda r: float(r['pick'] == 'sharp')  # noqa: E731
        u8, u9 = A.auc_ci(rs, lambda r: r['p8'], lab), A.auc_ci(rs, lambda r: r['p9'], lab)

        def dstat(rr):
            return A.auc([r['p9'] for r in rr], [lab(r) for r in rr]) - A.auc(
                [r['p8'] for r in rr], [lab(r) for r in rr]
            )

        du = A.bootstrap(rs, dstat)
        log('- AUC sharp vs rest: merged8 %s; merged9 %s; merged9 - merged8 %s' % (f3(u8), f3(u9), f3(du, True)))
    dis = [r for r in g if r['stratum'] != 'control']
    log('\n### direction (disagree items, graded; grade follows p9 / p8 / neither)')
    for nm, rs in (('all', dis), ('p9 higher', [r for r in dis if r['stratum'] == 'p9_higher']),
                   ('p9 lower', [r for r in dis if r['stratum'] == 'p9_lower'])):  # fmt: skip
        c = {k: sum(follows(r) == k for r in rs) for k in ('p9', 'p8', 'neither')}
        log('- %s (n %d): p9 %d, p8 %d, neither %d' % (nm, len(rs), c['p9'], c['p8'], c['neither']))
    for nm, rs in (('level flips', [r for r in dis if r['level_m8'] != r['level_m9']]),
                   ('same level', [r for r in dis if r['level_m8'] == r['level_m9']])):  # fmt: skip
        c = {k: sum(follows(r) == k for r in rs) for k in ('p9', 'p8', 'neither')}
        log('- %s (n %d): p9 %d, p8 %d, neither %d' % (nm, len(rs), c['p9'], c['p8'], c['neither']))
    log('\n### ISO bands (disagree items, graded; within-one match of merged8 / merged9)')
    for b in A.BANDS:
        rs = [r for r in dis if r['band'] == b]
        if rs:
            log('- %s (n %d): merged8 %.3f, merged9 %.3f' % (b, len(rs), sum(within1(r, 'level_m8') for r in rs) / len(rs),
                                                           sum(within1(r, 'level_m9') for r in rs) / len(rs)))  # fmt: skip


if __name__ == '__main__':
    lines = []
    report(sys.argv[1], lambda s='': (print(s), lines.append(str(s))))
    if len(sys.argv) > 2:
        open(sys.argv[2], 'w').write('\n'.join(lines) + '\n')
