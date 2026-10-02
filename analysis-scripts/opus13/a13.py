"""batch13 A/D contrasts per takeoff and per stop.
usage: python3 a13.py [--pool]   (--pool adds batch11/batch12 near-distance takeoffs and batch10 separately)"""

import sys, pickle, numpy as np, collections
from lib import *

POOL = '--pool' in sys.argv
batches = ['batch13'] + (['batch10', 'batch11', 'batch12'] if POOL else [])
rows = load(batches)
tk = group(rows)
X = []
S = []
for k, seq in tk.items():
    x, s = takeoff_metrics(seq)
    if x.get('n', 0) >= 8:
        X.append(x)
        S += s
pickle.dump((X, S), open('xs_pool.pkl' if POOL else 'xs13.pkl', 'wb'))


# epochs (batch13 time strata, from inv13.txt blocks): E1 blocks 0-2, E2 blocks 3-4, E3 blocks 5-9
def epoch(d):
    if d['b'] != 'batch13':
        return d['b']
    f = d['file0'] if 'file0' in d else None
    t = d['time0'][11:19]
    return 'E1' if t < '00:56:45' else ('E2' if t < '00:59:30' else 'E3')


for d in X:
    d['ep'] = epoch(d)
tk2 = {(d['b'], d['tk']): d for d in X}
for e in S:
    e['ep'] = tk2[(e['b'], e['tk'])]['ep']
    e['vin_bin'] = 0 if e['vin'] < 350 else (1 if e['vin'] < 550 else 2)

KEYS = [
    ('on', '%.3f', 'box on bird (share)'),
    ('first', '%.0f', 'first loss ms'),
    ('froze', '%.2f', 'froze'),
    ('boxlag', '%.1f', 'box lag ms'),
    ('if_all', '%.3f', 'in focus all (DOF)'),
    ('if_on', '%.3f', 'in focus box-on (DOF)'),
    ('if15', '%.3f', '|err|<=15mm box-on'),
    ('abserr', '%.1f', 'mean |err| mm box-on'),
    ('dlag_mm', '%.1f', 'signed lag along travel mm (median)'),
    ('dlag_v1', '%.1f', '  along travel |vz| 50-200'),
    ('dlag_v2', '%.1f', '  along travel |vz| 200-400'),
    ('dlag_v3', '%.1f', '  along travel |vz| >400'),
    ('e_acc', '%.1f', 'err along travel accelerating'),
    ('e_dec', '%.1f', 'err along travel decelerating'),
    ('tau_h', '%.1f', 'lag tau focus vs head ms'),
    ('g_h', '%.3f', 'gain focus vs head'),
    ('rms_h', '%.1f', 'rms resid vs head mm'),
    ('tau_b', '%.1f', 'lag tau focus vs box ms'),
    ('g_b', '%.3f', 'gain focus vs box'),
    ('tau_bh', '%.1f', 'lag tau box vs head ms'),
    ('g_bh', '%.3f', 'gain box vs head'),
    ('foc_box', '%.1f', 'focus - box mm'),
    ('exc30', '%.3f', 'share box-on stills |focus-box|>30mm'),
    ('rv_m', '%.1f', 'reversal -100..0 mm'),
    ('rv0', '%.1f', 'reversal 0-100 mm'),
    ('rv1', '%.1f', 'reversal 100-200 mm'),
    ('rv2', '%.1f', 'reversal 200-300 mm'),
    ('rv3', '%.1f', 'reversal 300-500 mm'),
    ('rv_settle', '%.0f', 'reversal settle ms (|err|<=15)'),
    ('hov_abserr', '%.1f', 'hover |err| mm'),
    ('hov_if', '%.3f', 'hover in focus'),
    ('zhead', '%.0f', 'median z_head mm'),
    ('dof', '%.1f', 'median DOF mm'),
    ('vz_p90', '%.0f', '|vz| p90 mm/s'),
]
EKEYS = [
    ('pre', '%.1f', 'stop: -100..0 ms err along arrival'),
    ('s0', '%.1f', 'stop: 0-200 ms overshoot'),
    ('peak', '%.1f', 'stop: peak 0-200'),
    ('s1', '%.1f', 'stop: 200-400'),
    ('settle15', '%.0f', 'stop: settle ms |err|<=15 (within dwell)'),
    ('settle7', '%.0f', 'stop: settle ms |err|<=7.5 (within dwell)'),
    ('settle_frac', '%.2f', 'stop: frac stills |err|>7.5 in dwell'),
    ('vin', '%.0f', 'stop: approach depth speed'),
    ('dwell', '%.0f', 'stop: dwell ms'),
    ('onfrac', '%.2f', 'stop: box on 0-400'),
]


def sel(L, ad, b=None):
    return [d for d in L if d['ad'] == ad and (b is None or (d['b'] in b))]


def table(L, keys, groups, title):
    print(f'\n### {title}')
    print('metric'.ljust(42) + ''.join(f'{g[0]:>26}' for g in groups))
    for k, f, lab in keys:
        line = lab.ljust(42)
        for name, sub in groups:
            m, lo, hi = bootm([d.get(k, np.nan) for d in sub])
            n = sum(np.isfinite(d.get(k, np.nan)) for d in sub)
            line += f'{(f % m) + " [" + (f % lo) + "," + (f % hi) + "]"}'.rjust(22) + f' n{n:<3d}'
        print(line)


def contrasts(L, keys, pairs, strata, title, perm=True):
    print(f'\n### {title}')
    for k, f, lab in keys:
        line = lab.ljust(42)
        for (na, A), (nb, B) in pairs:
            e, lo, hi, n1, n2 = strat_diff(A, B, k, strata, n=2000)
            p = strat_perm(A, B, k, strata, n=2000) if perm else np.nan
            line += f'  {nb}-{na}: {f % e} [{f % lo},{f % hi}] p={p:.3f}'
        print(line)


B13 = ['batch13']
m2, z0, p2 = sel(X, -2, B13), sel(X, 0, B13), sel(X, 2, B13)
table(X, KEYS, [('AD-2', m2), ('AD0', z0), ('AD+2', p2)], 'batch13 per-takeoff means (bootstrap over takeoffs)')
st = lambda d: d['sc']
ste = lambda d: (d['sc'], d['ep'])
pairs = [(('-2', m2), ('+2', p2)), (('-2', m2), ('0', z0)), (('0', z0), ('+2', p2))]
contrasts(X, KEYS[:-3], pairs, st, 'batch13 contrasts, stratified by flight type')
contrasts(
    X,
    [
        k
        for k in KEYS
        if k[0] in ('if_on', 'if15', 'abserr', 'dlag_mm', 'tau_h', 'g_h', 'tau_b', 'rv1', 'rv_settle', 'on', 'first')
    ],
    pairs[:1],
    ste,
    'batch13 +2 vs -2, stratified by type x epoch',
)
# f/1.4 only
m2b = [d for d in m2 if d['fnum'] == '1.4']
contrasts(
    X,
    [k for k in KEYS if k[0] in ('if_on', 'if15', 'abserr', 'dlag_mm', 'tau_h', 'g_h', 'tau_b', 'rv1', 'on')],
    [(('-2f1.4', m2b), ('+2', p2))],
    st,
    'batch13 +2 vs -2 excluding the f/1.6 block, by type',
)

s2, s0, s2p = sel(S, -2, B13), sel(S, 0, B13), sel(S, 2, B13)
table(S, EKEYS, [('AD-2', s2), ('AD0', s0), ('AD+2', s2p)], 'batch13 stop events (bootstrap over events)')
epairs = [(('-2', s2), ('+2', s2p)), (('-2', s2), ('0', s0)), (('0', s0), ('+2', s2p))]
contrasts(S, EKEYS[:-3], epairs, lambda e: e['sc'], 'batch13 stop contrasts, strat by type (event unit)')
contrasts(
    S,
    EKEYS[:-3],
    epairs[:1],
    lambda e: (e['sc'], e['vin_bin']),
    'batch13 stop contrasts, strat by type x approach-speed bin',
)
contrasts(S, EKEYS[:-3], epairs[:1], lambda e: e['ep'], 'batch13 stop contrasts, strat by epoch')
