# THROWAWAY research code (RAW noise spike, round-5 phone rater, 2026-10-07). Not runtime code. Reads picks.csv and the
# hidden strata.csv of the rater folder; writes nothing but a text report. Run on the 2026-10-07 picks (with the strata_fix.csv
# of build_rater5.py fix for the items under the local raw root).
# The grades are human grades of one rater (the user). Agent labels do not appear in this round.
"""Analysis of round 5: which RAW reading agrees best with the user's grades.

  python analyse5.py [--dir <rater5 folder>] [--strata strata.csv] [--picks picks.csv] [--boots 2000] [--seed 20261006]

For each reading of v1, v2, n1, n4, e1 (and the Fusion p mg_p and the JPEG fa_p as references):
  - Spearman rank correlation with the 3-level grade (soft 0, mid 1, sharp 2), all graded items;
  - AUC soft vs sharp (the reading ranks a sharp item above a soft one), mid items left out;
  - within-burst pairwise accuracy on stratum 1 (burst runs): of the pairs of one burst with different grades, the share
    in which the reading orders the two frames as the user did (ties of the reading do not count);
each with a 95 % CI from a bootstrap over bursts (the unit is the burst id of strata.csv, an item outside a run is its own
burst), 2000 draws, seed 20261006; split by zone-SNR tertile (the main split) and by ISO band (cross-check only).
Paired differences against v1 are reported with their own bootstrap CI (the same draws). Anchors: the already graded frames
shown blind again; the new grade against the old four-grade rating (sharp -> sharp, slight -> mid, soft and verysoft -> soft):
the share equal and the share within one level. Skips are left out everywhere.
"""

import argparse
import csv
import os
import warnings

import numpy as np

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
LEVEL = {'soft': 0, 'mid': 1, 'sharp': 2}  # the page buttons
OLD = {'sharp': 2, 'slight': 1, 'soft': 0, 'verysoft': 0}  # the four grades of the ratings file mapped to three levels
READINGS = ('v1', 'v2', 'n1', 'n4', 'e1', 'mg_p', 'fa_p')
EXTRA = ('mg_main', 'lum_r2post')  # reported when the strata file has them (strata_fix.csv)
STRATA = ('burst', 'disagree', 'middle', 'anchor')
BANDS = ('lt1600', '1600-5000', 'ge6400')


def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


def num(v):
    return float(v) if v not in (None, '') else float('nan')


def load(strata, picks):
    """items = list of dicts: idx, stratum, burst, band, tertile, grade level, the readings, anchor_grade; only the picks whose
    idx is in the strata file (a subset file such as strata_fix.csv keeps only its items)"""
    rows = read_csv(strata)
    st = {int(r['idx']): r for r in rows}
    keys = [k for k in READINGS + EXTRA if k in rows[0]]
    items = []
    for r in read_csv(picks):
        if r['grade'] not in LEVEL or int(r['idx']) not in st:  # skip, or outside the subset
            continue
        s = st[int(r['idx'])]
        o = dict(idx=int(r['idx']), stratum=s['stratum'], burst=s['burst'], band=s['band'], tertile=int(s['tertile']),
                 y=LEVEL[r['grade']], anchor=s['anchor_grade'])  # fmt: skip
        for k in keys:
            o[k] = num(s[k])
        items.append(o)
    return items


def ranks(x):
    """average ranks (ties averaged), 1-based"""
    order = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[order] = np.arange(1, len(x) + 1)
    xs = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and xs[j + 1] == xs[i]:
            j += 1
        r[order[i : j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    return r


def spearman(x, y):
    if len(x) < 5 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return float('nan')
    return float(np.corrcoef(ranks(x), ranks(y))[0, 1])


def auc(x, y):
    """P(reading of a sharp item > reading of a soft item), ties half; mid items left out"""
    a, b = x[y == 2], x[y == 0]
    if len(a) == 0 or len(b) == 0:
        return float('nan')
    gt = (a[:, None] > b[None, :]).sum() + 0.5 * (a[:, None] == b[None, :]).sum()
    return float(gt / (len(a) * len(b)))


def pair_acc(x, y, burst):
    """share of same-burst pairs with different grades that the reading orders as the grades; reading ties left out"""
    ok = n = 0
    for b in set(burst):
        ix = np.where(burst == b)[0]
        for i in range(len(ix)):
            for j in range(i + 1, len(ix)):
                a, c = ix[i], ix[j]
                if y[a] == y[c] or x[a] == x[c]:
                    continue
                n += 1
                ok += (x[a] > x[c]) == (y[a] > y[c])
    return ok / n if n else float('nan')


def metrics(items, k):
    """(spearman, auc, within-burst pair accuracy on stratum 1) of reading k over the items with the reading"""
    it = [o for o in items if np.isfinite(o[k])]
    x = np.array([o[k] for o in it])
    y = np.array([o['y'] for o in it])
    bur = np.array([o['burst'] for o in it])
    s1 = np.array([o['stratum'] == 'burst' for o in it])
    return (spearman(x, y) if len(x) else float('nan'), auc(x, y) if len(x) else float('nan'),
            pair_acc(x[s1], y[s1], bur[s1]) if s1.any() else float('nan'))  # fmt: skip


def boot(items, rng, boots, fn):
    """fn(items) -> tuple; the point value and the 2.5 / 97.5 percentiles over burst resamples"""
    ids = sorted({o['burst'] for o in items})
    by = {b: [o for o in items if o['burst'] == b] for b in ids}
    pt = np.array(fn(items), float)
    ds = []
    for _ in range(boots):
        pick = rng.integers(0, len(ids), len(ids))
        ds.append(fn([o for i in pick for o in by[ids[i]]]))
    ds = np.array(ds, float)
    lo, hi = np.nanpercentile(ds, 2.5, axis=0), np.nanpercentile(ds, 97.5, axis=0)
    return pt, lo, hi


def report(items, name, boots, seed, out):
    rng = np.random.default_rng(seed)
    out.append(f'\n== {name}: {len(items)} graded items, {len({o["burst"] for o in items})} bursts')
    if len(items) < 10:
        return
    ys = np.array([o['y'] for o in items])
    out.append('  grades: soft %d, mid %d, sharp %d' % ((ys == 0).sum(), (ys == 1).sum(), (ys == 2).sum()))
    for k in [k for k in READINGS + EXTRA if k in items[0]]:
        pt, lo, hi = boot(items, rng, boots, lambda it, k=k: metrics(it, k))
        out.append('  %-5s spearman %+.3f [%+.3f %+.3f]   AUC soft-vs-sharp %.3f [%.3f %.3f]   within-burst pair acc %.3f [%.3f %.3f]'
                   % (k, pt[0], lo[0], hi[0], pt[1], lo[1], hi[1], pt[2], lo[2], hi[2]))  # fmt: skip
    for k in READINGS[1:5]:  # paired difference to v1 (same draws per reading: the rng is re-seeded)
        pt, lo, hi = boot(
            items, np.random.default_rng(seed), boots, lambda it, k=k: np.subtract(metrics(it, k), metrics(it, 'v1'))
        )
        out.append(
            '  %-5s minus v1: spearman %+.3f [%+.3f %+.3f]   AUC %+.3f [%+.3f %+.3f]'
            % (k, pt[0], lo[0], hi[0], pt[1], lo[1], hi[1])
        )


def pair_table(items, out):
    """stratum 'burst': per reading, how many same-burst pairs have different grades, how many the reading orders as the
    grades, how many it ties, and in how many bursts; then the list of bursts that have such pairs"""
    b = [o for o in items if o['stratum'] == 'burst']
    out.append(
        f'\n== within-burst pairs (stratum burst): {len(b)} graded items in {len({o["burst"] for o in b})} bursts'
    )
    by = {}
    for o in b:
        by.setdefault(o['burst'], []).append(o)
    multi = {k: v for k, v in by.items() if len(v) > 1}
    diff = {k: [(p, q) for i, p in enumerate(v) for q in v[i + 1 :] if p['y'] != q['y']] for k, v in multi.items()}
    out.append('  bursts with 2+ graded items %d, with a pair of different grades %d, pairs of different grades %d'
               % (len(multi), sum(1 for v in diff.values() if v), sum(len(v) for v in diff.values())))  # fmt: skip
    for k in [k for k in READINGS + EXTRA if b and k in b[0]]:
        right = wrong = tie = nb = 0
        for v in diff.values():
            r0, w0 = right, wrong
            for p, q in v:
                if not (np.isfinite(p[k]) and np.isfinite(q[k])):
                    continue
                if p[k] == q[k]:
                    tie += 1
                elif (p[k] > q[k]) == (p['y'] > q['y']):
                    right += 1
                else:
                    wrong += 1
            nb += (right + wrong) > (r0 + w0)
        out.append(
            '  %-10s pairs with a reading order: right %2d, wrong %2d, reading ties %d, bursts counted %d'
            % (k, right, wrong, tie, nb)
        )
    for k, v in diff.items():
        if v:
            out.append('  burst %s: grades %s' % (k, ' '.join(('soft', 'mid', 'sharp')[o['y']] for o in multi[k])))


def anchors(items, out):
    a = [o for o in items if o['stratum'] == 'anchor' and o['anchor'] in OLD]
    out.append(f'\n== anchors (blind again): {len(a)} graded')
    if not a:
        return
    d = np.array([o['y'] - OLD[o['anchor']] for o in a])
    out.append('  equal %.3f, within one level %.3f' % ((d == 0).mean(), (np.abs(d) <= 1).mean()))
    for g in OLD:
        s = [o['y'] - OLD[g] for o in a if o['anchor'] == g]
        if s:
            out.append('  was %-8s n %2d  equal %.2f' % (g, len(s), np.mean(np.array(s) == 0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rawnoise', 'rater5'))
    ap.add_argument('--strata', default=None, help='default <dir>/strata.csv')
    ap.add_argument('--picks', default=None, help='default <dir>/picks_final_2026-10-07.csv')
    ap.add_argument('--boots', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=20261006)
    a = ap.parse_args()
    warnings.simplefilter('ignore')  # all-NaN bootstrap slices of tiny groups
    items = load(
        a.strata or os.path.join(a.dir, 'strata.csv'), a.picks or os.path.join(a.dir, 'picks_final_2026-10-07.csv')
    )
    out = [f'round 5, human grades of one rater, {len(items)} graded (skips left out)']
    report(items, 'all', a.boots, a.seed, out)
    for t in range(3):
        report([o for o in items if o['tertile'] == t], f'zone-SNR tertile {t} (0 = lowest)', a.boots, a.seed, out)
    for b in BANDS:
        report([o for o in items if o['band'] == b], f'ISO band {b} (cross-check)', a.boots, a.seed, out)
    for g in STRATA:
        report([o for o in items if o['stratum'] == g], f'stratum {g}', a.boots, a.seed, out)
    pair_table(items, out)
    anchors(items, out)
    print('\n'.join(out))


if __name__ == '__main__':
    main()
