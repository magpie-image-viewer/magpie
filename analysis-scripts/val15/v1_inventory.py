"""Inventory: own takeoff segmentation vs af_bird's takeoff ids, TS from exif TSV vs CSV, order, runs, QC."""

import collections, csv
import numpy as np
from vlib import *

rows = load('batch15')
# exif TSV (independent read of the JPEGs by the analyst's exiftool run; file, time, case, TS, AD, ...)
ex = {}
for line in open(f'{R}/batch15/exif15.tsv'):
    f = line.rstrip('\n').split('\t')
    ex[f[0]] = f
mis = [d['file'] for d in rows if ex.get(d['file'], [None] * 5)[3] != str(d['TS'])]
print('rows', len(rows), 'exif rows', len(ex), 'TS mismatches CSV vs exif TSV:', len(mis))
print('files not in exif:', len([d for d in rows if d['file'] not in ex]))

fls = flights_by_time(rows)
print('own flights (time order, key=(rep,scen), gap 3 s):', len(fls))
# per flight: TS unique? af_bird takeoff unique?
bad = 0
for i, fl in enumerate(fls):
    tss = {d['TS'] for d in fl}
    tks = {d['takeoff'] for d in fl}
    if len(tss) > 1 or len(tks) > 1:
        bad += 1
        print('  flight', i + 1, 'TS', tss, 'af_bird takeoffs', tks)
print('flights with >1 TS or >1 af_bird takeoff id:', bad)
# af_bird takeoff ids mapping to >1 own flight
m = collections.defaultdict(set)
for i, fl in enumerate(fls):
    for d in fl:
        m[d['takeoff']].add(i)
print('af_bird takeoff ids spanning >1 own flight:', sum(len(v) > 1 for v in m.values()), ' n ids', len(m))

# max intra-flight gap, and whether any flight lacks post-takeoff stills
print('\nflight  TS  rep scen  n  n_pre n_fl  t_first t_last  maxgap_s  first_time')
seqinfo = []
for i, fl in enumerate(fls):
    T = [d['T'] for d in fl]
    gaps = np.diff(T) if len(T) > 1 else [0]
    npre = sum(d['t_ms'] < 0 for d in fl)
    nfl = len(flight_stills(fl))
    seqinfo.append(
        (
            i + 1,
            fl[0]['TS'],
            int(fl[0]['rep']),
            int(fl[0]['scen']),
            len(fl),
            npre,
            nfl,
            int(min(d['t_ms'] for d in fl)),
            int(max(d['t_ms'] for d in fl)),
            max(gaps),
            fl[0]['time'][11:22],
        )
    )
for s in seqinfo:
    print('%3d  %+d  %2d  %d  %3d  %3d  %3d  %6d %6d  %6.2f  %s' % s)

# rep sequence continuity
reps = [s[2] for s in seqinfo]
sc = [s[3] for s in seqinfo]
print('\nrep sequence:', reps)
print('scen sequence:', ''.join(map(str, sc)))
print(
    'rep steps != +1 (mod 32):',
    [(k + 1, reps[k], reps[k + 1]) for k in range(len(reps) - 1) if (reps[k + 1] - reps[k]) % 32 != 1],
)
print('scen alternates every flight:', all(sc[k] != sc[k + 1] for k in range(len(sc) - 1)))
tsq = [s[1] for s in seqinfo]
runs = [(k, len(list(g))) for k, g in itertools.groupby(tsq)]
print('runs:', ' '.join(('A' if k == -2 else 'B') + str(n) for k, n in runs))
print('n runs', len(runs), 'run lengths', collections.Counter(n for _, n in runs))
print('TS counts all', collections.Counter(tsq), ' flights 5-84:', collections.Counter(tsq[4:]))
print('by type flights 5-84:', collections.Counter((s[1], s[3]) for s in seqinfo[4:]))
# t_ms monotone within flight in capture-time order?
nonmono = []
for i, fl in enumerate(fls):
    t = [d['t_ms'] for d in fl]
    for k in range(len(t) - 1):
        if t[k + 1] <= t[k]:
            nonmono.append((i + 1, fl[k]['file'], t[k], t[k + 1]))
print('non-advancing t_ms in capture order:', nonmono)
# residual of t_ms vs camera time within flight (flight stills only)
res = []
for fl in fls:
    fs = [d for d in fl if d['t_ms'] >= 0]
    if len(fs) < 3:
        continue
    T = np.array([d['T'] for d in fs])
    t = np.array([d['t_ms'] for d in fs])
    off = np.median(t - 1000 * (T - T[0]))
    res += list(np.abs(t - 1000 * (T - T[0]) - off))
print('|t_ms - camera time| median %.1f p95 %.1f max %.1f' % (np.median(res), np.percentile(res, 95), max(res)))
# frame interval
dts = []
for fl in fls:
    fs = sorted([d for d in fl if d['t_ms'] >= 0], key=lambda d: d['T'])
    dts += list(np.diff([d['T'] for d in fs]) * 1000)
print('flight still interval ms: median', np.median(dts), 'p5/p95', np.percentile(dts, [5, 95]))
csv.writer(open('flights15.csv', 'w')).writerows(
    [('flight', 'TS', 'rep', 'scen', 'n', 'npre', 'nflight', 'tmin', 'tmax', 'maxgap', 'time')] + seqinfo
)
