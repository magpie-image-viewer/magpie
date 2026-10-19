#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Exposure Tone acceptance test (kill rules of the 2026-10-20 JPEG note).
"""Held-out test of the Exposure Tone RAW Box below ISO 1600 against the merged14 JPEG box and the shipped RAW Box, with the
merged14 harness (2026-10-19-m14-eval.py: term set T8+td, 1/sqrt(pairs per burst) row weights, stage A pairwise ridge
logistic and stage B least squares refit leaving one scene out; V1 / V2 scored with the all-rows fit, never fitted).

Arms (cache of 2026-10-20-et-score.py; all three box inputs measured the same way on the same region):
  shrink    RAW Box with the Scoring Tone at every ISO (merged14 without its JPEG rule)
  jpeg      merged14: the embedded JPEG box below ISO 1600, read against J5's mu / sd
  etone     the Exposure Tone RAW Box below ISO 1600, read against J5's mu / sd (as the JPEG box)
  etone_raw the same readings against MAIN's mu / sd (sensitivity of the z-map)
  etone_all the Exposure Tone at every ISO, J5's mu / sd (the ISO >= 1600 question, cheap)

Kill rules (note 2026-10-20-jpeg-vs-raw-low-iso.md, section 6), fit sets below ISO 1600 unless stated:
  1 etone - jpeg: 95 % CI entirely below 0, or point < -1.5
  2 etone - shrink: point < +1.5
  3 V below ISO 1600: etone worse than jpeg by more than 3 points
  4 sweeps below ISO 1600: mean Spearman (u_hat vs geometric u, AGENT-derived target) more than 0.01 under shrink

Labels: the owner's pair picks (HUMAN); stage-B targets HUMAN-derived (R pair-fit u); sweep u AGENT-derived geometry.
usage: et-eval.py --scores scores.json --picks-dir DIR --live DIR --frames-u F --rate-set F --ugeo F --sweeps F --out F"""

import argparse
import copy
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
CUT = 1600


def with_box(D, slot, take):
    """a copy of Data D whose frames carry the `take` readings ('etone') in the box slot `slot` ('jpg' or 'raw')"""
    D2 = copy.copy(D)
    D2.cache = copy.deepcopy(D.cache)
    for e in D2.cache.values():
        for fr in e['frames']:
            v = fr.get(take)
            if slot == 'jpg':
                fr['jpg'] = v
            elif fr.get('raw') is not None:
                for k in ('fa_p', 'fa_tile75', 'es_n50'):
                    fr['raw'][k] = None if v is None else v[k]
    return D2


def sweep_rows(D, arms_w, sweeps):
    """per sweep (ISO, Spearman of u_hat with u_geo per arm); arms_w: name -> (Data, src rule, w, b)"""
    sw = {f'S|{s["key"]}|{s["crop"]}': s for s in sweeps}
    rows = []
    for ck, e in D.cache.items():
        if not ck.startswith('S|') or ck not in sw:
            continue
        u = np.array([np.nan if x is None else x for x in sw[ck]['u_geo']], float)
        rec = dict(ck=ck, iso=e['iso'])
        for name, (Dx, rule, w, b) in arms_w.items():
            src = rule(e['iso'])
            B = L.Burst(Dx.cache[ck]['frames'], NAMES, 'jpg' if src == 'jpg' else 'raw', E.extra_of)
            if B.n < 6:
                continue
            uh, _C = B.uhat(w, b)
            ug = u[B.idx]
            m = np.isfinite(ug)
            if m.sum() >= 6:
                rec[name] = E.spearman(uh[m], ug[m])
        rows.append(rec)
    return rows


def mean_ci(x, seed=3):
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    bs = [x[rng.integers(0, len(x), len(x))].mean() for _ in range(2000)]
    return float(x.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)), len(x)


def level_shares(D, arm_specs, sel):
    """sharp / likely / soft / very soft counts per arm over the scored frames of the bursts sel(ck, iso) picks"""
    out = {}
    for name, (Dx, rule, w, b) in arm_specs.items():
        cnt = np.zeros(4)
        for ck, e in Dx.cache.items():
            if not sel(ck, e['iso']):
                continue
            src = rule(e['iso'])
            B = L.Burst(e['frames'], NAMES, 'jpg' if src == 'jpg' else 'raw', E.extra_of)
            if not B.n:
                continue
            _uh, _ua, _e, _S, lv, _c = B.levels(w, b)
            for x in lv:
                cnt[int(x)] += 1
        out[name] = cnt
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--picks-dir', required=True)
    ap.add_argument('--live', required=True)
    ap.add_argument('--frames-u', required=True)
    ap.add_argument('--rate-set', required=True)
    ap.add_argument('--ugeo')
    ap.add_argument('--sweeps', required=True)
    ap.add_argument('--park', action='append', default=[], help='NAME=frames.csv: AF-box tables (af_field)')
    ap.add_argument('--afbox', default=None, help='et-afbox.py output: Exposure Tone readings of their AF boxes')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    a.prune = None
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    De = with_box(D, 'jpg', 'etone')
    Dr = with_box(D, 'raw', 'etone')
    say(f'pairs {len(D.recs)}; per set ' + str({s: sum(r["set"] == s for r in D.recs) for s in E.EVAL_SETS}))
    lo = E.src_rule(CUT, 'jpg')
    allj = E.src_rule(10**9, 'jpg')
    shr = lambda iso: 'shrink'  # noqa: E731
    specs = {
        'shrink': (D, shr),
        'jpeg': (D, lo),
        'etone': (De, lo),
        'etone_raw': (Dr, shr),
        'etone_all': (De, allj),
    }
    U, S, FIT = {}, {}, {}
    for k, (Dx, rule) in specs.items():
        U[k], S[k], FIT[k], _ = E.Arm(Dx, NAMES, rule).loso()
        say(f'arm {k}: fitted')
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}
    groups = E.GROUPS + (
        ('ISO < 1600, fit sets + V', lambda r: 0 <= r['iso'] < 1600),
        ('ISO 1600-3200, fit sets', lambda r: 1600 <= r['iso'] <= 3200 and r['set'] in E.FIT_SETS),
    )
    for ref in ('shrink', 'jpeg'):
        say(f'\n### In-burst agreement %, held out (V: all-rows fit); paired against {ref}')
        E.table(D, vv, ref, say, groups=groups)
    say('\n### Cross-stack (u_geo, HUMAN-derived)')
    E.cross(D, S, say, 'jpeg')

    # sweeps: all-rows fits per arm
    sweeps = json.load(open(a.sweeps))['sweeps']
    arms_w = {k: (specs[k][0], specs[k][1], FIT[k][0], FIT[k][1]) for k in specs}
    rows = sweep_rows(D, arms_w, sweeps)
    say('\n### Sweeps: Spearman of u_hat with the geometric u (AGENT-derived), mean over sweeps, sweep bootstrap')
    for band, f in (('ISO < 1600', lambda r: r['iso'] < 1600), ('ISO 1600-3200', lambda r: 1600 <= r['iso'] <= 3200)):
        for k in specs:
            ok = [r for r in rows if f(r) and k in r and 'shrink' in r]
            if not ok:
                continue
            m = mean_ci([r[k] for r in ok])
            d = mean_ci([r[k] - r['shrink'] for r in ok])
            say(
                f'- {band}, {k}: {m[0]:+.3f} [{m[1]:+.3f}, {m[2]:+.3f}] ({m[3]}); minus shrink {d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]'
            )

    # kill rules
    units = np.array([r['ck'] for r in D.recs])
    lo_fit = np.array([0 <= r['iso'] < CUT and r['set'] in E.FIT_SETS for r in D.recs])
    lo_v = np.array([0 <= r['iso'] < CUT and r['set'] in ('V1', 'V2') for r in D.recs])
    r1 = L.boot(units[lo_fit], vv['etone'][lo_fit], vv['jpeg'][lo_fit])
    r2 = L.boot(units[lo_fit], vv['etone'][lo_fit], vv['shrink'][lo_fit])
    r3 = L.boot(units[lo_v], vv['etone'][lo_v], vv['jpeg'][lo_v])
    sw_lo = [r for r in rows if r['iso'] < CUT and 'etone' in r and 'shrink' in r]
    r4 = mean_ci([r['etone'] - r['shrink'] for r in sw_lo]) if sw_lo else None
    say('\n### Kill rules')
    say(
        f'1 etone - jpeg, fit sets < 1600: {L.fmt(r1, True)} -> '
        + ('FAIL' if r1 and (r1[2] < 0 or r1[0] < -0.015) else 'pass')
    )
    say(f'2 etone - shrink, fit sets < 1600: {L.fmt(r2, True)} -> ' + ('FAIL' if r2 and r2[0] < 0.015 else 'pass'))
    say(f'3 etone - jpeg, V < 1600: {L.fmt(r3, True)} -> ' + ('FAIL' if r3 and r3[0] < -0.03 else 'pass'))
    if r4:
        say(
            f'4 sweeps < 1600, etone - shrink Spearman: {r4[0]:+.3f} [{r4[1]:+.3f}, {r4[2]:+.3f}] ({r4[3]}) -> '
            + ('FAIL' if r4[0] < -0.01 else 'pass')
        )

    # constants of the etone arm (all rows of H, C, P, R) and level shares
    w, b, srows = FIT['etone']
    bk = np.array([r[0] for r in srows])
    X, u = np.array([r[1] for r in srows]), np.array([r[2] for r in srows])
    uh = np.zeros(len(u))
    for g in np.unique(bk):
        tr = bk != g
        uh[~tr] = X[~tr] @ np.linalg.lstsq(X[tr], u[tr], rcond=None)[0]
    s_lobo = float(np.sqrt(np.mean((uh - u) ** 2)))
    K = math.pi / (math.sqrt(3) * s_lobo)
    say('\n### Constants of the etone arm (all rows of H, C, P, R)')
    say('STAGE_A = (' + ', '.join(repr(float(x)) for x in w) + ')  # ' + ', '.join(NAMES))
    say('STAGE_B (b0, b_Ln, b_C, b_zt, b_zx) = (' + ', '.join(repr(float(x)) for x in b) + ')')
    say(
        f'stage-B rows {len(srows)} in {len(set(bk))} R bursts; LOBO sd {s_lobo!r}; K_SLOPE {K!r}; Spearman {E.spearman(uh, u):.3f}'
    )
    for k in ('jpeg', 'shrink'):
        w2, b2, _r = FIT[k]
        say(f'(refit {k} for reference) STAGE_B = ' + ', '.join(f'{float(x):+.4f}' for x in b2))
    json.dump(
        dict(names=list(NAMES), w=[float(x) for x in w], b=[float(x) for x in b], s_lobo=s_lobo, K=K),
        open(a.out + '.const.json', 'w'),
        indent=1,
    )
    ship = (D, lo, L.SHIP_W, L.SHIP_B)  # merged14 as shipped (JPEG box below 1600, shipped weights)
    say('\n### Level shares (sharp / likely / soft / very soft %), frames on the judged crops, no labels')
    for lab, sel in (
        ('park frames (R) < 1600', lambda ck, iso: ck.startswith('R|') and iso is not None and iso < CUT),
        ('validation (V) < 1600', lambda ck, iso: ck.startswith('V') and iso is not None and iso < CUT),
        ('card C < 1600', lambda ck, iso: ck.startswith('C|') and iso is not None and iso < CUT),
        ('all fit + V, >= 1600', lambda ck, iso: not ck.startswith('S|') and iso is not None and iso >= CUT),
    ):
        sh = level_shares(
            D,
            {'merged14 (shipped)': ship, 'merged15 etone (refit)': (De, lo, w, b)},
            sel,
        )
        for k, c in sh.items():
            say(f'- {lab}, {k}: n {int(c.sum())}: ' + ' / '.join(f'{100 * x / max(c.sum(), 1):.1f}' for x in c))
    if a.park and a.afbox:
        afb = json.load(open(a.afbox))
        say(
            '\n### Level shares on the camera AF boxes (af_field tables), sharp / likely / soft / very soft %, no labels'
        )
        for spec in a.park:
            name, path = spec.split('=', 1)
            bursts = E.park_bursts(path)
            E.park_add_jpg(bursts)
            cnt = {k: np.zeros(4) for k in ('merged14', 'merged15')}
            miss = 0
            for rws, frames in bursts:
                if float(rws[0]['iso']) >= CUT:
                    continue
                fe = []
                for r_, f_ in zip(rws, frames):
                    g = dict(f_)
                    v = afb.get(f'{r_["dir"]}/{r_["file"]}') or {}
                    g['jpg'] = v.get('etone')
                    miss += g['jpg'] is None
                    fe.append(g)
                for lab, fr_, ww, bb in (('merged14', frames, L.SHIP_W, L.SHIP_B), ('merged15', fe, w, b)):
                    B_ = L.Burst(fr_, NAMES if lab == 'merged15' else L.SHIP_NAMES, 'jpg', E.extra_of)
                    if not B_.n:
                        continue
                    _uh, _ua, _e, _S, lv, _c = B_.levels(ww, bb)
                    for x in lv:
                        cnt[lab][int(x)] += 1
            for lab, c in cnt.items():
                say(
                    f'- {name} AF boxes < 1600, {lab}: n {int(c.sum())}: '
                    + ' / '.join(f'{100 * x / max(c.sum(), 1):.1f}' for x in c)
                )
            say(f'  ({miss} frames without an Exposure Tone reading: their box inputs stand at the burst median)')
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
