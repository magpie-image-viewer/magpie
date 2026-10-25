#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow): stage 1 of the stack-card falloff = score every frame of the focus-bracket stacks of
the 2026-10-25 card on the camera AF zone box of the stack's frame 0 (the same box, in JPEG px, for every frame of the stack: owner rule,
the algorithms run on the box the camera gives). No runtime change; not imported by the runtime.

Per frame the per-algorithm readings of analysis-scripts/stackfalloff/falloff.py READS, each alone, with the runtime functions as
field/pairscore.score_burst calls them but on a rectangular box (score_burst takes a square crop): track.measure on the box (Detail
Contrast fa_p, Box Edges fa_tile75, Edge Steepness es_n50, RAW Edge Width x_E / ew_s, Spectral Cutoff, RAW Detail, Empty Target tg_l /
tg_u), rawgate.detail_snr_of (Detail SNR tdm / tdf, the frame's own noise line), regdetail.region_gd (Green Detail gd_z and the Burst
Octaves tile features) on the 480 px square at the box centre (those two are defined on the 480 px crop), bandladder.burst_scores over
the stack (Burst Octaves bl_rel, burst-relative as in the viewer). NO model output is computed: no Fusion Score, S, u_hat, A5, mg_rank,
p_blur3 (merged.* is not called). The per-stack JSON files go to --out/scores/, resumable on the score version string.

ROI (--roi): af = the AF zone box of frame 0 (default); c480 = a 480 px square at the centre of that box (same box for every frame), to
test whether the AF zone's depth range explains the falloff readings (x-zero spike, 2026-10-25). Green Detail and the Burst Octaves
features are on the 480 px square at the box centre in both, so those two readings do not change between the ROIs.

usage: taskset -c 0-3 $MAGPIE_PY analysis-scripts/stackcard/score_card.py --frames frames.csv --stacks stacks.csv --card DIR --out DIR
           [--pick 1,2] [--drop 4] [--roi af|c480]"""

import argparse
import csv
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


ROI_SIDE = 480  # px, side of the centre square of --roi c480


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
    ap.add_argument('--card', required=True, help='folder of the CR3 files of the card (read only)')
    ap.add_argument('--out', required=True)
    ap.add_argument('--pick', default='', help='comma list of stack numbers')
    ap.add_argument('--drop', default='4', help='comma list of stack numbers to skip (4: two frames, no bracketing)')
    ap.add_argument('--roi', default='af', choices=('af', 'c480'))
    a = ap.parse_args()
    from field import bandladder, framenoise, optics, pairscore, rawcrop, rawgate, regdetail

    fr_rows = {r['name']: r for r in csv.DictReader(open(a.frames))}
    stacks = list(csv.DictReader(open(a.stacks)))
    drop = {int(v) for v in a.drop.split(',') if v}
    pick = {int(v) for v in a.pick.split(',') if v}
    os.makedirs(os.path.join(a.out, 'scores'), exist_ok=True)
    ver = pairscore.version()
    if a.roi != 'af':
        ver += '|' + a.roi  # the resume check keeps the two ROIs apart
    print('score version', ver, flush=True)
    for st in stacks:
        sn = int(st['stack'])
        if sn in drop or (pick and sn not in pick):
            continue
        fp = os.path.join(a.out, 'scores', f'{sn:03d}.json')
        if os.path.isfile(fp) and json.load(open(fp)).get('v') == ver:
            continue
        a0, a1 = int(st['first'][4:8]), int(st['last'][4:8])
        names = [f'R52_{k:04d}.CR3' for k in range(a0, a1 + 1)]
        missing = [n for n in names if n not in fr_rows or not os.path.isfile(os.path.join(a.card, n))]
        if missing:
            raise SystemExit(f'stack {sn}: missing frames {missing[:3]}')  # a missing input is an error
        paths = [os.path.join(a.card, n) for n in names]
        r0 = fr_rows[names[0]]
        box = tuple(int(r0[k]) for k in ('af_x0', 'af_y0', 'af_x1', 'af_y1'))  # frame 0's AF zone, JPEG px
        if a.roi == 'c480':
            cx0, cy0 = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
            box = (cx0 - ROI_SIDE // 2, cy0 - ROI_SIDE // 2, cx0 + ROI_SIDE // 2, cy0 + ROI_SIDE // 2)
        t0 = time.perf_counter()
        noise = []
        for p in paths:
            try:
                r = framenoise.measure_file(p, rawcrop.info(p))
                noise.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None)
            except Exception:
                noise.append(None)
        got = [v for v in noise if v]
        fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got]))) if got else None
        noise = [v or fill for v in noise]
        recs, bl, box_jpeg_chk = [], [], None
        for k, p in enumerate(paths):
            row, jpg, af, (cl, ct) = pairscore.frame_row(p)
            if k == 0:
                box_jpeg_chk = None if af is None else [round(float(v), 1) for v in af]
            pair, feats = {}, None
            ro = {}
            m = pairscore._read(p, jpg, row, box, ro)
            if m is not None:
                sn_ref = pairscore._num(m.get('sn_ref'))
                nz = noise[k] if noise[k] is not None else (None, None)
                tg_l, tg_u = pairscore._num(m.get('tg_l')), pairscore._num(m.get('tg_u'))
                if tg_l is None and noise[k] is not None:
                    _tg, tg_l, tg_u = rawgate.target_state(ro, noise[k][0])
                    tg_l, tg_u = pairscore._num(tg_l), pairscore._num(tg_u)
                tdm, tdf = (pairscore._num(v) for v in rawgate.detail_snr_of(ro, nz[0], nz[1]))
                jpeg = m.get('box_src') == 'jpeg'
                es = pairscore._num(ro.get('rb_es_n50'))
                es_in = pairscore._num(ro.get('lib_es_n50')) if jpeg else pairscore._num(m.get('es_n50'))
                pair = dict(fa_p=pairscore._num(m.get('in_fa_p')), fa_tile75=pairscore._num(m.get('in_fa_tile75')),
                            es_n50=es_in if jpeg else (es if es is not None else pairscore._num(ro.get('lib_es_n50'))),
                            x_E=pairscore._num(m.get('x_E')), tdm=tdm, tdf=tdf, tg_l=tg_l, tg_u=tg_u, sn_ref=sn_ref,
                            rb_sn=pairscore._num(m.get('rb_sn')), box_src=m.get('box_src') or 'raw')  # fmt: skip
                feats = {kk: (pairscore._num(v) if not isinstance(v, (str, list, dict, type(None))) else v)
                         for kk, v in rawgate.parity_inputs(ro).items()}  # fmt: skip
            gbl = None
            try:  # Green Detail and the Burst Octaves features on the 480 px square at the box centre
                if noise[k] is not None:
                    side = regdetail.CROP
                    cx, cy = (box[0] + box[2]) // 2 + cl, (box[1] + box[3]) // 2 + ct
                    g = regdetail.region_gd(p, rawcrop.info(p), noise[k], cx - side // 2, cy - side // 2, side=side)
                    if g:
                        pair['gd_z'] = pairscore._num(g.get('gd_z'))
                        if g.get('bl'):
                            b = g['bl']
                            gbl = (
                                np.asarray(b['E'], float),
                                np.asarray(b['mloc'], float),
                                np.asarray(b['m'], float),
                                noise[k],
                            )
            except Exception:
                pass
            bl.append(gbl)
            pitch = optics.pitch_from_diag(row['sensor_diag'], row['img_w'], row['img_h'])
            fr = fr_rows[names[k]]
            recs.append(dict(name=names[k], i=k, path=p, pair=pair, feats=feats, iso=row.get('iso'), fnum=row.get('fnum'),
                             fl=row.get('fl'), fd_mm=num(row.get('fd_mm')), pitch_um=num(pitch), crop_origin=[cl, ct],
                             sensor_diag=num(row.get('sensor_diag')), img_wh=[row['img_w'], row['img_h']],
                             fd_csv=num(fr['fd_mm'])))  # fmt: skip
        have = [k for k in range(len(paths)) if bl[k] is not None]
        if have:  # Burst Octaves, burst-relative over the stack's frames
            ab = bandladder.pool_noise(
                np.array([bl[k][3][0] for k in have], float), np.array([bl[k][3][1] for k in have], float)
            )
            if ab is not None and len(have) >= bandladder.MIN_BURST:
                _x, rel = bandladder.burst_scores(np.array([bl[k][0] for k in have]), np.array([bl[k][1] for k in have]),
                                                  np.array([bl[k][2] for k in have]), ab[0], ab[1])  # fmt: skip
                for k, v in zip(have, rel):
                    recs[k]['pair']['bl_rel'] = pairscore._num(v)
        json.dump(dict(v=ver, stack=sn, iso=int(st['iso']), box=box, box_f0_runtime=box_jpeg_chk, frames=recs,
                       ms=round(1e3 * (time.perf_counter() - t0))), open(fp, 'w'))  # fmt: skip
        print(f'stack {sn:2d} iso {st["iso"]:>6} {len(names)} frames {time.perf_counter() - t0:.1f} s', flush=True)


if __name__ == '__main__':
    main()
