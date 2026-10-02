"""Frozen-box flag sanity: every af_frozen=1 still has the same single box as the still before it (t_ms order);
and the first still of a frozen run (box unchanged since it stopped) is never flagged."""

import collections
from vlib import *

for b in ('batch15', 'batch7'):
    rows = load(b)
    fls = flights_by_time(rows)
    n = same = first_unflagged = 0
    for fl in fls:
        s = sorted(fl, key=lambda d: (d['t_ms'], d['T']))
        for a, c in zip(s, s[1:]):
            if c['af_frozen'] == 1:
                n += 1
                same += a['af_boxes'] == c['af_boxes'] and c['nbox'] == 1
        # a frozen run's first still (box equal to next ones, but flagged 0) -> is it 'on bird'?
        for a, c in zip(s, s[1:]):
            if c['af_frozen'] == 1 and a['af_frozen'] != 1 and a['af_boxes'] == c['af_boxes'] and a['t_ms'] >= 0:
                first_unflagged += 1
    print(
        '%s: frozen stills %d, same box as previous still %d; frozen runs whose first still is unflagged: %d'
        % (b, n, same, first_unflagged)
    )
# in batch 15: does any primary 'held' first-clear still sit at the start of a frozen run?
from v2_primary import outcome

rows = load('batch15')
fls = flights_by_time(rows)
k = 0
for i, fl in enumerate(fls[4:]):
    o, allc, cr, seq = outcome(fl)
    j = o['j']
    if o['held'] and j + 1 < len(seq) and seq[j + 1]['af_frozen'] == 1 and seq[j + 1]['af_boxes'] == seq[j]['af_boxes']:
        k += 1
        print('  held still that starts a frozen run:', seq[j]['file'])
print('batch 15 held outcomes at the start of a frozen run:', k)
