#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Noise switch: JPEG box vs RAW Box keyed on sn_ref instead of EXIF ISO.
"""Held-out test of the JPEG-box switch keyed on the Reference-Exposure Noise sn_ref (field/rawgate.py sn_ref_of) in place of
EXIF ISO, on the 5ar / 5at harness (2026-10-19-m14-eval.py: terms T8+td, 1/sqrt(pairs per burst) row weights, stage A and stage
B refit leaving one scene out; V1 / V2 scored with the all-rows fit, never fitted).

Switch rules (a burst takes its box inputs from one source; the JPEG box is read against J5's mu / sd as in merged14):
  iso<X     JPEG box when the burst's EXIF ISO < X (merged14 ships X = 1600)
  sn<T      JPEG box when the burst's median sn_ref < T (frames with a finite sn_ref; no finite sn_ref: the ISO rule at 1600)
  shrink    the RAW Box at every ISO
T_X, the noise cut equivalent to ISO X on the R5 Mark II, comes from 2026-10-20-ns-thresholds.py (--thr-json).

Box inputs (fa_p, fa_tile75, es_n50) of both sources are measured by one library call on the same region
(2026-10-20-et-score.py cache); es_n50 of the RAW arm is the RAW grey's, not track.measure's (KNOWLEDGE 5ar, measurement trap).

Labels: the owner's pair picks (HUMAN); stage-B targets HUMAN-derived (R pair-fit u); sweep u AGENT-derived geometry.
usage: ns-eval.py --scores scores.json --picks-dir DIR --live DIR --frames-u F --rate-set F --ugeo F --sweeps F --thr-json F --out F"""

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
NAMES = E.TERM_SETS['T8+td']


def burst_sn(e):
    """median sn_ref (8-bit units) over the frames of a cached burst that have one; NaN when none has"""
    v = [((fr.get('raw') or {}).get('sn_ref')) for fr in e['frames']]
    v = [float(x) for x in v if x is not None and math.isfinite(float(x))]
    return float(np.median(v)) if v else math.nan


def iso_rule(cut):
    return lambda ck, e: 'jpg' if (e['iso'] is not None and 0 <= e['iso'] < cut) else 'shrink'


def noise_rule(thr, fallback_cut=1600):
    def rule(ck, e):
        s = burst_sn(e)
        if not math.isfinite(s):
            return iso_rule(fallback_cut)(ck, e)
        return 'jpg' if s < thr else 'shrink'

    return rule


class BurstArm(E.Arm):
    """E.Arm with a source rule on the whole burst entry (ck, e) instead of its ISO alone"""

    def __init__(self, D, names, rule):
        self.D, self.names, self.brule = D, list(names), rule
        self.rule = None
        self.B = {}
        for ck, e in D.cache.items():
            src = rule(ck, e)
            self.B[ck] = L.Burst(D.frames(ck, 'shrink'), self.names, 'jpg' if src == 'jpg' else 'raw', E.extra_of)


def sweep_rho(D, arm, w, b, sweeps):
    """per card sweep: (ck, iso, Spearman of u_hat with the geometric u, AGENT-derived)"""
    sw = {f'S|{s["key"]}|{s["crop"]}': s for s in sweeps}
    out = {}
    for ck, e in D.cache.items():
        if not ck.startswith('S|') or ck not in sw:
            continue
        u = np.array([np.nan if x is None else x for x in sw[ck]['u_geo']], float)
        B = arm.B[ck]
        if B.n < 6:
            continue
        uh, _C = B.uhat(w, b)
        ug = u[B.idx]
        m = np.isfinite(ug)
        if m.sum() >= 6:
            out[ck] = (e['iso'], E.spearman(uh[m], ug[m]))
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ('--scores', '--picks-dir', '--live', '--frames-u', '--rate-set', '--sweeps', '--thr-json', '--out'):
        ap.add_argument(k, required=True)
    ap.add_argument('--ugeo')
    a = ap.parse_args()
    a.prune = None
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    thr = json.load(open(a.thr_json))['equiv']  # {"800": T, "1250": T, ...}
    say(f'pairs {len(D.recs)}; per set ' + str({s: sum(r["set"] == s for r in D.recs) for s in E.EVAL_SETS}))
    say('noise cuts (ISO-equivalent on the R5 Mark II): ' + ', '.join(f'{k}: {v:.4f}' for k, v in thr.items()))

    specs = {'shrink': lambda ck, e: 'shrink'}
    for x in (800, 1250, 1600, 2000, 3200):
        specs[f'iso<{x}'] = iso_rule(x)
        specs[f'sn<{x}eq'] = noise_rule(thr[str(x)])

    # which bursts change side (noise rule vs ISO rule at the same equivalent)
    for x in (800, 1250, 1600, 2000, 3200):
        flips = []
        for ck, e in D.cache.items():
            si, sn = specs[f'iso<{x}'](ck, e), specs[f'sn<{x}eq'](ck, e)
            if si != sn:
                flips.append(f'{ck.split("|")[0]}:{e["iso"]}:{burst_sn(e):.3f}:{si}->{sn}')
        say(f'- bursts that change side at {x}-eq: {len(flips)} ' + ('; '.join(flips) if flips else ''))

    U, FIT, ARM = {}, {}, {}
    for k, rule in specs.items():
        ARM[k] = BurstArm(D, NAMES, rule)
        U[k], _S, FIT[k], _W = ARM[k].loso()
        say(f'arm {k}: fitted')
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}

    groups = (
        ('all fit sets', lambda r: r['set'] in E.FIT_SETS),
        ('V (all)', lambda r: r['set'] in ('V1', 'V2')),
        ('fit ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in E.FIT_SETS),
        ('fit ISO 1600-3200', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] in E.FIT_SETS),
        ('fit ISO 3201-6399', lambda r: 3200 < r['iso'] < 6400 and r['set'] in E.FIT_SETS),
        ('fit ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in E.FIT_SETS),
        ('V ISO < 1600', lambda r: 0 <= r['iso'] < 1600 and r['set'] in ('V1', 'V2')),
        ('V ISO 1600-5000', lambda r: 1600 <= r['iso'] < 6400 and r['set'] in ('V1', 'V2')),
        ('V ISO >= 6400', lambda r: r['iso'] >= 6400 and r['set'] in ('V1', 'V2')),
        ('C', lambda r: r['set'] == 'C'),
        ('P', lambda r: r['set'] == 'P'),
        ('R', lambda r: r['set'] == 'R'),
        ('H', lambda r: r['set'] == 'H'),
    )
    ref = 'iso<1600'
    say(f'\n### In-burst agreement %, held out (V: all-rows fit); burst bootstrap; paired against {ref}')
    show = ['iso<1600', 'sn<1600eq', 'shrink', 'sn<800eq', 'sn<1250eq', 'sn<2000eq', 'sn<3200eq']
    E.table(D, {k: vv[k] for k in show}, ref, say, groups=groups)
    say('\n### ISO-cut sweep for reference (same harness)')
    E.table(D, {k: vv[k] for k in ['iso<1600', 'iso<800', 'iso<1250', 'iso<2000', 'iso<3200']}, ref, say, groups=groups)

    # scene-level bootstrap of the headline differences
    say('\n### Scene-level bootstrap, paired differences against iso<1600 (fit sets; V separately)')
    sc = np.array([r['scene'] for r in D.recs])
    for lab, f in (('fit sets', lambda r: r['set'] in E.FIT_SETS), ('V', lambda r: r['set'] in ('V1', 'V2'))):
        m = np.array([f(r) for r in D.recs])
        for k in show[1:]:
            say(f'- {lab}, {k} - iso<1600: {L.fmt(L.boot(sc[m], vv[k][m], vv[ref][m]), True)}')

    sweeps = json.load(open(a.sweeps))['sweeps']
    say('\n### Card sweeps: mean Spearman of u_hat with the geometric u (AGENT-derived), ISO <= 3200, all-rows fits')
    rho = {k: sweep_rho(D, ARM[k], FIT[k][0], FIT[k][1], sweeps) for k in specs}
    base = rho[ref]
    for k in specs:
        ks = [ck for ck in rho[k] if ck in base]
        if not ks:
            continue
        d = np.array([rho[k][ck][1] - base[ck][1] for ck in ks])
        say(f'- {k}: {np.mean([rho[k][ck][1] for ck in ks]):.3f} ({len(ks)} sweeps); minus iso<1600 {d.mean():+.4f}')
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
