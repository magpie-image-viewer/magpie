#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges round 2): re-read the Box Edges columns (in_fa_tile75, es_n50, box_src)
of every frame of the card stacks or the old u_geo stacks under ONE tile configuration, with the runtime call pairscore._read on
the same box the template score files used. The configuration is the environment of the process (sharplib spike switches
MAGPIE_ES_TILE, MAGPIE_ES_NOFF, MAGPIE_ES_SCALES, MAGPIE_ES_SCALE_AGG, SHARP_TILES; MAGPIE_SHARPLIB = the spike build). Output: one
JSON per stack, a copy of the template score file (so analysis-scripts/stackfalloff and stackcard loaders read it) with pair.fa_tile75,
pair.es_n50 and pair.box_src overwritten, plus per frame `spk` (the ro tile counts and every measure_crop call: box w h, tiles,
tiles_n, tiles_total, edge_px, effective tiles, ms, steepness-stage ms, from MAGPIE_ES_LOG). Resumable (a stack file that exists is
skipped). Nothing is fitted here.

card: --template DIR/scores of a score_card.py run (box and frame paths come from it); stack 004 is skipped (dropped upstream).
old:  --template DIR/scores of a score_stacks.py run, with --geo ugeo.json --set H=picks.csv --set C=picks.csv --root H=DIR ... (the
      registered 480 px crop box of pairscore.score_burst).

usage: MAGPIE_ES_LOG=<file> MAGPIE_SHARPLIB=<spike build> [MAGPIE_ES_*=...] $MAGPIE_PY analysis-scripts/boxedges_ab/cfg_run.py
           --kind card|old --template DIR --out DIR [--sample K] [--fps K] [--tag NAME]"""

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pairval'))

RO_KEYS = ('rb_tiles', 'rb_tiles_total', 'lib_tiles', 'lib_tiles_total', 'rb_es_n50', 'lib_es_n50')


def num(v):
    """float or None (NaN and inf are None) -> JSON-safe"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def new_calls(logp, pos):
    """-> (the measure_crop log lines written since byte `pos` as dicts, the new position); no log file -> ([], 0)"""
    if not logp or not os.path.isfile(logp):
        return [], 0
    with open(logp) as fh:
        fh.seek(pos)
        txt = fh.read()
        pos = fh.tell()
    out = []
    for ln in txt.splitlines():
        p = ln.split()
        if len(p) == 10 and p[0] == 'C':
            out.append(dict(w=int(p[1]), h=int(p[2]), tiles=int(p[3]), tiles_n=int(p[4]), tiles_total=int(p[5]),
                            edge_px=int(p[6]), eff=float(p[7]), ms=float(p[8]), ms2=float(p[9])))  # fmt: skip
    return out, pos


def read_frame(pairscore, p, boxfn):
    """-> (pair columns dict, spk dict) of one frame; boxfn(cl, ct) -> the box in JPEG px"""
    row, jpg, af, (cl, ct) = pairscore.frame_row(p)
    ro = {}
    m = pairscore._read(p, jpg, row, boxfn(cl, ct), ro)
    spk = {k: num(ro.get(k)) for k in RO_KEYS}
    if m is None:
        return dict(fa_tile75=None, es_n50=None, box_src=None), spk
    jpeg = m.get('box_src') == 'jpeg'  # as pairscore.score_burst: the JPEG box's es_n50 where the box source is jpeg
    es_in = num(ro.get('lib_es_n50')) if jpeg else num(m.get('es_n50'))
    return dict(fa_tile75=num(m.get('in_fa_tile75')), es_n50=es_in, box_src=m.get('box_src') or 'raw'), spk


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--kind', required=True, choices=('card', 'old'))
    ap.add_argument('--template', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--sample', type=int, default=0, help='run K evenly spaced stacks of the template (0: all)')
    ap.add_argument('--fps', type=int, default=0, help='keep K evenly spaced frames per stack (0: all; timing runs)')
    ap.add_argument('--geo')
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    a = ap.parse_args()
    from field import pairscore

    logp = os.environ.get('MAGPIE_ES_LOG')
    if logp and os.path.exists(logp):
        os.remove(logp)  # one log per run of this script
    pos = 0
    files = sorted(f for f in os.listdir(a.template) if f.endswith('.json'))
    if a.kind == 'card':
        files = [f for f in files if f[:3] != '004']
    if a.sample:
        files = [files[int(i)] for i in np.linspace(0, len(files) - 1, a.sample).round().astype(int)]
    if a.kind == 'old':
        import validate as V

        geo = json.load(open(a.geo))
        keys = sorted(geo)
        sets = {}
        for s in a.set:
            n, pth = s.split('=', 1)
            sets[n] = V.read_picks(pth, n)
    os.makedirs(a.out, exist_ok=True)
    print('score version', pairscore.version(), 'stacks', len(files), flush=True)
    for fn in files:
        fp = os.path.join(a.out, fn)
        if os.path.isfile(fp):
            continue
        d = json.load(open(os.path.join(a.template, fn)))
        frames = d['frames']
        if a.fps:
            frames = [
                frames[int(i)] for i in np.linspace(0, len(frames) - 1, min(a.fps, len(frames))).round().astype(int)
            ]
        if a.kind == 'card':
            bx = [int(v) for v in d['box']]
            regs = {fr['name']: None for fr in frames}
        else:
            sname, key, crop = d['group'].split('|')
            g = sets[sname].get((key, crop))
            if g is None:
                raise SystemExit(f'stack {d["group"]}: not in the picks of set {sname}')  # a missing input is an error
            cx0, cy0, side = (int(v) for v in crop.split(','))
            regs = g['reg']
        out = []
        for fr in frames:
            p = fr['path']
            if not os.path.isfile(p):
                raise SystemExit(f'missing frame {p}')
            if a.kind == 'card':

                def boxfn(cl, ct):
                    return tuple(bx)

            else:
                dy, dx = regs[fr['name']]

                def boxfn(cl, ct, dy=dy, dx=dx):
                    sx, sy = cx0 + 2 * int(dx), cy0 + 2 * int(dy)
                    return (sx - cl, sy - ct, sx - cl + side, sy - ct + side)

            cols, spk = read_frame(pairscore, p, boxfn)
            calls, pos = new_calls(logp, pos)
            spk['calls'] = calls
            pair = dict(fr['pair']) if isinstance(fr.get('pair'), dict) else {}
            pair.update(cols)
            fr = dict(fr, pair=pair, spk=spk)
            out.append(fr)
        d['frames'] = out
        d['cfg'] = {
            k: os.environ.get(k)
            for k in ('MAGPIE_ES_TILE', 'MAGPIE_ES_NOFF', 'MAGPIE_ES_SCALES', 'MAGPIE_ES_SCALE_AGG', 'SHARP_TILES')
        }
        json.dump(d, open(fp, 'w'))
        print(fn, len(out), 'frames', flush=True)


if __name__ == '__main__':
    main()
