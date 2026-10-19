#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study, pass 3: held-out pair agreement of every arm.
"""The 5ar harness (2026-10-20-et-eval.py, on 2026-10-19-m14-eval.py: term set T8+td, 1/sqrt(pairs per burst) row weights,
stage A and stage B refit leaving one scene out; V1 / V2 scored with the all-rows fit, never fitted) run for every arm of
2026-10-20-oj-arms.py. An arm replaces the three box inputs (fa_p, fa_tile75, es_n50) below EXIF ISO 1600 and is read against
J5's mu / sd, exactly as merged14 reads the JPEG box (and as the Exposure Tone arm of 5ar); ISO 1600 and above read the
shipped shrink in every arm.

References: 'shrink' (the shipped RAW Box at every ISO, MAIN z-map) and 'jpeg' (merged14: the camera JPEG box below 1600).

Kill rules of 5ar (2026-10-20-jpeg-vs-raw-low-iso.md section 6), fit sets below ISO 1600 unless stated:
  1 arm - jpeg: 95 % CI entirely below 0, or point < -1.5
  2 arm - shrink: point < +1.5
  3 V below ISO 1600: arm worse than jpeg by more than 3 points
  4 sweeps below ISO 1600: mean Spearman (u_hat vs geometric u, AGENT-derived target) more than 0.01 under shrink

Labels: the owner's pair picks (HUMAN); stage-B targets HUMAN-derived (R pair-fit u); sweep u AGENT-derived geometry.
usage: oj-eval.py --scores scores.json --arms arms.json --picks-dir DIR --live DIR --frames-u F --rate-set F --ugeo F
       --sweeps F --out F [--only ARM,ARM]"""

import argparse
import copy
import importlib.util
import json
import os
import sys
import time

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


EE = _load('eteval', os.path.join(HERE, '2026-10-20-et-eval.py'))
E, L = EE.E, EE.L
NAMES = EE.NAMES
CUT = 1600


def arm_data(D, arms, name):
    """a copy of D whose frames carry arm `name`'s readings in the JPEG slot (None where the arm has none)"""
    D2 = copy.copy(D)
    D2.cache = copy.deepcopy(D.cache)
    for ck, e in D2.cache.items():
        A = arms.get(ck, {})
        for k, fr in enumerate(e['frames']):
            if not fr:
                continue
            v = (A.get(str(k)) or {}).get(name)
            fr['jpg'] = None if v is None else dict(fa_p=v[0], fa_tile75=v[1], es_n50=v[2])
    return D2


def main():
    ap = argparse.ArgumentParser()
    for k in ('scores', 'arms', 'picks-dir', 'live', 'frames-u', 'rate-set', 'ugeo', 'sweeps', 'out'):
        ap.add_argument('--' + k, required=k != 'ugeo')
    ap.add_argument('--only', default=None)
    a = ap.parse_args()
    a.prune = None
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    arms = json.load(open(a.arms))
    names = sorted({n for v in arms.values() for s in v.values() for n in s if n not in ('chk', 'err')})
    if a.only:
        names = [n for n in names if n in a.only.split(',')]
    say(f'pairs {len(D.recs)}; per set ' + str({s: sum(r["set"] == s for r in D.recs) for s in E.EVAL_SETS}))
    lo = E.src_rule(CUT, 'jpg')
    shr = lambda iso: 'shrink'  # noqa: E731
    specs = {'shrink': (D, shr), 'jpeg': (D, lo)}
    for n in names:
        specs[n] = (arm_data(D, arms, n), lo)
    U, FIT = {}, {}
    for k, (Dx, rule) in specs.items():
        t0 = time.perf_counter()
        U[k], _S, FIT[k], _ = E.Arm(Dx, NAMES, rule).loso()
        say(f'arm {k}: fitted ({time.perf_counter() - t0:.0f} s)')
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}
    units = np.array([r['ck'] for r in D.recs])
    sel = dict(
        fit_lo=np.array([0 <= r['iso'] < CUT and r['set'] in E.FIT_SETS for r in D.recs]),
        v_lo=np.array([0 <= r['iso'] < CUT and r['set'] in ('V1', 'V2') for r in D.recs]),
        fit_all=np.array([r['set'] in E.FIT_SETS for r in D.recs]),
        fit_hi=np.array([r['iso'] >= CUT and r['set'] in E.FIT_SETS for r in D.recs]),
        field_lo=np.array([0 <= r['iso'] < CUT and r['set'] in ('R', 'V1', 'V2') for r in D.recs]),
    )
    sweeps = json.load(open(a.sweeps))['sweeps']
    arms_w = {k: (specs[k][0], specs[k][1], FIT[k][0], FIT[k][1]) for k in specs}
    rows = EE.sweep_rows(D, arms_w, sweeps)
    sw_lo = [r for r in rows if r['iso'] < CUT]

    res = {}
    say('\n### Held-out agreement below ISO 1600 (burst bootstrap, paired on the pairs both order); kill rules of 5ar')
    say(
        '| arm | fit < 1600 | minus shrink | minus JPEG | V < 1600 | V minus JPEG | field R+V < 1600 minus JPEG | '
        'all fit sets | fit >= 1600 minus shrink | sweeps < 1600 minus shrink | rules |'
    )
    say('|' + '---|' * 11)
    for k in specs:
        f = lambda m, ref=None: L.boot(units[m], vv[k][m], None if ref is None else vv[ref][m])  # noqa: E731
        r_fit = f(sel['fit_lo'])
        r1 = f(sel['fit_lo'], 'jpeg')
        r2 = f(sel['fit_lo'], 'shrink')
        rv = f(sel['v_lo'])
        r3 = f(sel['v_lo'], 'jpeg')
        rfl = f(sel['field_lo'], 'jpeg')
        rall = f(sel['fit_all'])
        rhi = f(sel['fit_hi'], 'shrink')
        sw = [r[k] - r['shrink'] for r in sw_lo if k in r and 'shrink' in r]
        r4 = EE.mean_ci(sw) if sw else None
        fails = []
        if r1 and (r1[2] < 0 or r1[0] < -0.015):
            fails.append('1')
        if r2 and r2[0] < 0.015:
            fails.append('2')
        if r3 and r3[0] < -0.03:
            fails.append('3')
        if r4 and r4[0] < -0.01:
            fails.append('4')
        verdict = 'pass' if not fails else 'fail ' + ','.join(fails)
        if k in ('shrink', 'jpeg'):
            verdict = 'reference'
        res[k] = dict(fit=r_fit, r1=r1, r2=r2, v=rv, r3=r3, field=rfl, all=rall, hi=rhi, r4=r4, verdict=verdict)
        s4 = '-' if r4 is None else f'{r4[0]:+.3f} [{r4[1]:+.3f}, {r4[2]:+.3f}] ({r4[3]})'
        say(
            f'| {k} | {L.fmt(r_fit)} | {L.fmt(r2, True)} | {L.fmt(r1, True)} | {L.fmt(rv)} | {L.fmt(r3, True)} | '
            f'{L.fmt(rfl, True)} | {L.fmt(rall)} | {L.fmt(rhi, True)} | {s4} | {verdict} |'
        )
    json.dump(res, open(a.out + '.json', 'w'), indent=1)
    with open(a.out, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
