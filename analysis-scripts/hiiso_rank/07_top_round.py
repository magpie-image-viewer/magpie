# THROWAWAY analysis code (top-frames round candidate lists, 2026-10-15). Not runtime. numpy only.
"""Write top_round.json per high-ISO series: the frames the scorers put on top, plus the frame of the user's old
Bradley-Terry peak, so that the top frames get judged directly against each other in Pair Rating (field/pairs.py TOP_FILE).

Scorers (higher is sharper): Band Ladder bl_rel, Green Detail gd_z, NN run 2 nn_run2, read from the cached feature csvs of
01_features.py (frame index k is its column k = R52 number - (6178 + 30 * series)). Per series each scorer ranks the frames it
has a value for (1 = best); a frame's rank sum is the sum over the scorers that have a value for it (a missing value is
skipped); the TOP frames with the lowest rank sum, ties broken by the better bl_rel, form the list. The old peak of the
user's Bradley-Terry fit (OLD_PEAK) is added when it is not in the list.
Also prints, per series, how many pairs of the list the user's picks (a scratch copy of picks.csv, read only) already
judge directly (an undo row takes back the last pick of its burst) and how many are left for the round.
Usage: python 07_top_round.py <features-all.csv> <features-c.csv> <picks snapshot> <export dir with s00..s11> [top=6]
Writes <export dir>/sNN/top_round.json = {"frames": [k, ...]} for series 0..11 (series 12 has no features: skipped).
"""

import csv
import json
import os
import sys

import numpy as np

SCORERS = ('bl_rel', 'gd_z', 'nn_run2')  # the scorers whose ranks are summed
OLD_PEAK = {
    0: 24,
    1: 13,
    2: 12,
    3: 5,
    4: 6,
    5: 15,
    6: 9,
    7: 10,
    8: 11,
    9: 16,
    10: 13,
    11: 12,
}  # the user's old Bradley-Terry peak frame per series
BASE = 6178  # R52 number of series 0, frame 0
SERIES_N = 30  # frames per series


def num(s):
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def read_features(paths):
    """{series: {k: {scorer: value or None}}} from the csvs"""
    out = {}
    for p in paths:
        with open(p, newline='', encoding='utf-8') as f:
            for r in csv.DictReader(f):
                s, k = int(r['series']), int(r['k'])
                n = int(r['name'][4:-4]) - (BASE + SERIES_N * s)
                assert n == k, (r['name'], s, k)
                out.setdefault(s, {})[k] = {c: num(r.get(c)) for c in SCORERS}
    return out


def top_frames(rows, top):
    """the TOP frames of a series by lowest rank sum (tie: higher bl_rel) -> list of k"""
    rsum = {}
    for c in SCORERS:
        have = sorted((k for k, v in rows.items() if v[c] is not None), key=lambda k: -rows[k][c])
        for rank, k in enumerate(have, 1):
            rsum[k] = rsum.get(k, 0) + rank
    order = sorted(rsum, key=lambda k: (rsum[k], -(rows[k]['bl_rel'] if rows[k]['bl_rel'] is not None else -1e9)))
    return order[:top]


def judged(picks, series):
    """the frame pairs {k, k'} the user's picks judge directly in a series, as a set of frozensets"""
    key = f'2026-October-14-highiso/R52_{BASE + SERIES_N * series}.CR3+30'
    off = BASE + SERIES_N * series
    seq = []
    with open(picks, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['burst'] != key or r['pick'] in ('unratable', 'ratable', 'motion', 'review'):
                continue
            if r['pick'] == 'undo':
                if seq:
                    seq.pop()
                continue
            if r['a'].startswith('R52_') and r['b'].startswith('R52_'):
                seq.append(frozenset((int(r['a'][4:-4]) - off, int(r['b'][4:-4]) - off)))
    return set(seq)


def main():
    feats = read_features(sys.argv[1:3])
    picks, export = sys.argv[3], sys.argv[4]
    top = int(sys.argv[5]) if len(sys.argv) > 5 else 6
    for s in range(12):
        ks = top_frames(feats[s], top)
        if OLD_PEAK[s] not in ks:
            ks.append(OLD_PEAK[s])
        ks.sort()
        d = os.path.join(export, f's{s:02d}')
        with open(os.path.join(d, 'top_round.json'), 'w', encoding='utf-8') as f:
            json.dump({'frames': ks}, f)
        pairs = {frozenset((a, b)) for i, a in enumerate(ks) for b in ks[i + 1 :]}
        have = judged(picks, s) & pairs
        print(f'S{s:02d} frames {ks} pairs {len(pairs)} judged {len(have)} left {len(pairs) - len(have)}')


if __name__ == '__main__':
    main()
