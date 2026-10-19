#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull, pass 3: held-out test against merged14n.
"""Held-out test of the class-masked readings (2026-10-20-pp-readings.py) on the 5ar / 5ax harness (2026-10-19-m14-eval.py: terms
T8+td, 1/sqrt(pairs per burst) row weights, stage A and stage B refit leaving one scene out on H, C, P, R; V1 / V2 scored with the
all-rows fit, never fitted; the JPEG box below ISO 1600, which equals merged14n's sn_ref < 1.70 rule on every pair, 5ax).

Arms (each a full refit; a reading replaces the shipped one in both stage A and stage B, or is added with its noise interaction):
  m14n      the merged14n terms (T8+td), refit held out: the base
  E         x_E -> x_Ee, RAW Edge Width read inside the EDGE tiles only
  PP        x_E -> x_PP, the push-pull blur (edge and texture families, inverse-variance weights, defocus vote)
  T         tdf, tdm -> tdfT, tdmT, the Detail SNR inside the TEXTURE tiles
  F         tdf, tdm -> tdfF, tdmF, the Detail SNR inside the EDGE + TEXTURE tiles (in-focus content: flat and defocus out)
  E+T, PP+T, PP+F   the two replacements together (merged15 candidates)
  +cutW / +cutT / +cutF   m14n + the cutoff (log2 cut_i) of the whole window / TEXTURE tiles / EDGE + TEXTURE tiles
  PP+F+cutF the full class-masked candidate
  BX0 / BXF / BXE   the RAW Box inputs es_n50 (les) and fa_tile75 re-read by the library on the grey restricted to a class set:
            the whole box (BX0, the control through the same code path: heatbox tiles, subject-mode es_n50), EDGE + TEXTURE (BXF),
            EDGE (BXE); fa_tile75 here is the tile q75 before the Diffraction Correction (burst-constant); a frame whose set
            has no qualifying tile takes the whole-box value; frames on the JPEG box (below ISO 1600) are not changed
A class-masked reading is used only where the shipped reading exists (x_E: the runtime's own_ok gate; td: a noise line), so an arm
differs from the base only by the class mask.

Agreement: the frame with the lower u_hat is the one the owner picked (HUMAN labels, scratch copies of the picks); ties and missing
scores give no verdict; burst bootstrap (2000 draws) per group, paired on the pairs both arms order; scene bootstrap for the
headline differences; cross-stack agreement with u_geo (HUMAN-derived) on the shown score S.

usage: pp-eval.py --scores scores.json --pp pp.json --picks-dir DIR --live DIR --frames-u F --rate-set F --ugeo F --out F"""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
os.environ.setdefault('M14_WEIGHT', 'sqrt')
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


E = _load('m14eval', os.path.join(HERE, '2026-10-19-m14-eval.py'))
L = E.L
BASE = list(E.TERM_SETS['T8+td'])
X_OVERRIDE = {
    'key': None,
    'box': None,
}  # pp readings that replace x_E / the Box Edges inputs in L.inputs (None: shipped)
_orig_inputs = L.inputs
_orig_extra = E.extra_of


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def inputs_pp(fr, src='raw'):
    """L.inputs with x_E replaced by a class-masked reading where the shipped x_E exists"""
    d = _orig_inputs(fr, src)
    if d is None:
        return d
    pp = fr.get('pp') or {}
    k = X_OVERRIDE['key']
    if k is not None and d.get('x_E') is not None and math.isfinite(_f(d.get('x_E'))):
        v = _f(pp.get(k))
        d['x_E'] = v if math.isfinite(v) else d['x_E']
    bx = X_OVERRIDE['box']
    if bx is not None and src == 'raw':  # the RAW Box readings only; the JPEG box (below ISO 1600) is left as shipped
        for key, pre in (('es_n50', 'n50_'), ('fa_tile75', 't75_')):
            v, full = _f(pp.get(pre + bx)), _f(pp.get(pre + 'full'))
            d[key] = v if math.isfinite(v) else (full if math.isfinite(full) else None)
    return d


L.inputs = inputs_pp


def extra_pp(k, fr):
    """the harness readings plus the class-masked Detail SNR (gated on the shipped td) and the cutoffs"""
    out = _orig_extra(k, fr)
    pp = fr.get('pp') or {}
    for nm in ('tdfT', 'tdmT', 'tdfF', 'tdmF'):
        v = _f(pp.get(nm))
        ship = out.get(nm[:3])  # tdf / tdm of the whole crop
        out[nm] = (
            v
            if (math.isfinite(v) and ship is not None and math.isfinite(ship))
            else (ship if ship is not None else math.nan)
        )
    for nm in ('cutW', 'cutT', 'cutF'):
        v = _f(pp.get(nm))
        out[nm] = math.log2(v) if math.isfinite(v) and v > 0 else math.nan
    return out


E.extra_of = extra_pp


def swap(names, old, new):
    out = list(names)
    for o, n in zip(old, new):
        out[out.index(o)] = n
        out[out.index('Lx_' + o)] = 'Lx_' + n
    return out


TD = ('tdf', 'tdm')
ARMS = {
    'm14n': (BASE, None),
    'BX0': (BASE, None, 'full'),
    'BXF': (BASE, None, 'foc'),
    'BXE': (BASE, None, 'edge'),
    'BXF+PP+F': (swap(BASE, TD, ('tdfF', 'tdmF')), 'xPP', 'foc'),
    'BXE+PP+F': (swap(BASE, TD, ('tdfF', 'tdmF')), 'xPP', 'edge'),
    'E': (BASE, 'xEe'),
    'PP': (BASE, 'xPP'),
    'T': (swap(BASE, TD, ('tdfT', 'tdmT')), None),
    'F': (swap(BASE, TD, ('tdfF', 'tdmF')), None),
    'E+T': (swap(BASE, TD, ('tdfT', 'tdmT')), 'xEe'),
    'PP+T': (swap(BASE, TD, ('tdfT', 'tdmT')), 'xPP'),
    'PP+F': (swap(BASE, TD, ('tdfF', 'tdmF')), 'xPP'),
    '+cutW': (BASE + ['cutW', 'Lx_cutW'], None),
    '+cutT': (BASE + ['cutT', 'Lx_cutT'], None),
    '+cutF': (BASE + ['cutF', 'Lx_cutF'], None),
    'PP+F+cutF': (swap(BASE, TD, ('tdfF', 'tdmF')) + ['cutF', 'Lx_cutF'], 'xPP'),
}

GROUPS = (
    ('all fit sets', lambda r: r['set'] in E.FIT_SETS),
    ('H', lambda r: r['set'] == 'H'),
    ('C', lambda r: r['set'] == 'C'),
    ('P', lambda r: r['set'] == 'P'),
    ('R', lambda r: r['set'] == 'R'),
    ('V (held out)', lambda r: r['set'] in ('V1', 'V2')),
    ('fit ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in E.FIT_SETS),
    ('fit ISO 1600-5000', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in E.FIT_SETS),
    ('fit ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in E.FIT_SETS),
    ('V ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in ('V1', 'V2')),
    ('V ISO 1600-5000', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in ('V1', 'V2')),
    ('V ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in ('V1', 'V2')),
)


def main():
    ap = argparse.ArgumentParser()
    for k in ('--scores', '--pp', '--picks-dir', '--live', '--frames-u', '--rate-set', '--out'):
        ap.add_argument(k, required=True)
    ap.add_argument('--ugeo')
    ap.add_argument('--arms', default=','.join(ARMS))
    a = ap.parse_args()
    a.prune = None
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    pp = json.load(open(a.pp))
    n_pp = 0
    for ck, e in D.cache.items():
        for fr, r in zip(e['frames'], pp.get(ck) or []):
            if r and 'error' not in r:
                fr['pp'] = r
                n_pp += 1
    say(f'pairs {len(D.recs)}; per set ' + str({s: sum(r["set"] == s for r in D.recs) for s in E.EVAL_SETS}))
    say(f'frames with class-masked readings: {n_pp}')
    rule = E.src_rule(1600, 'jpg')
    U, S = {}, {}
    arms = a.arms.split(',')
    for lab in arms:
        names, xkey, *bx = ARMS[lab]
        X_OVERRIDE['key'] = xkey
        X_OVERRIDE['box'] = bx[0] if bx else None
        arm = E.Arm(D, names, rule)
        U[lab], S[lab], fit, _W = arm.loso()
        w = fit[0]
        say(f'arm {lab}: fitted; all-rows stage A ' + ', '.join(f'{n} {v:+.2f}' for n, v in zip(names, w)))
    X_OVERRIDE['key'] = X_OVERRIDE['box'] = None
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}
    ref = 'm14n'
    say('\n### In-burst agreement %, held out (V: all-rows fit); burst bootstrap; paired against m14n')
    for chunk in (arms[: len(arms) // 2 + 1], [ref] + arms[len(arms) // 2 + 1 :]):
        E.table(D, {k: vv[k] for k in chunk}, ref, say, groups=GROUPS)
        say('')
    say('### Scene-level bootstrap, paired differences against m14n')
    sc = np.array([r['scene'] for r in D.recs])
    for lab, f in (
        ('fit sets', lambda r: r['set'] in E.FIT_SETS),
        ('V', lambda r: r['set'] in ('V1', 'V2')),
        ('H', lambda r: r['set'] == 'H'),
        ('C', lambda r: r['set'] == 'C'),
    ):
        m = np.array([f(r) for r in D.recs])
        for k in arms:
            if k != ref:
                say(f'- {lab}, {k} - m14n: {L.fmt(L.boot(sc[m], vv[k][m], vv[ref][m]), True)}')
    if D.ugeo:
        say('\n### Cross-stack agreement with u_geo (HUMAN-derived), score S, stack bootstrap')
        E.cross(D, {k: S[k] for k in arms}, say, ref)
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
