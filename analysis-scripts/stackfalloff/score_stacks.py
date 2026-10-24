#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): per-stack falloff of one-frame readings, stage 1 = score every frame of the u_geo
stacks (sets H and C) on its judged pair crop, at the commit this script runs from. No runtime change; not imported by the runtime.

For each stack of the geometry file (ugeo.json: per stack x0 = focus position in frame-index units, A_L / A_R = px per focus
step, idx = frame name -> frame index) the burst's frames, crop and registration come from the owner's pair picks (a copy of
picks.csv, read by analysis-scripts/pairval/validate.py read_picks, never the live ratings), and every frame is scored with
field/pairscore.score_burst (the runtime functions on the judged crop; the same call validate.py makes). Nothing is read from an
older score file. Per frame the output keeps the pairscore columns, the merged inputs (feats, with RAW Edge Width, Spectral
Cutoff, RAW Detail), the one-frame Fusion form (merged.burst_explain on a burst of one: S, u_abs, uhat) and the stage-A matrix row
(for the one-shot A5 reading, built in stage 2). The per-stack JSON files go to --out/scores/, resumable.

usage: taskset -c 0-3 $MAGPIE_PY analysis-scripts/stackfalloff/score_stacks.py --geo ugeo.json --set H=H.csv --set C=C.csv
           $MAGPIE_ROOTS_H $MAGPIE_ROOTS_C --out DIR [--pick 0,12,25 | --first N]"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pairval'))
import validate as V  # noqa: E402  (the pair validator: read_picks, find)


def num(v):
    """float or None (NaN and inf are None) -> JSON-safe"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--geo', required=True, help='ugeo.json')
    ap.add_argument('--set', action='append', required=True, help='NAME=picks.csv (a copy of the owner picks)')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--pick', default='', help='comma list of stack indices (sorted key order) to run')
    ap.add_argument('--first', type=int, default=0, help='run only the first N stacks')
    a = ap.parse_args()
    from field import merged, pairscore

    geo = json.load(open(a.geo))
    sets = {}
    for s in a.set:
        n, p = s.split('=', 1)
        sets[n] = V.read_picks(p, n)
    keys = sorted(geo)
    sel = [int(v) for v in a.pick.split(',') if v] or list(range(len(keys)))
    if a.first:
        sel = sel[: a.first]
    os.makedirs(os.path.join(a.out, 'scores'), exist_ok=True)
    print('score version', pairscore.version(), 'stacks', len(sel), flush=True)
    for si in sel:
        gk = keys[si]
        sname, key, crop = gk.split('|')
        fp = os.path.join(a.out, 'scores', f'{si:03d}.json')
        if os.path.isfile(fp) and json.load(open(fp)).get('v') == pairscore.version():
            continue
        g = sets[sname].get((key, crop))
        if g is None:
            raise SystemExit(f'stack {gk}: not in the picks of set {sname}')  # a missing input is an error
        names = g['names']
        paths = [V.find(a.root, key, n, sname) for n in names]
        if any(p is None for p in paths):
            raise SystemExit(f'stack {gk}: missing frames {[n for n, p in zip(names, paths) if p is None][:3]}')
        reg = [g['reg'][n] for n in names]
        t0 = time.perf_counter()
        res = pairscore.score_burst(paths, crop, reg, [True] * len(names))
        iso = pairscore.frame_row(paths[0])[0].get('iso')
        fr = []
        for n, p, o, f in zip(names, paths, res['frames'], res['feats']):
            rec = dict(name=n, path=p, i=geo[gk]['idx'].get(n), pair=o, feats=None, one=None, phi=None)
            if f is not None:
                rec['feats'] = {
                    k: (num(v) if not isinstance(v, (str, list, dict, type(None))) else v) for k, v in f.items()
                }
                x = dict(f, gd_z=None, bl_rel=None)
                e = merged.burst_explain([x])[0]  # one frame, no burst context
                rec['one'] = dict(model=e.get('model'), S=num(e.get('score')), u_abs=num(e.get('u_abs')), uhat=num(e.get('uhat')),
                                  p_lvl=num(e.get('p_lvl')), level=e.get('level'))  # fmt: skip
                if merged.which(x) == 'main':
                    P, L, Z, les = merged.phi_matrix([x])
                    rec['phi'] = dict(P=[num(v) for v in P[0]], L=num(L[0]), Z=[num(v) for v in Z[0]], les=num(les[0]))
            fr.append(rec)
        json.dump(
            dict(v=pairscore.version(), model=merged.MODEL_V, group=gk, iso=iso, ms=res['ms'], frames=fr), open(fp, 'w')
        )
        print(f'{si:3d} {gk} iso {iso} {len(names)} frames {time.perf_counter() - t0:.1f} s', flush=True)


if __name__ == '__main__':
    main()
