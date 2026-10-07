# THROWAWAY spike code (Frame Noise gates, 2026-10-07). Not runtime. numpy only.
"""Measured gates for steps 1 and 3 of the Frame Noise chain, against the ISO rule (ISO >= 800 / 1600).

Input $NOISE_OUT/gates_frames.pkl (gates_extract.py). Reference per frame: the median a of its pool (camera model, ISO,
bit depth, shutter mode), all frames of the pool, own frame included; pools of fewer than 3 frames have no reference
and are left out of the confusion tables. A frame is "biased high" when a / pool median > 1 + TOL. A rule keeps a frame
(step 1) or rejects it (the frame then takes a from its pool or the slope).
Prints: the criteria of biased-high frames against the rest, the confusion tables of the ISO rule and of the measured
rules, the threshold held out by burst halves, the same against the body slope, and the step-3 check (the slope from
the frames another ISO, leave one ISO out). Usage: gates_analyze.py"""

import csv
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', '..')))
SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
RN = os.path.join(SCRATCH, 'rawnoise')
OUT = os.environ.get('NOISE_OUT', os.path.join(RN, 'noise2'))
TOL = 0.10
SE_MAX, MIN_BINS = 0.05, 3  # the step-1 limits that stay


def load():
    d = [r for r in pickle.load(open(os.path.join(OUT, 'gates_frames.pkl'), 'rb')) if 'err' not in r]
    grp = {r['path']: r['group'] for r in csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv')))}
    for r in d:
        r['nbits'] = int(r['nbits'])
        r['pool'] = (r['model'], r['iso'], r['nbits'], r['shutter'])
        r['group'] = grp.get(r['path'], 'sample')
        den = r['a'] * r['m_w'] + r['b_g']
        r['rel_se'] = r['a_se'] * r['m_w'] / den if np.isfinite(den) and den > 0 else np.inf
        r['shot'] = r['a'] * r['m_w'] / r['b_g'] if r['b_g'] > 0 else np.nan  # shot / read variance at the window mean
        r['valid'] = bool(np.isfinite(r['a']) and r['a'] > 0 and r['n_bins'] >= MIN_BINS and r['rel_se'] <= SE_MAX)
    return d


def references(d):
    pools = {}
    for r in d:
        if np.isfinite(r['a']) and r['a'] > 0:
            pools.setdefault(r['pool'], []).append(r['a'])
    for r in d:
        v = pools.get(r['pool'], [])
        r['pool_n'] = len(v)
        r['ratio'] = r['a'] / float(np.median(v)) if len(v) >= 3 and np.isfinite(r['a']) else np.nan
    # the body slope k = median a / ISO of the valid frames at ISO >= 1600 of the same (model, bits): a second reference
    k = {}
    for r in d:
        if r['valid'] and r['iso'] >= 1600:
            k.setdefault((r['model'], r['nbits']), []).append(r['a'] / r['iso'])
    for r in d:
        kk = k.get((r['model'], r['nbits']))
        r['ratio_k'] = r['a'] / (float(np.median(kk)) * r['iso']) if kk and len(kk) >= 5 else np.nan
    return d


def conf(rows, rule, label, ref='ratio'):
    """one confusion line of a keep rule against 'biased high' (ref > 1 + TOL)"""
    rows = [r for r in rows if np.isfinite(r[ref])]
    keep = np.array([bool(rule(r)) for r in rows])
    hi = np.array([r[ref] > 1 + TOL for r in rows])
    print(
        f'{label:44s} n {len(rows):4d} | keep: biased {int((keep & hi).sum()):2d}, good {int((keep & ~hi).sum()):4d}'
        f' | reject: biased {int((~keep & hi).sum()):2d}, good {int((~keep & ~hi).sum()):3d}'
    )
    return keep, hi


def old1(r):
    return r['valid'] and r['iso'] >= 800


def new1(cm):
    return lambda r: r['valid'] and r['contam'] >= cm


def main():
    d = references(load())
    s854 = [r for r in d if r['tag'] == 's854']
    smp = [r for r in d if r['tag'] == 'sample']
    print(f'frames {len(d)}: 854 set {len(s854)}, samples {len(smp)}; models {sorted({r["model"] for r in d})}')
    print(
        f'pool reference present: 854 {sum(np.isfinite(r["ratio"]) for r in s854)}, samples {sum(np.isfinite(r["ratio"]) for r in smp)}'
    )
    hi = [r for r in d if r['ratio'] > 1 + TOL]
    ok = [r for r in d if abs(r['ratio'] - 1) < 0.05]
    print(
        f'\ncriteria, biased-high frames ({len(hi)}) against frames within 5 % of the pool ({len(ok)}): median [p5, p95]'
    )
    for k in ('contam', 'resid', 'rel_se', 'shot', 'n_bins'):
        f = lambda rows: np.percentile([r[k] for r in rows], [50, 5, 95]).round(3)
        print(f'  {k:7s} biased {f(hi)} | rest {f(ok)}')
    print('\nstep 1, pool reference (biased high = own a > 1.10 x the pool median)')
    for lab, rows in (('854 set', s854), ('854 + samples', d)):
        print(f'-- {lab}')
        conf(rows, old1, 'old: ISO >= 800, SE, bins')
        conf(rows, lambda r: r['valid'], 'no ISO rule: SE, bins only')
        for cm in (0.96, 0.965, 0.97, 0.975, 0.98):
            conf(rows, new1(cm), f'new: contam >= {cm}, SE, bins')
    print('\nstep 1, body-slope reference (own a > 1.10 x k ISO, k = median a / ISO of the ISO >= 1600 frames)')
    for lab, rows in (('854 + samples', d), ('ISO < 1600 only', [r for r in d if r['iso'] < 1600])):
        print(f'-- {lab}')
        conf(rows, old1, 'old: ISO >= 800, SE, bins', 'ratio_k')
        conf(rows, new1(0.97), 'new: contam >= 0.97, SE, bins', 'ratio_k')
    # threshold chosen on one half of the bursts, scored on the other
    print(
        '\nheld-out bursts: the contam threshold that keeps no more than 5 % of the good frames out, chosen on one half'
    )
    groups = sorted({r['group'] for r in s854})
    for half in (0, 1):
        tr = [r for r in s854 if groups.index(r['group']) % 2 == half and np.isfinite(r['ratio'])]
        te = [r for r in s854 if groups.index(r['group']) % 2 != half and np.isfinite(r['ratio'])]
        best = None
        for cm in np.arange(0.90, 1.0001, 0.005):
            keep = np.array([new1(cm)(r) for r in tr])
            hib = np.array([r['ratio'] > 1 + TOL for r in tr])
            if (~keep & ~hib).sum() <= 0.05 * (~hib).sum():
                best = cm  # the largest threshold that still passes the 5 % limit
        print(f'  train half {half}: threshold {best:.3f}')
        conf(te, new1(best), f'  test on the other half, contam >= {best:.3f}')
        conf(te, old1, '  test, old ISO rule')
    step3(d)


def step3(d):
    """leave one ISO out: the slope a / ISO from the step-1 frames of the other ISOs of the same (model, bits), times the
    ISO, against the median own a of the held-out ISO's step-1 frames. Slope frames: ISO >= 1600 (old), every step-1
    frame, and the step-1 frames with the shot noise at the window mean above SHOT_MIN times the read noise."""
    print('\nstep 3 check: slope from other ISOs, held-out ISO, step-1 frames of the new rule (contam >= 0.97)')
    rules = {
        'old: ISO >= 1600': lambda r: r['iso'] >= 1600,
        'all step-1 frames': lambda r: True,
        'shot >= 10': lambda r: r['shot'] >= 10,
        'shot >= 20': lambda r: r['shot'] >= 20,
        'rel_se <= 0.01': lambda r: r['rel_se'] <= 0.01,
    }
    s1 = [r for r in d if new1(0.97)(r)]
    for model in sorted({r['model'] for r in s1}):
        rows = [r for r in s1 if r['model'] == model]
        isos = sorted({r['iso'] for r in rows})
        print(f'-- {model}: {len(rows)} step-1 frames, {len(isos)} ISOs')
        for name, f in rules.items():
            err, ebins = [], {}
            for i in isos:
                test = [r['a'] for r in rows if r['iso'] == i]
                tr = [r['a'] / r['iso'] for r in rows if r['iso'] != i and f(r)]
                if len(tr) < 3 or not test:
                    continue
                e = float(np.median(tr)) * i / float(np.median(test)) - 1
                err.append(e)
                ebins.setdefault('<1600' if i < 1600 else '>=1600', []).append(e)
            if err:
                a = np.abs(err)
                bins = ' '.join(
                    f'{k}: n {len(v)} med|e| {np.median(np.abs(v)):.3f} max|e| {np.max(np.abs(v)):.3f}'
                    for k, v in sorted(ebins.items())
                )
                print(f'  {name:18s} ISOs {len(err):2d} median |err| {np.median(a):.3f} max {a.max():.3f} | {bins}')


if __name__ == '__main__':
    main()
