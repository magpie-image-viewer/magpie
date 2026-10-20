#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 6 (eagle 2026-10-22, research code): subject-ROI rescreen of rejected bursts (SROI_V).

The owner's idea: a burst rejected on its camera AF box may still be usable when its subject does not move much; measure the
sharpness inside the subject mask instead. Every class here is an AGENT label; the AF-box verdict of stage 3 is kept.

Candidates: the bursts named with action subject-roi in <out>/overrides.csv (HUMAN), plus every burst of class
rejected-low-contrast, rejected-disagree or rejected-other (never the motion pool) for the proposal.

Per burst (cached in <out>/cache/subject/<burst_id>.json, keyed by SROI_V, the detector's version and the frame list):
  mask      the runtime's subject path (field/subject.find_subject: YOLO11m-seg near the frame's camera AF box, refined on a
            tight crop; the detector mode of MAGPIE_DET_MODE, 'exact' when unset), per frame, in JPEG px
  movement  against the reference frame (the AF-box profile's best frame, else the middle one):
              det_share  frames with a subject
              iou_med / iou_min  mask shape IoU after moving the centroids together (posture, wings, head turns)
              size_ratio  largest over smallest sqrt(mask area) (distance or posture change)
              move_raw  largest centroid move over the subject size (sqrt area)
              move_res  the same after the frame's framing shift (stage-2 coarse JPEG shift) is removed (subject against
                        the scene; it reads 0 when the subject itself fills the coarse window)
  proposal  det_share >= DET_SHARE, iou_med >= IOU_MED, iou_min >= IOU_MIN, size_ratio <= SIZE_MAX, move_res <= MOVE_MAX
  rescreen  (proposed or listed) the reference frame's mask, moved to each frame's centroid (one area for the whole burst),
            feathered (3 box blurs of radius FEATHER plane px: the mask's own edge stays below the detail band), is the
            window of the G1 x G2 readings (fdlib.cross_readings with weight): detail z = sum Re X / sqrt(sum Im^2 X) in
            the detail band and the cutoff. Then the stage-3 profile rules (s3_profile.profile) run on them unchanged: A =
            ln(max(z, 0) + 0.1) in place of Green Detail (the A scale is borrowed from Green Detail; not calibrated for
            this reading), C = the masked cutoff, the same fd_mm front / back rule.
Outputs: <out>/subject_moves.csv (one row per candidate), <out>/subject_profile.csv and subject_profile_frames.csv (the
rescreen, sub ids <burst_id>__sroi[__front|__back]). Stage 4 files them: <band>/subject-roi-candidates/<burst_id>/ (all
frames of a proposal) and <band>/clean-subject/<sub_id>/ (rescreen passed, pending the owner's confirmation).
usage: s6_subject.py [--out DIR] [--jobs N]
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

STAGE = 's6'
PROPOSE_FROM = ('rejected-low-contrast', 'rejected-disagree', 'rejected-other')
DET_SHARE, IOU_MED, IOU_MIN, SIZE_MAX, MOVE_MAX = 0.75, 0.80, 0.60, 1.30, 0.25
WIN_MIN, WIN_MAX = 256, 1024  # sensor px of the measured window around the subject
FEATHER = 8  # plane px


def _full_mask(r):
    """the detection's mask resized to its box (bool, box px), or the filled box when the model gives no mask"""
    x0, y0, x1, y1 = r['box']
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    m = r.get('mask')
    if m is None:
        return np.ones((h, w), bool)
    m = np.asarray(m, bool)
    iy = np.minimum((np.arange(h) * m.shape[0] / h).astype(int), m.shape[0] - 1)
    ix = np.minimum((np.arange(w) * m.shape[1] / w).astype(int), m.shape[1] - 1)
    return m[iy][:, ix]


def _centred_iou(a, b, step=4):
    """IoU of two box masks after moving their centroids together (sampled every step px)"""
    a, b = a[::step, ::step], b[::step, ::step]
    ya, xa = np.nonzero(a)
    yb, xb = np.nonzero(b)
    if not len(ya) or not len(yb):
        return math.nan
    oy, ox = round(ya.mean() - yb.mean()), round(xa.mean() - xb.mean())
    H = max(a.shape[0], b.shape[0] + abs(oy)) + abs(oy) + 2
    W = max(a.shape[1], b.shape[1] + abs(ox)) + abs(ox) + 2
    A = np.zeros((H, W), bool)
    B = np.zeros((H, W), bool)
    py, px = abs(oy) + 1, abs(ox) + 1
    A[py : py + a.shape[0], px : px + a.shape[1]] = a
    B[py + oy : py + oy + b.shape[0], px + ox : px + ox + b.shape[1]] = b
    u = (A | B).sum()
    return float((A & B).sum() / u) if u else math.nan


def burst_job(item):
    """pool worker: one candidate burst -> result dict (movement, per-frame subject readings)"""
    from field import cr3, rawcrop, rawfeat, regdetail, subject, tjdec

    spec = item
    t0 = time.time()
    frames = spec['frames']
    dets = []
    prev = None
    last_box = None
    for f in frames:
        inf = rawcrop.info(f['path'], measure=False)
        cl, ct = inf['crop'][:2]
        box = None
        if f['box'] is not None:
            b = f['box']
            box = (b[0] - cl, b[1] - ct, b[2] - cl, b[3] - ct)
        use = box or last_box
        r = None
        if use is not None:
            try:
                _h, jpg = cr3.read_cr3(f['path'])
                W, H, _ = tjdec.header(jpg)
                r = subject.find_subject(jpg, use, prev, W, H)
            except Exception as ex:  # an unreadable JPEG or a detector failure: no subject for this frame
                r = dict(error=repr(ex)[:80])
        prev = box
        if r is not None and 'box' in r:
            m = _full_mask(r)
            ys, xs = np.nonzero(m)
            last_box = r['box']
            dets.append(dict(box=r['box'], conf=r['conf'], cls=r.get('cls'), mask=m, cy=r['box'][1] + ys.mean(),
                             cx=r['box'][0] + xs.mean(), area=float(m.sum())))  # fmt: skip
        else:
            dets.append(None)
    n = len(frames)
    ok = [k for k, d in enumerate(dets) if d is not None and d['area'] > 0]
    out = dict(v=L.SROI_V, det_v=subject.version(), burst_id=spec['burst_id'], sig=spec['sig'], n=n, n_det=len(ok))
    if not ok:
        out.update(det_share=0.0)
        return out
    ref = spec['ref'] if spec['ref'] in ok else ok[len(ok) // 2]
    R = dets[ref]
    size = math.sqrt(R['area'])
    shifts = spec['shifts']
    rows = []
    for k in range(n):
        d = dets[k]
        row = dict(file=os.path.basename(frames[k]['path']), det=int(d is not None))
        if d is not None:
            sx, sy = shifts[k] if shifts[k] is not None else (math.nan, math.nan)
            mv = math.hypot(d['cx'] - R['cx'], d['cy'] - R['cy'])
            mr = math.hypot(d['cx'] - R['cx'] - sx, d['cy'] - R['cy'] - sy) if math.isfinite(sx) else math.nan
            row.update(conf=d['conf'], cls=d['cls'], cx=d['cx'], cy=d['cy'], size=math.sqrt(d['area']),
                       iou=_centred_iou(d['mask'], R['mask']), move_raw=mv / size, move_res=mr / size)  # fmt: skip
        rows.append(row)
    D = pd.DataFrame(rows)
    dd = D[D.det == 1]
    out.update(
        ref=ref,
        det_share=len(ok) / n,
        iou_med=float(dd.iou.median()),
        iou_min=float(dd.iou.min()),
        size_ratio=float(dd['size'].max() / dd['size'].min()),
        move_raw=float(dd.move_raw.max()),
        move_res=float(np.nanmax(dd.move_res)) if dd.move_res.notna().any() else math.nan,
        cls=int(pd.Series([d['cls'] for d in dets if d is not None]).mode().iloc[0]),
        subject_px=size,
    )
    prop = bool(out['det_share'] >= DET_SHARE and out['iou_med'] >= IOU_MED and out['iou_min'] >= IOU_MIN
                and out['size_ratio'] <= SIZE_MAX and (not math.isfinite(out['move_res']) or out['move_res'] <= MOVE_MAX))  # fmt: skip
    out['proposed'] = prop
    # ---- rescreen inside the subject mask (proposed or listed by the owner)
    if prop or spec['listed']:
        Rm = R['mask']
        ry, rx = np.nonzero(Rm)
        rcy, rcx = ry.mean(), rx.mean()  # centroid inside the reference box (box px)
        for k in ok:
            d = dets[k]
            path = frames[k]['path']
            try:
                inf = rawcrop.info(path)
                cl, ct = inf['crop'][:2]
                side = int(min(WIN_MAX, max(WIN_MIN, 1.1 * max(Rm.shape)))) // 4 * 4
                cxs, cys = d['cx'] + cl, d['cy'] + ct  # sensor px
                x0 = int(min(max(cxs - side / 2, cl), cl + inf['crop'][2] - side)) & ~3
                y0 = int(min(max(cys - side / 2, ct), ct + inf['crop'][3] - side)) & ~3
                win = regdetail.window(path, x0, y0, side).astype(np.float64)
                o = rawfeat.plane_offsets(inf['ph'], (x0, y0))
                g1 = win[o[1][0] :: 2, o[1][1] :: 2] - float(inf['black'][1])
                g2 = win[o[2][0] :: 2, o[2][1] :: 2] - float(inf['black'][2])
                h, w = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
                g1, g2 = g1[:h, :w], g2[:h, :w]
                # the reference mask placed with its centroid on this frame's centroid, sampled at the G1 positions
                yy = y0 + o[1][0] + 2 * np.arange(h) - ct  # JPEG px
                xx = x0 + o[1][1] + 2 * np.arange(w) - cl
                my = np.round(yy - d['cy'] + rcy).astype(int)
                mx = np.round(xx - d['cx'] + rcx).astype(int)
                vy = (my >= 0) & (my < Rm.shape[0])
                vx = (mx >= 0) & (mx < Rm.shape[1])
                mp = np.zeros((h, w))
                mp[np.ix_(vy, vx)] = Rm[np.ix_(my[vy], mx[vx])]
                wt = mp
                for _ in range(3):
                    wt = L.box_blur(wt, FEATHER)
                d12 = ((o[2][0] - o[1][0]) / 2.0, (o[2][1] - o[1][1]) / 2.0)
                cr = L.cross_readings(g1, g2, d12, weight=wt)
                rows[k].update(sz=cr['det'] / math.sqrt(max(cr['det_v'], 1e-30)), cut=cr['cut'], mask_share=float(mp.mean()),
                               win=side)  # fmt: skip
            except Exception as ex:
                rows[k]['read_error'] = repr(ex)[:120]
    out['frames'] = rows
    out['s'] = round(time.time() - t0, 1)
    return out


def worker_init():
    from field import rawcrop

    rawcrop.THREADS = 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args()
    out = a.out
    os.environ.setdefault('MAGPIE_ORT_THREADS', str(max(1, 12 // max(1, a.jobs))))
    from field import subject

    if not subject.available():
        L.log(out, STAGE, 'SUMMARY subject detector not available (model or onnxruntime missing): stage skipped')
        return
    det_v = subject.version()
    F = pd.read_csv(os.path.join(out, 'frames.csv'), low_memory=False)
    B = pd.read_csv(os.path.join(out, 'bursts.csv'), low_memory=False)
    PR = pd.read_csv(os.path.join(out, 'profile.csv'))
    SF = pd.read_csv(os.path.join(out, 'static_frames.csv'))
    plan = L.owner_plan(out, F)
    listed = {b for b, p in plan.items() if 'subject-roi' in p}
    cand = set(PR[PR.cls.isin(PROPOSE_FROM)].burst_id) | listed
    d = os.path.join(out, 'cache', 'subject')
    os.makedirs(d, exist_ok=True)
    jobs, res = [], {}
    for bid in sorted(cand):
        g = F[F.burst_id == bid].sort_values('i')
        paths = list(g.path)
        sig = L.burst_sig(paths)
        cp = os.path.join(d, bid + '.json')
        c = L.jload(cp)
        if c is not None and c.get('v') == L.SROI_V and c.get('det_v') == det_v and c.get('sig') == sig:
            measured = any('sz' in f for f in c.get('frames') or [])
            if bid not in listed or measured or not c.get('n_det'):  # a newly listed burst gets its mask readings
                res[bid] = c
                continue
        if not (g.reachable == 1).all():
            res[bid] = dict(burst_id=bid, missing=True)
            continue
        m = L.jload(os.path.join(out, 'cache', 'meas', bid + '.json')) or {}
        mf = {f['file']: f for f in m.get('frames') or []}
        pr = PR[PR.burst_id == bid]
        best = pr.best.iloc[0] if len(pr) and isinstance(pr.best.iloc[0], str) else None
        files = list(g.file)
        ref = files.index(best) if best in files else len(files) // 2
        shifts = []
        for f in files:
            x = mf.get(f) or {}
            shifts.append((x['dx'], x['dy']) if x.get('ok') and x.get('dx') is not None else None)
        frames = [dict(path=p, box=[float(v) for v in bx.split(',')] if isinstance(bx, str) and bx else None)
                  for p, bx in zip(g.path, g.box)]  # fmt: skip
        jobs.append(dict(burst_id=bid, sig=sig, frames=frames, ref=ref, shifts=shifts, listed=bid in listed))
    t0 = time.time()
    nf = sum(len(j['frames']) for j in jobs)
    if jobs:
        with Pool(a.jobs, initializer=worker_init) as pool:
            for k, r in enumerate(pool.imap_unordered(burst_job, jobs)):
                L.jdump(r, os.path.join(d, r['burst_id'] + '.json'))
                res[r['burst_id']] = r
                if k % 20 == 0 or k == len(jobs) - 1:
                    L.log(out, STAGE, f'subject {k + 1}/{len(jobs)} {r["burst_id"]}: {r.get("n_det")}/{r.get("n")} found, '
                          f'{r.get("s")} s')  # fmt: skip
    dt = time.time() - t0
    L.log(
        out,
        STAGE,
        f'detect: {len(jobs)} bursts, {nf} frames in {dt:.0f} s ({nf / max(dt, 1e-9):.1f} frames/s), {det_v}',
    )
    # ---- tables and the rescreen
    band = dict(zip(B.burst_id, B.band))
    af_cls = PR.groupby('burst_id').cls.agg(lambda s: ';'.join(sorted(set(s)))).to_dict()
    mrows, prows, pfrows = [], [], []
    for bid, r in res.items():
        base = dict(burst_id=bid, band=band.get(bid), af_class=af_cls.get(bid, ''), listed=bid in listed, version=L.SROI_V,
                    det_v=r.get('det_v'))  # fmt: skip
        if r.get('missing'):
            mrows.append(dict(base, status='missing-source'))
            continue
        mrows.append(dict(base, status='measured', **{k: r.get(k) for k in ('n', 'n_det', 'det_share', 'iou_med', 'iou_min',
                     'size_ratio', 'move_raw', 'move_res', 'cls', 'subject_px', 'proposed')}))  # fmt: skip
        fr = r.get('frames') or []
        if not any('sz' in f for f in fr):
            continue
        mm = dict(
            frames=[dict(file=f['file'], ok=int('sz' in f), gd_z=f.get('sz'), cut=f.get('cut', math.nan)) for f in fr]
        )
        mm['frames'] = [x if x['ok'] else dict(file=x['file'], ok=0) for x in mm['frames']]
        sfr = {x['file']: x for x in SF[SF.burst_id == bid].to_dict('records')}
        frr = {x['file']: x for x in F[F.burst_id == bid].to_dict('records')}
        pl = plan.get(bid, {}) if bid in listed else {}
        rows, frows = P3.profile(bid + '__sroi', mm, sfr, frr, force='include' in pl, force_split='force-split' in pl)
        for x in rows:
            x.update(burst_id=bid, band=band.get(bid), version=L.SROI_V, det_v=r.get('det_v'), listed=bid in listed,
                     proposed=r.get('proposed'), af_class=af_cls.get(bid, ''),
                     sroi_class={'clean': 'clean-subject', 'owner-included': 'owner-included'}.get(x['cls'], 'subject-roi-' + x['cls']))  # fmt: skip
        for x in frows:
            x['burst_id'] = bid
        prows += rows
        pfrows += frows
    MV = pd.DataFrame(mrows)
    MV.to_csv(os.path.join(out, 'subject_moves.csv'), index=False)
    PP = pd.DataFrame(prows)
    PP.to_csv(os.path.join(out, 'subject_profile.csv'), index=False)
    pd.DataFrame(pfrows).to_csv(os.path.join(out, 'subject_profile_frames.csv'), index=False)
    prop = MV[MV.get('proposed', pd.Series(dtype=bool)).fillna(False).astype(bool)] if len(MV) else MV
    L.log(out, STAGE, f'SUMMARY subject-ROI (agent, {L.SROI_V}, {det_v}): {len(MV)} candidates, {len(prop)} proposed, '
          f'{int(MV.listed.sum()) if len(MV) else 0} listed by the owner; rescreen: '
          + (', '.join(f'{k} {v}' for k, v in PP.sroi_class.value_counts().items()) if len(PP) else 'none'))  # fmt: skip


if __name__ == '__main__':
    main()
