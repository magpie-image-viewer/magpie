# THROWAWAY spike (Content Map, round 2, 2026-10-17). Not runtime.
"""Round 2 on the picks, the burst camera box and the burst subject boxes: V0, V3 (V0 + coverage rule), V4 (single Hann
window x smoothed content map), V4c (V4 + coverage rule), the term-by-term logit of the merged model, and the replay check
against the p the runtime (track.measure) gave in extract.py.
Usage: analyse_r2_frames.py <picks|burst>   -> results_r2_picks.md / results_r2_burst.md
Every p here is the SINGLE-FRAME merged p of the box (no burst terms), the chain slope from framenoise.resolve over the
extracted frames of the group. A V4 reading that is NaN (no content weight) keeps the V0 values."""

import math
import os
import pickle
import sys

import env
import numpy as np

import analyse_frames as AF
import cmap
import v3lib as L
import v4 as W4
import variants as V
from field import diffraction, merged, rawgate

sys.path.insert(0, os.path.join(env.REPO, 'analysis-scripts', 'hiiso_rank'))
import picks_util as PU

NB = 2000
_lines = []
say0 = AF.say


def say(s=''):
    print(s, flush=True)
    _lines.append(s)


def evaluate(r, a, st, lum=None):
    """(p, level, explain dict) of the row r for slope a, step st; lum overrides the RAW Detail pair"""
    r = dict(r, raw_a_used=a, raw_step=int(st))
    rawf = None
    if r.get('raw_gate') == 'on' and math.isfinite(a):
        rawf, _ = rawgate.stored(r)
        if rawf and lum is not None and math.isfinite(lum['lum_r2post']) and math.isfinite(lum['lum_z2_log10']):
            rawf = dict(rawf, lum_r2post=lum['lum_r2post'], lum_z2_log10=lum['lum_z2_log10'])
    feats, rawf, why = rawgate.merged_inputs(r, rawf=rawf)
    ex = merged.explain(feats)
    lvl = merged.noedge_level(feats) if rawgate.level_withheld(feats) else merged.level(ex['p'])
    return float(ex['p']), lvl, ex


def table(res, wex=None, chain_of=None):
    """key -> dict(a, st, cov, p, lvl, ex per variant V0, V4; runtime (p, level), own a, lum) over the frames with a row.
    wex: key -> extract with the window (default the frame's own ex); chain_of: key -> (a, st) instead of the group chain."""
    rows = [r for r in res if r.get('row')]
    groups = {}
    for r in rows:
        groups.setdefault(r['key'][0] if isinstance(r['key'], tuple) else 0, []).append(r)
    T = {}
    for g, rs in groups.items():
        A, ST = AF.chain(rs)
        for r, a, st in zip(rs, A, ST):
            if chain_of is not None:
                a, st = chain_of(r['key'], a, st)
            ex = (wex or {}).get(r['key'], r.get('ex')) if wex is not None else r.get('ex')
            if wex is not None and r['key'] in wex:
                ex = wex[r['key']]['ex']
            shift = diffraction.r2_shift(r['row']) or 0.0
            v = V.lum_variants(ex, a, shift)
            lum4 = W4.lum_v4(ex, a, shift)
            t = dict(key=r['key'], a=a, st=st, own_a=r['row'].get('raw_a'), cov=v['cov'], p={}, lvl={}, expl={}, lum={})
            for k, lum in (('V0', None), ('V4', lum4)):
                p, lv, e = evaluate(r['row'], a, st, lum)
                t['p'][k], t['lvl'][k], t['expl'][k] = p, lv, e
                feats = {tt['name']: tt['value'] for tt in e['terms']}
                t['lum'][k] = (feats.get('lum_r2post'), feats.get('lum_z2_log10'))
            t['nan4'] = not (math.isfinite(lum4['lum_r2post']) and math.isfinite(lum4['lum_z2_log10']))
            t['wsum'] = lum4['wsum']
            # coverage rule variants
            for base, new in (('V0', 'V3'), ('V4', 'V4c')):
                t['p'][new] = t['p'][base]
                t['lvl'][new] = 'notarget' if t['cov']['notarget'] else t['lvl'][base]
            t['runtime'] = (r['m'].get('p'), r['m'].get('level'))
            t['box'] = r.get('box')
            T[r['key']] = t
    return T


def picks():
    res = pickle.load(open(os.path.join(env.SCR, 'extract_picks.pkl'), 'rb'))
    wres = {r['key']: r for r in pickle.load(open(os.path.join(env.SCR, 'extract_pickswin.pkl'), 'rb')) if r.get('ex')}
    T = table(res, wex=wres)
    pr = [d for d in PU.pick_rows(os.path.join(env.SCR, 'picks.csv')) if d['a'] < PU.SERIES_N and d['b'] < PU.SERIES_N]
    rows = []
    frames = set()
    for d in pr:
        ka, kb = (d['series'], d['a']), (d['series'], d['b'])
        if ka in T and kb in T:
            rows.append((d['series'], ka, kb, d['pick']))
            frames.update([ka, kb])
    dec = [x for x in rows if x[3] in ('a', 'b')]
    win = [x[1] if x[3] == 'a' else x[2] for x in dec]
    los = [x[2] if x[3] == 'a' else x[1] for x in dec]
    dser = np.array([x[0] for x in dec])
    say('# Content Map spike round 2: Pair Rating picks (user HUMAN picks), single-frame Fusion p')
    say()
    say(
        f'Pairs {len(rows)} (decided {len(dec)}), frames {len(frames)}, series {len({x[0] for x in rows})}. Stack bootstrap {NB} draws, seed {L.SEED}.'
    )
    nota = np.array([T[k]['cov']['notarget'] for k in frames])
    nan4 = np.array([T[k]['nan4'] for k in frames])
    say(
        f'Coverage (window of this round): notarget {int(nota.sum())} of {len(frames)} = {100 * nota.mean():.1f} %; V4 NaN (kept V0 values) {int(nan4.sum())}.'
    )
    say()

    def acc_vec(v):
        c = np.zeros(len(dec))
        for i, (w, l) in enumerate(zip(win, los)):
            pw, pl = T[w]['p'][v], T[l]['p'][v]
            c[i] = 1.0 if pw > pl else (0.5 if pw == pl else 0.0)
        return c

    C = {v: acc_vec(v) for v in ('V0', 'V4')}
    keep = np.array([not (T[w]['cov']['notarget'] or T[l]['cov']['notarget']) for w, l in zip(win, los)])
    us, inv = np.unique(dser, return_inverse=True)
    gi = [np.where(inv == i)[0] for i in range(len(us))]
    rng = np.random.default_rng(L.SEED)
    draws = [np.concatenate([gi[j] for j in rng.integers(0, len(gi), len(gi))]) for _ in range(NB)]

    def ci(fn):
        b = np.array([fn(ix) for ix in draws])
        return L.pct(b)

    say('| variant | pairs | accuracy [95 % CI] | diff vs V0 same pairs [95 % CI] |')
    say('|---|---|---|---|')
    say(f'| V0 | {len(dec)} | {L.f3(C["V0"].mean(), *ci(lambda ix: C["V0"][ix].mean()))} | |')
    d4 = C['V4'].mean() - C['V0'].mean()
    lo, hi = ci(lambda ix: C['V4'][ix].mean() - C['V0'][ix].mean())
    say(
        f'| V4 | {len(dec)} | {L.f3(C["V4"].mean(), *ci(lambda ix: C["V4"][ix].mean()))} | {d4:+.4f} [{lo:+.4f}, {hi:+.4f}] |'
    )
    say()
    say(
        f'Pairs without a notarget frame: {int(keep.sum())} of {len(dec)} (V3 and V4c score these pairs only; V3 = V0 there).'
    )
    for v, nm in (('V0', 'V3 = V0'), ('V4', 'V4c')):
        a = C[v][keep].mean()
        c0 = C['V0'][keep].mean()
        lo, hi = ci(
            lambda ix, v=v: (C[v][ix][keep[ix]].mean() - C['V0'][ix][keep[ix]].mean()) if keep[ix].any() else np.nan
        )
        say(
            f'- {nm} on those pairs: {L.f3(a, *ci(lambda ix, v=v: C[v][ix][keep[ix]].mean() if keep[ix].any() else np.nan))}; V0 on the same pairs {c0:.4f}; difference {a - c0:+.4f} [{lo:+.4f}, {hi:+.4f}]'
        )
    c0 = C['V0'].mean()
    lo, hi = ci(lambda ix: C['V0'][ix][keep[ix]].mean() - C['V0'][ix].mean() if keep[ix].any() else np.nan)
    say(f'- V3 (V0 on those pairs) minus V0 on all pairs: {C["V0"][keep].mean() - c0:+.4f} [{lo:+.4f}, {hi:+.4f}]')
    say()
    # replay check against the runtime p
    say(
        '## Replay check: the runtime p (track.measure of the extraction; the frame\'s own slope, J5 where it has no RAW box)'
    )
    rt = {k: T[k]['runtime'][0] for k in frames}
    have = [i for i, (w, l) in enumerate(zip(win, los)) if rt[w] is not None and rt[l] is not None]
    cr = np.array([1.0 if rt[win[i]] > rt[los[i]] else 0.5 if rt[win[i]] == rt[los[i]] else 0.0 for i in have])
    cv = C['V0'][have]
    sub = dser[have]
    us2, inv2 = np.unique(sub, return_inverse=True)
    gi2 = [np.where(inv2 == i)[0] for i in range(len(us2))]
    rng = np.random.default_rng(L.SEED)
    dr2 = [np.concatenate([gi2[j] for j in rng.integers(0, len(gi2), len(gi2))]) for _ in range(NB)]
    b = np.array([cr[ix].mean() for ix in dr2])
    bd = np.array([cr[ix].mean() - cv[ix].mean() for ix in dr2])
    say(
        f'- runtime p pair accuracy on {len(have)} of {len(dec)} decided pairs (both frames have a runtime p): {L.f3(cr.mean(), *L.pct(b))}; replay V0 on the same pairs {cv.mean():.4f}; difference {cr.mean() - cv.mean():+.4f} [{L.pct(bd)[0]:+.4f}, {L.pct(bd)[1]:+.4f}]'
    )
    diffs = []
    for k in sorted(frames):
        p = rt[k]
        if p is None:
            continue
        d = abs(T[k]['p']['V0'] - p)
        if d > 0.1:
            diffs.append((d, k))
    say(f'- frames with |replay V0 - runtime p| > 0.1: {len(diffs)} of {len([k for k in frames if rt[k] is not None])}')
    say()
    say('| frame (series, index) | runtime p | replay V0 p | own raw_a | chain a | chain step | raw_gate |')
    say('|---|---|---|---|---|---|---|')
    for d, k in sorted(diffs, reverse=True)[:40]:
        t = T[k]
        say(f'| {k} | {t["runtime"][0]:.3f} | {t["p"]["V0"]:.3f} | {t["own_a"]} | {t["a"]:.4f} | {t["st"]} | |')
    # reasons
    n_slope = sum(
        1
        for d, k in diffs
        if not (
            T[k]['own_a'] is not None
            and math.isfinite(float(T[k]['own_a']))
            and abs(float(T[k]['own_a']) - T[k]['a']) < 1e-6
        )
    )
    say()
    say(
        f'- of those {len(diffs)}: chain slope differs from the frame\'s own slope (or the frame has none) in {n_slope}; slope equal in {len(diffs) - n_slope}'
    )
    with open(os.path.join(env.SCR, 'results_r2_picks.md'), 'w') as f:
        f.write('\n'.join(_lines) + '\n')
    pickle.dump(T, open(os.path.join(env.SCR, 'r2_picks_table.pkl'), 'wb'))


def terms_row(t, v):
    e = t['expl'][v]
    d = {x['name']: x for x in e['terms']}
    return e, d


def burst():
    res = pickle.load(open(os.path.join(env.SCR, 'extract_burst.pkl'), 'rb'))
    Tc = table(res)
    sub = pickle.load(open(os.path.join(env.SCR, 'extract_subj.pkl'), 'rb'))

    def chain_of(key, a, st):  # the subject boxes use the burst's chain slope of their frame
        t = Tc.get('R52_%04d' % key[1])
        return (t['a'], t['st']) if t else (a, st)

    Ts = table(sub, chain_of=chain_of)
    say('# Content Map spike round 2: the burst R52_0012..0024, camera AF box and subject target')
    say()
    say(
        'User words (human, 2026-10-17): "yes, I judge the subject box, if going by the AF box... 22 - quite sharp, 16 also quite sharp." '
        'and earlier "R52_0016 is fairly sharp in the subject box. 0022 less sharp but that\'s because it\'s a sharp subject partially occluded by leaves".'
    )
    say(
        'Subject target: POST /api/track seeded with the camera AF box of R52_0016 on a scratch viewer (combined tracker, neural networks on). '
        '"sbox" = the tracked box; "zone" = the Subject-mode zone (the 480 px square of Subject Tiles the viewer scores, its subject Fusion p). The subject mask itself is not in the reply (popped), so no mask-weighted variant.'
    )
    say(
        'p = single-frame merged p with the burst chain slope; level = the viewer\'s rule (No-Edge / Noise Ceiling withhold the level).'
    )
    say()
    for title, T, keyf in (
        ('camera AF box', Tc, lambda k: 'R52_%04d' % k),
        ('subject: tracked box', Ts, lambda k: ('sbox', k)),
        ('subject: Subject-mode zone', Ts, lambda k: ('zone', k)),
    ):
        say(f'## {title}')
        say()
        say(
            '| frame | share | area | V0 level p | V3 | V4 level p | V4c | lum_r2post V0 / V4 | lum_z2_log10 V0 / V4 | Hann energy kept (V4) | runtime p |'
        )
        say('|---|---|---|---|---|---|---|---|---|---|---|')
        for k in range(12, 25):
            t = T.get(keyf(k))
            if not t:
                say(f'| {k:04d} | none |')
                continue
            c = t['cov']
            f = lambda x: 'nan' if x is None or not math.isfinite(x) else f'{x:+.2f}'
            say(
                f'| {k:04d} | {c["share"]:.3f} | {c["area"]} | {t["lvl"]["V0"]} {t["p"]["V0"]:.3f} | {t["lvl"]["V3"]} | {t["lvl"]["V4"]} {t["p"]["V4"]:.3f} | {t["lvl"]["V4c"]} | '
                f'{f(t["lum"]["V0"][0])} / {f(t["lum"]["V4"][0])} | {f(t["lum"]["V0"][1])} / {f(t["lum"]["V4"][1])} | {t["wsum"]:.3f} | {t["runtime"][0] if t["runtime"][0] is None else round(t["runtime"][0], 3)} |'
            )
        a16, a22 = T.get(keyf(16)), T.get(keyf(22))
        if a16 and a22:
            say()
            say(
                '0016 above 0022 (p): '
                + ', '.join(
                    f'{v}: {a16["p"][v] > a22["p"][v]} ({a16["p"][v]:.3f} vs {a22["p"][v]:.3f})' for v in ('V0', 'V4')
                )
            )
        say()
    # term-by-term logits (V0 inputs and V4 inputs)
    say(
        '## Term-by-term logit of the merged model (main model: logit = intercept + noise term + sum of w z; the contribution of each term)'
    )
    say()
    for title, T, keyf in (
        ('camera AF box', Tc, lambda k: 'R52_%04d' % k),
        ('subject: Subject-mode zone', Ts, lambda k: ('zone', k)),
        ('subject: tracked box', Ts, lambda k: ('sbox', k)),
    ):
        for v in ('V0', 'V4'):
            say(f'### {title}, {v} inputs')
            say()
            first = True
            for k in range(12, 25):
                t = T.get(keyf(k))
                if not t:
                    continue
                e, d = terms_row(t, v)
                if first:
                    names = [x['name'] for x in e['terms']]
                    say(
                        '| frame | model | intercept | noise (rb_sn, term) | '
                        + ' | '.join(f'{n} value (z) term' for n in names)
                        + ' | logit | p |'
                    )
                    say('|' + '---|' * (7 + len(names)))
                    first = False
                nz = e['noise']
                cells = []
                for n in names:
                    x = d[n]
                    val = 'miss' if x['missing'] else f'{x["value"]:+.3f}'
                    cells.append(f'{val} ({x["z"]:+.2f}) {x["term"]:+.2f}')
                say(
                    f'| {k:04d} | {e["model"]} | {e["intercept"]:+.2f} | '
                    + (f'{nz["value"]:.2f}, {nz["term"]:+.2f}' if nz else 'none')
                    + ' | '
                    + ' | '.join(cells)
                    + f' | {e["logit"]:+.2f} | {e["p"]:.3f} |'
                )
            say()
    with open(os.path.join(env.SCR, 'results_r2_burst.md'), 'w') as f:
        f.write('\n'.join(_lines) + '\n')
    pickle.dump(dict(Tc=Tc, Ts=Ts), open(os.path.join(env.SCR, 'r2_burst_table.pkl'), 'wb'))


if __name__ == '__main__':
    {'picks': picks, 'burst': burst}[sys.argv[1]]()
