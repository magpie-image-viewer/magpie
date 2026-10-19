#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Sharpness bias, the Subject ROI of each AF-box window.
"""The Subject ROI of a frame as the runtime builds it (subject.segment_box on the frame's camera AF box, subject_cpu.full_mask,
roi.candidates: the detector's mask dilated by 16 px, geometry check), put on the green-plane grid of the frame's saved AF-box
window (plane px (i, j) sits at sensor (ox + 2 j, oy + 2 i), JPEG px = sensor - crop offset). Written as <roi dir>/<npz name> with
key roi (bool, rows // 2 x cols // 2 of the window) and the ROI's cover of the AF box. Pass 2 (sb-readings.py --roi) then reads
the class map and every reading inside the mask.

Approximation (stated in the note): the runtime's Subject target scores the ROI's own bounding box; here the ROI is cut to the AF-
box window that pass 1 saved, so a subject that reaches outside the AF box is read on its part inside it.

Labels: none read here. The detector is a model, not a label.
usage: sb-roi.py --scores scores.json --npz DIR --out ROIDIR [--root SET=DIR ...] [--workers 4] [--only S]"""

import argparse
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def plane_roi(z, md):
    """the ROI mask md (x0, y0, x1, y1, bool array; JPEG px) on the plane grid of the window of npz z"""
    win = z['win']
    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    ox, oy = (int(round(float(v))) for v in z['origin'])
    cl, ct = (int(v) for v in z['crop'])
    x0, y0, x1, y1, m = md
    jj, ii = np.meshgrid(np.arange(W2), np.arange(H2))
    X = ox + 2 * jj - cl - x0
    Y = oy + 2 * ii - ct - y0
    ok = (X >= 0) & (X < x1 - x0) & (Y >= 0) & (Y < y1 - y0)
    out = np.zeros((H2, W2), bool)
    out[ok] = np.asarray(m, bool)[Y[ok], X[ok]]
    return out


def one(job):
    path, box, npz_dir, fn, out_dir = job
    from field import pairscore, roi, subject, subject_cpu

    try:
        row, jpg, _box, _crop = pairscore.frame_row(path)
        W, H = int(row['img_w']), int(row['img_h'])
        seg = subject.segment_box(jpg, tuple(int(v) for v in box), W, H)
        if seg is None:
            seg = subject.find_subject(jpg, tuple(int(v) for v in box), None, W, H)
        if seg is None:
            return fn, dict(state='nodet')
        cand = roi.candidates(subject_cpu.full_mask(seg), W, H)['subject']
        if cand is None:
            return fn, dict(state='geom', cls=seg.get('cls'))
        z = np.load(os.path.join(npz_dir, fn))
        pr = plane_roi(z, cand['mask'])
        bx = [int(v) for v in box]
        x0, y0, x1, y1, m = cand['mask']
        a, b = max(bx[0], x0), max(bx[1], y0)
        c, d = min(bx[2], x1), min(bx[3], y1)
        inside = int(m[b - y0 : d - y0, a - x0 : c - x0].sum()) if c > a and d > b else 0
        cover = inside / max((bx[2] - bx[0]) * (bx[3] - bx[1]), 1)
        np.savez_compressed(os.path.join(out_dir, fn), roi=pr, cover=cover, cls=int(seg.get('cls') or -1))
        return fn, dict(state='ok', cover=cover, plane_share=float(pr.mean()), cls=seg.get('cls'), conf=seg.get('conf'))
    except Exception as e:
        return fn, dict(state='error', error=repr(e))


def main():
    import validate as V

    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--only', default=None)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    cache = json.load(open(a.scores))
    jobs = []
    for ck, e in cache.items():
        if a.only and not any(s in ck for s in a.only.split(',')):
            continue
        sname, key = ck.split('|')[:2]
        for k, fr in enumerate(e['frames']):
            if not fr.get('npz') or not fr.get('box'):
                continue
            p = e['paths'][k] if os.path.isabs(e['paths'][k]) else V.find(a.root, key, e['names'][k], sname)
            if p is None:
                continue
            jobs.append((p, fr['box'], a.npz, fr['npz'], a.out))
    print(f'{len(jobs)} frames', flush=True)
    log = {}
    with Pool(a.workers) as pool:
        for i, (fn, r) in enumerate(pool.imap_unordered(one, jobs, chunksize=2)):
            log[fn] = r
            if (i + 1) % 50 == 0:
                print(i + 1, flush=True)
    json.dump(log, open(os.path.join(a.out, 'roi_log.json'), 'w'), indent=0)
    from collections import Counter

    print(Counter(v['state'] for v in log.values()), flush=True)


if __name__ == '__main__':
    main()
