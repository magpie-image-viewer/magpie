import sys

sys.path.insert(0, '../opus13')
import numpy as np, collections
from met import all_metrics

X, EV = all_metrics(['batch10', 'batch11', 'batch12', 'batch13'])
# my events: add fable settle computed from analyst lib for comparison is separate; here dwell vs settle
S = collections.defaultdict(list)
for e in EV:
    S[(e['b'], e['ad'])].append(e)
print('session A/D n  dwell_med  set7_med  censored7  corr(set7,dwell)  vin100_med  s0 mean  exc mean')
for k, L in sorted(S.items()):
    d = np.array([e['dwell'] for e in L])
    s = np.array([e.get('set7', np.nan) for e in L])
    c = np.array([e.get('cens7', np.nan) for e in L])
    m = np.isfinite(s)
    print(
        k,
        len(L),
        round(np.median(d)),
        round(np.nanmedian(s)),
        round(np.nanmean(c), 2),
        round(np.corrcoef(s[m], d[m])[0, 1], 2) if m.sum() > 2 else '',
        round(np.nanmedian([e['vin'] for e in L])),
        round(np.nanmean([e['s0'] for e in L]), 1),
        round(np.nanmean([e['exc'] for e in L]), 1),
    )
# analyst's own events: fable settle vs dwell
import pickle
from lib import load, group, takeoff_metrics

ev = []
for b in ['batch10', 'batch11', 'batch12', 'batch13']:
    for k, s in group(load([b])).items():
        x, e = takeoff_metrics(s)
        ev += e
S = collections.defaultdict(list)
for e in ev:
    S[(e['b'], e['ad'])].append(e)
print('\nanalyst events: session A/D n dwell_med settle_fab_med corr(fab,dwell) share fab>=dwell-10  settle7_med')
allf = []
alld = []
for k, L in sorted(S.items()):
    d = np.array([e['dwell'] for e in L])
    s = np.array([e.get('settle_fab', np.nan) for e in L])
    m = np.isfinite(s)
    allf += list(s[m])
    alld += list(d[m])
    print(
        k,
        len(L),
        round(np.median(d)),
        round(np.nanmedian(s)),
        round(np.corrcoef(s[m], d[m])[0, 1], 2),
        round(np.mean(s[m] >= d[m] - 10), 2),
        round(np.nanmedian([e.get('settle7', np.nan) for e in L])),
    )
print('pooled corr fab settle vs dwell', round(np.corrcoef(allf, alld)[0, 1], 2))
