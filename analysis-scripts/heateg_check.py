# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY check script (branch heat-eg-py), not part of the runtime. On real CR3 frames it runs the sharplib heat
exports of Edge Width and Green Detail (field/heatlib_eg.py) and reports: the edge core-pixel and block counts, the
parity of the scalar x_E (the export's own, and one recomputed from the exported block energies with the numpy
rawedge.estimate_from_blocks) against the scored rawedge.read, the Green Detail tile parity (gd_z recomputed from the
counted tiles against rgdlib.green_detail) for the frame and for its burst reference, and the time of each export.

usage: python analysis-scripts/heateg_check.py FRAME.CR3 REF.CR3 [FRAME.CR3 REF.CR3 ...]
  The AF box of each file is read from its own metadata (the single AF box, as the library rows hold it); the Green Detail
  crop of each file is the 480 px square centred on that box. Both files of a pair are checked for Green Detail; Edge
  Width runs on the frame (the first of a pair) and on the reference too.
Needs MAGPIE_SHARPLIB (a build with the heat exports) and MAGPIE_CANON_CRXFAST (source magpie-data/agent-env.sh)."""

import math
import os
import statistics
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from field import cr3, fastmeta, heatlib_eg, meta, rawcrop, rawedge, rawgate, regdetail, rgdlib  # noqa: E402

REPS = 3  # timing repeats; the median is reported


def timed(fn, reps=REPS):
    """(median ms, last result) of fn() over reps runs"""
    ts, out = [], None
    for _ in range(reps):
        t0 = time.perf_counter()
        out = fn()
        ts.append(1e3 * (time.perf_counter() - t0))
    return statistics.median(ts), out


def frame_meta(path):
    """(iso, AF box x0,y0,x1,y1 in the image px of the embedded JPEG) of a CR3's single AF box"""
    head, _ = cr3.read_cr3(path)
    e, _ = fastmeta.get(None, os.path.basename(path), head, extra=True, path=path)
    boxes = meta.af_boxes(e, e.get('AFImageWidth'), e.get('AFImageHeight'))
    if len(boxes) != 1:
        raise SystemExit(f'{path}: not a single AF box')
    return e.get('ISO'), tuple(int(round(v)) for v in boxes[0])


def edge_check(path, iso, box):
    """Edge Width heat against the scored reading on the AF window of one frame. -> dict of the numbers"""
    row = dict(af_mode='single', af_boxes='%d,%d,%d,%d' % box, iso=iso)
    rd = rawgate._noise_read(path, row)
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0 = rd['window'][:2]
    a, black, white, ph = float(est['a']), inf['black'], inf['white'], inf['ph']
    t_s, ref = timed(lambda: rawedge.read(win, ph, (sx0, sy0), a, obv, black, white))
    t_h, h = timed(lambda: heatlib_eg.heat_edge(win, ph, (sx0, sy0), a, obv, black, white))
    r = dict(
        iso=iso,
        win=win.shape,
        state=h['state'],
        state_ref=ref['state'],
        core=h['core'],
        core_ref=ref['core'],
        points=len(h['points']),
        blocks=h['n_blocks'],
        solved=int((h['blocks']['status'] == 0).sum()),
        t_scored=t_s,
        t_heat=t_h,
        x_E_ref=ref['x_E'],
        x_E_heat=h['x_E'],
        x_E_numpy=None,
    )
    if h['n_blocks']:
        est_b = rawedge.estimate_from_blocks(h['blocks']['energy'])
        if est_b is not None:
            r['x_E_numpy'] = -float(rawedge.shrunk(est_b[0], est_b[1]))
    return r


def green_check(path, box, inf, ab, crop0):
    """Green Detail heat against the scored reading on the registered-crop window at sensor px crop0 (x, y). -> dict"""
    x0, y0 = int(crop0[0]) & ~1, int(crop0[1]) & ~1
    wx, wy = x0 - regdetail.MARGIN, y0 - regdetail.MARGIN
    n = regdetail.CROP + 2 * regdetail.MARGIN
    win = regdetail.window(path, wx, wy, n)
    m = regdetail.MARGIN // 2
    args = (win, inf['ph'], (wx, wy), inf['black'], ab[0], ab[1], inf['white'], m)
    t_s, ref = timed(lambda: rgdlib.green_detail(*args))
    t_h, h = timed(lambda: heatlib_eg.heat_green(*args))
    out = dict(win=win.shape, grid=(h['ny'], h['nx']), t_scored=t_s, t_heat=t_h, state=h['state'])
    if ref is not None and h['state'] == 'ok':
        t = h['tile']
        c = t['counted'] != 0
        out.update(
            tiles=int(c.sum()),
            tiles_ref=int(ref['tiles']),
            tiles_all=int(t.size),
            gd_z_ref=ref['gd_z'],
            gd_z_heat=h['gd_z'],
            gd_z_sum=float(t['e'][c].sum() / t['var'][c].sum()),
        )
    return out, h


def main(argv):
    if not heatlib_eg.available():
        raise SystemExit('heat exports not available: check MAGPIE_SHARPLIB')
    paths = argv[1:]
    if len(paths) % 2 or not paths:
        raise SystemExit(__doc__)
    for fp, rp in zip(paths[::2], paths[1::2]):
        res = {}
        for tag, p in (('frame', fp), ('ref', rp)):
            iso, box = frame_meta(p)
            print(f'== {tag} {os.path.basename(p)} ISO {iso} AF box {box}')
            e = edge_check(p, iso, box)
            print('  edge  ', {k: (round(v, 6) if isinstance(v, float) else v) for k, v in e.items()})
            if e['x_E_ref'] is not None and e['x_E_heat'] is not None:
                print(
                    '  edge x_E diff heat-scored %.3g, numpy-from-blocks-scored %s'
                    % (
                        e['x_E_heat'] - e['x_E_ref'],
                        '%.3g' % (e['x_E_numpy'] - e['x_E_ref']) if e['x_E_numpy'] is not None else 'n/a',
                    )
                )
            inf = rawcrop.info(p, measure=True)
            rd = rawgate._noise_read(p, dict(af_mode='single', af_boxes='%d,%d,%d,%d' % box, iso=iso))
            ab = (float(rd['est']['a']), float(rd['est']['b_g']))
            cx = inf['crop'][0] + (box[0] + box[2]) // 2 - regdetail.CROP // 2
            cy = inf['crop'][1] + (box[1] + box[3]) // 2 - regdetail.CROP // 2
            g, h = green_check(p, box, inf, ab, (cx, cy))
            res[tag] = g
            print('  green ', {k: (round(v, 6) if isinstance(v, float) else v) for k, v in g.items()})
            if 'gd_z_ref' in g:
                print(
                    '  green gd_z diff heat-scored %.3g, tile-sum-scored %.3g'
                    % (g['gd_z_heat'] - g['gd_z_ref'], g['gd_z_sum'] - g['gd_z_ref'])
                )
        if res['frame']['grid'] == res['ref']['grid']:
            print('  green grids match', res['frame']['grid'])


if __name__ == '__main__':
    main(sys.argv)
