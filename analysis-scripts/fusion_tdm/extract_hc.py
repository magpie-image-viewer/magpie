#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-23 -- per-frame Fusion Score inputs of the owner's judged crops of sets H and C (notes/eagle/2026-10-23-fusion-tdm-refit.md).
Not runtime code; nothing here is imported by it.

Reads scratch COPIES of the picks files through analysis-scripts/pairval/validate.py (read_picks, find: the validator's read rules,
exclusions and roots), scores every named frame of each (burst, crop) group on the judged crop with field/pairscore.score_burst (the
frame's own Frame Noise line, the burst median where a frame has none) and records the merged inputs that pairscore._fusion_terms sees
(fa_p, fa_tile75, x_E, es_n50, tdf, tdm, sn_ref, box_src, airy) by wrapping it (the runtime function runs unchanged).

usage: python extract_hc.py --set H=<scratch>/H2.csv --set C=<scratch>/C.csv --root ... --out <scratch>/hc [--jobs 8]
Writes <out>/<set>__<key>__<crop>.json per group (skipped when present)."""

import argparse
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def group_file(out, ck):
    return os.path.join(out, ck.replace('/', '_').replace('|', '__') + '.json')


def score_group(item):
    ck, paths, names, crop, reg, out = item
    dst = group_file(out, ck)
    if os.path.isfile(dst):
        return ck, 'cached'
    try:
        from field import framenoise, pairscore, rawcrop

        rawcrop.THREADS = 1
        noise = []
        for p in paths:
            try:
                r = framenoise.measure_file(p, rawcrop.info(p))
                ok = r['status'] == 0 and math.isfinite(r['a'])
                noise.append((float(r['a']), float(r['b_g'])) if ok else None)
            except Exception:
                noise.append(None)
        got = [v for v in noise if v]
        if not got:
            return ck, 'no noise line'
        fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got])))
        noise = [v or fill for v in noise]
        cap = {}
        orig = pairscore._fusion_terms

        def ft(o, okk, feats):
            cap['feats'] = [dict(f) if f else None for f in feats]
            return orig(o, okk, feats)

        pairscore._fusion_terms = ft
        try:
            res = pairscore.score_burst(paths, crop, reg, [True] * len(paths), noise=noise)
        finally:
            pairscore._fusion_terms = orig
        feats = cap.get('feats') or [None] * len(paths)
        frames = []
        for k in range(len(paths)):
            s = {kk: v for kk, v in res['frames'][k].items() if isinstance(v, (int, float, str, type(None)))}
            frames.append(dict(name=names[k], scores=s, feats=feats[k]))
        iso = pairscore.frame_row(paths[0])[0].get('iso')
        with open(dst + '.new', 'w', encoding='utf-8') as f:
            json.dump(dict(key=ck, iso=iso, names=names, frames=frames), f)
        os.replace(dst + '.new', dst)
        return ck, f'{len(names)} frames'
    except Exception as ex:
        return ck, 'error ' + repr(ex)[:200]


def main():
    import validate as V

    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', required=True)
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    items = []
    for s in a.set:
        sname, path = s.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            names = g['names']
            paths = [V.find(a.root, key, n, sname) for n in names]
            if any(p is None for p in paths):
                print('missing frames, left out:', sname, key)
                continue
            items.append((f'{sname}|{key}|{crop}', paths, names, crop, [g['reg'][n] for n in names], a.out))
    with Pool(a.jobs) as pool:
        for ck, st in pool.imap_unordered(score_group, items):
            print(ck, st, flush=True)


if __name__ == '__main__':
    main()
