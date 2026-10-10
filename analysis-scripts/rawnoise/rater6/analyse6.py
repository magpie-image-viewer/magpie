# THROWAWAY research code (RAW noise spike, round-6 phone rater for Edge Gated Cross, 2026-10-10). Not runtime code.
# Skeleton: NOT RUN until picks.csv exists. The labels are the user's own picks (human), not agent labels.
"""Analysis of round 6: which reading agrees with what the user sees in the zone, gated versus ungated.

  python analyse6.py [--dir <scratch>/rater6] [--boot 2000]

A pick (ungated / jpeg / gated) means "this reading matches what I see". It gives the zone a LABEL: sharp when the picked
reading's within-ISO-band percentile rank is >= 0.5, else soft (skip is dropped). Every reading is then scored by SIDE: it
agrees when its own rank is on the same side of 0.5 as the label, so all agreeing readings are credited, not only the pressed
one. Stricter agreement: also within 0.15 rank of the picked reading. "Times picked" is never an accuracy.

Readings: ungated (mg_u), jpeg (fa_p), gated at the gamma floors 0.01 / 0.02 / 0.05 (floor f: the floor-0 value mg_z when the frame's
gamma >= f, else its fallback reading, see floor_value; the shown card is floor 0.02, mg_g; a check line compares the two).
Ranks are taken against the whole usable pool (work/pool.csv) of the ISO band, not the 150 items.

Per ISO band and pooled, and for the featureless / pulse / disagree subsets of strata.csv: agreement per reading and the paired
difference gated minus ungated, with 95 % CIs of a burst-level bootstrap (bursts resampled with their items), seed 20261014.
Picks of the strata are NOT a random sample: disagree frames are selected for gated-versus-ungated disagreement, so read the
paired difference there as a test on the disputed frames, and the control frames as the check that the readings agree there.
"""

import argparse
import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, '..', 'rater5'), os.path.join(HERE, '..')):
    sys.path.insert(0, p)
from items5 import pct_rank  # noqa: E402

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
FLOORS = (0.01, 0.02, 0.05)  # gamma floors tested offline
STRICT = 0.15  # strict agreement: within this rank of the picked reading
SEED = 20261014
BANDS = ('lt1600', '1600-5000', 'ge6400')


def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def replay(path):
    """state of picks.csv (append-only, columns time, item, id, pick, undo): the last pick of each item unless undone"""
    st = {}
    for r in read_csv(path):
        k = int(r['item'])
        if r.get('undo') in ('1', 'True', 'true'):
            st.pop(k, None)
        else:
            st[k] = r['pick']
    return st


def floor_value(o, f):
    """the gated reading at gamma floor f from the two gated passes: the floor-0 value mg_z when the mask holds a share gamma
    >= f of the frame's weight; else the fallback reading: mg_g of the floor-0.02 pass when it fell back there (gamma under
    0.02, or a mask of under 16 support pixels), else (0.02 <= gamma < f) the ungated value mg_u as the stand-in (the exact
    fallback value of a frame that is gated at 0.02 was not recorded)"""
    gm = num(o['gamma'])
    if o['gated0'] in ('1', 1) and np.isfinite(gm) and gm >= f:
        return num(o['mg_z'])
    if o['gated0'] not in ('1', 1) or not np.isfinite(gm) or gm < 0.02:
        return num(o['mg_g'])
    return num(o['mg_u'])


def readings(o):
    """name -> value of the item or pool row o"""
    r = {'ungated': num(o['mg_u']), 'jpeg': num(o['fa_p'])}
    for f in FLOORS:
        r['gated%.2f' % f] = floor_value(o, f)
    return r


def rank_tables(pool):
    """(band, reading) -> sorted values of the pool"""
    t = {}
    for o in pool:
        for k, v in readings(o).items():
            if np.isfinite(v):
                t.setdefault((o['band'], k), []).append(v)
    return t


def score(items, pool, picks):
    """one row per picked item: dict(idx, band, stratum, burst, feat, pulse, agree{reading}, strict{reading})"""
    tab = rank_tables(pool)
    out = []
    for o in items:
        pk = picks.get(int(o['idx']))
        if pk is None or pk == 'skip':
            continue
        rv = readings(o)
        rk = {k: pct_rank(v, tab[(o['band'], k)]) if np.isfinite(v) and len(tab.get((o['band'], k), [])) > 2 else np.nan
              for k, v in rv.items()}  # fmt: skip
        shown = {'ungated': 'ungated', 'jpeg': 'jpeg', 'gated': 'gated0.02'}[pk]
        if not np.isfinite(rk[shown]):
            continue
        sharp = rk[shown] >= 0.5
        ag = {k: (np.isfinite(v) and (v >= 0.5) == sharp) for k, v in rk.items()}
        st = {k: bool(ag[k] and abs(v - rk[shown]) <= STRICT) for k, v in rk.items()}
        out.append(dict(idx=int(o['idx']), band=o['band'], stratum=o['stratum'], burst=o['burst'], feat=o['feat'] == '1',
                        pulse=o['pulse'] == '1', agree=ag, strict=st, pick=pk))  # fmt: skip
    return out


def boot_ci(rows, f, n, rng):
    """(estimate, lo, hi) of f(rows) with bursts resampled together with their items"""
    by = {}
    for r in rows:
        by.setdefault(r['burst'], []).append(r)
    keys = list(by)
    est = f(rows)
    if len(keys) < 2:
        return est, np.nan, np.nan
    v = []
    for _ in range(n):
        pick = [keys[j] for j in rng.integers(len(keys), size=len(keys))]
        v.append(f([r for k in pick for r in by[k]]))
    return est, float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))


def report(name, rows, n, rng):
    if not rows:
        print(f'{name}: no picks')
        return
    print(f'\n{name}: {len(rows)} items, {len({r["burst"] for r in rows})} bursts')
    names = ['ungated', 'jpeg'] + ['gated%.2f' % f for f in FLOORS]
    for kind in ('agree', 'strict'):
        print(f'  {kind} (share of items on which the reading agrees with the label)')
        for k in names:
            e, lo, hi = boot_ci(rows, lambda rr, k=k: np.mean([r[kind][k] for r in rr]), n, rng)
            print('    %-10s %.3f  [%.3f, %.3f]' % (k, e, lo, hi))
        for k in names[2:]:
            e, lo, hi = boot_ci(
                rows, lambda rr, k=k: np.mean([float(r[kind][k]) - float(r[kind]['ungated']) for r in rr]), n, rng
            )
            print('    %-10s minus ungated  %+.3f  [%+.3f, %+.3f]' % (k, e, lo, hi))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=os.path.join(SCRATCH, 'rater6'))
    ap.add_argument('--boot', type=int, default=2000)
    a = ap.parse_args()
    items = read_csv(os.path.join(a.dir, 'strata.csv'))
    pool = read_csv(os.path.join(a.dir, 'work', 'pool.csv'))
    picks = replay(os.path.join(a.dir, 'picks.csv'))
    rows = score(items, pool, picks)
    rng = np.random.default_rng(SEED)
    print(
        'picks',
        len(picks),
        'scored',
        len(rows),
        '(skips and unreadable ranks dropped); who was shown: pick counts are NOT accuracies',
    )
    # check of the offline floor 0.02 against the shown gated reading (mg_g)
    bad = sum(1 for o in items if abs(floor_value(o, 0.02) - num(o['mg_g'])) > 1e-3)
    print('floor 0.02 substitution differs from the shown gated reading on', bad, 'of', len(items), 'items')
    report('pooled', rows, a.boot, rng)
    for b in BANDS:
        report('ISO band ' + b, [r for r in rows if r['band'] == b], a.boot, rng)
    report('featureless frames', [r for r in rows if r['feat']], a.boot, rng)
    report('pulse runs', [r for r in rows if r['pulse']], a.boot, rng)
    for st in ('disagree', 'control'):
        report('stratum ' + st, [r for r in rows if r['stratum'] == st], a.boot, rng)


if __name__ == '__main__':
    main()
