# THROWAWAY research code (spot check 10, 2026-10-11). Not runtime. The grades are the user's (human rater), not agent labels.
"""Analysis of the spot-check-10 round (run it only after the user has graded): within-burst ranking at very high noise.
Needs the round folder (picks.csv, strata.csv) and the raterkit helpers (the bootstrap unit is the run, 2000 resamples, seed
20261014).

Grades: soft 0, mid 1, sharp 2 (No subject and Skip are left out). Readings (higher = sharper): lum_r2post, p_R3 (RAW-only p, the
merged form on lum_r2post, lum_z2_log10, x_E), mg_p (merged Fusion p, empty for noedge frames), lib_p (library p of the JPEG), x_E.
  per run        Spearman rho between the grades and each reading (runs with at least 3 graded frames, a reading and a grade that vary);
                 mean rho over those runs with the run bootstrap CI
  top-1          share of runs where the frame a reading ranks highest holds the user's best grade (ties of the best grade all count);
                 the chance value (mean share of best-grade frames in the run) stands beside it; runs where the reading is missing for a
                 frame are left out of that reading
  pooled AUC     grade sharp against soft and mid over all graded frames, run bootstrap CI (few runs: the CI is wide)
  levels         the current level against the grade: confusion table, and the agreement 'level sharp or likely with grade sharp or mid,
                 level unsure or soft with grade soft'; the noedge and overnoise (fa_sn >= 7) frames listed with their grades
Few items: every figure carries its n; the CIs are wide.

Usage: analyse10.py <round folder> [out text file]
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'rater'))
from raterkit import analysis as A  # noqa: E402

GRADE = dict(soft=0, mid=1, sharp=2)
READ = (
    ('lum_r2post', 'lum_r2post'),
    ('p_R3', 'RAW-only p (R3)'),
    ('mg_p', 'Fusion p (mg_p)'),
    ('lib_p', 'library p'),
    ('x_E', 'x_E'),
)
OVERNOISE = 7.0  # fa_sn at and above this counts as overnoise (the 854 set has 5 rows there)


def f3(t):
    e, lo, hi = t
    return '%.3f [%.3f, %.3f]' % (e, lo, hi)


def val(r, k):
    v = r.get(k)
    return float(v) if isinstance(v, float) and np.isfinite(v) else float('nan')


def ranks(v):
    """average ranks (ties share the mean rank)"""
    v = np.asarray(v, float)
    o = np.argsort(v, kind='mergesort')
    r = np.empty(len(v))
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[o[j + 1]] == v[o[i]]:
            j += 1
        r[o[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x, y):
    """Spearman rho, nan when fewer than 3 pairs or either side does not vary"""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return float('nan')
    return float(np.corrcoef(ranks(x), ranks(y))[0, 1])


def runs_of(rows):
    g = {}
    for r in rows:
        g.setdefault(r['burst'], []).append(r)
    return [sorted(v, key=lambda r: r['pos']) for v in g.values()]


def rho_stat(key):
    def stat(rs):
        v = [spearman([val(r, key) for r in run], [GRADE[r['pick']] for r in run]) for run in runs_of(rs)]
        v = [x for x in v if np.isfinite(x)]
        return float(np.mean(v)) if v else float('nan')

    return stat


def top1(run, key):
    """(1 or 0, chance) of a run: does the top-ranked frame hold the best grade; None when the reading is missing or the grades tie"""
    s = np.array([val(r, key) for r in run])
    g = np.array([GRADE[r['pick']] for r in run])
    if len(run) < 3 or not np.isfinite(s).all() or np.ptp(g) == 0:
        return None
    return float(g[int(np.argmax(s))] == g.max()), float((g == g.max()).mean())


def top1_stat(key):
    def stat(rs):
        t = [top1(run, key) for run in runs_of(rs)]
        t = [x[0] for x in t if x is not None]
        return float(np.mean(t)) if t else float('nan')

    return stat


def report(d, log=print):
    rows = A.load_rows(d)
    gr = [r for r in rows if r['pick'] in GRADE]
    log('# Spot check 10: within-burst ranking at very high noise (user grades; items %d)' % len(rows))
    log(
        'answered %d of %d; ' % (sum(r['pick'] != '' for r in rows), len(rows))
        + ', '.join('%s %d' % (k, sum(r['pick'] == k for r in rows)) for k in list(GRADE) + ['nosubject', 'skip'])
    )
    log(
        'graded %d frames in %d runs; ISO %s'
        % (
            len(gr),
            len({r['burst'] for r in gr}),
            ', '.join('%d %d' % (k, sum(r['iso'] == k for r in gr)) for k in sorted({r['iso'] for r in gr})),
        )
    )
    if not gr:
        return
    log('\n### grades by run (positions in order; grade s soft, m mid, S sharp, - other)')
    for run in runs_of(rows):
        log(
            '- %s: %s; levels %s'
            % (
                run[0]['burst'],
                ' '.join({'soft': 's', 'mid': 'm', 'sharp': 'S'}.get(r['pick'], '-') for r in run),
                ' '.join(r['level'] for r in run),
            )
        )
    log(
        '\n### per-run Spearman rho (grades vs reading; runs with >= 3 graded frames and variation), mean over runs, run bootstrap 95 % CI'
    )
    for k, nm in READ:
        per = [spearman([val(r, k) for r in run], [GRADE[r['pick']] for r in run]) for run in runs_of(gr)]
        per = [x for x in per if np.isfinite(x)]
        log(
            '- %s: runs %d, mean rho %s; per run %s'
            % (nm, len(per), f3(A.bootstrap(gr, rho_stat(k))) if per else 'nan', ' '.join('%+.2f' % x for x in per))
        )
    log(
        '\n### top-1 agreement (the reading\'s top frame holds the user\'s best grade; runs where the grades differ and the reading is complete)'
    )
    for k, nm in READ:
        t = [top1(run, k) for run in runs_of(gr)]
        t = [x for x in t if x is not None]
        if t:
            log(
                '- %s: runs %d, top-1 %s; chance %.3f'
                % (nm, len(t), f3(A.bootstrap(gr, top1_stat(k))), float(np.mean([c for _, c in t])))
            )
        else:
            log('- %s: no usable run' % nm)
    log(
        '\n### pooled AUC, grade sharp against soft and mid (n %d, runs %d; few runs: the CI is wide)'
        % (len(gr), len({r['burst'] for r in gr}))
    )
    lab = lambda r: float(r['pick'] == 'sharp')  # noqa: E731
    for k, nm in READ:
        n = sum(np.isfinite(val(r, k)) for r in gr)
        log('- %s (n %d): AUC %s' % (nm, n, f3(A.auc_ci(gr, lambda r, k=k: val(r, k), lab))))
    log('\n### current level against the grade (rows level, columns grade)')
    levs = ['sharp', 'likely', 'unsure', 'soft', 'noedge']
    log(
        '- level: '
        + ' | '.join(
            '%s %d/%d/%d' % (l, *(sum(r['level'] == l and r['pick'] == g for r in gr) for g in GRADE)) for l in levs
        )
        + '  (soft/mid/sharp counts per level)'
    )
    sc = [r for r in gr if r['level'] != 'noedge']
    ag = [
        float(
            (r['level'] in ('sharp', 'likely') and r['pick'] in ('mid', 'sharp'))
            or (r['level'] in ('unsure', 'soft') and r['pick'] == 'soft')
        )
        for r in sc
    ]
    log(
        '- agreement (sharp or likely with grade sharp or mid; unsure or soft with soft), scored frames n %d: %.3f'
        % (len(sc), float(np.mean(ag)) if ag else float('nan'))
    )
    log('\n### noedge and overnoise frames (graded)')
    for nm, rs in (
        ('noedge', [r for r in gr if r['level'] == 'noedge']),
        ('fa_sn >= %.0f' % OVERNOISE, [r for r in gr if val(r, 'fa_sn') >= OVERNOISE]),
    ):
        log(
            '- %s: n %d, grades %s'
            % (nm, len(rs), ', '.join('%s %d' % (g, sum(r['pick'] == g for r in rs)) for g in GRADE))
        )
    log(
        '- noedge frames: '
        + '; '.join(
            '%s %s (p_R3 %.2f, state %s) %s' % (r['file'], r['run'], val(r, 'p_R3'), r['state'], r['pick'])
            for r in gr
            if r['level'] == 'noedge'
        )
    )


if __name__ == '__main__':
    lines = []
    report(sys.argv[1], lambda s='': (print(s), lines.append(str(s))))
    if len(sys.argv) > 2:
        open(sys.argv[2], 'w').write('\n'.join(lines) + '\n')
