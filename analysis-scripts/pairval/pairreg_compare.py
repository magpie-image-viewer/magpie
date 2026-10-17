# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY comparison script (not part of the runtime): Pair Rating registration without and with the wide search
(pairs.wide_match, pairs.WIDE_NCC).

For each burst id of a pair-set json it runs pairs.prepare twice per variant, interleaved (before, after, before, after; the
prepare time of each run is kept), then the Band Ladder score of the burst (pairscore.score_burst, Burst.gap_scores) from the
first run of each variant. 'before' is the same code with the wide search switched off (pairs.WIDE_NCC above any
correlation). Prints per burst the registered and scored counts, the shifts (sensor px) and, for every frame the wide search
took, its why_reg text; with --sheets it writes a contact sheet of the 'after' run (crops at the registered position, scored
frames framed green, unscored red) as OUTDIR/<id>-after.png. OUTDIR gets cmp.json with every number.

Run from the repository root with the environment of magpie-data/agent-env.sh:
  python analysis-scripts/pairval/pairreg_compare.py SET.json OUTDIR [--sheets] afp-r0-b531 afp-r0-b208 ...
OUTDIR may hold a pair_parts.json (the part cache) to reuse. Reads RAW files only."""

import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import af_viewer  # noqa: E402
import gapscore_diag as gd  # noqa: E402
from field import pairs, pairscore  # noqa: E402


def run(it, wide):
    """prepare the burst of the set item it with the wide search on or off -> (Burst, prepare seconds)"""
    files = [x['path'] for x in it['frames']]
    es = [x.get('es_rel') or 0 for x in it['frames']]
    ref = int(max(range(len(files)), key=lambda i: es[i]))
    saved = pairs.WIDE_NCC
    pairs.WIDE_NCC = saved if wide else 9.0
    try:
        b = pairs.Burst(af_viewer.pair_key(files), it['id'], files)
        t = time.perf_counter()
        pairs.prepare(b, ref, af_viewer.pair_cands)
        dt = time.perf_counter() - t
    finally:
        pairs.WIDE_NCC = saved
    return b, dt


def score(b):
    """Band Ladder bl_rel per frame (None for an unregistered frame) -> list"""
    nf = b.nf
    sc = pairscore.score_burst(b.paths, b.crop, list(b.reg[:nf]), list(b.ok[:nf]), b.noise[:nf])
    b.scores, b.score_state = sc, 'ready'
    return b.gap_scores()


def main():
    args = [a for a in sys.argv[1:] if a != '--sheets']
    sheets = '--sheets' in sys.argv
    set_path, out, ids = args[0], args[1], args[2:]
    os.makedirs(out, exist_ok=True)
    af_viewer.CACHE_DIR = out
    res = {}
    for it in gd.load_set(set_path, ids):
        row = {}
        times = {False: [], True: []}
        bs = {}
        for rep in range(2):
            for wide in (False, True):
                b, dt = run(it, wide)
                times[wide].append(dt)
                if rep == 0:
                    bs[wide] = b
        for wide in (False, True):
            b = bs[wide]
            gs = score(b)
            row['after' if wide else 'before'] = dict(
                ok=[bool(v) for v in b.ok[: b.nf]],
                reg=[list(map(int, v)) for v in b.reg[: b.nf]],
                bl=[None if v is None else float(v) for v in gs],
                why=list(b.why_reg),
                crop=b.crop,
                ref=b.ref,
                secs=times[wide],
            )
        r0, r1 = row['before'], row['after']
        n0, n1 = sum(r0['ok']), sum(r1['ok'])
        s0, s1 = sum(v is not None for v in r0['bl']), sum(v is not None for v in r1['bl'])
        both = [k for k in range(len(r0['ok'])) if r0['ok'][k] and r1['ok'][k]]
        dmax = max(
            [max(abs(r0['reg'][k][0] - r1['reg'][k][0]), abs(r0['reg'][k][1] - r1['reg'][k][1])) for k in both] or [0]
        )
        bdif = [abs(r0['bl'][k] - r1['bl'][k]) for k in both if r0['bl'][k] is not None and r1['bl'][k] is not None]
        row.update(registered=(n0, n1), scored=(s0, s1), max_offset_diff=dmax, max_bl_diff=max(bdif or [0.0]))
        res[it['id']] = row
        print(
            it['id'],
            'registered %d -> %d, scored %d -> %d, shared-frame max offset diff %d px (plane/2), max bl diff %.3g'
            % (n0, n1, s0, s1, dmax, row['max_bl_diff']),
            'prepare s before %s after %s' % (['%.1f' % v for v in times[False]], ['%.1f' % v for v in times[True]]),
        )
        for k in range(len(r1['ok'])):
            if r1['ok'][k] and not r0['ok'][k]:
                print(
                    '   new %2d reg(dy,dx plane px x2 = sensor) %s bl %s | %s'
                    % (k, r1['reg'][k], r1['bl'][k], r1['why'][k])
                )
            elif not r1['ok'][k]:
                print('   still unregistered %2d | %s' % (k, r1['why'][k]))
        if sheets:
            b = bs[True]
            gd.sheet(
                b,
                [gd.tile(b, k) for k in range(b.nf)],
                [v is not None for v in score(b)],
                os.path.join(out, f'{it["id"]}-after.png'),
            )
        with open(os.path.join(out, 'cmp.json'), 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=1)


if __name__ == '__main__':
    main()
