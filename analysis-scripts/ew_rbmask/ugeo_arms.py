# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-ew-rbmask). Not imported by the runtime.

The arms of arms.py on the clean old u_geo stacks (analysis-scripts/stackfalloff: ugeo.json geometric labels, excluded_stacks.json
the 17 double-peak stacks dropped). The stacks are bursts of the pair sets H and C on their judged crops, so the readings come from
the raw_<SET>.json of run_arms.py (same crop, same pass, this commit), not from an older score file. Reading of an arm: the RAW
Edge Width sigma s (sensor px; sign: smaller is sharper, analysis unit log2), None where the arm has no reading (gate failure,
no core). Arms: ship (no gate), A (gate, shipped), B (gate, variant x), C (gate, variant x5).
Per arm: peak error (|best frame - x0| in steps, median over stacks; share within 1 step), per-side Spearman with -D (median),
sharp-vs-soft AUC (frames D <= 1 px against frames D >= 4 px, pooled; AUC over frames with a reading, and with a missing reading
counted below every reading), in-focus loss (frames D <= 1 px that had a shipped reading and have none), paired differences to A
with a stack-level bootstrap 95 % CI (400 draws, seed 0), via stackfalloff/falloff.py per_stack / stat_set.
usage: python ugeo_arms.py --geo ugeo.json --raw DIR --out FILE [--excluded FILE]"""

import argparse
import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
_spec = importlib.util.spec_from_file_location(
    'falloff', os.path.join(os.path.dirname(HERE), 'stackfalloff', 'falloff.py')
)
falloff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(falloff)

sys.path.insert(0, HERE)
import arms as ARMS  # noqa: E402

DRAWS = 400
ARMLIST = ('ship', 'A', 'B', 'C')


def reading_s(e, k, arm):
    """s (sensor px) of frame k of burst e under arm, or None"""
    ft, v = e['feats'][k], e['var'][k]
    if ft is None:
        return None
    if arm == 'ship':
        s = ft.get('ew_s')
        return s if s is not None and math.isfinite(s) else None
    if not ARMS.gate_ok(ft):
        return None
    if arm == 'A':
        s = ft.get('ew_s')
        return s if s is not None and math.isfinite(s) else None
    r = None if v is None else v['x' if arm == 'B' else 'x5']
    return None if r is None else r['s']


def build_stacks(geo, raw, excluded):
    """the stacks of the clean set: list of dict(gk, x0, ids, frames: [dict(name, i, D, side, s: {arm: s or None})])"""
    stacks = []
    for si, gk in enumerate(sorted(geo)):
        if gk in excluded:
            continue
        e = raw.get(gk)
        if e is None:
            raise SystemExit(f'stack {gk}: not in the raw scores (a missing input is an error)')
        g = geo[gk]
        fr = []
        for k, nm in enumerate(e['names']):
            i = g['idx'].get(nm)
            if i is None:
                continue
            A = g['A_L'] if i < g['x0'] else g['A_R']
            fr.append(dict(name=nm, i=i, D=A * abs(i - g['x0']), side=-1 if i < g['x0'] else 1,
                           s={a: reading_s(e, k, a) for a in ARMLIST}))  # fmt: skip
        fr.sort(key=lambda f: f['i'])
        stacks.append(dict(gk=gk, si=si, x0=g['x0'], frames=fr, iso=e['iso']))
    return stacks


def view(st, arm):
    """the stack as falloff.per_stack reads it, for one arm"""
    fr = []
    for f in st['frames']:
        s = f['s'][arm]
        sig = -math.log2(s) if s is not None and s > 0 else math.nan
        fr.append(
            dict(
                name=f['name'],
                i=f['i'],
                D=f['D'],
                side=f['side'],
                sig={'e': sig},
                raw={'e': s if s is not None else math.nan},
            )
        )
    return dict(x0=st['x0'], frames=fr)


def auc_arm(stacks, arm, missing_low):
    """P(sharp reading > soft reading) over frames D <= 1 (pos) and D >= 4 (neg) pooled; missing: dropped or counted below all"""
    pos, neg = [], []
    for st in stacks:
        for f in st['frames']:
            if f['D'] <= 1.0:
                tgt = pos
            elif f['D'] >= 4.0:
                tgt = neg
            else:
                continue
            s = f['s'][arm]
            if s is None:
                if missing_low:
                    tgt.append(-1e9)
            else:
                tgt.append(-math.log2(s))
    return falloff.auc(pos, neg), len(pos), len(neg)


def stats_of(stacks, arm):
    ps = [falloff.per_stack(view(st, arm), 'e') for st in stacks]
    s = falloff.stat_set(ps)
    s['auc'], s['n_pos'], s['n_neg'] = auc_arm(stacks, arm, False)
    s['auc_miss'] = auc_arm(stacks, arm, True)[0]
    sharp = [f for st in stacks for f in st['frames'] if f['D'] <= 1.0]
    s['sharp_n'] = len(sharp)
    s['sharp_noread'] = sum(1 for f in sharp if f['s'][arm] is None)
    s['sharp_lost_vs_ship'] = sum(1 for f in sharp if f['s'][arm] is None and f['s']['ship'] is not None)
    s['sharp_ship_read'] = sum(1 for f in sharp if f['s']['ship'] is not None)
    return s


KEYS = ('peak_med', 'within1', 'rho_med', 'rho_gt08', 'auc', 'auc_miss')


def run(stacks, label, rng, md):
    n = len(stacks)
    pt = {a: stats_of(stacks, a) for a in ARMLIST}
    draws = []
    for _ in range(DRAWS):
        ix = rng.integers(0, n, n)
        sub = [stacks[i] for i in ix]
        draws.append({a: stats_of(sub, a) for a in ARMLIST})
    md += [f'### {label}: {n} stacks, {sum(len(st["frames"]) for st in stacks)} frames', '',
           '| arm | stacks with a peak | peak error med (steps) [CI] | within 1 step [CI] | rho med [CI] | rho > 0.8 [CI] | AUC sharp v soft (readers only) [CI] | AUC (missing lowest) [CI] |',
           '|---|---|---|---|---|---|---|---|']  # fmt: skip
    for a in ARMLIST:
        row = [a, str(pt[a]['n'])]
        for k in KEYS:
            v = np.array([d[a][k] for d in draws], float)
            lo, hi = np.nanpercentile(v, [2.5, 97.5])
            row.append(f'{pt[a][k]:.3f} [{lo:.3f}, {hi:.3f}]')
        md.append('| ' + ' | '.join(row) + ' |')
    md += [
        '',
        'Paired differences to A (arm minus A, stack bootstrap):',
        '',
        '| arm | ' + ' | '.join(KEYS) + ' |',
        '|---|' + '---|' * len(KEYS),
    ]
    for a in ('ship', 'B', 'C'):
        row = [a]
        for k in KEYS:
            v = np.array([d[a][k] - d['A'][k] for d in draws], float)
            lo, hi = np.nanpercentile(v, [2.5, 97.5])
            row.append(f'{pt[a][k] - pt["A"][k]:+.3f} [{lo:+.3f}, {hi:+.3f}]')
        md.append('| ' + ' | '.join(row) + ' |')
    md += [
        '',
        '| arm | sharp frames (D <= 1 px) | with a shipped reading | no reading under the arm | lost vs shipped | lost share of the shipped readers |',
        '|---|---|---|---|---|---|',
    ]
    for a in ARMLIST:
        p = pt[a]
        md.append(f'| {a} | {p["sharp_n"]} | {p["sharp_ship_read"]} | {p["sharp_noread"]} | {p["sharp_lost_vs_ship"]} | '
                  f'{100 * p["sharp_lost_vs_ship"] / max(p["sharp_ship_read"], 1):.1f}% ({100 * p["sharp_noread"] / p["sharp_n"]:.1f}% of all sharp frames without a reading) |')  # fmt: skip
    md.append('')
    return pt


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--geo', required=True)
    ap.add_argument('--raw', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--excluded', default=falloff.EXCLUDED_DEFAULT)
    a = ap.parse_args()
    geo = json.load(open(a.geo))
    ex = json.load(open(a.excluded))
    excluded = {r['group'] for r in ex['stacks']}
    raw = {}
    for nm in ('H', 'C'):
        raw.update(json.load(open(os.path.join(a.raw, f'raw_{nm}.json'))))
    print('excluded stack indices:', len(excluded))
    rng = np.random.default_rng(0)
    md = []
    clean = build_stacks(geo, raw, excluded)
    allst = build_stacks(geo, raw, set())
    run(clean, 'clean u_geo stacks (excluded_stacks.json dropped)', rng, md)
    run(allst, 'all 59 u_geo stacks (reference, not the brief set)', rng, md)
    open(a.out, 'w').write('\n'.join(md))
    print('\n'.join(md))


if __name__ == '__main__':
    main()
