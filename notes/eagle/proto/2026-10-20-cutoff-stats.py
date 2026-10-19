#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: the statistics of questions 1-6.
"""Statistics of the readings of 2026-10-20-cutoff-measure.py against the geometric blur of the stacks.

Targets (labels):
  U  the 26 fit stacks: u_geo per frame is HUMAN-derived (owner picks + anchors + the sweep geometry, KNOWLEDGE 5ai)
  S  the card sweeps: u_geo per frame is AGENT-derived (0x4058 focus tag, thin lens, c0 = the frame the owner's window
     picks favour; floor hypot(0.9, airy))

Every reading is turned into a blur in log2 sensor px on the u_geo scale:
  cutoffs   x = log2(1.22 / f_cut)                  (the disc diameter whose first zero is at the cutoff)
  fits      x = log2 hypot(d_hat, hypot(0.9, airy)) (airy = 0.958 N / pitch, the merged13 limit's floor)

Reported per reading and group: within-stack Spearman (median, stacks > 0.5), pooled Spearman, best-frame Spearman across
stacks, raw bias and residual sd of x - u, the leave-one-stack-out affine calibration u ~ a + b x and its residual sd split
into between-stack (the stack's mean residual) and within-stack parts, cross-stack pair agreement (frames of different
stacks with |du| >= 0.5; stack bootstrap, 2000 draws) and the four-level agreement (bands of merged13: e = u - log2
hypot(0.9, airy) cut at 0.434 / 1.152 / 1.837, the Ln term left out).

usage: cutoff-stats.py --readings readings.json [--what q1|near|q6|ties|jk|all] [--picks-dir DIR] [--jk jk.json]"""

import argparse
import importlib.util
import json
import math
import os
import sys
from collections import defaultdict

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('cl', os.path.join(_HERE, '2026-10-20-cutoff-lib.py'))
CL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CL)

RNG = np.random.default_rng(11)
E_CUTS = (0.434, 1.152, 1.837)  # sharp / likely / soft / very soft (S = 100 x 2^-e at 74 / 45 / 28)


def floor_of(r):
    airy = 0.958 * (r.get('fnum') or 5.6) / (r.get('pitch_um') or 4.39)
    return math.hypot(0.9, airy)


def x_cut(f):
    return math.log2(1.22 / f) if f and f > 0 else math.nan


def x_fit(r, fit):
    return math.log2(math.hypot(fit['d'], floor_of(r)))


READERS = {
    'cut_m14': lambda r: x_cut(r['cut_m14']),
    'cut_run': lambda r: x_cut(r['cut_run']),
    'cut_pool': lambda r: x_cut(r['cut_pool']),
    'fit_a2 (no slope norm.)': lambda r: x_fit(r, r['fit_a2']),
    'fit_prior (alpha 2.2+-0.5)': lambda r: x_fit(r, r['fit_prior']),
    'fit_free (slope norm.)': lambda r: x_fit(r, r['fit_free']),
    'curvature (Gaussian fall-off)': lambda r: x_curv(r),
}


def rankdata(a):
    a = np.asarray(a, float)
    o = np.argsort(a, kind='mergesort')
    r = np.empty(len(a))
    r[o] = np.arange(len(a))
    # average ties
    s = a[o]
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        r[o[i : j + 1]] = 0.5 * (i + j)
        i = j + 1
    return r


def spearman(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = np.isfinite(x) & np.isfinite(y)
    if m.sum() < 4:
        return math.nan
    a, b = rankdata(x[m]), rankdata(y[m])
    if a.std() == 0 or b.std() == 0:
        return math.nan
    return float(np.corrcoef(a, b)[0, 1])


def level(e):
    return int(np.searchsorted(E_CUTS, e))


def by_stack(rows):
    st = defaultdict(list)
    for r in rows:
        if r['u'] is not None and math.isfinite(r['u']):
            st[r['stack']].append(r)
    return st


def loso_calibrate(st, xs):
    """leave one stack out: fit u = a + b x on the other stacks (least squares), predict the held-out stack.
    -> {stack: (pred array, u array)}"""
    out = {}
    keys = list(st)
    for k in keys:
        X = np.concatenate([xs[j] for j in keys if j != k])
        U = np.concatenate([np.array([r['u'] for r in st[j]]) for j in keys if j != k])
        m = np.isfinite(X) & np.isfinite(U)
        b, a = np.polyfit(X[m], U[m], 1)
        out[k] = (a + b * xs[k], np.array([r['u'] for r in st[k]]))
    return out


def cross_pairs(st, val, near=None):
    """cross-stack pairs: frames of different stacks with |du| >= 0.5 -> per stack-pair (agree, total) counts for the
    bootstrap. val: {stack: array of predictions (lower = sharper)}"""
    keys = list(st)
    cnt = {}
    for i, a in enumerate(keys):
        ua = np.array([r['u'] for r in st[a]])
        for b in keys[i + 1 :]:
            ub = np.array([r['u'] for r in st[b]])
            du = ua[:, None] - ub[None, :]
            dv = val[a][:, None] - val[b][None, :]
            m = (np.abs(du) >= 0.5) & np.isfinite(dv)
            if near is not None:
                m &= (ua[:, None] <= near) & (ub[None, :] <= near)
            if m.sum():
                cnt[(a, b)] = (int(((np.sign(du) == np.sign(dv)) & m).sum()), int(m.sum()))
    return keys, cnt


def boot_pairs(keys, cnt, draws=2000):
    tot = sum(v[0] for v in cnt.values()) / max(sum(v[1] for v in cnt.values()), 1)
    idx = {k: i for i, k in enumerate(keys)}
    A = np.zeros((len(keys), len(keys)))
    T = np.zeros((len(keys), len(keys)))
    for (a, b), (g, n) in cnt.items():
        A[idx[a], idx[b]] = A[idx[b], idx[a]] = g
        T[idx[a], idx[b]] = T[idx[b], idx[a]] = n
    bs = []
    for _ in range(draws):
        s = RNG.integers(0, len(keys), len(keys))
        w = np.bincount(s, minlength=len(keys)).astype(float)
        W = np.outer(w, w)
        bs.append((A * W).sum() / max((T * W).sum(), 1))
    return 100 * tot, 100 * np.percentile(bs, 2.5), 100 * np.percentile(bs, 97.5)


def q1(rows, say, group_name):
    st = by_stack(rows)
    say(f'\n#### {group_name}: {len(st)} stacks, {sum(len(v) for v in st.values())} frames\n')
    say(
        '| reading | within rho median (stacks > 0.5) | pooled rho | best-frame rho | raw bias, sd (log2) | LOSO resid sd | between / within sd | cross-stack % [95 % CI] | near focus (u <= 3.5) cross-stack % | level exact / within 1 |'
    )
    say('|---|---|---|---|---|---|---|---|---|---|')
    res = {}
    for name, fn in READERS.items():
        xs = {k: np.array([fn(r) for r in v]) for k, v in st.items()}
        within = [spearman(xs[k], [r['u'] for r in v]) for k, v in st.items()]
        within = [w for w in within if math.isfinite(w)]
        X = np.concatenate(list(xs.values()))
        U = np.concatenate([[r['u'] for r in v] for v in st.values()])
        pooled = spearman(X, U)
        best = [(xs[k][int(np.argmin([r['u'] for r in v]))], min(r['u'] for r in v)) for k, v in st.items()]
        bestr = spearman([b[0] for b in best], [b[1] for b in best])
        m = np.isfinite(X)
        bias, sdr = float(np.mean(X[m] - U[m])), float(np.std(X[m] - U[m]))
        cal = loso_calibrate(st, xs)
        resid = {k: p - u for k, (p, u) in cal.items()}
        allr = np.concatenate([v[np.isfinite(v)] for v in resid.values()])
        mean_k = np.array([np.nanmean(v) for v in resid.values()])
        within_sd = math.sqrt(np.nanmean([np.nanvar(v) for v in resid.values()]))
        keys, cnt = cross_pairs(st, {k: cal[k][0] for k in st})
        ag = boot_pairs(keys, cnt)
        keys2, cnt2 = cross_pairs(st, {k: cal[k][0] for k in st}, near=3.5)
        ag2 = boot_pairs(keys2, cnt2)
        lv = []
        for k, v in st.items():
            for r, p in zip(v, cal[k][0]):
                if math.isfinite(p) and r['u'] <= 3.5:  # near focus only: far frames are very soft on both sides
                    lim = math.log2(floor_of(r))
                    lv.append((level(r['u'] - lim), level(p - lim)))
        lv = np.array(lv)
        ex = 100 * np.mean(lv[:, 0] == lv[:, 1])
        w1 = 100 * np.mean(np.abs(lv[:, 0] - lv[:, 1]) <= 1)
        say(
            f'| {name} | {np.median(within):+.2f} ({sum(w > 0.5 for w in within)} of {len(within)}) | {pooled:+.2f} | '
            f'{bestr:+.2f} | {bias:+.2f}, {sdr:.2f} | {allr.std():.2f} | {mean_k.std():.2f} / {within_sd:.2f} | '
            f'{ag[0]:.1f} [{ag[1]:.1f}, {ag[2]:.1f}] | {ag2[0]:.1f} [{ag2[1]:.1f}, {ag2[2]:.1f}] | {ex:.0f} / {w1:.0f} |'
        )
        res[name] = dict(resid=resid, xs=xs, cal=cal)
    return st, res


def x_curv(r):
    s2 = CL.fit_curvature(r['S'], r['V'], r['n'])[0]
    return math.log2(math.sqrt(max(s2, 0.01))) if math.isfinite(s2) else math.nan


def near_focus(rows, say, umax=3.0):
    """frames with u <= umax only: LOSO affine calibration, residual sd against the sd of u itself, cross-stack agreement"""
    say(f'\n### Near focus (u <= {umax:g}): leave-one-stack-out calibration on near-focus frames only\n')
    say(
        '| group | reading | frames, stacks | median slope b | resid sd | sd of u | between-stack sd | cross-stack % (pairs) |'
    )
    say('|---|---|---|---|---|---|---|---|')
    groups = (
        ('U (human-derived)', lambda r: r['kind'] == 'ugeo'),
        ('S ISO <= 1600 (agent)', lambda r: r['kind'] == 'sweep' and r['iso'] <= 1600),
        ('S ISO > 1600 (agent)', lambda r: r['kind'] == 'sweep' and r['iso'] > 1600),
    )
    readers = (
        ('cut_run', READERS['cut_run']),
        ('fit_free', READERS['fit_free (slope norm.)']),
        ('curvature', x_curv),
    )
    for gl, sel in groups:
        for name, fx in readers:
            st = defaultdict(list)
            for r in rows:
                if sel(r) and r['u'] <= umax and math.isfinite(fx(r)):
                    st[r['stack']].append(r)
            xs = {k: np.array([fx(r) for r in v]) for k, v in st.items()}
            cal = loso_calibrate(st, xs)
            slopes = []
            for k in st:  # the slope of each held-out fit, for the table
                X = np.concatenate([xs[j] for j in st if j != k])
                U = np.concatenate([[r['u'] for r in st[j]] for j in st if j != k])
                slopes.append(np.polyfit(X, U, 1)[0])
            res = np.concatenate([p - u for p, u in cal.values()])
            means = [np.mean(p - u) for p, u in cal.values()]
            keys, cnt = cross_pairs(st, {k: cal[k][0] for k in st})
            tot = sum(v[1] for v in cnt.values())
            ag = 100 * sum(v[0] for v in cnt.values()) / max(tot, 1)
            us = [r['u'] for v in st.values() for r in v]
            say(
                f'| {gl} | {name} | {len(us)}, {len(st)} | {np.median(slopes):+.2f} | {res.std():.2f} | {np.std(us):.2f} | '
                f'{np.std(means):.2f} | {ag:.1f} ({tot}) |'
            )


def within_near(rows, say, umax=3.0):
    say(f'\n### Within-stack order near focus (u <= {umax:g}, stacks with >= 5 such frames): median Spearman\n')
    say('| group | stacks | cut_run | cut_pool | fit_free |')
    say('|---|---|---|---|---|')
    for gl, sel in (
        ('U (human-derived)', lambda r: r['kind'] == 'ugeo'),
        ('S ISO <= 1600 (agent)', lambda r: r['kind'] == 'sweep' and r['iso'] <= 1600),
        ('S ISO > 1600 (agent)', lambda r: r['kind'] == 'sweep' and r['iso'] > 1600),
    ):
        st = defaultdict(list)
        for r in rows:
            if sel(r) and r['u'] <= umax:
                st[r['stack']].append(r)
        st = {k: v for k, v in st.items() if len(v) >= 5}
        cells = []
        for name in ('cut_run', 'cut_pool', 'fit_free (slope norm.)'):
            w = [spearman([READERS[name](r) for r in v], [r['u'] for r in v]) for v in st.values()]
            cells.append(f'{np.nanmedian(w):+.2f}')
        say(f'| {gl} | {len(st)} | ' + ' | '.join(cells) + ' |')


def noise_spectrum(rows, say):
    say('\n### Question 6: noise spectrum ratio rho(f), frames with u >= 5 (no signal above about 0.1 cycles per px)\n')
    say(
        'rho = measured Var Im X per bin / the white-noise expectation from the frame noise line; 1 = white at the line level\n'
    )
    grp = defaultdict(list)
    for r in rows:
        if r.get('rho') and r['u'] >= 5:
            iso = r['iso']
            band = (
                '100-400'
                if iso <= 400
                else '500-1600'
                if iso <= 1600
                else '2000-5000'
                if iso <= 5000
                else '6400-12800'
                if iso <= 12800
                else '>=25600'
            )
            grp[(r['quality'], band)].append(np.array(r['rho']))
    edges = ((4, 8), (8, 16), (16, 24), (24, 32), (32, 40))
    say('| quality | ISO | frames | ' + ' | '.join(f'{e[0] * 0.00625:.3f}-{e[1] * 0.00625:.3f}' for e in edges) + ' |')
    say('|---|---|---|' + '---|' * len(edges))
    for k in sorted(grp):
        arr = np.array(grp[k])
        say(
            f'| {k[0]} | {k[1]} | {len(arr)} | '
            + ' | '.join(f'{np.median(arr[:, i:j].mean(axis=1)):.2f}' for i, j in edges)
            + ' |'
        )


def owner_ties(rows, say, picks_dir):
    """the owner's pick rows on the 26 fit stacks (HUMAN): tie share and cutoff agreement by the sharper frame's cutoff"""
    import sys

    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(here)))
    sys.path.insert(0, os.path.join(repo, 'analysis-scripts', 'pairval'))
    import validate as V

    read = {(r['stack'][2:], r['name']): r for r in rows if r['kind'] == 'ugeo'}
    out = []
    for s in ('H', 'C'):
        for (key, _crop), g in V.read_picks(os.path.join(picks_dir, s + '.csv'), s).items():
            for a, b, pick, _kind in g['rows'].values():
                ra, rb = read.get((key, a)), read.get((key, b))
                if not ra or not rb:
                    continue
                agree = None
                if pick in ('L', 'R'):
                    w, lo = (ra, rb) if pick == 'L' else (rb, ra)
                    agree = 1.0 if w['cut_run'] > lo['cut_run'] else 0.5 if w['cut_run'] == lo['cut_run'] else 0.0
                out.append(
                    dict(pick=pick, du=abs(ra['u'] - rb['u']), fmax=max(ra['cut_run'], rb['cut_run']), agree=agree)
                )
    say(f'\n### Owner ties (T) on the 26 fit stacks (HUMAN picks, {len(out)} rows)\n')
    say(
        '| sharper frame f_cut | T share, du < 0.5 | T, 0.5-1.0 | T, >= 1.0 | cutoff agrees with pick, du < 0.5 | 0.5-1.0 | >= 1.0 |'
    )
    say('|---|---|---|---|---|---|---|')
    for lo, hi in ((0, 0.1), (0.1, 0.15), (0.15, 0.2), (0.2, 0.26)):
        c = []
        for key in ('T', 'agree'):
            for a, b in ((0, 0.5), (0.5, 1.0), (1.0, 99)):
                if key == 'T':
                    v = [o['pick'] == 'T' for o in out if lo <= o['fmax'] < hi and a <= o['du'] < b]
                else:
                    v = [
                        o['agree'] for o in out if o['agree'] is not None and lo <= o['fmax'] < hi and a <= o['du'] < b
                    ]
                c.append(f'{100 * np.mean(v):.0f} % ({len(v)})' if v else '-')
        say(f'| {lo}-{hi} | ' + ' | '.join(c) + ' |')


def jackknife(rows, say, jk_path):
    """does the tile jackknife SE of x_cut (2026-10-20-cutoff-jackknife.py) predict the absolute error?"""
    jk = json.load(open(jk_path))
    say('\n### Question 3: tile jackknife SE against the absolute error of cut_run (LOSO calibration on all frames)\n')
    say('| group | frames | Spearman(|resid|, SE) | median SE (u units) | median abs resid |')
    say('|---|---|---|---|---|')
    for gl, sel in (
        ('U (human-derived)', lambda r: r['kind'] == 'ugeo'),
        ('S (agent)', lambda r: r['kind'] == 'sweep'),
    ):
        st = by_stack([r for r in rows if sel(r)])
        xs = {k: np.array([READERS['cut_run'](r) for r in v]) for k, v in st.items()}
        res, se, uu = [], [], []
        for k, v in st.items():
            X = np.concatenate([xs[j] for j in st if j != k])
            U = np.concatenate([[r['u'] for r in st[j]] for j in st if j != k])
            b, a0 = np.polyfit(X, U, 1)
            for r, x in zip(v, xs[k]):
                res.append(abs(a0 + b * x - r['u']))
                se.append(abs(b) * jk[r['stack'] + '|' + r['name']]['se'])
                uu.append(r['u'])
        res, se, uu = np.array(res), np.array(se), np.array(uu)
        for nm, m in (('all', np.ones(len(uu), bool)), ('u <= 3', uu <= 3)):
            say(
                f'| {gl}, {nm} | {m.sum()} | {spearman(res[m], se[m]):+.2f} | {np.median(se[m]):.2f} | {np.median(res[m]):.2f} |'
            )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--readings', required=True)
    ap.add_argument('--what', default='q1')
    ap.add_argument('--picks-dir')
    ap.add_argument('--jk')
    a = ap.parse_args()
    rows = json.load(open(a.readings))
    say = print
    if a.what in ('near', 'all'):
        near_focus(rows, say)
        within_near(rows, say)
    if a.what in ('q6', 'all'):
        noise_spectrum(rows, say)
    if a.what in ('ties', 'all') and a.picks_dir:
        owner_ties(rows, say, a.picks_dir)
    if a.what in ('jk', 'all') and a.jk:
        jackknife(rows, say, a.jk)
    if a.what in ('q1', 'all'):
        say('### Question 1: absolute placement across stacks')
        say('Labels: U = HUMAN-derived u_geo (26 fit stacks); S = AGENT-derived u_geo (card sweeps).')
        q1([r for r in rows if r['kind'] == 'ugeo'], say, 'U, 26 fit stacks (human-derived)')
        S = [r for r in rows if r['kind'] == 'sweep']
        q1(S, say, 'S, card sweeps, all ISO (agent-derived)')
        q1([r for r in S if r['iso'] <= 1600], say, 'S, card sweeps, ISO <= 1600 (agent-derived)')
        q1([r for r in S if r['iso'] > 1600], say, 'S, card sweeps, ISO > 1600 (agent-derived)')


if __name__ == '__main__':
    main()


def gate_table(rows, say):
    """the cutoff as a one-sided absolute gate: the geometric level mix of the frames in each cutoff band, per group and ISO
    band (U HUMAN-derived, S AGENT-derived); e = u - log2 hypot(0.9, airy), levels by E_CUTS"""
    say(
        '\n### The cutoff as a one-sided gate: geometric level mix per cutoff band (sharp / likely / soft / very soft, %)\n'
    )
    say('| group | ISO | f_cut band (cycles per px) | frames | sharp | likely | soft | very soft |')
    say('|---|---|---|---|---|---|---|---|')
    groups = (
        ('U (human-derived)', lambda r: r['kind'] == 'ugeo'),
        ('S (agent)', lambda r: r['kind'] == 'sweep'),
    )
    for gl, sel in groups:
        for il, isel in (
            ('<= 1600', lambda r: r['iso'] <= 1600),
            ('2000-12800', lambda r: 1600 < r['iso'] <= 12800),
            ('>= 25600', lambda r: r['iso'] > 12800),
        ):
            for lo, hi in ((0.0, 0.1), (0.1, 0.15), (0.15, 0.2), (0.2, 0.26)):
                v = [r for r in rows if sel(r) and isel(r) and lo <= r['cut_run'] < hi]
                if not v:
                    continue
                lv = np.array([level(r['u'] - math.log2(floor_of(r))) for r in v])
                say(
                    f'| {gl} | {il} | {lo}-{hi} | {len(v)} | '
                    + ' | '.join(f'{100 * np.mean(lv == k):.0f}' for k in range(4))
                    + ' |'
                )


if __name__ == '__main__' and os.environ.get('CUTOFF_GATE'):
    gate_table(json.load(open(sys.argv[sys.argv.index('--readings') + 1])), print)


def gate_roi(rows, say, fgate=0.15):
    """the one-sided gate (f_cut < fgate at ISO <= 12800 -> not sharp or likely) on the centred sub-windows: violations
    (geometric sharp or likely frames that fire) and the catch rate (geometric very soft frames that fire)"""
    say(f'\n### The gate f_cut < {fgate} at ISO <= 12800 by window size (U HUMAN-derived + S AGENT-derived pooled)\n')
    say(
        '| window (sensor px) | sharp + likely frames | fired on them (violations) | very soft frames | fired on them (catch) |'
    )
    say('|---|---|---|---|---|')
    v = [r for r in rows if r['iso'] <= 12800]
    for w, get in (
        ('480', lambda r: r['cut_run']),
        ('320', lambda r: r['sub']['160']['cut_run']),
        ('240', lambda r: r['sub']['120']['cut_run']),
        ('160', lambda r: r['sub']['80']['cut_run']),
    ):
        lv = np.array([level(r['u'] - math.log2(floor_of(r))) for r in v])
        fire = np.array([get(r) < fgate for r in v])
        good, bad = lv <= 1, lv == 3
        say(
            f'| {w} | {good.sum()} | {fire[good].sum()} ({100 * fire[good].mean():.1f} %) | {bad.sum()} | '
            f'{fire[bad].sum()} ({100 * fire[bad].mean():.0f} %) |'
        )


if __name__ == '__main__' and os.environ.get('CUTOFF_GATE'):
    for fg in (0.10, 0.15):
        gate_roi(json.load(open(sys.argv[sys.argv.index('--readings') + 1])), print, fgate=fg)
