#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""Candidates against merged3 on the focus stacks. ALL STACK LABELS ARE AGENT LABELS (RAW band-pass curves), not
human ratings; the one human statement is the spider pair (frame 14 above frame 25, 0-based frame numbers).

Label of a frame: c >= 0.7 of a curve normalised 0..1 along its stack; two curves, the area curve (p50 over 16 px
cells, primary) and the mean curve (as analysis-scripts/stacks/rawcurve.py). The cats card (6 focus-bracket stacks,
frames 50 per stack) is labelled on a user-named head region of the white cat, for both conditions:
  a  the camera's AF box as the product uses it (the frames' own first-pass features),
  b  the head box injected as the AF box (the JPEG and RAW first pass run again with it).
Scorers: M3pub = the runtime's merged3 p of the frame rows; M3r = merged3 form refitted here; J5pub; the candidates
of flatlib.CANDS fitted on the 854 rated frames; with --stk also the with-stack variants fitted with agent-label
stack frames (in = all stacks in the training, so in-sample for the stacks; loso = the evaluated stack left out).
A / B / B2 use their main form on the frames the runtime scores with the main form and their J5 form elsewhere; C / C2
are J5 forms on every frame. A frame with no library p has no score (policy low: ranked below all; drop: left out).

Outputs in --out: stacks_long.csv (one row per stack and scorer), frames_p.csv (every frame's p per scorer),
eval.md (pooled tables, spider, cats), printed too.

usage: evalstacks.py --table merged_v2.csv --feats feats_full.csv --frames frames_in.csv --frames-b frames_in_b.csv
                     --head feats_head.csv --curves curves.csv --out DIR [--stk]
"""

import argparse
import os

import numpy as np
import pandas as pd

import flatlib as L

F = L.F
N_BOOT = 2000
GROUPS = (
    'all 18 (cats a)',
    'all 18 (cats b)',
    'non-cats 12',
    'cats a',
    'cats b',
    'olympus',
    'canon_new',
    'canon_0929 2-8',
)


def fit_stk(spec, dr, y, extra):
    """(main model, J5 model) fitted on the rated rows plus the stack rows `extra` (y, sw columns)"""
    mf, jf, pen = spec
    mo = L.main_ok(dr)
    cols = list(dict.fromkeys(list(L.JPEG + L.RAW + L.AREA) + ['fa_sn']))
    base = dr[cols]
    mm = None
    if mf is not None:
        e = extra[extra['route_main']]
        d = pd.concat([base[mo], e[cols]], ignore_index=True)
        mm = L.Cand(mf, True, pen, d, np.r_[y[mo], e['y'].to_numpy()], np.r_[np.ones(mo.sum()), e['sw'].to_numpy()])
    d = pd.concat([base, extra[cols]], ignore_index=True)
    j5 = L.Cand(jf, False, pen, d, np.r_[y, extra['y'].to_numpy()], np.r_[np.ones(len(y)), extra['sw'].to_numpy()])
    return mm, j5


def p_of(pair, d):
    """P(sharp) of a fitted pair on frame rows d; NaN where the frame has no library p"""
    p = L.sig(L.score_pair(pair, d, d['route_main'].to_numpy()))
    return np.where(np.isfinite(d['fa_p'].to_numpy(float)), p, np.nan)


def fill_low(s):
    f = np.isfinite(s)
    return np.where(f, s, (s[f].min() - 1.0) if f.any() else 0.0)


def spearman(a, b):
    ra, rb = pd.Series(a).rank().to_numpy(), pd.Series(b).rank().to_numpy()
    return float(np.corrcoef(ra, rb)[0, 1]) if ra.std() and rb.std() else np.nan


def stack_row(g, s, scorer, cond):
    """metric dict of one stack g (sorted by idx) for one score vector s"""
    out = dict(
        cond=cond,
        set=g['set'].iloc[0],
        stack=int(g['stack'].iloc[0]),
        scorer=scorer,
        n=len(g),
        iso=g['iso'].iloc[0],
        excluded=bool(g['excluded'].iloc[0]),
        cov=float(np.isfinite(s).mean()),
    )
    sl = fill_low(s)
    out['pick'] = int(np.argmax(sl)) if np.isfinite(s).any() else -1
    for lab in ('cp', 'ce'):
        c = g[lab].to_numpy(float)
        y = c >= L.THR
        nm = 'area' if lab == 'cp' else 'mean'
        out['peak_' + nm] = int(np.argmax(c))
        out['err_' + nm] = abs(out['pick'] - out['peak_' + nm]) if out['pick'] >= 0 else np.nan
        for pol in ('low', 'drop'):
            ss, yy = (sl, y) if pol == 'low' else (s[np.isfinite(s)], y[np.isfinite(s)])
            out['auc_%s_%s' % (nm, pol)] = (
                F.auc(ss, yy.astype(int)) if len(ss) and yy.any() and not yy.all() else np.nan
            )
        out['rho_' + nm] = spearman(sl, c)
    return out


def boot(v, rng):
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    if not len(v):
        return np.nan, np.nan, np.nan, 0
    if len(v) == 1:
        return float(v[0]), np.nan, np.nan, 1
    m = rng.choice(v, (N_BOOT, len(v))).mean(1)
    return float(v.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5)), len(v)


def fmt(t, sign=False):
    m, lo, hi, n = t
    if n == 0:
        return 'n/a'
    f = '%+.3f' if sign else '%.3f'
    return (f + ' [' + f + ', ' + f + ']') % (m, lo, hi) if np.isfinite(lo) else (f + ' (k=1)') % m


def group_masks(T):
    ok = ~T['excluded']
    a, b, nc = T['cond'] == 'a', T['cond'] == 'b', T['set'] != 'cats'
    return {
        'all 18 (cats a)': ok & (nc | (a & (T['set'] == 'cats'))),
        'all 18 (cats b)': ok & (nc & a | (b & (T['set'] == 'cats'))),
        'non-cats 12': ok & nc & a,
        'cats a': ok & a & (T['set'] == 'cats'),
        'cats b': ok & b,
        'olympus': ok & a & (T['set'] == 'olympus'),
        'canon_new': ok & a & (T['set'] == 'canon_new'),
        'canon_0929 2-8': ok & a & (T['set'] == 'canon_0929'),
    }


def pooled(T, col, base, scorers, lines):
    """mean per-stack metric [stack-bootstrap CI] per scorer and group; paired difference to `base` (same stacks)"""
    masks = group_masks(T)
    piv = T.pivot_table(index=['cond', 'set', 'stack'], columns='scorer', values=col, dropna=False)
    lines.append('%-14s ' % 'scorer' + ' | '.join('%-24s' % g for g in GROUPS))
    for sc in scorers:
        cells = []
        for g in GROUPS:
            keys = T[masks[g] & (T['scorer'] == base)].set_index(['cond', 'set', 'stack']).index
            rng = np.random.default_rng(1)
            cells.append(fmt(boot(piv.loc[keys, sc].to_numpy(), rng)))
        lines.append('%-14s ' % sc + ' | '.join('%-24s' % c for c in cells))
    lines.append('paired difference to %s:' % base)
    for sc in scorers:
        if sc == base:
            continue
        cells = []
        for g in GROUPS:
            keys = T[masks[g] & (T['scorer'] == base)].set_index(['cond', 'set', 'stack']).index
            rng = np.random.default_rng(1)
            cells.append(fmt(boot(piv.loc[keys, sc].to_numpy() - piv.loc[keys, base].to_numpy(), rng), True))
        lines.append('%-14s ' % sc + ' | '.join('%-24s' % c for c in cells))


def main():
    ap = argparse.ArgumentParser()
    for k in ('table', 'feats', 'frames', 'frames_b', 'head', 'curves', 'out'):
        ap.add_argument('--' + k.replace('_', '-'), required=True)
    ap.add_argument('--src', default='table', choices=('table', 'current'))
    ap.add_argument('--stk', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    dr = L.load_rated(a.table, a.feats, a.src)
    y = dr['y'].to_numpy()
    stk = L.load_stacks(a.frames, a.feats, a.curves, a.frames_b, a.head)
    specs = dict(L.CANDS)
    specs['M3r'] = (L.BASE['M3'][0], L.BASE['M3'][1], {})
    pairs = {n: L.fit_pair(s, dr, y) for n, s in specs.items()}
    names = ['M3pub', 'M3r', 'J5pub'] + list(L.CANDS)
    extra = None
    loso = {}
    if a.stk:
        extra = L.stack_train(stk)
        for n in L.CANDS:
            pairs[n + '+stk(in)'] = fit_stk(specs[n], dr, y, extra)
        keys = sorted({(s, k) for s, k in zip(extra['set'], extra['stack'])})
        for key in keys:
            ex = L.stack_train(stk, exclude=key)
            for n in L.CANDS:
                loso[(n, key)] = fit_stk(specs[n], dr, y, ex)
        names += [n + '+stk(in)' for n in L.CANDS] + [n + '+stk(loso)' for n in L.CANDS]
    rows, fp = [], []
    for cond in ('a', 'b'):
        D = stk[cond]
        for (s, k), g in D.groupby(['set', 'stack'], sort=False):
            g = g.sort_values('idx').reset_index(drop=True)
            sc = {
                'M3pub': g['mg_p'].to_numpy(float),
                'J5pub': np.where(np.isfinite(g['fa_p']), L.sig(L.published(g, np.zeros(len(g), bool))), np.nan),
            }
            for n in ['M3r'] + list(L.CANDS):
                sc[n] = p_of(pairs[n], g)
            if a.stk:
                for n in L.CANDS:
                    sc[n + '+stk(in)'] = p_of(pairs[n + '+stk(in)'], g)
                    sc[n + '+stk(loso)'] = p_of(loso.get((n, (s, k)), pairs[n + '+stk(in)']), g)
            for n in names:
                rows.append(stack_row(g, sc[n], n, cond))
            fp.append(
                pd.DataFrame(
                    dict(
                        cond=cond,
                        set=s,
                        stack=k,
                        idx=g['idx'],
                        file=g['file'],
                        cp=g['cp'],
                        ce=g['ce'],
                        **{n: sc[n] for n in names},
                    )
                )
            )
    T = pd.DataFrame(rows)
    T.to_csv(os.path.join(a.out, 'stacks_long.csv'), index=False)
    pd.concat(fp).to_csv(os.path.join(a.out, 'frames_p.csv'), index=False)
    lines = ['# Candidates on the focus stacks (AGENT LABELS of the RAW band-pass curves; not human ratings)', '']
    for lab in ('area', 'mean'):
        for pol in ('low', 'drop'):
            lines += [
                '',
                '## mean within-stack AUC, label = %s curve c >= %.1f, missing score: %s' % (lab, L.THR, pol),
                '',
            ]
            pooled(T, 'auc_%s_%s' % (lab, pol), 'M3pub', names, lines)
    for lab in ('area', 'mean'):
        lines += ['', '## mean peak-frame error (frames) vs the %s curve' % lab, '']
        pooled(T, 'err_' + lab, 'M3pub', names, lines)
        lines += ['', '## mean Spearman vs the %s curve' % lab, '']
        pooled(T, 'rho_' + lab, 'M3pub', names, lines)
    open(os.path.join(a.out, 'eval.md'), 'w').write('\n'.join(lines))
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
