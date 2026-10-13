# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. HUMAN grades (near-miss set, testsets.near_miss user_grade).
"""RAW Box shrink refit, step 3 on the near-miss set: the Fusion Score of the runtime (rawgate.score_frames on the rate-viewer
state rows, the folder's Frame Noise chain included) with
  old: the cached rows' RAW Box replaced by rb0 (shrink off, runtime path) and the shipped MAIN (merged10b);
  new: rb1 (shrink on) and the refit MAIN of main_fits.json ('new');
  old_cached: the cached rows as they are (main's runtime when the rate viewer ran), shipped MAIN: a parity check of rb0.
Labels: user_grade of testsets.near_miss() (sharp 2, slight 1, soft 0); bursts with user_excluded out; frames tagged
motion / nosubject or ungraded dropped; burst park1-b206 (01, partial, its slight frame looks like motion) out of the main
set and reported as a sensitivity row. Score for ranking: mg_rank (mg_p; the rank p of a withheld frame), as the burst
ranking uses it. Metrics: within-burst pair accuracy (ties 0.5) binary sharp vs slight-or-soft and ordinal, top-1 (the
burst's top frame graded sharp; bursts with a sharp and a not-sharp frame), pooled AUC sharp vs rest; bootstrap over
bursts (2000 draws, seed 20261012), paired differences on the same draws. ISO bands < 1600, 1600-8000, >= 10000.
Also: level changes old -> new per frame (cppmodel.box_level).
Usage: py.sh 2026-10-12-shrink-refit-nearmiss.py fnm.csv main_fits.json"""

import csv
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'analysis-scripts', 'fieldlib')
)
import testsets  # noqa: E402
from field import cppmodel, merged, rawgate  # noqa: E402

SC = os.environ['MAGPIE_SCRATCH']
GR = {'sharp': 2, 'slight': 1, 'soft': 0}
BANDS = (('ISO < 1600', 0, 1600), ('ISO 1600-8000', 1600, 9000), ('ISO >= 10000', 9000, 1e9))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def as_main(d):
    return dict(d, terms=tuple(tuple(t) for t in d['terms']))


def scored(rows, rb, M):
    """rawgate.score_frames on the rows (one folder each), RAW Box columns from rb (path -> dict key -> value, or None to keep
    the cached ones), constants M -> dict path -> (mg_p, mg_rank, level, rb_sn)"""
    old = merged.MAIN
    merged.MAIN = M
    try:
        out = {}
        by = {}
        for r in rows:
            by.setdefault(os.path.dirname(r['_key_path']), []).append(r)
        for _, grp in by.items():
            recs = []
            for r in grp:
                q = dict(r)
                if rb is not None:
                    for k, v in rb[r['_real']].items():
                        q['rb_' + k] = v
                recs.append(q)
            df = pd.DataFrame(recs)
            rawgate.score_frames(df)
            for q in df.to_dict('records'):
                p, lv = cppmodel.box_level(q)
                out[q['_real']] = (num(q.get('mg_p')), num(q.get('mg_rank')), lv, num(q.get('rb_noise_sigma')))
        return out
    finally:
        merged.MAIN = old


def tables(score, frames):
    """per burst: [bin correct, bin pairs, ord correct, ord pairs, top1 hit, top1 eligible, auc pos, auc neg]"""
    T = {}
    for b, fs in frames.items():
        v = np.array([score.get(f['real'], math.nan) for f in fs], float)
        lo = np.nanmin(v) - 1 if np.isfinite(v).any() else -1.0
        v = np.where(np.isfinite(v), v, lo)  # a missing score ranks lowest in its burst
        g = np.array([f['g'] for f in fs])
        D = v[:, None] - v[None, :]
        R = np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0))
        hi = g[:, None] > g[None, :]
        bi = (g[:, None] == 2) & (g[None, :] < 2)
        top = [float(g[int(np.argmax(v))] == 2), 1.0] if (g == 2).any() and (g < 2).any() else [0.0, 0.0]
        T[b] = [R[bi].sum(), bi.sum(), R[hi].sum(), hi.sum()] + top
    return T


def pooled_auc(score, frames, ids, weights=None):
    xs, ys, ws = [], [], []
    for k, b in enumerate(ids):
        w = 1.0 if weights is None else weights[k]
        if w == 0:
            continue
        for f in frames[b]:
            s = score.get(f['real'], math.nan)
            xs.append(s if math.isfinite(s) else -1e9)
            ys.append(f['g'] == 2)
            ws.append(w)
    x, y, w = np.array(xs), np.array(ys), np.array(ws)
    if y.all() or not y.any():
        return math.nan
    o = np.argsort(x, kind='stable')
    x, y, w = x[o], y[o], w[o]
    wn = np.where(~y, w, 0.0)
    cn0 = np.concatenate([[0.0], np.cumsum(wn)])
    lo, hi = np.searchsorted(x, x, 'left'), np.searchsorted(x, x, 'right')
    below = (cn0[lo] + cn0[hi]) * 0.5
    wp = np.where(y, w, 0.0)
    return float((wp * below).sum() / (wp.sum() * wn.sum()))


def report(name_scores, frames, ids, title, ref='old', nb=2000, seed=20261012):
    print(f'\n## {title}: {len(ids)} bursts, {sum(len(frames[b]) for b in ids)} frames')
    tabs = {k: tables(s, frames) for k, s in name_scores.items()}
    rng = np.random.default_rng(seed)
    picks = [rng.integers(0, len(ids), len(ids)) for _ in range(nb)]
    for j, mn in ((0, 'binary pair acc'), (2, 'ordinal pair acc'), (4, 'top-1'), (None, 'pooled AUC')):
        est, bs = {}, {}
        for k in name_scores:
            T = tabs[k]
            if j is None:
                est[k] = pooled_auc(name_scores[k], frames, ids)
                bs[k] = np.array(
                    [pooled_auc(name_scores[k], frames, ids, np.bincount(pk, minlength=len(ids))) for pk in picks]
                )
            else:
                c = np.array([T[b][j] for b in ids])
                m = np.array([T[b][j + 1] for b in ids])
                est[k] = c.sum() / m.sum() if m.sum() else math.nan
                cnt = np.array([np.bincount(pk, minlength=len(ids)) for pk in picks])
                bs[k] = (cnt @ c) / np.maximum(cnt @ m, 1e-9)
        npair = int(sum(tabs[ref][b][(j or 0) + 1] for b in ids)) if j is not None else None
        print(f' {mn}' + (f' ({npair} pairs/bursts)' if npair is not None else ''))
        for k in name_scores:
            lo, hi = np.nanpercentile(bs[k], [2.5, 97.5])
            line = f'   {k:10s} {est[k]:.3f} [{lo:.3f}, {hi:.3f}]'
            if k != ref:
                d = bs[k] - bs[ref]
                dl, dh = np.nanpercentile(d, [2.5, 97.5])
                line += f'  vs {ref}: {est[k] - est[ref]:+.3f} [{dl:+.3f}, {dh:+.3f}]'
            print(line)


def main():
    src, fits = sys.argv[1], sys.argv[2]
    F = json.load(open(fits))
    M_new = as_main(F['new'])
    M_ship = merged.MAIN
    cache = json.load(open(os.path.join(SC, 'rate-viewer', 'state', 'cache.json')))
    rows = []
    for k, r in cache.items():
        q = dict(r)
        q['_key_path'] = k.split(':', 1)[1].rsplit(':', 2)[0]
        q['_real'] = os.path.realpath(q['_key_path'])
        rows.append(q)
    rb0, rb1, par = {}, {}, []
    for r in csv.DictReader(open(src)):
        rb0[r['path']] = {k: num(r['rb0_' + k]) for k in rawgate.RB_KEYS + ('rc',)}
        rb1[r['path']] = {k: num(r['rb1_' + k]) for k in rawgate.RB_KEYS + ('rc',)}
    for q in rows:  # parity of the cached RAW Box with rb0
        a, b = num(q.get('rb_noise_sigma')), rb0[q['_real']]['noise_sigma']
        par.append(abs(a - b) / b if b > 0 else 0.0)
    print(f'parity cached rb_noise_sigma vs rb0: median rel diff {np.median(par):.2e}, max {np.max(par):.2e}')
    S = dict(
        old_cached=scored(rows, None, M_ship),
        old=scored(rows, rb0, M_ship),
        new=scored(rows, rb1, M_new),
        new_shipW=scored(rows, rb1, M_ship),  # shrink inputs with the old constants (why the refit is needed)
    )
    # labels
    frames, iso_of, main_ids, sens = {}, {}, [], []
    for b in testsets.near_miss():
        if b['user_excluded']:
            continue
        fs = []
        for p, g in zip(b['paths'], b['user_grade']):
            if g in GR:
                fs.append(dict(real=os.path.realpath(p), g=GR[g]))
        frames[b['id']] = fs
        iso_of[b['id']] = b['iso']
        (sens if b['id'] == 'park1-b206' else main_ids).append(b['id'])
    sc = {k: {p: v[1] for p, v in s.items()} for k, s in S.items()}
    names = ('old', 'new', 'old_cached', 'new_shipW')
    report({k: sc[k] for k in names}, frames, main_ids, 'all ISO, main set (park1-b206 out)')
    report({k: sc[k] for k in names}, frames, main_ids + sens, 'sensitivity: park1-b206 in')
    for bn, lo, hi in BANDS:
        ids = [b for b in main_ids if lo <= iso_of[b] < hi]
        if ids:
            report({k: sc[k] for k in names}, frames, ids, bn)
    print('\nper burst, binary pair accuracy old -> new (pairs)')
    To, Tn = tables(sc['old'], frames), tables(sc['new'], frames)
    for b in main_ids + sens:
        if To[b][1]:
            print(
                f'  {b:22s} ISO {iso_of[b]:5d}: {To[b][0] / To[b][1]:.3f} -> {Tn[b][0] / Tn[b][1]:.3f} ({int(To[b][1])})'
            )
    # level changes on all 255 frames
    chg = {}
    for p in S['old']:
        a, b = S['old'][p][2], S['new'][p][2]
        chg[(a, b)] = chg.get((a, b), 0) + 1
    moved = sum(v for (a, b), v in chg.items() if a != b)
    print(f'\nlevel old -> new, all {len(S["old"])} near-miss frames: {moved} change')
    for (a, b), v in sorted(chg.items(), key=lambda t: -t[1]):
        if a != b:
            print(f'  {a} -> {b}: {v}')
    gl = {}
    for b in main_ids + sens:
        for f in frames[b]:
            gl.setdefault(f['g'], []).append((S['old'][f['real']][2], S['new'][f['real']][2]))
    for g, v in sorted(gl.items()):
        print(f'  graded {g}: ' + ', '.join(f'{x}->{y}' for x, y in v if x != y) or '  none')


if __name__ == '__main__':
    main()
