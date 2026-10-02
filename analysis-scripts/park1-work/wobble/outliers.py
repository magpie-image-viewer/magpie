"""Outlier census (prereg.txt O1-O7), per batch and per setting; takeoff = unit for rates (Wilson 95% CI).
python3 outliers.py [af|cen] > outliers_<est>.txt"""

import sys
from lib import *

EST = sys.argv[1] if len(sys.argv) > 1 else 'af'
T = pd.read_pickle(f'{W}/wob_{EST}_tk.pkl')
X = pd.read_pickle(f'{W}/wob_{EST}_still.pkl')
E = pd.read_pickle(f'{W}/wob_{EST}_ep.pkl')
T['setting'] = 'TS' + T.tsens.astype(int).map('{:+d}'.format) + ' AD' + T.ad.astype(int).map('{:+d}'.format)
raw = {b: pd.read_csv(f'{R}cr3/{b}/{FN[b]}_frames.csv', low_memory=False) for b in BATCHES}
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
print(f'estimator {EST}')
print('\n== Still-level decode status per batch (all files)')
for b, d in raw.items():
    ok = d[d.status == 'ok']
    print(
        f"{b}: files {len(d)}, status {d.status.value_counts().to_dict()}, ok without takeoff {int(ok.takeoff.isna().sum())}, "
        f"code_fmt {ok.code_fmt.value_counts().to_dict()}, focus_state (bird on screen) {ok[ok.bird == 1].focus_state.value_counts(dropna=False).to_dict()}"
    )
T['o4_any'] = (T.f_nonadv > 0) | (T.f_jumps > 0)
T['o1_any'] = T.o1 > 0
T['o2_any'] = T.o2 > 0
T['o3_any'] = T.o3 > 0
T['fr_any'] = T.frozen > 0
T['f1_any'] = T.F1 > 0
T['f2_any'] = T.F2 > 0
T['wob_any'] = T.f1_any | T.f2_any
conf = E[E.exif == 'CONFIRMED'].tk.unique()
art = E[(E.exif == 'FLAT') & E.pred_rev].tk.unique()
T['wob_conf'] = T.tk.isin(conf)
T['wob_art'] = T.tk.isin(art)
T['p_wob'] = T.p_rev.fillna(0) >= 2
cols = [
    'o1_any',
    'o2_any',
    'o3_any',
    'o4_any',
    'o5_run',
    'fr_any',
    'garbage',
    'x1',
    'p_wob',
    'f1_any',
    'f2_any',
    'wob_any',
    'wob_conf',
    'wob_art',
]
print('\n== Takeoffs with at least one flagged still, per batch (counts; n = takeoffs)')
g = T.groupby('batch')
tab = g[cols].sum().astype(int)
tab.insert(0, 'n', g.size())
tab['o1_st'] = g.o1.sum().astype(int)
tab['o2_st'] = g.o2.sum().astype(int)
tab['o4_st'] = (g.f_nonadv.sum() + g.f_jumps.sum()).astype(int)
tab['o5_st'] = g.o5.sum().astype(int)
tab['n_on'] = g.n_on.sum().astype(int)
print(tab.to_string())
print('\n== Rates per batch x setting (share of takeoffs, Wilson 95% CI)')
for (b, s), h in T.groupby(['batch', 'setting']):
    n = len(h)
    parts = []
    for c in ['o2_any', 'o4_any', 'o5_run', 'wob_any', 'wob_conf', 'wob_art', 'garbage', 'x1']:
        k = int(h[c].sum())
        lo, hi = wilson(k, n)
        parts.append(f'{c} {k}/{n} [{100 * lo:.0f},{100 * hi:.0f}]')
    print(f'{b:8} {s:11} ' + '; '.join(parts))
print('\n== Worst takeoffs by class (file0 = first file of the takeoff)')
for c, key in (
    ('O4 timing', 'f_nonadv'),
    ('O4 jumps', 'f_jumps'),
    ('O2 clipped stills', 'o2'),
    ('O5 lens far from box stills', 'o5'),
    ('O1 strip/EXIF', 'o1'),
):
    w = T.sort_values(key, ascending=False).head(6)
    print(
        c + ': ' + '; '.join(f'({r.batch}, {r.file0}) {getattr(r, key)}' for r in w.itertuples() if getattr(r, key) > 0)
    )
print('\nGarbage takeoffs (O7):')
print(T[T.garbage][['tk', 'batch', 'file0', 'setting', 'f_n', 'f_nonadv', 'f_jumps', 'fmt_bad']].to_string(index=False))
print('\nX1 exclusions (O7 or >= 20% of box-on stills O1/O2):')
print(T[T.x1][['tk', 'batch', 'file0', 'setting', 'n_on', 'o1', 'o2', 'garbage']].to_string(index=False))
O5 = X[(X.kind == 'outlier') & (X.o5 == True)]
print(
    '\nO5 episodes (box on, lens >= 40 mm from the box for >= 3 stills, not after a head reversal): stills',
    len(O5),
    'takeoffs',
    O5.tk.nunique(),
)
print(O5.groupby('batch').tk.nunique().to_string())
o5l = (
    O5.assign(err=O5.zf - O5.zb)
    .groupby('tk')
    .agg(batch=('batch', 'first'), file=('file', 'first'), n=('file', 'size'), med_zf_minus_zb=('err', 'median'))
)
print(o5l.sort_values('n', ascending=False).head(15).to_string())
T.to_pickle(f'{W}/outliers_{EST}_tk.pkl')
