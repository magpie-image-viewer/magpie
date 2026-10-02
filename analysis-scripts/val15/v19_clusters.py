"""Do held outcomes cluster in time within batch 15 (session state), independent of TS? Medium and slow flights in
order; lag-1 agreement and number of runs vs 20000 random orderings (within type); a 10-flight moving window."""

import csv
import numpy as np

rng = np.random.default_rng(19)
r = [x for x in csv.DictReader(open('prim_val15.csv')) if int(x['flight']) >= 5]
for sc, nm in (('1', 'slow'), ('2', 'medium')):
    s = [x for x in r if x['scen'].startswith(sc)]
    h = np.array([int(x['held']) for x in s])
    ts = [int(float(x['TS'])) for x in s]
    print('%s in flight order (H/L, A=TS-2 B=TS+2):' % nm)
    print('  ' + ' '.join(('A' if t == -2 else 'B') + ('H' if v else 'L') for t, v in zip(ts, h)))
    runs = lambda v: 1 + int(np.sum(v[1:] != v[:-1]))
    agree = lambda v: np.mean(v[1:] == v[:-1])
    ro, ao = runs(h), agree(h)
    pr = [runs(rng.permutation(h)) for _ in range(20000)]
    pa = [agree(rng.permutation(h)) for _ in range(20000)]
    print(
        '  runs %d (random-order mean %.1f, P(runs <= obs) %.3f); lag-1 agreement %.2f (random mean %.2f, P(>= obs) %.3f)'
        % (ro, np.mean(pr), np.mean(np.array(pr) <= ro), ao, np.mean(pa), np.mean(np.array(pa) >= ao))
    )
    w = 7
    mv = [h[k : k + w].mean() for k in range(len(h) - w + 1)]
    print('  moving %d-flight held share: min %.2f max %.2f' % (w, min(mv), max(mv)))
