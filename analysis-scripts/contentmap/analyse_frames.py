# THROWAWAY spike (Content Map, 2026-10-17). Not runtime.
"""Picks (user HUMAN pair picks, frame vs frame) and the user's burst, scored by the runtime merged model on the single frame.

Per frame: the measured row of track.measure (runtime path; extract.py), the noise slope from framenoise.resolve over the
frames of its group (a Pair Rating series, or the folder of the burst), then V0 / V1T / V1 / V1B inputs for the RAW Detail
pair into rawgate.merged_inputs -> merged.explain (coefficients unchanged). The single-frame replay has no burst terms
(Registered Green Detail, Band Ladder): V0 here is the single-frame Fusion p, not the number the burst page shows.
Level: noedge / overnoise when the level is withheld (rawgate.level_withheld), else merged.level(p); V2 adds 'notarget'.
Usage: analyse_frames.py <picks|burst>.  Picks bootstrap: 2000 draws over series (stacks), seed L.SEED.
"""

import math
import os
import pickle
import sys

import env
import numpy as np

import cmap
import variants as V
import v3lib as L
from field import diffraction, framenoise, merged, rawgate

sys.path.insert(0, os.path.join(env.REPO, 'analysis-scripts', 'hiiso_rank'))
import picks_util as PU

NB = 2000
_lines = []
VARS = ('V0', 'V1T', 'V1', 'V1B')


def say(s=''):
    print(s, flush=True)
    _lines.append(s)


def f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def chain(rows):
    """the folder / series chain: (a_used, step) per row with raw_gate 'on' (as rawgate.score_frames)"""
    on = [i for i, r in enumerate(rows) if r['row'].get('raw_gate') == 'on']
    keyed = [
        dict(
            iso=f(rows[i]['row'].get('iso')),
            model=rows[i]['row'].get('Model'),
            shutter=rows[i]['row'].get('ShutterMode'),
            nbits=f(rows[i]['row'].get('raw_nbits')),
            quality=rows[i]['row'].get('Quality'),
            fnum=f(rows[i]['row'].get('fnum')),
            a=f(rows[i]['row'].get('raw_a')),
            a_se=f(rows[i]['row'].get('raw_a_se')),
            n_bins=f(rows[i]['row'].get('raw_bins')),
            m_w=f(rows[i]['row'].get('raw_mw')),
            b_g=f(rows[i]['row'].get('raw_bg')),
            contam=f(rows[i]['row'].get('raw_contam')),
        )
        for i in on
    ]
    a_used, step = framenoise.resolve(keyed) if keyed else ([], [])
    A, ST = np.full(len(rows), np.nan), np.zeros(len(rows), int)
    for k, i in enumerate(on):
        A[i], ST[i] = a_used[k], (step[k] if math.isfinite(a_used[k]) else 0)
    return A, ST


def score(r, a, st, lum=None):
    """(p, level) of the row for the slope a with the RAW Detail pair lum (dict lum_r2post, lum_z2_log10) or None = as stored.
    p is the merged p of the inputs (indicative when the level is withheld); level as in track.measure"""
    r = dict(r, raw_a_used=a, raw_step=int(st))
    rawf = None
    if r.get('raw_gate') == 'on' and math.isfinite(a):
        rawf, _ = rawgate.stored(r)
        if rawf and lum is not None:
            rawf = dict(rawf, lum_r2post=lum['lum_r2post'], lum_z2_log10=lum['lum_z2_log10'])
    feats, rawf, why = rawgate.merged_inputs(r, rawf=rawf)
    p = merged.explain(feats)['p']
    if rawgate.level_withheld(feats):
        lvl = merged.noedge_level(feats)
    else:
        lvl = merged.level(p)
    return float(p), lvl


def frame_table(res):
    """per extracted frame: dict key, share, area, nkept, ntiles, notarget, p[v], level[v], r2[v], z2[v]"""
    rows = [r for r in res if r.get('row')]
    groups = {}
    for r in rows:
        groups.setdefault(r['key'][0] if isinstance(r['key'], tuple) else 0, []).append(r)
    out = {}
    for g, rs in groups.items():
        A, ST = chain(rs)
        for r, a, st in zip(rs, A, ST):
            ex = r.get('ex')
            shift = diffraction.r2_shift(r['row']) or 0.0
            v = V.lum_variants(ex, a, shift)
            t = dict(key=r['key'], a=a, cov=v['cov'], p={}, lvl={}, lum={})
            p0, l0 = score(r['row'], a, st)
            t['p']['V0'], t['lvl']['V0'] = p0, l0
            rawf = None
            if r['row'].get('raw_gate') == 'on' and math.isfinite(a):
                rawf, _ = rawgate.stored(dict(r['row'], raw_a_used=a, raw_step=int(st)))
            t['lum']['V0'] = (rawf['lum_r2post'], rawf['lum_z2_log10']) if rawf else (math.nan, math.nan)
            for k in ('V1T', 'V1', 'V1B'):
                if rawf:
                    t['p'][k], t['lvl'][k] = score(r['row'], a, st, v[k])
                    t['lum'][k] = (v[k]['lum_r2post'], v[k]['lum_z2_log10'])
                else:
                    t['p'][k], t['lvl'][k] = p0, l0
                    t['lum'][k] = t['lum']['V0']
            t['model_runtime'] = (r['m'].get('p'), r['m'].get('level'))
            out[r['key']] = t
    return out


def picks():
    res = pickle.load(open(os.path.join(env.SCR, 'extract_picks.pkl'), 'rb'))
    T = frame_table(res)
    pr = [d for d in PU.pick_rows(os.path.join(env.SCR, 'picks.csv')) if d['a'] < PU.SERIES_N and d['b'] < PU.SERIES_N]
    say('# Content Map spike: Pair Rating picks (user HUMAN picks), single-frame Fusion p')
    say()
    frames = set()
    rows = []
    for d in pr:
        ka, kb = (d['series'], d['a']), (d['series'], d['b'])
        if ka not in T or kb not in T:
            continue
        frames.update([ka, kb])
        rows.append((d['series'], ka, kb, d['pick']))
    dec = [x for x in rows if x[3] in ('a', 'b')]
    say(
        f'Frame-vs-frame pairs {len(rows)} (ties {len(rows) - len(dec)}, decided {len(dec)}), frames in them {len(frames)}, series {len({x[0] for x in rows})}.'
    )
    # V0 against the runtime p of track.measure (own slope) for sanity
    dif = [abs(T[k]['p']['V0'] - T[k]['model_runtime'][0]) for k in frames if T[k]['model_runtime'][0] is not None]
    say(
        f'Check: V0 p with the series chain slope vs the own-slope track.measure p: median |diff| {np.median(dif):.4f}, max {max(dif):.4f} over {len(dif)} frames.'
    )
    cov = np.array([T[k]['cov']['share'] for k in frames])
    nota = np.array([T[k]['cov']['notarget'] for k in frames])
    say()
    say('## Coverage of the picked frames (480 px squares: 7 x 7 map tiles, 3 x 3 RAW tiles)')
    say(
        f'- frames with content share < 0.30: {int((cov < 0.30).sum())} of {len(frames)}; < 0.15: {int((cov < 0.15).sum())}'
    )
    say(
        f'- notarget under V2 (share < {cmap.S_MIN} or area < {cmap.A_MIN}): {int(nota.sum())} of {len(frames)} = {100 * nota.mean():.1f} %'
    )
    say(
        f'- share median {np.nanmedian(cov):.3f}, min {np.nanmin(cov):.3f}; frames with no RAW tile kept (V1 missing): {sum(T[k]["cov"]["nkept"] == 0 for k in frames)}'
    )
    say()
    ser = np.array([x[0] for x in rows])
    dser = np.array([x[0] for x in dec])
    win = [x[1] if x[3] == 'a' else x[2] for x in dec]
    los = [x[2] if x[3] == 'a' else x[1] for x in dec]

    def correct(v, ignore_nota=False):
        c = np.zeros(len(dec))
        for i, (w, l) in enumerate(zip(win, los)):
            pw, pl = T[w]['p'][v], T[l]['p'][v]
            c[i] = 1.0 if pw > pl else (0.5 if pw == pl else 0.0)
        return c

    C = {v: correct(v) for v in VARS}
    # V2: a notarget frame has no level; two readings. (a) drop the pairs that hold one: V0 / V1 compared on the same pairs.
    # (b) a notarget frame is ranked below every frame with a level.
    keep = np.array([not (T[w]['cov']['notarget'] or T[l]['cov']['notarget']) for w, l in zip(win, los)])
    cb = np.zeros(len(dec))
    for i, (w, l) in enumerate(zip(win, los)):
        nw, nl = T[w]['cov']['notarget'], T[l]['cov']['notarget']
        if nw and nl:
            cb[i] = 0.5
        elif nw:
            cb[i] = 0.0
        elif nl:
            cb[i] = 1.0
        else:
            cb[i] = C['V1'][i]
    C['V2b'] = cb
    # bootstrap over series
    us, inv = np.unique(dser, return_inverse=True)
    gi = [np.where(inv == i)[0] for i in range(len(us))]
    rng = np.random.default_rng(L.SEED)
    draws = [np.concatenate([gi[j] for j in rng.integers(0, len(gi), len(gi))]) for _ in range(NB)]

    def acc(v, m=None):
        c = C[v] if m is None else C[v][m]
        return float(c.mean())

    def boot(fn):
        return np.array([fn(ix) for ix in draws])

    say('## Within-stack pair accuracy of the single-frame Fusion p (stack = Pair Rating series, 2000 bootstrap draws)')
    say()
    say('| variant | pairs | accuracy [95 % CI] |')
    say('|---|---|---|')
    for v in VARS:
        b = boot(lambda ix, v=v: C[v][ix].mean())
        say(f'| {v} | {len(dec)} | {L.f3(acc(v), *L.pct(b))} |')
    say()
    say('| paired difference | point | 95 % CI | upper < 0 |')
    say('|---|---|---|---|')
    for v in ('V1T', 'V1', 'V1B'):
        b = boot(lambda ix, v=v: C[v][ix].mean() - C['V0'][ix].mean())
        lo, hi = L.pct(b)
        say(f'| {v} - V0 | {acc(v) - acc("V0"):+.4f} | [{lo:+.4f}, {hi:+.4f}] | {hi < 0} |')
    say()
    say('V2 (coverage rule, notarget frames carry no level):')
    say(
        f'- (a) pairs without a notarget frame: {int(keep.sum())} of {len(dec)}; V0 {acc("V0", keep):.4f}, V1 = V2 {acc("V1", keep):.4f}'
    )
    if keep.sum() < len(dec):
        b = boot(lambda ix: (C['V1'][ix][keep[ix]].mean() - C['V0'][ix][keep[ix]].mean()) if keep[ix].any() else np.nan)
        say(
            f'  - V2 - V0 on those pairs: {acc("V1", keep) - acc("V0", keep):+.4f} [{L.pct(b)[0]:+.4f}, {L.pct(b)[1]:+.4f}]'
        )
    b = boot(lambda ix: C['V2b'][ix].mean() - C['V0'][ix].mean())
    say(
        f'- (b) a notarget frame ranked below every leveled frame: V2 accuracy {acc("V2b"):.4f}; V2 - V0 {acc("V2b") - acc("V0"):+.4f} [{L.pct(b)[0]:+.4f}, {L.pct(b)[1]:+.4f}]'
    )
    kill = nota.mean() > 0.02
    say()
    say(f'- more than 2 % of the picked frames notarget under V2: {kill} ({100 * nota.mean():.1f} %)')
    pickle.dump(dict(T=T, rows=rows), open(os.path.join(env.SCR, 'picks_table.pkl'), 'wb'))


def burst():
    res = pickle.load(open(os.path.join(env.SCR, 'extract_burst.pkl'), 'rb'))
    T = frame_table(res)
    say(
        '# Content Map spike: the user burst R52_0001..0024 (the user said: R52_0022 No-edge - bad, only one image rated)'
    )
    say()
    say('Frames 5-11 have a multi-point AF area (no single AF box): no target, not scored by the box path.')
    say(
        'The user said: only one image of the burst is rated (not which), and 0022 reads sharp, 0023 probably sharp today.'
    )
    say()
    say(
        '| frame | a | tiles kept/all | content share | area | V0 level p | V1 level p | V1B level p | V2 level | V2B level |'
    )
    say('|---|---|---|---|---|---|---|---|---|---|')
    for r in res:
        k = r['key']
        if k not in T:
            say(f'| {k} | no target ({r.get("af_mode")}) |')
            continue
        t = T[k]
        c = t['cov']
        nt = 'notarget' if c['notarget'] else None
        fmt = lambda v: f'{t["lvl"][v]} {t["p"][v]:.3f}'
        say(
            f'| {k} | {t["a"]:.4f} | {c["nkept"]}/{c["ntiles"]} | {c["share"]:.3f} | {c["area"]} | {fmt("V0")} | {fmt("V1")} | {fmt("V1B")} | '
            f'{nt or t["lvl"]["V1"]} | {nt or t["lvl"]["V1B"]} |'
        )
    say()
    say(
        '| frame | V0 lum_r2post | V0 z2log | V1 lum_r2post | V1 z2log | V1T lum_r2post | V1B lum_r2post | runtime p (own a) |'
    )
    say('|---|---|---|---|---|---|---|---|')
    for r in res:
        k = r['key']
        if k in T:
            t = T[k]
            L_ = t['lum']
            say(
                f'| {k} | {L_["V0"][0]:+.3f} | {L_["V0"][1]:+.3f} | {L_["V1"][0]:+.3f} | {L_["V1"][1]:+.3f} | {L_["V1T"][0]:+.3f} | {L_["V1B"][0]:+.3f} | {t["model_runtime"][0] if t["model_runtime"][0] is None else round(t["model_runtime"][0], 3)} |'
            )
    pickle.dump(T, open(os.path.join(env.SCR, 'burst_table.pkl'), 'wb'))


if __name__ == '__main__':
    name = sys.argv[1]
    {'picks': picks, 'burst': burst}[name]()
    with open(os.path.join(env.SCR, 'results_%s.md' % name), 'w') as fh:
        fh.write('\n'.join(_lines) + '\n')
