# THROWAWAY research code (spot check 9, 2026-10-11). Not runtime. The grades are the user's (human rater), not agent labels.
"""Analysis of the spot-check-9 round (run it only after the user has graded): the RAW rescue for JPEG-noedge frames of people.
Needs the round folder (picks.csv, strata.csv) and the raterkit helpers (bursts are the bootstrap unit, 2000 resamples, seed
20261014).

Grades: soft, mid, sharp (No subject and Skip are left out). Items: the rescue items (stratum rescue_*, RAW Edge Width state edge,
rescue p of the F1 form without fa_tile75) and the controls (stratum control, state none, no rescue p).
  rescue precision   among the rescue-sharp / rescue-likely items (p at or above the likely cut 0.31): the share graded sharp or mid;
                     the same for the rescue-sharp items alone (p >= 0.78) and the share graded sharp alone. Eagle's kill: the
                     precision of the rescue-sharp items below 0.8 (point estimate, with the burst bootstrap CI beside it)
  AUC                the rescue p against the grade sharp (against soft and mid), graded rescue items, burst bootstrap CI
  controls           the grades of the state none frames (a sharp or mid grade = a rescue the model cannot make: no reading)
  gate               for the rescue-sharp / likely items: precision on each side of the se and x_E cuts (the eagle rule is se <= 0.35 and
                     Ln >= 0.47); a threshold scan over se and over x_E names the cut that best separates sharp-or-mid from soft when a side
                     has at least MIN_SIDE items; 'clean' when one side has no soft grade and the other side mostly soft
Few items: every figure carries its n; the CIs are wide.

Usage: analyse9.py <round folder> [out text file]
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'rater'))
from raterkit import analysis as A  # noqa: E402

GRADES = ('soft', 'mid', 'sharp')
CUT_LIKELY = 0.31  # rescue p at or above this = a rescue-likely frame
CUT_SHARP = 0.78  # rescue p at or above this = a rescue-sharp frame
KILL = 0.8  # eagle's kill: precision of the rescue-sharp items below this
MIN_SIDE = 3  # items on each side of a gate cut


def f3(t):
    e, lo, hi = t
    return '%.3f [%.3f, %.3f]' % (e, lo, hi)


def good(r):
    """1 when the grade is sharp or mid (the rescue's call 'in focus' is right), 0 for soft"""
    return float(r['pick'] in ('mid', 'sharp'))


def prec(rows, log, name, fn=good):
    rs = rows
    if not rs:
        log('- %s: n 0' % name)
        return
    log('- %s: n %d (bursts %d), share %.3f, 95%% CI %s' % (name, len(rs), len({r['burst'] for r in rs}), sum(fn(r) for r in rs) / len(rs),
                                                           f3(A.bootstrap(rs, A.mean_of(fn)))))  # fmt: skip


def scan(rows, key, log, hi_is_good):
    """best cut of rows on key: the side with the larger precision against the other, by the gap of the two shares; cuts at the item
    values, MIN_SIDE items on each side"""
    v = sorted({r[key] for r in rows})
    best = None
    for c in v[:-1]:
        lo, hi = [r for r in rows if r[key] <= c], [r for r in rows if r[key] > c]
        if len(lo) < MIN_SIDE or len(hi) < MIN_SIDE:
            continue
        pl, ph = sum(good(r) for r in lo) / len(lo), sum(good(r) for r in hi) / len(hi)
        gap = (ph - pl) if hi_is_good else (pl - ph)
        if best is None or gap > best[0]:
            best = (gap, c, len(lo), pl, len(hi), ph)
    if best is None:
        log('- %s: no cut with %d items on each side' % (key, MIN_SIDE))
        return None
    gap, c, nl, pl, nh, ph = best
    soft_good = (nl and pl in (0.0, 1.0)) or (nh and ph in (0.0, 1.0))
    log('- %s: best cut %s <= %.4f (n %d, share good %.3f) vs above (n %d, share good %.3f), gap %+.3f%s' % (
        key, key, c, nl, pl, nh, ph, gap, '; CLEAN split (one side all one grade class)' if gap >= 0.5 and soft_good else ''))  # fmt: skip
    return c


def report(d, log=print):
    rows = A.load_rows(d)
    g = [r for r in rows if r['pick'] in GRADES]
    log('round %s: %d items, graded soft/mid/sharp %d, no subject %d, skip %d, open %d' % (
        d, len(rows), len(g), sum(r['pick'] == 'nosubject' for r in rows), sum(r['pick'] == 'skip' for r in rows),
        sum(r['pick'] == '' for r in rows)))  # fmt: skip
    resc = [r for r in g if str(r['stratum']).startswith('rescue_')]
    ctl = [r for r in g if r['stratum'] == 'control']
    log(
        'rescue items graded %d, controls graded %d. Grades are the user (human), not agent labels.'
        % (len(resc), len(ctl))
    )
    for lv in ('sharp', 'likely', 'unsure', 'soft'):
        rs = [r for r in resc if r['level_R'] == lv]
        log(
            '- rescue %s: n %d, grades %s'
            % (lv, len(rs), ', '.join('%s %d' % (k, sum(r['pick'] == k for r in rs)) for k in GRADES))
        )
    hi = [r for r in resc if r['p_R'] >= CUT_LIKELY]
    sh = [r for r in resc if r['p_R'] >= CUT_SHARP]
    log('\n### rescue precision (human grades; "good" = graded sharp or mid)')
    prec(sh, log, 'rescue-sharp (p >= %.2f), sharp or mid' % CUT_SHARP)
    prec(sh, log, 'rescue-sharp, sharp alone', lambda r: float(r['pick'] == 'sharp'))
    prec(hi, log, 'rescue-sharp or likely (p >= %.2f), sharp or mid' % CUT_LIKELY)
    prec(hi, log, 'rescue-sharp or likely, sharp alone', lambda r: float(r['pick'] == 'sharp'))
    if sh:
        p = sum(good(r) for r in sh) / len(sh)
        log(
            'eagle kill (rescue-sharp precision < %.1f): %s (point %.3f, n %d; the CI above is the honest range)'
            % (KILL, 'TRIGGERED' if p < KILL else 'not triggered', p, len(sh))
        )
    low = [r for r in resc if r['p_R'] < CUT_LIKELY]
    prec(low, log, 'rescue-soft or unsure (p < %.2f): share graded sharp or mid (missed by the rescue)' % CUT_LIKELY)
    lab = lambda r: float(r['pick'] == 'sharp')  # noqa: E731
    log(
        '\n### AUC of the rescue p against the grade sharp (vs soft and mid), n %d, bursts %d'
        % (len(resc), len({r['burst'] for r in resc}))
    )
    if resc:
        log('- AUC %s (few items: the CI is wide)' % f3(A.auc_ci(resc, lambda r: r['p_R'], lab)))
        for nm, rs in (
            ('eagle rule (Ln >= 0.47, se <= 0.35)', [r for r in resc if r['eagle'] == 1]),
            ('outside the eagle rule', [r for r in resc if r['eagle'] != 1]),
        ):
            if len(rs) >= 4:
                log('- AUC, %s, n %d: %s' % (nm, len(rs), f3(A.auc_ci(rs, lambda r: r['p_R'], lab))))
    log('\n### controls (noedge, RAW Edge Width state none, no rescue possible)')
    log('- n %d, grades %s' % (len(ctl), ', '.join('%s %d' % (k, sum(r['pick'] == k for r in ctl)) for k in GRADES)))
    log('- missed rescues (graded sharp or mid): %d of %d' % (sum(good(r) for r in ctl), len(ctl)))
    log('\n### gate (rescue-sharp / likely items, n %d)' % len(hi))
    for nm, rs in (
        ('eagle rule', [r for r in hi if r['eagle'] == 1]),
        ('outside the eagle rule', [r for r in hi if r['eagle'] != 1]),
    ):
        prec(rs, log, nm)
    scan(hi, 'se', log, hi_is_good=False)  # a large se should be the bad side
    scan(hi, 'x_E', log, hi_is_good=True)
    log('\n### ISO bands (rescue items, graded; share graded sharp or mid, rescue-sharp / likely items)')
    for b in A.BANDS:
        rs = [r for r in hi if r['band'] == b]
        if rs:
            log('- %s (n %d): %.3f' % (b, len(rs), sum(good(r) for r in rs) / len(rs)))


if __name__ == '__main__':
    lines = []
    report(sys.argv[1], lambda s='': (print(s), lines.append(str(s))))
    if len(sys.argv) > 2:
        open(sys.argv[2], 'w').write('\n'.join(lines) + '\n')
