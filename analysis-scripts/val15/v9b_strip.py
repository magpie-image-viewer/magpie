"""Strip-state shares with the analyst's denominator (bird drawn, bird==1, incl. partly off screen)."""

from vlib import *
import collections, numpy as np

for b in ('batch7', 'batch14', 'batch15'):
    rows = load(b)
    dr = [d for d in rows if d['bird'] == 1]
    c = collections.Counter(d['focus_state'] or 'none' for d in dr)
    n = sum(c.values())
    print(b, 'bird drawn (bird==1, incl. partly off screen):', {k: '%.1f%%' % (100 * v / n) for k, v in c.items()})
    ed = [d for d in dr if d['focus_state'] == 'edge']
    print(
        '   edge: n',
        len(ed),
        'bird_in=0 share %.0f%%' % (100 * np.mean([d['bird_in'] != 1 for d in ed])),
        'TS split',
        dict(collections.Counter(d['TS'] for d in ed)),
    )
