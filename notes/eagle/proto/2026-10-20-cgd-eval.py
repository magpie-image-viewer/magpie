#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Cutoff vs Green Detail / Burst Octaves, in-burst, by Content Stability.
"""Head-to-head on the owner's pair picks (HUMAN labels, scratch copies), cache of 2026-10-20-cgd-score.py, Content Stability
of 2026-10-19-m14-stability.py (median NCC of the registered JPEG crops with the burst median; static >= 0.9, AGENT-made,
label free, the merged14 note's definition).

Single readings (no fit: each has a fixed sign, so every set is held out; burst-centring does not change an in-burst order):
  cut       log2 f_run, the first-run G1 x G2 cutoff (half plane, z >= 3, 40 bins): higher = sharper
  gd_z      Green Detail (registered against the burst reference): higher = sharper
  bl_rel    Burst Octaves (burst-relative): higher = sharper
  dsnr      Detail SNR as merged14 weighs it: the tdf, Lx_tdf, tdm, Lx_tdm part of the shipped stage A
  m14       merged14 as shipped (all terms, JPEG box below ISO 1600; in-sample on H, C, P, R; V never fitted)
Add-ons (stage A and stage B refit, leave one scene out on H, C, P, R; V scored with the all-rows fit; sqrt row weights,
JPEG box below ISO 1600, as merged14 was fitted):
  m14_ho    the merged14 terms refit held out (the fair base for the add-ons)
  +cut      m14 terms + cut, Lx_cut
  +gdbo     m14 terms + xrel, bl, Lx_bl (the merged13 use of Green Detail and Burst Octaves)

Agreement: the frame with the better reading is the one the owner picked; ties and missing readings give no verdict.
Bootstrap unit: the burst (2000 draws); a paired difference is taken on the pairs both arms order.

usage: cgd-eval.py --scores scores.json --stab stab.json --picks-dir DIR --live DIR --frames-u F --rate-set F --out FILE"""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


E = _load('m14eval', '2026-10-19-m14-eval.py')
L = E.L
_orig_extra = E.extra_of


def cut_of(fr):
    """log2 of the first-run cutoff (cycles per sensor px), NaN when missing"""
    c = (fr.get('xs') or {}).get('cut') if isinstance(fr.get('xs'), dict) else None
    f = (c or {}).get('f_run')
    return math.log2(f) if f and f > 0 else math.nan


def cut_interp(fr, zmin=3.0, k0=2):
    """log2 of the first-run cutoff with the z = zmin crossing interpolated linearly between the last bin that passes and
    the first that fails (the 40-bin first run ties many pairs; a frame whose run reaches the green Nyquist stays at 0.25,
    the limit the research note names). NaN when missing"""
    c = (fr.get('xs') or {}).get('cut') if isinstance(fr.get('xs'), dict) else None
    if not c:
        return math.nan
    S, V = np.array(c['S']), np.array(c['V'])
    z = S / np.sqrt(np.maximum(V, 1e-30))
    nb, df = len(z), 0.25 / len(z)
    fc = (np.arange(nb) + 0.5) * df
    k = k0
    while k < nb and z[k] >= zmin:
        k += 1
    if k == k0:  # nothing significant above the detrend footprint: half the first bin centre, scaled by its z
        return math.log2(fc[k0] / 2)
    if k == nb:
        return math.log2(0.25)
    t = (z[k - 1] - zmin) / max(z[k - 1] - z[k], 1e-12)
    return math.log2(fc[k - 1] + t * df)


def extra_of(k, fr):
    out = _orig_extra(k, fr)
    out['cut'] = cut_of(fr)
    out['cut_i'] = cut_interp(fr)
    return out


E.extra_of = extra_of  # Arm builds its bursts through the module global

M14 = list(L.SHIP_NAMES)
TD = ('tdf', 'Lx_tdf', 'tdm', 'Lx_tdm')


def single_U(D, arm, fn):
    """u per frame (lower = sharper) = minus a reading fn(burst, j, frame), on the frames merged14 scores; None if missing"""
    U = {}
    for ck, B in arm.B.items():
        fr = D.cache[ck]['frames']
        u = [None] * len(fr)
        for j, k in enumerate(B.idx):
            v = fn(B, j, fr[k])
            u[k] = -float(v) if v is not None and math.isfinite(v) else None
        U[ck] = u
    return U


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--stab', required=True)
    ap.add_argument('--picks-dir', required=True)
    ap.add_argument('--live', required=True)
    ap.add_argument('--frames-u', required=True)
    ap.add_argument('--rate-set', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    a.prune, a.ugeo = None, None
    os.environ.setdefault('M14_WEIGHT', 'sqrt')
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    stab = json.load(open(a.stab))
    rule = E.src_rule(1600, 'jpg')
    A = E.Arm(D, M14, rule)
    w_td = np.array([L.SHIP_W[M14.index(n)] for n in TD])
    i_td = [M14.index(n) for n in TD]
    U = {
        'cut': single_U(D, A, lambda B, j, f: cut_of(f)),
        'cut_i': single_U(D, A, lambda B, j, f: cut_interp(f)),
        'gd_z': single_U(D, A, lambda B, j, f: f.get('gd_z')),
        'bl_rel': single_U(D, A, lambda B, j, f: f.get('bl_rel')),
        'dsnr': single_U(
            D, A, lambda B, j, f: float(np.nan_to_num(B.P[j, i_td]) @ w_td) if np.isfinite(B.P[j, i_td]).any() else None
        ),
        'm14': A.uhat_all(L.SHIP_W, L.SHIP_B),
    }
    for lab, names in (
        ('m14_ho', M14),
        ('+cut', M14 + ['cut', 'Lx_cut']),
        ('+cut_i', M14 + ['cut_i', 'Lx_cut_i']),
        ('+gdbo', M14 + ['xrel', 'bl', 'Lx_bl']),
    ):
        U[lab] = E.Arm(D, names, rule).loso()[0]
        say(f'(fitted {lab})')
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}

    def st(r):
        m = stab.get(r['ck'], {}).get('median')
        return None if m is None else ('static' if m >= 0.9 else 'moving')

    say('Content Stability per set (bursts static / moving / no reading):')
    for s in ('H', 'C', 'P', 'R', 'V'):
        cks = sorted({r['ck'] for r in D.recs if r['set'].startswith(s)})
        c = [stab.get(ck, {}).get('median') for ck in cks]
        say(
            f'- {s}: {sum(x is not None and x >= 0.9 for x in c)} / {sum(x is not None and x < 0.9 for x in c)} / {sum(x is None for x in c)}'
        )

    def band(r):
        i = r['iso']
        return '<1600' if 0 <= i < 1600 else '1600-5000' if 1600 <= i < 6400 else '>=6400' if i >= 6400 else None

    groups = [('all', lambda r: True)]
    for stv in ('static', 'moving'):
        groups.append((f'all {stv}', lambda r, stv=stv: st(r) == stv))
    for s in ('H', 'C', 'P', 'R', 'V'):
        groups.append((s, lambda r, s=s: r['set'].startswith(s)))
        for stv in ('static', 'moving'):
            groups.append((f'{s} {stv}', lambda r, s=s, stv=stv: r['set'].startswith(s) and st(r) == stv))
    for b in ('<1600', '1600-5000', '>=6400'):
        for stv in ('static', 'moving'):
            groups.append((f'ISO {b} {stv}', lambda r, b=b, stv=stv: band(r) == b and st(r) == stv))
    groups.append(('R+V moving', lambda r: r['set'][0] in 'RV' and st(r) == 'moving'))
    groups.append(('R+V static', lambda r: r['set'][0] in 'RV' and st(r) == 'static'))
    groups.append(('V moving', lambda r: r['set'][0] == 'V' and st(r) == 'moving'))

    units = np.array([r['ck'] for r in D.recs])

    def cell(m, k, ref=None):
        c = L.boot(units[m], vv[k][m], None if ref is None else vv[ref][m])
        if c is None:
            return '-'
        f = (lambda x: f'{100 * x:+.1f}') if ref else (lambda x: f'{100 * x:.1f}')
        return f'{f(c[0])} [{f(c[1])}, {f(c[2])}]' + ('' if ref else f' ({c[3]}/{c[4]})')

    singles = ('cut', 'cut_i', 'gd_z', 'bl_rel', 'dsnr', 'm14')
    say('\n### Single readings, in-burst agreement % [95 % burst bootstrap] (pairs / bursts)')
    say('| group | ' + ' | '.join(singles) + ' |')
    say('|---' * (len(singles) + 1) + '|')
    for g, f in groups:
        m = np.array([f(r) for r in D.recs])
        if m.any():
            say(f'| {g} | ' + ' | '.join(cell(m, k) for k in singles) + ' |')
    diffs = (
        ('cut', 'gd_z'),
        ('cut_i', 'gd_z'),
        ('cut_i', 'bl_rel'),
        ('cut_i', 'dsnr'),
        ('cut_i', 'm14'),
        ('gd_z', 'm14'),
        ('bl_rel', 'm14'),
    )
    say('\n### Paired differences, points [95 % CI], on the pairs both order')
    say('| group | ' + ' | '.join(f'{x} - {y}' for x, y in diffs) + ' |')
    say('|---' * (len(diffs) + 1) + '|')
    for g, f in groups:
        m = np.array([f(r) for r in D.recs])
        if m.any():
            say(f'| {g} | ' + ' | '.join(cell(m, x, y) for x, y in diffs) + ' |')
    adds = ('m14', 'm14_ho', '+cut', '+cut_i', '+gdbo')
    say('\n### Add-ons to merged14 (held out, leave one scene out; m14 = shipped weights, in-sample on H C P R)')
    say('| group | ' + ' | '.join(adds) + ' | +cut - m14_ho | +cut_i - m14_ho | +gdbo - m14_ho | +cut_i - +gdbo |')
    say('|---' * (len(adds) + 5) + '|')
    for g, f in groups:
        m = np.array([f(r) for r in D.recs])
        if m.any():
            say(
                f'| {g} | '
                + ' | '.join(cell(m, k) for k in adds)
                + f' | {cell(m, "+cut", "m14_ho")} | {cell(m, "+cut_i", "m14_ho")} | {cell(m, "+gdbo", "m14_ho")}'
                + f' | {cell(m, "+cut_i", "+gdbo")} |'
            )
    # coverage: frames merged14 scores that have each reading
    tot = {k: 0 for k in ('cut', 'gd_z', 'bl_rel')}
    n = 0
    for ck, B in A.B.items():
        fr = D.cache[ck]['frames']
        for k in B.idx:
            n += 1
            tot['cut'] += math.isfinite(cut_of(fr[k]))
            tot['gd_z'] += fr[k].get('gd_z') is not None
            tot['bl_rel'] += fr[k].get('bl_rel') is not None
    for k in ('cut', 'cut_i', 'gd_z', 'm14'):
        decided = int(np.isfinite(vv[k]).sum())
        say(
            f'- {k}: decided {decided} of {len(D.recs)} pairs ({100 * (1 - decided / len(D.recs)):.1f} % ties or missing)'
        )
    say(f'\ncoverage of the {n} frames merged14 scores: ' + ', '.join(f'{k} {v}' for k, v in tot.items()))
    with open(a.out, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    sys.exit(main())
