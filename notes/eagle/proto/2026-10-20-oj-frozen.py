#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Own-encode study, pass 3 on local data only: frozen merged14 per arm.
"""The fit sets H, C, P, R were not readable for this run (their raws sit on external drives that were closed to agents during
the run), so the held-out refit of 2026-10-20-oj-eval.py cannot run. This pass scores what is local with the FROZEN merged14
model (shipped STAGE_A / STAGE_B, merged.PHI terms): every arm replaces the three box inputs below ISO 1600 and is read against
J5's mu / sd, as merged14 reads the JPEG box; ISO 1600 and above read the shipped shrink.

  V      the owner's validation pairs (V1 + V2, never fitted), below ISO 1600: in-burst agreement, paired against the camera
         JPEG box ('jpeg') and the shipped RAW Box ('shrink'), burst bootstrap
  sweeps the card's low-ISO through-focus sweeps that were scored before the drives closed: Spearman of u_hat with the
         geometric u (AGENT-derived target), paired against shrink and jpeg
  single readings on V below 1600: univariate in-burst agreement of fa_p and fa_tile75 (higher = sharper)

Kill rules of 5ar that this data can evaluate: 3 (V vs jpeg, here frozen, not refit) and 4 (sweeps, partial). Rules 1 and 2
need the fit sets below ISO 1600 and are NOT evaluated.
Labels: owner's pair picks (HUMAN); sweep u AGENT-derived geometry.
usage: oj-frozen.py --scores scores.json --arms arms.json --picks-dir DIR --live DIR --frames-u F --rate-set F --sweeps F
       --out F"""

import argparse
import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


OE = _load('ojeval', os.path.join(HERE, '2026-10-20-oj-eval.py'))
EE, E, L = OE.EE, OE.E, OE.L
CUT = 1600


def univariate(D, recs, key, slot_of):
    """in-burst agreement of one reading (higher = sharper) per pair; nan where missing or tied"""
    v = np.full(len(recs), np.nan)
    for i, r in enumerate(recs):
        fr = D.cache[r['ck']]['frames']
        a, b = slot_of(fr[r['a']]), slot_of(fr[r['b']])
        if not a or not b or a.get(key) is None or b.get(key) is None or a[key] == b[key]:
            continue
        v[i] = float((a[key] > b[key]) == bool(r['y']))
    return v


def main():
    ap = argparse.ArgumentParser()
    for k in ('scores', 'arms', 'picks-dir', 'live', 'frames-u', 'rate-set', 'sweeps', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    a.prune, a.ugeo = None, None
    lines = []

    def say(*x):
        t = ' '.join(str(y) for y in x)
        print(t, flush=True)
        lines.append(t)

    D = E.Data(a)
    arms = json.load(open(a.arms))
    names = sorted({n for v in arms.values() for s in v.values() for n in s if n not in ('chk', 'err')})
    say(f'pairs {len(D.recs)}; per set ' + str({s: sum(r["set"] == s for r in D.recs) for s in E.EVAL_SETS}))
    lo = E.src_rule(CUT, 'jpg')
    specs = {'shrink': (D, lambda iso: 'shrink'), 'jpeg': (D, lo)}
    for n in names:
        specs[n] = (OE.arm_data(D, arms, n), lo)
    W, B = L.SHIP_W, L.SHIP_B
    NAMES = L.SHIP_NAMES
    U = {k: E.Arm(Dx, NAMES, rule).uhat_all(W, B) for k, (Dx, rule) in specs.items()}
    vv = {k: E.verdicts(D.recs, u) for k, u in U.items()}
    units = np.array([r['ck'] for r in D.recs])
    v_lo = np.array([0 <= r['iso'] < CUT and r['set'] in ('V1', 'V2') for r in D.recs])
    sweeps = json.load(open(a.sweeps))['sweeps']
    rows = EE.sweep_rows(D, {k: (specs[k][0], specs[k][1], W, B) for k in specs}, sweeps)
    sw_lo = [r for r in rows if r['iso'] < CUT]
    say(f'V pairs below ISO 1600: {int(v_lo.sum())} in {len(set(units[v_lo]))} bursts; low-ISO sweeps: {len(sw_lo)}')
    recs_v = [r for r, m in zip(D.recs, v_lo) if m]
    uv = {}
    for k, (Dx, _r) in specs.items():
        slot = (lambda f: f.get('raw')) if k == 'shrink' else (lambda f: f.get('jpg'))
        uv[k] = {q: univariate(Dx, recs_v, q, slot) for q in ('fa_p', 'fa_tile75')}
    res = {}
    say(
        '\n| arm | V < 1600 | V minus JPEG (rule 3) | V minus shrink | sweeps < 1600 | sweeps minus shrink (rule 4) | '
        'sweeps minus JPEG | V fa_p alone | V tile75 alone |'
    )
    say('|' + '---|' * 9)
    uv_units = np.array([r['ck'] for r in recs_v])
    for k in specs:
        rv = L.boot(units[v_lo], vv[k][v_lo])
        r3 = L.boot(units[v_lo], vv[k][v_lo], vv['jpeg'][v_lo])
        rs = L.boot(units[v_lo], vv[k][v_lo], vv['shrink'][v_lo])
        s = [r[k] for r in sw_lo if k in r]
        d4 = [r[k] - r['shrink'] for r in sw_lo if k in r and 'shrink' in r]
        dj = [r[k] - r['jpeg'] for r in sw_lo if k in r and 'jpeg' in r]
        m, m4, mj = (EE.mean_ci(x) if x else None for x in (s, d4, dj))
        ua = L.boot(uv_units, uv[k]['fa_p'])
        ut = L.boot(uv_units, uv[k]['fa_tile75'])
        f3 = lambda c: '-' if c is None else f'{c[0]:+.3f} [{c[1]:+.3f}, {c[2]:+.3f}] ({c[3]})'  # noqa: E731
        res[k] = dict(v=rv, r3=r3, rs=rs, sw=m, r4=m4, swj=mj, fa_p=ua, tile75=ut)
        say(
            f'| {k} | {L.fmt(rv)} | {L.fmt(r3, True)} | {L.fmt(rs, True)} | {f3(m)} | {f3(m4)} | {f3(mj)} | '
            f'{L.fmt(ua)} | {L.fmt(ut)} |'
        )
    json.dump(res, open(a.out + '.json', 'w'), indent=1)
    with open(a.out, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
