# THROWAWAY (raw-scoring, 2026-10-11). Not runtime. numpy + pandas. HUMAN grades (the user's blind picks of spot 9, spot 10 and round 7;
# read only copies in the scratch folder). Viewer rows come from two scratch viewers on the same folders: merged10 (this branch, p3_dump.py
# dumps dump_sn_*.csv) and merged9n (main, dump_so_*.csv).
"""p5: the new levels and p against the user's grades on spot 10 (levels, within-run ranking: merged10 logit vs RAW Edge Width x_E alone vs
merged9n mg_p), spot 9 and round 7 (the noedge strata). Usage: p5_spots.py (env SC = the scratch folder). Output: stdout."""

import csv
import os
from collections import Counter

import numpy as np
import pandas as pd

SC = os.environ['SC']
RS = SC + '/raw-scoring'
G = {'soft': 0, 'mid': 1, 'sharp': 2}
LV = ['soft', 'unsure', 'likely', 'sharp']


def grades(path):
    last = {}
    for r in csv.DictReader(open(path)):
        if r['undo'] == '1':
            last.pop(r['id'], None)
        else:
            last[r['id']] = r['pick']
    return last


def auc(s, y):
    s, y = np.asarray(s, float), np.asarray(y, int)
    p, n = s[y == 1], s[y == 0]
    if len(p) == 0 or len(n) == 0:
        return np.nan
    return float(((p[:, None] > n[None]).sum() + 0.5 * (p[:, None] == n[None]).sum()) / (len(p) * len(n)))


def boot_auc(s, y, rng, n=2000):
    s, y = np.asarray(s, float), np.asarray(y, int)
    out = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        a = auc(s[i], y[i])
        if np.isfinite(a):
            out.append(a)
    return np.percentile(out, [2.5, 97.5]) if out else (np.nan, np.nan)


def rank(a):
    return pd.Series(a).rank().to_numpy()


def spear(a, b):
    ra, rb = rank(a), rank(b)
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def load(sub):
    n = pd.read_csv(f'{RS}/dump_sn_{sub}.csv').set_index('file')
    o = pd.read_csv(f'{RS}/dump_so_{sub}.csv').set_index('file')
    return n, o


def spot10():
    print('\n=== SPOT 10 (user grades: 26 graded frames, 7 runs; withheld = noedge / overnoise) ===')
    st = pd.read_csv(f'{SC}/spot10/round/strata.csv')
    gr = grades(f'{SC}/spot10/round/picks.csv')
    n, o = load('cardset')
    st['grade'] = st['id'].map(gr)
    st = st[st.grade.isin(G)].copy()
    st['g'] = st.grade.map(G)
    for c in ('level', 'mg_p', 'rank_raw', 'mg_model', 'mg_why', 'rb_noise_sigma', 'raw_ew_x'):
        st['n_' + c] = st.file.map(n[c]) if c in n else np.nan
    st['o_level'] = st.file.map(o['level'])
    st['o_p'] = st.file.map(o['mg_p'])
    st['xE'] = st.file.map(n['raw_ew_x'])
    print(f'frames {len(st)}; levels now vs before:')
    ct = pd.crosstab(st.o_level, st.n_level)
    print(ct.to_string())
    same = float((st.o_level == st.n_level).mean())
    both = st[st.o_level.isin(LV) & st.n_level.isin(LV)]
    print(
        f'level agreement merged10 vs merged9n (same label): {same:.2f} (n {len(st)}); of the {len(both)} frames with a level in both: {float((both.o_level == both.n_level).mean()):.2f}'
    )
    print('grade vs level now:')
    print(pd.crosstab(st.grade, st.n_level).to_string())
    print('grade vs level before:')
    print(pd.crosstab(st.grade, st.o_level).to_string())
    st['s_new'] = logit(st.n_mg_p)
    st['s_old'] = st.mg_p  # merged9n p of the spike table (strata.csv), NaN where it had none
    st['s_old'] = st.s_old.fillna(st.o_p)
    print(
        f"merged9n p missing for {int(st.s_old.isna().sum())} of {len(st)} frames; merged10 p missing for {int(st.n_mg_p.isna().sum())}; x_E missing for {int(st.xE.isna().sum())}"
    )
    print(f'xE here vs strata x_E max abs diff {float((st.xE - st.x_E).abs().max()):.4f}')
    models = {'merged10 logit': 's_new', 'x_E alone': 'xE', 'merged9n mg_p': 's_old'}
    print('\nwithin-run ranking vs the user grades (runs with graded variation; a missing score ranks last):')
    runs = [r for r, d in st.groupby('run') if d.g.nunique() > 1 and len(d) >= 2]
    print(f'runs with variation: {len(runs)} of {st.run.nunique()}; frames in them {int(st.run.isin(runs).sum())}')
    chance = np.mean([float((d.g == d.g.max()).mean()) for r, d in st.groupby('run') if r in runs])
    for k, c in models.items():
        hit, sp = [], []
        for r in runs:
            d = st[st.run == r]
            s = d[c].fillna(-1e9).to_numpy()
            hit.append(float(d.g.to_numpy()[int(np.argmax(s))] == d.g.max()))
            sp.append(spear(s, d.g.to_numpy()))
        print(
            f'  {k:16s} top-1 {int(sum(hit))}/{len(hit)} (chance {chance:.2f}), mean Spearman {np.nanmean(sp):+.2f} (runs: {" ".join("%+.2f" % x for x in sp)})'
        )
    rng = np.random.default_rng(20261006)
    y = (st.g == 2).astype(int).to_numpy()
    print('pooled AUC sharp vs mid (n %d), bootstrap over frames (runs not resampled: tiny n):' % len(st))
    for k, c in models.items():
        a = auc(st[c].fillna(-1e9), y)
        lo, hi = boot_auc(st[c].fillna(-1e9), y, rng)
        print(f'  {k:16s} {a:.3f} [{lo:.3f}, {hi:.3f}]')
    return st, n, o


def spot9():
    print('\n=== SPOT 9 (noedge frames of people, Eye AF, ISO 3200-25600; user grades) ===')
    st = pd.read_csv(f'{SC}/spot9/round/strata.csv')
    gr = grades(f'{SC}/spot9/round/picks.csv')
    n, o = load('cardset')
    st['grade'] = st['id'].map(gr)
    st = st[st.grade.isin(G)].copy()
    st['g'] = st.grade.map(G)
    st['n_level'] = st.file.map(n['level'])
    st['o_level'] = st.file.map(o['level'])
    st['p'] = st.file.map(n['mg_p'])
    print(f'frames {len(st)}; grades {dict(Counter(st.grade))}')
    print('grade vs level now:')
    print(pd.crosstab(st.grade, st.n_level).to_string())
    print('grade vs level before (main):')
    print(pd.crosstab(st.grade, st.o_level).to_string())
    sc = st.p.fillna(-1)
    y = (st.g == 2).astype(int).to_numpy()
    rng = np.random.default_rng(20261006)
    lo, hi = boot_auc(sc, y, rng)
    print(
        f'AUC of the new p (withheld frames last) vs graded sharp: {auc(sc, y):.3f} [{lo:.3f}, {hi:.3f}] (n {len(st)}, sharp {int(y.sum())})'
    )
    y2 = (st.g >= 1).astype(int).to_numpy()
    print(
        f'level soft or withheld among sharp/mid graded frames: {int(st.n_level.isin(["soft", "noedge", "overnoise"]).sum())} of {len(st)}'
    )


def round7():
    print('\n=== ROUND 7 (park1, user grades; the strata flagged noedge in the old table) ===')
    st = pd.read_csv(f'{SC}/rater7/strata.csv')
    gr = grades(f'{SC}/rater7/picks.csv')
    n, o = load('parkset')
    st['grade'] = st['id'].map(gr)
    st = st[st.grade.isin(G)].copy()
    st['g'] = st.grade.map(G)
    st['n_level'] = st.file.map(n['level'])
    st['o_level'] = st.file.map(o['level'])
    st['p'] = st.file.map(n['mg_p'])
    st['old_noedge'] = st.noedge == 1
    print(f'graded {len(st)}; by stratum: {dict(Counter(st.stratum))}; flagged noedge {int(st.old_noedge.sum())}')
    for name, d in (('all graded', st), ('old noedge', st[st.old_noedge]), ('not noedge', st[~st.old_noedge])):
        print(f'-- {name} (n {len(d)}): grade vs level now')
        print(pd.crosstab(d.grade, d.n_level).to_string())
        print(f'-- {name}: grade vs level before (main, today)')
        print(pd.crosstab(d.grade, d.o_level).to_string())
        y = (d.g == 2).astype(int).to_numpy()
        if 0 < y.sum() < len(y):
            a, b = auc(d.p.fillna(-1), y), auc(d.file.map(o['mg_p']).fillna(-1), y)
            rng = np.random.default_rng(20261006)
            lo, hi = boot_auc(d.p.fillna(-1), y, rng)
            print(f'   AUC sharp vs rest, withheld last: merged10 {a:.3f} [{lo:.3f}, {hi:.3f}], merged9n {b:.3f}')
    print(
        f'level agreement (same label) merged10 vs merged9n on the graded frames: {float((st.n_level == st.o_level).mean()):.2f}'
    )


if __name__ == '__main__':
    spot10()
    spot9()
    round7()
