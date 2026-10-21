#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-23 -- per-frame Fusion Score inputs and Burst Octaves readings of the focusdb pair-set items, on the
crop the Pair Rating page shows (notes/eagle/2026-10-23-fusion-vs-bo.md). Not runtime code; nothing here is imported by it.

For every item of a focusdb pair set (af_viewer.pair_set format: frames, the pinned crop and part) the burst is prepared as the
viewer prepares a pinned re-judge item (field/pairs.prepare with window = the crop centre, keep_ref for part 'scene',
pin_part = the part; the cached pictures are not built), then scored with field/pairscore.score_burst on that crop and
registration. Two runtime internals are recorded on the way, by wrapping (the runtime functions run unchanged):
  - the per-frame Fusion inputs (pairscore._fusion_terms' feats: fa_p, fa_tile75, x_E, es_n50, tdf, tdm, sn_ref, box_src, airy);
  - the per-frame Burst Octaves tile features (regdetail.region_gd's bl: E (4 tiles x 5 octaves, DN^2), mloc, m (DN)) and the
    frame's noise line (a, b), so single-frame octave readings can be formed offline.
Labels: none are read. The pair set's es_rel marks the dataset's best sharp frame (an agent label); it only picks the
reference frame, as the viewer does.

usage: python extract.py --set focusdb-2026-10-20-v3.json --out <scratch>/fvb [--jobs 8] [--only ID ...]
Writes <out>/<item id>.json per item (skipped when present)."""

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)


def _f(v):
    """float or None"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float('inf') else None


def run_item(item, out_dir):
    """prepare and score one pair-set item; writes <out_dir>/<id>.json. Returns (id, status text)"""
    from field import pairs, pairscore, regdetail

    dst = os.path.join(out_dir, item['id'] + '.json')
    if os.path.exists(dst):
        return item['id'], 'cached'
    t0 = time.time()
    paths = [fr['path'] for fr in item['frames']]
    es = [fr.get('es_rel') or 0 for fr in item['frames']]
    ref = max(range(len(paths)), key=lambda i: es[i])
    x, y, size = (int(v) for v in item['crop'].split(','))
    win = (x + size / 2, y + size / 2)
    part = item.get('part') or None

    def part_fn(p):  # the viewer's pair_cands, AF box only (no networks: the pinned part is af or scene)
        try:
            return dict(head=None, eye=None, zone=None, af=pairscore.frame_row(p)[2])
        except Exception:
            return dict(head=None, eye=None, zone=None, af=None)

    b = pairs.Burst(item['id'], item['id'], paths)
    b.build_cache = lambda *a, **k: None  # the pictures are not needed
    try:
        pairs.prepare(b, ref, part_fn, window=win, keep_ref=part == 'scene', pin_part=part)
    except Exception as e:
        res = dict(id=item['id'], error=f'prepare: {type(e).__name__}: {e}')
        json.dump(res, open(dst, 'w'))
        return item['id'], res['error']
    n = len(paths)
    reg, ok, noise = list(b.reg[:n]), list(b.ok[:n]), list(b.noise[:n])

    cap = {'feats': None, 'bl': {}}
    orig_ft, orig_rgd = pairscore._fusion_terms, regdetail.region_gd

    def ft(out, okk, feats):
        cap['feats'] = [dict(f) if f else None for f in feats]
        return orig_ft(out, okk, feats)

    def rgd(path, inf, ab, sx, sy, side=regdetail.CROP):
        g = orig_rgd(path, inf, ab, sx, sy, side=side)
        if g and g.get('bl'):
            bl = g['bl']
            cap['bl'][os.path.basename(path)] = dict(
                E=[[float(v) for v in row] for row in bl['E']],
                mloc=[float(v) for v in bl['mloc']],
                m=[float(v) for v in bl['m']],
                ab=[float(ab[0]), float(ab[1])],
            )
        return g

    pairscore._fusion_terms, regdetail.region_gd = ft, rgd
    try:
        sc = pairscore.score_burst(paths, b.crop, reg, ok, noise)
    finally:
        pairscore._fusion_terms, regdetail.region_gd = orig_ft, orig_rgd
    frames = []
    for k, p in enumerate(paths):
        nm = os.path.basename(p)
        r = {kk: (_f(v) if not isinstance(v, str) else v) for kk, v in sc['frames'][k].items()}
        frames.append(
            dict(
                name=nm,
                ok=bool(ok[k]),
                reg=list(reg[k]),
                noise=list(noise[k]) if noise[k] else None,
                scores=r,
                feats=(cap['feats'] or [None] * n)[k],
                bl=cap['bl'].get(nm),
            )
        )
    res = dict(
        id=item['id'],
        band=item.get('band'),
        iso=item.get('iso'),
        kind=item.get('kind'),
        part=part,
        crop_pinned=item['crop'],
        crop=b.crop,
        ref=int(ref),
        frames=frames,
        sec=round(time.time() - t0, 1),
    )
    tmp = dst + '.new'
    with open(tmp, 'w') as f:
        json.dump(res, f)
    os.replace(tmp, dst)
    return item['id'], f'ok {res["sec"]} s, {sum(ok)}/{n} registered, crop reused {b.crop == item["crop"]}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--only', nargs='*')
    a = ap.parse_args()
    items = json.load(open(a.set))['bursts']
    if a.only:
        items = [it for it in items if it['id'] in a.only]
    os.makedirs(a.out, exist_ok=True)
    if a.jobs <= 1:
        for it in items:
            print(*run_item(it, a.out), flush=True)
        return
    with ProcessPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(run_item, it, a.out): it['id'] for it in items}
        for k, fu in enumerate(as_completed(futs)):
            try:
                print(k + 1, *fu.result(), flush=True)
            except Exception as e:
                print(k + 1, futs[fu], f'FAILED {type(e).__name__}: {e}', flush=True)


if __name__ == '__main__':
    main()
