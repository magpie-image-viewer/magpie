#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Keep-in-check variants of the RAW Detail (lum) terms.
"""Does RAW Detail (lum_r2post, lum_z2_log10) earn a place in the new model, in a form that cannot push a frame to Unsure?

Variants (pair agreement: leave one scene out on the owner's picks, HUMAN; level shares: no labels):
  removed   F4 without both lum terms (reference)
  a         burst-relative only: the lum terms enter centred within the burst (F4 as fitted; no absolute effect)
  b(k)      Detail group: g = clip((w_r + w'_r Ln) z_r + (w_z + w'_z Ln) z_z, -k, +k) with the shipped lum weights, one
            feature in the pairwise fit beside the F4 terms without lum; absolute effect = g
  b+gd(k)   the same group with Green Detail's x_rel term (2.19 x_rel) inside the clip (pairs only: the validation set has
            no registration)
  c(t)      z2 as a detectability gate: lum_z2_log10 < t flags "fine detail below the noise"; no score term. Reported: flag
            share per ISO band; on pairs with both frames flagged, the owner's cannot-tell share and the agreement of the
            refit / Band Ladder against the unflagged pairs
  d         r2post only through an interaction with the outline measure: z_r2post x z_fa_tile75 (and x Ln), burst-relative
Level shares: validation set (AF box, base logit), the shipped intercept / noise prior / cuts held fixed so that only the
lum contribution changes: logit = shipped base - shipped lum terms + variant lum contribution. Bursts = validation folders.
Env: REFIT_SCRATCH (scratch folder of the refit)."""

import importlib.util
import json
import math
import os
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = _load('pilot', '2026-10-18-refit-pilot.py')
merged = A.merged
F4 = A.FORMS['F4 F1 + bl ungated + es']
LUM = ('lum_r2post', 'lum_z2_log10')
F4_NOLUM = [n for n in F4 if not any(n.endswith(k) for k in LUM)]
W = {k: (w, wl) for k, w, wl, *_ in merged.MAIN['terms']}


def lum_terms(f):
    """shipped lum contributions (r2post, z2) of a frame dict with the raw inputs and rb_sn"""
    L = merged.noise_term({'rb_sn': f.get('rb_sn')})
    if L is None:
        return None
    out = []
    for k, w, wl, med, mu, sd in merged.MAIN['terms']:
        if k in LUM:
            out.append((w + wl * L) * merged._z(f.get(k), med, mu, sd))
    return out


def group(f, k, gd=False):
    t = lum_terms(f)
    if t is None:
        return 0.0
    s = sum(t)
    if gd:
        g = A.num(f.get('gd_z'))
        s += (
            0.0 if g is None else 2.19 * math.log(max(g, 0.0) + 0.1)
        )  # absolute x_rel part (the burst median cancels in pairs)
    return float(np.clip(s, -k, k))


def extra_cols(dec, fn):
    """difference column of a per-frame function"""
    return np.array([fn(r['fa']) - fn(r['fb']) for r in dec])


def loso_extra(dec, names, extra, lam=1.0):
    X = np.concatenate([A.diff_matrix(dec, names)] + [e[:, None] for e in extra], 1)
    y = np.array([r['y'] for r in dec], float)
    sc = np.array([r['scene'] for r in dec])
    out = np.zeros(len(dec))
    for s in np.unique(sc):
        tr, te = sc != s, sc == s
        sd = X[tr].std(0) + 1e-9
        w = A.fit_pairwise(X[tr] / sd, y[tr], lam)
        out[te] = (X[te] / sd) @ w
    sd = X.std(0) + 1e-9
    return out, A.fit_pairwise(X / sd, y, lam) / sd


def z_of(f, k):
    for kk, w, wl, med, mu, sd in merged.MAIN['terms']:
        if kk == k:
            return merged._z(f.get(k), med, mu, sd)


def main():
    recs, _ = A.load()
    allrec = recs
    dec = [r for r in recs if r['y'] is not None]
    G = dict(A.groups(dec))
    ref = A.agree(dec, A.col_diff(dec, 'logit_crop'))
    var = {}
    d_rm, w_rm = loso_extra(dec, F4_NOLUM, [])
    var['removed'] = A.agree(dec, d_rm)
    d_a, w_a = loso_extra(dec, F4, [])
    var['a burst-relative (F4)'] = A.agree(dec, d_a)
    for k in (0.5, 1.0, 1.5):
        var[f'b group clip {k}'] = A.agree(dec, loso_extra(dec, F4_NOLUM, [extra_cols(dec, lambda f: group(f, k))])[0])
        var[f'b+gd group clip {k}'] = A.agree(
            dec,
            loso_extra(
                [r for r in dec],
                [n for n in F4_NOLUM if n not in ('xrel',)],
                [extra_cols(dec, lambda f: group(f, k, True))],
            )[0],
        )
    dcol = extra_cols(dec, lambda f: z_of(f, 'lum_r2post') * z_of(f, 'z_fa_tile75'[2:]))
    dcolL = extra_cols(dec, lambda f: z_of(f, 'lum_r2post') * z_of(f, 'fa_tile75') * A.frame_feats(f)['Ln'])
    var['d r2post x tile75 (+Ln)'] = A.agree(dec, loso_extra(dec, F4_NOLUM, [dcol, dcolL])[0])
    print('## pair agreement (human picks, LOSO), paired vs shipped logit_crop and vs removed')
    print(
        '| variant | all | vs removed | H | C-full | C+P sharp | R | R vs removed | ISO <1600 | ISO <1600 vs removed | 1600-5000 | >=6400 |'
    )
    print('|---|---|---|---|---|---|---|---|---|---|---|---|')
    for lab, v in var.items():
        cells = []
        for g in ('all', 'H', 'C-full', 'C+P sharp', 'R', 'ISO <1600', 'ISO 1600-5000', 'ISO >=6400'):
            m = G[g]
            rs = A.sub(dec, m)
            cells.append(A.fmt(A.boot(rs, v[m], ref[m]), sign=True).split(' n')[0])
            if g in ('all', 'R', 'ISO <1600'):
                cells.append(
                    A.fmt(A.boot(rs, v[m], var['removed'][m]), sign=True).split(' n')[0] if lab != 'removed' else '-'
                )
        print(f'| {lab} | ' + ' | '.join(cells) + ' |')

    # c. z2 gate on the pairs: flags, owner cannot-tell share, readings' agreement on flagged-both pairs
    print('\n## c. z2 detectability gate on the pair rows (all judgements incl. cannot-tell)')
    for t in (0.0, 0.3, 0.477, 0.7, 1.0):
        fl = lambda f: A.num(f.get('lum_z2_log10')) is not None and f['lum_z2_log10'] < t  # noqa: E731
        both = [r for r in allrec if fl(r['fa']) and fl(r['fb'])]
        none = [r for r in allrec if not fl(r['fa']) and not fl(r['fb'])]
        tb = sum(r['y'] is None for r in both) / max(len(both), 1)
        tn = sum(r['y'] is None for r in none) / max(len(none), 1)
        mb = np.array([fl(r['fa']) and fl(r['fb']) for r in dec])
        mn = np.array([not fl(r['fa']) and not fl(r['fb']) for r in dec])
        line = f'  t {t:.3f}: pairs both flagged {len(both)} (cannot-tell {100 * tb:.1f} %), none flagged {len(none)} ({100 * tn:.1f} %)'
        for lab, v in (
            ('F4 removed', var['removed']),
            ('BL', A.agree(dec, A.col_diff(dec, 'bl_rel'))),
            ('shipped', ref),
        ):
            rb = A.boot(A.sub(dec, mb), v[mb]) if mb.any() else None
            rn = A.boot(A.sub(dec, mn), v[mn]) if mn.any() else None
            line += f'; {lab} flagged {A.fmt(rb)} / unflagged {A.fmt(rn)}'
        print(line)
        sets = Counter(r['set'] for r in both)
        print(f'    flagged-both pairs by set: {dict(sets)}')

    # level shares on the validation set, shipped intercept and cuts, only the lum contribution varies
    vp = os.path.join(A.S, 'valset', 'afbox.json')
    rows = {rel: dict(r, fa_p=r.get('lib_p')) for rel, r in json.load(open(vp)).items() if 'err' not in r}
    burst = {rel: os.path.dirname(rel) for rel in rows}
    wl_a = {n: w for n, w in zip(F4, w_a)}

    def lum_rel_a(f):
        ff = A.frame_feats(f)
        return sum(wl_a[n] * A.fval(ff, n) for n in F4 if any(n.endswith(k) for k in LUM))

    med_a = {}
    for b in set(burst.values()):
        vals = [lum_rel_a(rows[r]) for r in rows if burst[r] == b and A.num(rows[r].get('rb_sn'))]
        med_a[b] = float(np.median(vals)) if vals else 0.0

    def logit_variant(rel, f, mode):
        if A.num(f.get('rb_sn')) is None or A.num(f.get('logit')) is None:
            return None
        base_nolum = f['logit'] - sum(lum_terms(f))
        if mode == 'shipped':
            return f['logit']
        if mode == 'removed':
            return base_nolum
        if mode == 'a':
            return base_nolum + lum_rel_a(f) - med_a[burst[rel]]
        if mode.startswith('b'):
            return base_nolum + group(f, float(mode[1:]))
        return None

    def lev(lg, f):
        if A.num(f.get('fa_tile75')) is None:
            return 'withheld'
        p = 1 / (1 + math.exp(-lg))
        return 'sharp' if p >= 0.82 else ('likely' if p >= 0.45 else 'unsure')

    print(
        '\n## level shares, validation set AF box (697 frames, 40 bursts), shipped intercept / noise prior / cuts; '
        'sharp / likely / unsure / withheld %, and frames the z2 gate (t 0.477) would flag'
    )
    for bn, lo, hi in (('all', 0, 10**9),) + A.BANDS:
        sel = [rel for rel, f in rows.items() if f.get('iso') is not None and lo <= f['iso'] < hi]
        print(f'  ISO {bn} ({len(sel)} frames)')
        for mode in ('shipped', 'removed', 'a', 'b0.5', 'b1.0', 'b1.5'):
            c = Counter()
            for rel in sel:
                lg = logit_variant(rel, rows[rel], mode)
                c['withheld' if lg is None else lev(lg, rows[rel])] += 1
            n = len(sel)
            print(
                f'    {mode:8s} '
                + ' / '.join(f'{100 * c[k] / n:5.1f}' for k in ('sharp', 'likely', 'unsure', 'withheld'))
            )
        for t in (0.477, 0.7):
            nf = sum(
                1 for rel in sel if A.num(rows[rel].get('lum_z2_log10')) is not None and rows[rel]['lum_z2_log10'] < t
            )
            print(f'    z2 gate t {t}: {nf} frames flagged ({100 * nf / max(len(sel), 1):.1f} %)')
    print('\nF4-without-lum all-data weights: ' + ', '.join(f'{n} {w:+.4f}' for n, w in zip(F4_NOLUM, w_rm)))


if __name__ == '__main__':
    main()
