#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 7 (eagle 2026-10-22, research code): read the sharpness somewhere else than the camera AF box (REREAD_V).

Runs only for the bursts the owner names in <out>/overrides.csv (HUMAN) with action roi-shift or roi-point-auto. The
classes it produces are AGENT labels; the AF-box verdict of stage 3 stays in its own rows.

Both methods read, per registered frame, a square of the RAW green planes with the noise-unbiased G1 x G2 readings of
stage 6 (fdlib.cross_readings: detail z = sum Re X / sqrt(sum Im^2 X) over the detail band, and the cutoff); the stage-3
profile rules then run unchanged with A = ln(max(z, 0) + 0.1) and C = log2 cutoff (s3_profile.profile; include and
force-split from the overrides). The square follows each frame's registration (the stage-2 crop origin).
  roi-shift       the 480 px AF crop moved by dy x the reference AF box height and dx x its width (params dy=..;dx=..,
                  positive down / right; every listed value is tried and reported; sub id <burst>__shift-dy<dy>-dx<dx>)
  roi-point-auto  a grid of TILE px squares (step TILE / 2) over the subject (stage-6 centroid and size, when the subject
                  was found on at least half of the frames; else REGION px around the AF crop); the square whose reading
                  changes most through the burst is used: dynamic range D = ln((z_max + 1) / (z_low + 1)), z_low the median
                  of the lowest third, among squares with z_max >= Z_MIN (a square on the noise floor has no range). Its
                  centre in the reference frame (sensor px) and its offset from the AF box centre (in box heights / widths)
                  are written out for the owner to check. Sub id <burst>__auto.
Outputs: <out>/reread_profile.csv, reread_profile_frames.csv, reread_points.csv (cache: <out>/cache/reread/<burst>.json).
usage: s7_reread.py [--out DIR] [--jobs N]
"""

import argparse
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fdlib as L
import s3_profile as P3

STAGE = 's7'
REREAD_V = L.REREAD_V
CROP = 480
TILE = 240  # sensor px of an auto square (the relative cutoff order holds to 240 px at every ISO; 5ay)
REGION = 1440  # sensor px searched around the AF crop when no subject was found
Z_MIN = 10.0


def planes(path, inf, x0, y0, side):
    from field import rawfeat, regdetail

    win = regdetail.window(path, x0, y0, side).astype(np.float64)
    o = rawfeat.plane_offsets(inf['ph'], (x0, y0))
    g1 = win[o[1][0] :: 2, o[1][1] :: 2] - float(inf['black'][1])
    g2 = win[o[2][0] :: 2, o[2][1] :: 2] - float(inf['black'][2])
    h, w = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
    return g1[:h, :w], g2[:h, :w], ((o[2][0] - o[1][0]) / 2.0, (o[2][1] - o[1][1]) / 2.0)


def clip_origin(inf, x, y, side):
    cl, ct, cw, ch = inf['crop']
    return int(min(max(x, cl), cl + cw - side)) & ~3, int(min(max(y, ct), ct + ch - side)) & ~3


def job(spec):
    from field import rawcrop

    t0 = time.time()
    res = dict(v=REREAD_V, burst_id=spec['burst_id'], sig=spec['sig'], shifts={}, auto=None)
    frames = spec['frames']  # [dict(file, path, x0, y0)] registered frames only
    infs = {f['file']: rawcrop.info(f['path']) for f in frames}
    bh, bw = spec['box_h'], spec['box_w']
    for dy, dx in spec['shifts']:
        rows = []
        for f in frames:
            inf = infs[f['file']]
            x, y = clip_origin(inf, f['x0'] + dx * bw, f['y0'] + dy * bh, CROP)
            g1, g2, d12 = planes(f['path'], inf, x, y, CROP)
            cr = L.cross_readings(g1, g2, d12)
            rows.append(dict(file=f['file'], z=cr['det'] / math.sqrt(max(cr['det_v'], 1e-30)), cut=cr['cut'], x=x, y=y))
        res['shifts'][f'{dy:g},{dx:g}'] = rows
    if spec['auto']:
        cx, cy, side = spec['region']  # region centre in the reference frame (sensor px) and side
        side = int(side) // 4 * 4
        n_t = (side - TILE) // (TILE // 2) + 1
        Z = np.full((len(frames), n_t, n_t), np.nan)
        Cc = np.full((len(frames), n_t, n_t), np.nan)
        for k, f in enumerate(frames):
            inf = infs[f['file']]
            ox, oy = f['x0'] - spec['x_ref'], f['y0'] - spec['y_ref']  # the frame's registration shift
            x, y = clip_origin(inf, cx + ox - side / 2, cy + oy - side / 2, side)
            g1, g2, d12 = planes(f['path'], inf, x, y, side)
            tp = TILE // 2  # plane px of a tile
            for i in range(n_t):
                for j in range(n_t):
                    a, b = i * tp // 2, j * tp // 2
                    s1, s2 = g1[a : a + tp, b : b + tp], g2[a : a + tp, b : b + tp]
                    if s1.shape != (tp, tp):
                        continue
                    cr = L.cross_readings(s1, s2, d12)
                    Z[k, i, j] = cr['det'] / math.sqrt(max(cr['det_v'], 1e-30))
                    Cc[k, i, j] = cr['cut']
        best, best_d = None, -1.0
        rc = spec.get('radius')
        for i in range(n_t):
            for j in range(n_t):
                z = Z[:, i, j]
                if not np.isfinite(z).all() or z.max() < Z_MIN:
                    continue
                tx = cx - side / 2 + j * TILE / 2 + TILE / 2
                ty = cy - side / 2 + i * TILE / 2 + TILE / 2
                if rc is not None and math.hypot(tx - cx, ty - cy) > rc:
                    continue  # inside the subject only
                lo = np.median(np.sort(z)[: max(1, len(z) // 3)])
                d = math.log((z.max() + 1) / (max(lo, 0.0) + 1))
                if d > best_d:
                    best, best_d = (i, j, tx, ty), d
        if best is not None:
            i, j, tx, ty = best
            res['auto'] = dict(
                tile=TILE,
                cx=tx,
                cy=ty,
                dyn=best_d,
                off_dy=(ty - spec['box_cy']) / bh,
                off_dx=(tx - spec['box_cx']) / bw,
                rows=[dict(file=f['file'], z=float(Z[k, i, j]), cut=float(Cc[k, i, j])) for k, f in enumerate(frames)],
                inside_subject=rc is not None,
            )
    res['s'] = round(time.time() - t0, 1)
    return res


def worker_init():
    from field import rawcrop

    rawcrop.THREADS = 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args()
    out = a.out
    F = pd.read_csv(os.path.join(out, 'frames.csv'), low_memory=False)
    B = pd.read_csv(os.path.join(out, 'bursts.csv'), low_memory=False)
    SF = pd.read_csv(os.path.join(out, 'static_frames.csv'))
    plan = L.owner_plan(out, F)
    want = {b: p for b, p in plan.items() if 'roi-shift' in p or 'roi-point-auto' in p}
    d = os.path.join(out, 'cache', 'reread')
    os.makedirs(d, exist_ok=True)
    specs, res = [], {}
    for bid, pl in sorted(want.items()):
        m = L.jload(os.path.join(out, 'cache', 'meas', bid + '.json'))
        if not m or 'ref' not in m:
            L.log(out, STAGE, f'{bid}: no stage-2 measurement (missing source or no AF box): skipped')
            continue
        g = F[F.burst_id == bid].set_index('file')
        mf = [f for f in m['frames'] if f.get('ok') and f.get('x0') is not None]
        ref = m['frames'][m['ref']]
        rbox = (
            [float(v) for v in str(g.loc[ref['file'], 'box']).split(',')]
            if isinstance(g.loc[ref['file'], 'box'], str)
            else None
        )
        if rbox is None:
            continue
        shifts = []
        for o in pl.get('roi-shift', []):
            pp = L.parse_params(o['params'])
            for dy in pp.get('dy', [0.0]):
                for dx in pp.get('dx', [0.0]):
                    shifts.append((dy, dx))
        sub = L.jload(os.path.join(out, 'cache', 'subject', bid + '.json')) or {}
        region, radius = None, None
        x_ref, y_ref = ref['x0'], ref['y0']
        if 'roi-point-auto' in pl:
            sfr = {f['file']: f for f in sub.get('frames') or []}
            rs = sfr.get(ref['file'])
            if sub.get('det_share', 0) >= 0.5 and rs and rs.get('det'):
                from field import rawcrop

                inf = rawcrop.info(g.loc[ref['file'], 'path'], measure=False)
                cl, ct = inf['crop'][:2]
                cx, cy = rs['cx'] + cl, rs['cy'] + ct
                size = rs['size']
                region = (cx, cy, min(REGION, max(3 * TILE, 2.2 * size)))
                radius = max(TILE / 2, size / 2)
            else:
                region = (x_ref + CROP / 2, y_ref + CROP / 2, REGION)
        frames = [dict(file=f['file'], path=g.loc[f['file'], 'path'], x0=f['x0'], y0=f['y0']) for f in mf]
        spec = dict(burst_id=bid, sig=L.burst_sig(list(g.path)) + f'|{shifts}|{region}', frames=frames, shifts=shifts,
                    auto='roi-point-auto' in pl, region=region, radius=radius, x_ref=x_ref, y_ref=y_ref,
                    box_h=rbox[3] - rbox[1], box_w=rbox[2] - rbox[0], box_cx=(rbox[0] + rbox[2]) / 2,
                    box_cy=(rbox[1] + rbox[3]) / 2)  # fmt: skip
        c = L.jload(os.path.join(d, bid + '.json'))
        if c and c.get('v') == REREAD_V and c.get('sig') == spec['sig']:
            res[bid] = c
        else:
            specs.append(spec)
    if specs:
        with Pool(a.jobs, initializer=worker_init) as pool:
            for r in pool.imap_unordered(job, specs):
                L.jdump(r, os.path.join(d, r['burst_id'] + '.json'))
                res[r['burst_id']] = r
    band = dict(zip(B.burst_id, B.band))
    prow, pfrow, pts = [], [], []
    for bid, r in res.items():
        pl = want[bid]
        sfr = {x['file']: x for x in SF[SF.burst_id == bid].to_dict('records')}
        frr = {x['file']: x for x in F[F.burst_id == bid].to_dict('records')}
        variants = [(f'shift-dy{k.split(",")[0]}-dx{k.split(",")[1]}', rows) for k, rows in r['shifts'].items()]
        if r.get('auto'):
            variants.append(('auto', r['auto']['rows']))
            au = r['auto']
            pts.append(dict(burst_id=bid, band=band.get(bid), x=round(au['cx']), y=round(au['cy']), tile=au['tile'],
                            off_dy_box=round(au['off_dy'], 2), off_dx_box=round(au['off_dx'], 2), dyn=round(au['dyn'], 2),
                            inside_subject=au['inside_subject']))  # fmt: skip
        elif 'roi-point-auto' in pl:
            pts.append(dict(burst_id=bid, band=band.get(bid), x=None, note='no square with a usable reading'))
        for name, rows in variants:
            mm = dict(frames=[dict(file=x['file'], ok=1, gd_z=x['z'], cut=x['cut']) for x in rows])
            pr, pf = P3.profile(f'{bid}__{name}', mm, sfr, frr, force='include' in pl, force_split='force-split' in pl)
            for x in pr:
                x.update(burst_id=bid, band=band.get(bid), method=name, version=REREAD_V)
            for x in pf:
                x['burst_id'] = bid
            prow += pr
            pfrow += pf
    pd.DataFrame(prow).to_csv(os.path.join(out, 'reread_profile.csv'), index=False)
    pd.DataFrame(pfrow).to_csv(os.path.join(out, 'reread_profile_frames.csv'), index=False)
    pd.DataFrame(pts).to_csv(os.path.join(out, 'reread_points.csv'), index=False)
    P = pd.DataFrame(prow)
    L.log(out, STAGE, f'SUMMARY reread (agent, {REREAD_V}): {len(res)} bursts, ' + (', '.join(
        f'{m} {c}' for m, c in zip(P.sub_id, P.cls)) if len(P) else 'none'))  # fmt: skip


if __name__ == '__main__':
    main()
