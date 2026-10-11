# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. HUMAN grades. q8: the candidate cuts (rounded refit) against the shipped cuts on the merged10 OOF
# logits (835 graded, paired bootstrap over bursts): BA, exact, 3-class M1, by ISO band; then the 203-frame census (level changes vs merged9n),
# and round 7 / spot 9 / spot 10 (user grades, scratch copies, mg_p of the merged10 viewer dumps) with the old and the new cuts. Usage: q8_cuts.py
import csv, os, sys
from collections import Counter
import numpy as np
import pandas as pd
import levmodels as LM
import m1_models as M1
import v3lib as L

NEW = tuple(float(x) for x in sys.argv[1:4]) if len(sys.argv) > 3 else (0.67, 0.34, 0.10)
OLD = (0.78, 0.31, 0.14)
S, X, _ = M1.load()
Z = np.load(os.environ['FUSCAL_OUT'] + '/p1_fit.npz')
gi, grp, iso = S['ord'], S['grp'], S['iso']
z = Z['RN_PDM']
lv = lambda p, c: (p >= c[2]).astype(int) + (p >= c[1]) + (p >= c[0])
p10 = 1 / (1 + np.exp(-np.clip(z, -30, 30)))
RS = L.resamples(grp, 1000)


def met(l, idx, mk=None):
    g, ll = gi[idx], l[idx]
    ok = g >= 0
    if mk is not None:
        ok = ok & mk[idx]
    rec = [(ll[ok & (g == k)] == k).mean() for k in range(4) if (ok & (g == k)).any()]
    g1 = np.where(g == 3, 3, np.where(g == 2, 1, 0))
    l1 = np.where(ll == 3, 3, np.where(ll == 0, 0, 1))
    return np.mean(rec), (ll[ok] == g[ok]).mean(), (l1[ok] == g1[ok]).mean()


a, b = lv(p10, OLD), lv(p10, NEW)
allidx = np.arange(len(gi))
print(f'merged10 OOF logits, 835 graded. new cuts {NEW} against shipped {OLD}')
for nm, mk in (
    ('all', np.ones(len(gi), bool)),
    ('ISO<1600', iso < 1600),
    ('ISO 1600-5000', (iso >= 1600) & (iso < 6400)),
    ('ISO>=6400', iso >= 6400),
):
    o = np.array(met(a, allidx, mk))
    n = np.array(met(b, allidx, mk))
    d = np.array([np.array(met(b, i, mk)) - np.array(met(a, i, mk)) for i in RS])
    ci = [L.pct(d[:, k]) for k in range(3)]
    ok = mk & (gi >= 0)
    reach = lambda l: (l[ok & (gi == 3)] == 3).mean()
    pur = lambda l: (gi[ok & (l == 3)] == 3).mean() if (ok & (l == 3)).any() else float('nan')
    print(
        f' {nm:14s} n {int(ok.sum())}  BA {o[0]:.3f} -> {n[0]:.3f} ({n[0] - o[0]:+.3f} [{ci[0][0]:+.3f},{ci[0][1]:+.3f}])  exact {o[1]:.3f} -> {n[1]:.3f} ({n[1] - o[1]:+.3f} [{ci[1][0]:+.3f},{ci[1][1]:+.3f}])  M1 {o[2]:.3f} -> {n[2]:.3f} ({n[2] - o[2]:+.3f} [{ci[2][0]:+.3f},{ci[2][1]:+.3f}])  sharp reach {reach(a):.2f} -> {reach(b):.2f}  purity {pur(a):.3f} -> {pur(b):.3f}'
    )

SC = os.environ['SC']
RSd = SC + '/raw-scoring'
LVN = ['soft', 'unsure', 'likely', 'sharp']
rl = lambda p, c: LVN[int(lv(np.array([p]), c)[0])] if np.isfinite(p) else None
# census
n = pd.read_csv(f'{RSd}/dump_sn_census.csv').set_index('file')
o = pd.read_csv(f'{RSd}/dump_so_census.csv').set_index('file')


def newlevel(r, c):
    if r['level'] in LVN and np.isfinite(r['mg_p']):
        return rl(r['mg_p'], c)
    return r['level']


n['lv_old'] = n.apply(lambda r: newlevel(r, OLD), axis=1)
n['lv_new'] = n.apply(lambda r: newlevel(r, NEW), axis=1)
print(
    '\ncensus, 203 frames: merged10 level with the shipped cuts equals the dump level:',
    float((n.lv_old == n.level).mean()),
)
for nm, c in (('merged10 + shipped cuts', 'lv_old'), ('merged10 + new cuts', 'lv_new')):
    chg = n[c] != o.loc[n.index, 'level']
    print(
        f' {nm}: level differs from merged9n on {int(chg.sum())} of {len(n)} ({chg.mean():.2f}); lower {int(sum(LVN.index(x) < LVN.index(y) for x, y in zip(n[c], o.loc[n.index, "level"]) if x in LVN and y in LVN))}, higher {int(sum(LVN.index(x) > LVN.index(y) for x, y in zip(n[c], o.loc[n.index, "level"]) if x in LVN and y in LVN))}'
    )
    print('   level shares:', {k: round(v / len(n), 3) for k, v in Counter(n[c]).items()})
print(' merged9n level shares:', {k: round(v / len(o), 3) for k, v in Counter(o.level).items()})
for band, f in (
    ('ISO<1600', lambda i: i < 1600),
    ('ISO 1600-5000', lambda i: (i >= 1600) & (i < 6400)),
    ('ISO>=6400', lambda i: i >= 6400),
):
    m = f(n.iso.to_numpy())
    for c in ('lv_old', 'lv_new'):
        print(
            f'  {band:14s} {c}: ' + ' '.join(f'{k} {int((n[c][m] == k).sum())}' for k in LVN),
            '| merged9n:',
            ' '.join(f'{k} {int((o.level[m] == k).sum())}' for k in LVN),
        )


# grades from picks
def grades(path):
    last = {}
    for r in csv.DictReader(open(path)):
        if r['undo'] == '1':
            last.pop(r['id'], None)
        else:
            last[r['id']] = r['pick']
    return last


G = {'soft': 0, 'mid': 1, 'sharp': 2}


def tab(st, pcol, title):
    st = st.copy()
    for nm, c in (('old cuts', OLD), ('new cuts', NEW)):
        st['l_' + nm] = [rl(p, c) if np.isfinite(p) else 'withheld' for p in st[pcol]]
        st.loc[st.level_orig.isin(['noedge', 'overnoise', 'lost', 'nodata']), 'l_' + nm] = 'withheld'
        print(f' {title}, merged10 {nm}: grade x level')
        print(pd.crosstab(st.grade, st['l_' + nm]).to_string().replace('\n', '\n   '))
        sh = st.grade == 'sharp'
        so = st.grade == 'soft'
        print(
            f'   sharp-graded at level sharp/likely {int(st.loc[sh, "l_" + nm].isin(["sharp", "likely"]).sum())} of {int(sh.sum())}; soft-graded at level sharp/likely {int(st.loc[so, "l_" + nm].isin(["sharp", "likely"]).sum())} of {int(so.sum())}'
        )


# spot 9
st = pd.read_csv(f'{SC}/spot9/round/strata.csv')
gr = grades(f'{SC}/spot9/round/picks.csv')
nc = pd.read_csv(f'{RSd}/dump_sn_cardset.csv').set_index('file')
st['grade'] = st['id'].map(gr)
st = st[st.grade.isin(G)]
st['p'] = st.file.map(nc.mg_p).astype(float)
st['level_orig'] = st.file.map(nc.level)
print('\nSPOT 9 (human grades, 24 frames; weak: noedge people frames)')
tab(st, 'p', 'spot 9')
st = pd.read_csv(f'{SC}/rater7/strata.csv')
gr = grades(f'{SC}/rater7/picks.csv')
npk = pd.read_csv(f'{RSd}/dump_sn_parkset.csv').set_index('file')
st['grade'] = st['id'].map(gr)
st = st[st.grade.isin(G)]
st['p'] = st.file.map(npk.mg_p).astype(float)
st['level_orig'] = st.file.map(npk.level)
print('\nROUND 7 (human grades, 103 frames)')
tab(st, 'p', 'round 7')
st = pd.read_csv(f'{SC}/spot10/round/strata.csv')
gr = grades(f'{SC}/spot10/round/picks.csv')
st['grade'] = st['id'].map(gr)
st = st[st.grade.isin(G)]
st['p'] = st.file.map(nc.mg_p).astype(float)
st['level_orig'] = st.file.map(nc.level)
print('\nSPOT 10 (human grades, 26 frames; user: barely able to rate them, weak evidence only)')
tab(st, 'p', 'spot 10')
for f in ('R52_2154.CR3', 'R52_2155.CR3', 'R52_2156.CR3'):
    p = float(nc.mg_p[f])
    print('burst 705 frame', f, 'p', round(p, 3), 'level old cuts', rl(p, OLD), 'new cuts', rl(p, NEW))
