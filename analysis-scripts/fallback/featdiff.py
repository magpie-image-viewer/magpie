"""THROWAWAY (spike sparrow-fallback-recal): alone u_abs of 102EOSR5/R52_1071 from the viewer-pass feats, with one eagle-card feature
swapped in at a time, to find which reading moves the fallback level between the two pipelines."""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from field import merged  # noqa: E402

W = '/home/yaro/personal-repos/r52-viewer/magpie-data/sparrow-fallback-recal'
mine = [r for r in json.load(open(W + '/test_c102/records.json')) if r['key'] == '102EOSR5/R52_1071.CR3'][0]['feats']
eag = [
    r
    for r in json.load(open('/home/yaro/personal-repos/r52-viewer/magpie-data/eagle-card2/card.json'))
    if r['id'] == '102/R52_1071.CR3'
][0]['feats']
print('mine  u_abs %.3f S %.1f' % tuple([merged.explain(mine)[k] for k in ('u_abs', 'score')]))
print('eagle u_abs %.3f S %.1f' % tuple([merged.explain(eag)[k] for k in ('u_abs', 'score')]))
for k in sorted(set(mine) | set(eag)):
    if mine.get(k) != eag.get(k):
        f = dict(mine)
        f[k] = eag.get(k)
        e = merged.explain(f)
        print(
            f'  swap {k:12s} mine={mine.get(k)!r:.22} eagle={eag.get(k)!r:.22} -> u_abs {e["u_abs"]:.3f} S {e["score"]:.1f}'
        )
