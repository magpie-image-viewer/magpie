import sys
from met import *
from stats import *

mode = sys.argv[1] if len(sys.argv) > 1 else 'drop'
edge = len(sys.argv) > 2 and sys.argv[2] == 'edge'
X, EV = all_metrics(['batch13'], mode=mode, edge=edge)
X = [x for x in X if x['n'] >= 8]
print('mode', mode, 'edge', edge, 'takeoffs', len(X), {a: sum(x['ad'] == a for x in X) for a in (-2, 0, 2)})
print('case', {x['case'] for x in X}, 'TS', {x['ts'] for x in X})
M = {
    'if_on': ('pts', 100, 5),
    'abserr': ('mm', 1, 5),
    'al2': ('mm', 1, 5),
    'al_all': ('mm', 1, 5),
    'tau': ('ms', 1, 4),
    'gain': ('', 1, 0.05),
    'on': ('pts', 100, 5),
}
for pair in ((-2, 2), (-2, 0), (0, 2)):
    Aa = [x for x in X if x['ad'] == pair[0]]
    Bb = [x for x in X if x['ad'] == pair[1]]
    print(f'\n== A/D {pair[1]:+d} minus {pair[0]:+d}  n={len(Bb)}/{len(Aa)}')
    for k, (u, sc, mg) in M.items():
        e, ci, ci90, sd = sdiff(Aa, Bb, k)
        ma = np.nanmean([x.get(k, np.nan) for x in Aa]) * sc
        mb = np.nanmean([x.get(k, np.nan) for x in Bb]) * sc
        eq = 'EQUIV' if (ci90[0] * sc > -mg and ci90[1] * sc < mg) else 'not-equiv'
        print(
            f'{k:7s} {ma:7.2f} {mb:7.2f}  d={e * sc:+6.2f} 95%[{ci[0] * sc:+6.2f},{ci[1] * sc:+6.2f}] 90%[{ci90[0] * sc:+6.2f},{ci90[1] * sc:+6.2f}] margin ±{mg} {eq}'
        )
EA = [e for e in EV if e['ad'] == -2]
EB = [e for e in EV if e['ad'] == 2]
E0 = [e for e in EV if e['ad'] == 0]
print('\n== stops, +2 minus -2 (cluster bootstrap)')
for k, mg in (('pre', 5), ('s0', 5), ('exc', 5), ('s1', 5), ('set7', 67), ('set15', 67), ('vin', 1e9), ('dwell', 1e9)):
    e, ci, ci90, na, nb, ea, eb = cluster_diff(EA, EB, k)
    print(
        f'{k:6s} -2 {np.nanmean([x.get(k, np.nan) for x in EA]):7.1f} 0 {np.nanmean([x.get(k, np.nan) for x in E0]):7.1f} +2 {np.nanmean([x.get(k, np.nan) for x in EB]):7.1f} d={e:+6.1f} 95%[{ci[0]:+6.1f},{ci[1]:+6.1f}] 90%[{ci90[0]:+6.1f},{ci90[1]:+6.1f}] tk {na}/{nb} ev {ea}/{eb}',
        'EQUIV' if ci90[0] > -mg and ci90[1] < mg else '',
    )
print('censored set7 share', np.nanmean([e.get('cens7', np.nan) for e in EV]))
import pickle

pickle.dump((X, EV), open(f'x13_{mode}_{int(edge)}.pkl', 'wb'))
