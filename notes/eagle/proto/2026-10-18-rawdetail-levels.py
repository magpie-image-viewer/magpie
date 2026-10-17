#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-18). Does RAW Detail push frames into Unsure? Term decomposition + pairs.
"""1. Per-frame decomposition of the shipped Fusion logit (merged.MAIN, merged11z) into its terms:
   intercept + w_N Ln, each input (w + w' Ln) z, and the burst terms (logit_crop - logit_base = x_rel term + bl term).
   Frames: every frame of the pair-set score caches (judged crop, with burst terms) and, separately, the validation-set
   frames on their AF box (base logit only: no registration there). Levels: sharp p >= 0.82, likely >= 0.45, else unsure;
   withheld = no measurable edge tile (fa_tile75 missing: noedge / overnoise). Scenarios: shipped; old cuts 0.67 / 0.34;
   RAW Detail terms neutral (z = 0, term 0) both / each; RAW Detail at the median fill (what a missing reading gets).
2. Pair agreement (HUMAN picks) of the RAW Detail options: no-fit (shipped weights, terms dropped) and refit F4 without
   the dropped terms (leave one scene out), paired against the shipped logit_crop.
No label enters part 1 (it counts levels); part 2 uses the owner's picks only."""

import importlib.util
import json
import math
import os
from collections import Counter

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('pilot', os.path.join(HERE, '2026-10-18-refit-pilot.py'))
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)
merged, bandladder = A.merged, A.bandladder

TERMS = [t[0] for t in merged.MAIN['terms']]
RD = ('lum_r2post', 'lum_z2_log10')
CUTS = {'shipped 0.82/0.45': (0.82, 0.45), 'old 0.67/0.34': (0.67, 0.34)}
BANDS = A.BANDS


def decompose(f, burst=True):
    """dict of logit terms of one frame (None when no main-model reading)"""
    sn = A.num(f.get('rb_sn'))
    if sn is None or sn <= 0:
        return None
    L = merged.noise_term({'rb_sn': sn})
    out = {'intercept': merged.MAIN['bias'] + merged.MAIN['w_noise'] * L}
    for k, w, wl, med, mu, sd in merged.MAIN['terms']:
        x = A.num(f.get(k))
        out[k] = (w + wl * L) * merged._z(f.get(k), med, mu, sd)
        out[k + '@median'] = (w + wl * L) * merged._z(None, med, mu, sd)
    if burst and A.num(f.get('logit_crop')) is not None and A.num(f.get('logit_base')) is not None:
        shift = f['logit_crop'] - f['logit_base']
        bl = A.num(f.get('bl_rel'))
        lu = math.log2(sn / merged.MAIN['s0'])
        blt = float(bandladder.weight_at(lu)) * (float(bandladder.burst_term([bl])[0]) if bl is not None else 0.0)
        out['bl_term'] = blt
        out['x_rel'] = shift - blt
    else:
        out['bl_term'] = out['x_rel'] = 0.0
    out['noedge'] = A.num(f.get('fa_tile75')) is None
    return out


def level(lg, cuts, noedge):
    if noedge:
        return 'withheld'
    p = 1 / (1 + math.exp(-lg))
    return 'sharp' if p >= cuts[0] else ('likely' if p >= cuts[1] else 'unsure')


def total(d, drop=(), median=()):
    s = d['intercept'] + d['bl_term'] + d['x_rel']
    for k in TERMS:
        if k in drop:
            continue
        s += d[k + '@median'] if k in median else d[k]
    return s


SCEN = (
    ('shipped', {}, 'shipped 0.82/0.45'),
    ('shipped, old cuts', {}, 'old 0.67/0.34'),
    ('RAW Detail both neutral (term 0)', dict(drop=RD), 'shipped 0.82/0.45'),
    ('r2post neutral', dict(drop=('lum_r2post',)), 'shipped 0.82/0.45'),
    ('z2 neutral', dict(drop=('lum_z2_log10',)), 'shipped 0.82/0.45'),
    ('RAW Detail both at median fill', dict(median=RD), 'shipped 0.82/0.45'),
)


def table(frames, title):
    print(f'\n### {title}: {len(frames)} frames')
    groups = [('all', frames)] + [
        (b, [x for x in frames if x[0] is not None and lo <= x[0] < hi]) for b, lo, hi in BANDS
    ]
    for gname, fr in groups:
        if not fr:
            continue
        print(f'  {gname} ({len(fr)} frames): share sharp / likely / unsure / withheld %')
        for lab, kw, cut in SCEN:
            c = Counter(level(total(d, **kw), CUTS[cut], d['noedge']) for _, d in fr)
            n = len(fr)
            print(
                f'    {lab:36s} '
                + ' / '.join(f'{100 * c[k] / n:5.1f}' for k in ('sharp', 'likely', 'unsure', 'withheld'))
            )
        # unsure only because of the cuts: unsure at 0.82/0.45, likely or sharp at 0.67/0.34
        cut_only = sum(
            1
            for _, d in fr
            if level(total(d), CUTS['shipped 0.82/0.45'], d['noedge']) == 'unsure'
            and level(total(d), CUTS['old 0.67/0.34'], d['noedge']) in ('sharp', 'likely')
        )
        uns = [d for _, d in fr if level(total(d), CUTS['shipped 0.82/0.45'], d['noedge']) == 'unsure']
        # the term whose removal (term 0) lifts an unsure frame to likely or better; and the most negative term
        lift, most = Counter(), Counter()
        for d in uns:
            for k in TERMS + ['bl_term', 'x_rel', 'intercept']:
                s = total(d) - d[k] if k != 'intercept' else total(d) - d[k] + merged.MAIN['bias']
                if 1 / (1 + math.exp(-s)) >= 0.45:
                    lift[k] += 1
            most[min(TERMS + ['bl_term', 'x_rel'], key=lambda k: d[k])] += 1
        mean_rd = {k: np.mean([d[k] for _, d in fr]) for k in TERMS + ['bl_term', 'x_rel', 'intercept']}
        print(f'    unsure frames {len(uns)}; unsure only because of the cut raise: {cut_only}')
        print(
            '    term whose removal lifts an unsure frame to >= likely: '
            + ', '.join(f'{k} {v}' for k, v in lift.most_common())
        )
        print('    most negative term of an unsure frame: ' + ', '.join(f'{k} {v}' for k, v in most.most_common()))
        print('    mean term (logit): ' + ', '.join(f'{k} {v:+.2f}' for k, v in mean_rd.items()))


def main():
    S = A.S
    fr_pairs = []
    for f in ('val/scores.json', 'valR/scores.json'):
        for ck, e in json.load(open(os.path.join(S, f))).items():
            for fr in e['frames']:
                d = decompose(fr)
                if d is not None:
                    fr_pairs.append((e['iso'], d))
    table(fr_pairs, 'pair-set frames, judged crop, with burst terms (H, C, P, R)')
    vp = os.path.join(S, 'valset', 'afbox.json')
    if os.path.isfile(vp):
        fr_v = []
        for rel, r in json.load(open(vp)).items():
            if 'err' in r:
                continue
            f = dict(r, fa_p=r.get('lib_p'))
            d = decompose(f, burst=False)
            if d is not None:
                fr_v.append((r.get('iso'), d))
        table(fr_v, 'validation set frames, AF box, base logit (no burst terms)')

    # 2. pair agreement of the RAW Detail options
    recs, _ = A.load()
    dec = [r for r in recs if r['y'] is not None]
    G = dict(A.groups(dec))
    ref = A.agree(dec, A.col_diff(dec, 'logit_crop'))
    n1 = A.FORMS['F1 same form (5 z, 5 Ln x z, x_rel, gated bl)']
    w0 = np.array(A.shipped_w0(n1))
    F4 = A.FORMS['F4 F1 + bl ungated + es']
    variants = {}
    for lab, drop in (
        ('no-fit: drop r2post', ('lum_r2post',)),
        ('no-fit: drop z2', ('lum_z2_log10',)),
        ('no-fit: drop both', RD),
    ):
        w = np.array([0.0 if any(n.endswith(k) for k in drop) else x for n, x in zip(n1, w0)])
        variants[lab] = A.agree(dec, A.diff_matrix(dec, n1) @ w)
    for lab, drop in (
        ('F4 refit (both kept)', ()),
        ('F4 refit without r2post', ('lum_r2post',)),
        ('F4 refit without both', RD),
        ('F4 refit without z2', ('lum_z2_log10',)),
    ):
        names = [n for n in F4 if not any(n.endswith(k) for k in drop)]
        variants[lab] = A.agree(dec, A.loso(dec, names, 1.0))
    print('\n## pair agreement of the RAW Detail options (human picks), paired vs shipped logit_crop')
    for lab, v in variants.items():
        print(f'  {lab}')
        for g in ('H', 'C-full', 'C+P sharp', 'R', 'ISO <1600', 'ISO 1600-5000', 'ISO >=6400', 'all'):
            m = G[g]
            rs = A.sub(dec, m)
            print(f'    {g:14s} {A.fmt(A.boot(rs, v[m]))}  diff {A.fmt(A.boot(rs, v[m], ref[m]), sign=True)}')
    # paired: F4 without r2post vs F4 with both, and without both vs without r2post
    for a, b in (
        ('F4 refit without r2post', 'F4 refit (both kept)'),
        ('F4 refit without both', 'F4 refit without r2post'),
    ):
        print(f'  {a} minus {b}:')
        for g in ('R', 'ISO <1600', 'ISO 1600-5000', 'all'):
            m = G[g]
            rs = A.sub(dec, m)
            print(f'    {g:14s} {A.fmt(A.boot(rs, variants[a][m], variants[b][m]), sign=True)}')


if __name__ == '__main__':
    main()
