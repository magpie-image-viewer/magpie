#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges A/B): the Box Edges columns of every frame of the card stacks that the score
files of analysis-scripts/stackcard/score_card.py do not keep (tile counts, es_q50, the raw and JPEG box values), read on the same box
(frame 0's AF zone, JPEG px) with the same runtime call (pairscore.frame_row, pairscore._read). Run once per arm through run.sh; the
sharplib build and MAGPIE_ES_LEGACY_OFFSET0 decide the arm. One JSON per stack, resumable. No scores are fitted here.

usage: bash run.sh <A|B> analysis-scripts/boxedges_ab/boxcols_card.py --frames frames.csv --stacks stacks.csv --card CARD_DIR \
    --scores DIR/scores (the stacks to read: the file names of a score_card.py run) --out DIR"""

import argparse
import csv
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

KEYS = ('fa_tile75', 'fa_tiles', 'lib_es_q50', 'lib_es_q75', 'lib_tiles', 'lib_tiles_total', 'rb_es_q50', 'rb_es_q75', 'rb_tiles',
        'rb_tiles_total')  # fmt: skip


def num(v):
    """float or None (NaN and inf are None) -> JSON-safe"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--frames', required=True)
    ap.add_argument('--stacks', required=True)
    ap.add_argument('--card', required=True)
    ap.add_argument('--scores', required=True, help='scores/ of a score_card.py run: its file names pick the stacks')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    from field import pairscore

    fr_rows = {r['name']: r for r in csv.DictReader(open(a.frames))}
    stacks = {int(r['stack']): r for r in csv.DictReader(open(a.stacks))}
    todo = sorted(int(f[:3]) for f in os.listdir(a.scores) if f.endswith('.json'))
    os.makedirs(a.out, exist_ok=True)
    for sn in todo:
        fp = os.path.join(a.out, f'{sn:03d}.json')
        if os.path.isfile(fp):
            continue
        st = stacks[sn]
        a0, a1 = int(st['first'][4:8]), int(st['last'][4:8])
        names = [f'R52_{k:04d}.CR3' for k in range(a0, a1 + 1)]
        missing = [n for n in names if n not in fr_rows or not os.path.isfile(os.path.join(a.card, n))]
        if missing:
            raise SystemExit(f'stack {sn}: missing frames {missing[:3]}')  # a missing input is an error
        r0 = fr_rows[names[0]]
        box = tuple(int(r0[k]) for k in ('af_x0', 'af_y0', 'af_x1', 'af_y1'))
        frames = []
        for i, n in enumerate(names):
            p = os.path.join(a.card, n)
            row, jpg, af, _ = pairscore.frame_row(p)
            ro = {}
            m = pairscore._read(p, jpg, row, box, ro)
            d = dict(i=i, name=n, box_src=None, in_fa_tile75=None)
            if m is not None:
                d.update(box_src=m.get('box_src') or 'raw', in_fa_tile75=num(m.get('in_fa_tile75')))
            for k in KEYS:
                d['ro_' + k] = num(ro.get(k))
            frames.append(d)
        json.dump(dict(stack=sn, box=list(box), frames=frames), open(fp, 'w'))
        print('stack', sn, len(frames), 'frames', flush=True)


if __name__ == '__main__':
    main()
