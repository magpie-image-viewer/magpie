"""The two secondary leads, re-derived: twig B held (TS +2 better?) and pre-twig focus lag (TS -2 shorter?).
Also the launch metrics (box lag, focus error before twig A)."""

import collections
import numpy as np
from vlib import *
from v2_primary import report

rows = load('batch15')
fls = flights_by_time(rows)
FL = [dict(flight=k + 1, TS=fl[0]['TS'], scen=int(fl[0]['scen']), fl=fl) for k, fl in enumerate(fls)]
main = [f for f in FL if f['flight'] >= 5]


print('=== twig B (second occluded run), eligible = preceding still on bird and a clear still follows ===')
resB, resB2, resB_any = [], [], []
for f in main:
    for order in ('T',):
        s = flight_stills(f['fl'], order)
        cr = crossings(s)
        if len(cr) < 2:
            continue
        i, j = cr[1]
        if not (i > 0 and on_bird(s[i - 1]) and j < len(s)):
            continue
        resB.append(dict(TS=f['TS'], scen=f['scen'], held=on_bird(s[j]), flight=f['flight']))
        resB2.append(
            dict(
                TS=f['TS'],
                scen=f['scen'],
                held=on_bird(s[j]) or (j + 1 < len(s) and on_bird(s[j + 1])),
                flight=f['flight'],
            )
        )
        resB_any.append(dict(TS=f['TS'], scen=f['scen'], held=any(on_bird(d) for d in s[j:]), flight=f['flight']))
report(resB, 'twig B held (1st clear still)')
report(resB2, 'twig B held (1st or 2nd clear still)')
report(resB_any, 'twig B: on bird at any later still')
# selection: eligibility for twig B depends on the twig-A outcome
for sc in (1, 2):
    for t in (-2, 2):
        n = sum(1 for f in main if f['TS'] == t and f['scen'] == sc)
        e = sum(1 for r in resB if r['TS'] == t and r['scen'] == sc)
        print('  eligible for twig B: %s TS %+d %d of %d' % (('slow', 'medium')[sc - 1], t, e, n))
# by half
for lo, hi in ((5, 44), (45, 84)):
    report([r for r in resB if lo <= r['flight'] <= hi], 'twig B held, flights %d-%d' % (lo, hi))

print('\n=== launch window (100 ms .. first twig-A still): per-takeoff medians ===')
mets = collections.defaultdict(list)
for f in main:
    s = flight_stills(f['fl'], 'T')
    i = crossings(s)[0][0]
    pre = [d for d in s[:i] if d['t_ms'] >= 100]
    ok = [d for d in pre if d['focus_state'] == 'ok']
    fl_ = [d['focus_lag_ms'] for d in pre if d['focus_lag_ms'] is not None]
    fl_ok = [d['focus_lag_ms'] for d in ok if d['focus_lag_ms'] is not None]
    lag = [d['af_lag_ms'] for d in pre if d['af_lag_ms'] is not None and on_bird(d)]
    k = (f['TS'], f['scen'])
    mets['n_pre_stills'].append((*k, len(pre)))
    mets['focus_lag_all'].append((*k, np.median(fl_) if fl_ else np.nan))
    mets['focus_lag_okonly'].append((*k, np.median(fl_ok) if fl_ok else np.nan))
    mets['focus_lag_defined_share'].append((*k, len(fl_) / len(pre) if pre else np.nan))
    mets['signed_err_mm'].append((*k, np.mean([d['focus_err_mm'] for d in ok]) if ok else np.nan))
    mets['abs_err_mm'].append((*k, np.mean([abs(d['focus_err_mm']) for d in ok]) if ok else np.nan))
    mets['box_lag_ms'].append((*k, np.median(lag) if lag else np.nan))
    mets['focus_minus_box_mm'].append(
        (*k, np.mean([d['z_focus_mm'] - d['z_box_mm'] for d in ok if d['z_box_mm'] is not None]) if ok else np.nan)
    )
for m, v in mets.items():
    per = []
    for sc in (1, 2):
        for t in (-2, 2):
            x = [q[2] for q in v if q[0] == t and q[1] == sc and not np.isnan(q[2])]
            per.append('%s%+d %.1f (n%d)' % (('S', 'M')[sc - 1], t, np.mean(x) if x else np.nan, len(x)))
    if m == 'n_pre_stills':
        print('  %-24s %s' % (m, '  '.join(per)))
        continue
    o, p, ci = strat_perm(v)
    print('  %-24s %s   diff %+.2f [%+.2f, %+.2f] p %.3f' % (m, '  '.join(per), o, ci[0], ci[1], p))
# how many takeoffs have a defined pre-twig focus lag, per TS x type (selection)
