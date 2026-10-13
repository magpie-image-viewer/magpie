# throwaway spike, 2026-10-15 (subj-burst). Part 0: frames and bursts without a single camera AF box.
"""Counts per set and ISO band. Run: source agent-env.sh; $MAGPIE_PY analysis-scripts/subj-burst/part0.py"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

res = []
for nm in ('G', 'N', 'P'):
    d = C.load_set(nm)
    d['miss'] = [C.no_single(a) for a in d.af]
    d['has_af'] = [a is not None for a in d.af]
    d['band'] = [C.band(i) if i == i else 'unknown' for i in d.iso]
    print(f'== {nm}: frames {len(d)}, bursts {d.burst.nunique()}, frames without af row {(~d.has_af).sum()}')
    for b in ['all'] + [x[0] for x in C.ISO_BANDS] + ['unknown']:
        s = d if b == 'all' else d[d.band == b]
        if not len(s):
            continue
        bm = s.groupby('burst').miss.agg(['all', 'any'])
        print(
            f'  {b:10s} frames {len(s):4d} no-single {int(s.miss.sum()):4d} ({100 * s.miss.mean():.1f}%) | bursts {len(bm):3d} '
            f'all-frames-no-single {int(bm["all"].sum()):3d} some-frame {int(bm["any"].sum()):3d}'
        )
