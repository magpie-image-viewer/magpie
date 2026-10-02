"""Do the established results survive the pre-registered outlier exclusions (prereg.txt X1, X2)?
  batch13: A/D +2 - -2, in focus with the box on (if_on) and mean |err| (abserr); val13 met.py metrics and val13 stats.sdiff
           (type-stratified bootstrap, 95 % and 90 % CI; equivalence margin +-5 pts / +-5 mm)
  batch14: stall rate, opus14 primary rule P (>= 5 consecutive box-on, not frozen, strip-ok flight stills >= 40 mm behind the
           head along travel, |v| > 50 mm/s); takeoffs 45+47 merged, 11 QC-excluded (as opus14)
  batch15: first eligible twig crossing held (twig15.py), TS -2 vs +2
Variants: V0 = inputs as used by the original analyses (batch13 bird_frames.csv pre edge-fix), V0e = batch13 edge-fixed CSV,
X1 = drop X1 takeoffs, X2 = X1 + drop O1 stills and stills of af-estimator F1/F2 episodes that are not EXIF-CONFIRMED,
X2all = X1 + drop all F1/F2 episode stills (af and cen), X3 = X1 + drop takeoffs with any O4 timing glitch.
python3 sens.py > sens.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, csv, collections

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/val13')
import numpy as np, pandas as pd
import met, stats
from lib import W, R, fisher_p, wilson
from twig15 import first_crossing
import lib

T = pd.read_pickle(f'{W}/outliers_af_tk.pkl')
E = pd.read_pickle(f'{W}/wob_af_ep.pkl')
Ec = pd.read_pickle(f'{W}/wob_cen_ep.pkl')
X = pd.read_pickle(f'{W}/wob_af_still.pkl')
X1 = set(T[T.x1].tk)
O4 = set(T[T.o4_any].tk)
O1 = {(r.batch, r.file) for r in X[(X.kind == 'outlier') & (X.o1 == True)].itertuples()}
UNC = {(r.batch, f) for r in E[E.exif != 'CONFIRMED'].itertuples() for f in r.files.split(';')}
ALL = {(r.batch, f) for D in (E, Ec) for r in D.itertuples() for f in r.files.split(';')}


def rows_csv(b, fn):
    out = []
    for r in csv.DictReader(open(f'{R}cr3/{b}/{fn}')):
        if r['status'] != 'ok' or r['code_fmt'] not in ('5', '5.0'):
            continue
        r['_b'] = b
        r['code_fmt'] = '5'
        out.append(r)
    return out


def variant(rows, b, v):
    """filter still rows (dicts) by variant; takeoff ids as in the CSV"""
    tkid = lambda r: f"{b}:{int(float(r['takeoff']))}"
    if v in ('X1', 'X2', 'X2all', 'X3'):
        rows = [r for r in rows if tkid(r) not in X1]
    if v == 'X3':
        rows = [r for r in rows if tkid(r) not in O4]
    if v == 'X2':
        rows = [r for r in rows if (b, r['file']) not in O1 and (b, r['file']) not in UNC]
    if v == 'X2all':
        rows = [r for r in rows if (b, r['file']) not in O1 and (b, r['file']) not in ALL]
    return rows


print(
    'Exclusion sets: X1 takeoffs',
    sorted(X1),
    '; O1 stills',
    len(O1),
    '; unconfirmed-episode stills',
    len(UNC),
    '; all episode stills',
    len(ALL),
    '; O4 takeoffs',
    len(O4),
)
print('\n== batch13 A/D +2 minus -2 (val13 metrics; 95% / 90% bootstrap CI; margins 5 pts / 5 mm)')
for v, fn in (
    ('V0', 'bird_frames.csv'),
    ('V0e', 'bird_edgefix_frames.csv'),
    ('X1', 'bird_edgefix_frames.csv'),
    ('X2', 'bird_edgefix_frames.csv'),
    ('X2all', 'bird_edgefix_frames.csv'),
    ('X3', 'bird_edgefix_frames.csv'),
):
    rows = variant(rows_csv('batch13', fn), 'batch13', v)
    Xs = []
    for k, s in met.takeoffs(rows).items():
        x, _ = met.metrics(s, 'drop', False)
        if x['n'] >= 8:
            Xs.append(x)
    Aa = [x for x in Xs if x['ad'] == -2]
    Bb = [x for x in Xs if x['ad'] == 2]
    stats.rng = np.random.default_rng(20260924)
    for k, sc, mg in (('if_on', 100, 5), ('abserr', 1, 5)):
        e, ci, ci90, sd = stats.sdiff(Aa, Bb, k)
        ma = np.nanmean([x.get(k, np.nan) for x in Aa]) * sc
        mb = np.nanmean([x.get(k, np.nan) for x in Bb]) * sc
        eq = 'EQUIV' if (ci90[0] * sc > -mg and ci90[1] * sc < mg) else 'not-equiv'
        print(
            f'{v:6} n={len(Aa)}/{len(Bb)} {k:7} -2 {ma:6.2f} +2 {mb:6.2f} d={e * sc:+6.2f} 95%[{ci[0] * sc:+6.2f},{ci[1] * sc:+6.2f}] 90%[{ci90[0] * sc:+6.2f},{ci90[1] * sc:+6.2f}] {eq}'
        )

print('\n== batch14 stall rate (opus14 primary rule P)')


def longest(cond):
    bi = []
    cur = []
    for i, c in enumerate(cond):
        if c:
            cur.append(i)
        else:
            if len(cur) > len(bi):
                bi = cur
            cur = []
    return cur if len(cur) > len(bi) else bi


def stall(s):
    fly, t = met.prep(s, 'drop')
    if len(fly) < 8:
        return None
    zh = met.A(fly, 'z_head_mm')
    zf = met.A(fly, 'z_focus_mm')
    ov = np.nan_to_num(met.A(fly, 'af_overlap'))
    fz = np.array([r['af_frozen'] == '1' for r in fly])
    fs = np.array([r['focus_state'] for r in fly])
    ok = np.isfinite(zh)
    if ok.sum() < 5:
        return None
    zhi = np.interp(t, t[ok], zh[ok])
    v = met.vel(t, zhi)
    e = np.sign(v) * (zf - zhi)
    c = (ov >= 0.25) & ~fz & (fs == 'ok') & (e <= -40) & (np.abs(v) > 50)
    return len(longest(c)) >= 5


for v in ('V0', 'X1', 'X2', 'X2all', 'X3'):
    rows = rows_csv('batch14', 'bird_frames.csv')
    for r in rows:
        if r['takeoff'] == '47':
            r['takeoff'] = '45'
    rows = [r for r in rows if r['takeoff'] != '11']
    rows = variant(rows, 'batch14', v)
    res = collections.defaultdict(list)
    for k, s in met.takeoffs(rows).items():
        st = stall(s)
        if st is not None:
            res[int(s[0]['AFAccelDecelTracking'])].append(st)
    a, b_ = res[-2], res[2]
    ka, kb = sum(a), sum(b_)
    p = fisher_p(ka, len(a) - ka, kb, len(b_) - kb)
    print(
        f'{v:6} A/D -2 {ka}/{len(a)} = {100 * ka / len(a):.1f}%  A/D +2 {kb}/{len(b_)} = {100 * kb / len(b_):.1f}%  RD {100 * (kb / len(b_) - ka / len(a)):+.1f} pts  Fisher p {p:.3f}'
    )

print('\n== batch15 first eligible twig crossing held, TS -2 vs +2')
df = lib.load('batch15')
for v in ('V0', 'X1', 'X2', 'X2all', 'X3'):
    g = df
    if v in ('X1', 'X2', 'X2all', 'X3'):
        g = g[~g.tk.isin(X1)]
    if v == 'X3':
        g = g[~g.tk.isin(O4)]
    if v == 'X2':
        g = g[[(('batch15', f) not in O1) and (('batch15', f) not in UNC) for f in g.file]]
    if v == 'X2all':
        g = g[[(('batch15', f) not in O1) and (('batch15', f) not in ALL) for f in g.file]]
    res = collections.defaultdict(list)
    for tk, h in g.groupby('tk'):
        el, held, _, _ = first_crossing(h)
        if el:
            res[int(h.tsens.iloc[0])].append(held)
    a, b_ = res[-2], res[2]
    ka, kb = sum(a), sum(b_)
    print(
        f'{v:6} TS -2 {ka}/{len(a)} = {100 * ka / len(a):.1f}%  TS +2 {kb}/{len(b_)} = {100 * kb / len(b_):.1f}%  RD {100 * (kb / len(b_) - ka / len(a)):+.1f} pts  Fisher p {fisher_p(ka, len(a) - ka, kb, len(b_) - kb):.3f}'
    )
