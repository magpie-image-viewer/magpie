# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code. Reads CR3s read only.
"""Stage fetch: per frame, the seed, the reach, one decode of the grown window (rawgate._noise_read with the grown window as the
box), the detector mask, and the time of a box-only decode for the cost check -> <ZR_OUT>/cache/<set>_<file>.pkl.

  zr_fetch.py [index ...]   rows of meta.pkl (all when none given)

The seed is the AF tracking area (centre cx, cy and size w, h in embedded-JPEG px, the mapping verified in t1_trk.py) when its
record is present, AFDetectedParts holds Eye or Face and the area lies inside the image; else the AF box. L_box is the long
side of the seed box (design 5.3); the grown window is the bounding box of seed and disc(c0, R) plus 24 px."""

import math
import os
import pickle
import sys
import time

import numpy as np

import zr_core as Z
from field import cr3, rawgate, subject

OUT = os.environ['ZR_OUT']
DET_CTX = 12.0  # detector crop: the seed centre +- DET_CTX * L_box, united with the window
GAP_MAX = 0.25  # largest distance of the picked mask from the seed centre, L_box
PAD = 24  # px around the reach disc in the decoded window


def seed_of(m):
    """(seed_rect, c0, kind) of a frame's metadata dict: the tracking area when valid and on a face or eye, else the AF box"""
    b = m['box']
    trk = m['trk']
    if trk is not None and ('Eye' in m['parts'] or 'Face' in m['parts']):
        cx, cy, w, h = trk
        r = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
        if w > 0 and h > 0 and r[0] >= 0 and r[1] >= 0 and r[2] <= m['img_w'] and r[3] <= m['img_h']:
            return r, (cx, cy), 'tracking'
    return tuple(float(v) for v in b), ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), 'box'


def fetch(m):
    seed, c0, kind = seed_of(m)
    L = max(seed[2] - seed[0], seed[3] - seed[1])
    R, r_depth, unchecked = Z.reach(L, m['fl'], m['fnum'], m['fd_mm'], m['pitch_um'])
    W, H = m['img_w'], m['img_h']
    win = (max(0, int(min(seed[0], c0[0] - R) - PAD)), max(0, int(min(seed[1], c0[1] - R) - PAD)),
           min(W, int(max(seed[2], c0[0] + R) + PAD)), min(H, int(max(seed[3], c0[1] + R) + PAD)))  # fmt: skip
    box = m['box']
    out = dict(seed=seed, c0=c0, kind=kind, L=L, R=R, r_depth=r_depth, unchecked=unchecked, window_img=win)
    # box-only decode (cost baseline) twice, the grown window once; the second box decode is the warm one
    t = {}
    row_box = dict(af_boxes=','.join(str(int(v)) for v in box), af_mode='single')
    for nm, row in (
        ('box0', row_box),
        ('grown', dict(af_boxes=','.join(str(v) for v in win), af_mode='single')),
        ('box', row_box),
    ):
        t0 = time.perf_counter()
        rd = rawgate._noise_read(m['path'], row)
        t[nm] = dict(total=time.perf_counter() - t0, decode=rd['ms_decode'] / 1e3, noise=rd['ms_noise'] / 1e3)
        if nm == 'grown':
            g = rd
    inf = g['inf']
    out.update(win=g['win'].astype(np.uint16), window=g['window'], ph=inf['ph'], black=inf['black'], white=inf['white'], crop=inf['crop'],
               obv=np.asarray(g['obv'], float), a=float(g['est']['a']), est={k: g['est'][k] for k in ('a', 'a_se', 'n_bins', 'contam')}, time=t)  # fmt: skip
    # detector mask under the seed (Nearest Subject: anchor = the seed)
    t0 = time.perf_counter()
    _, jpg = cr3.read_cr3(m['path'])
    det = None
    if subject.available():
        h = DET_CTX * L
        R = (max(0, int(min(win[0], c0[0] - h))), max(0, int(min(win[1], c0[1] - h))),
             min(W, int(max(win[2], c0[0] + h))), min(H, int(max(win[3], c0[1] + h))))  # fmt: skip
        dets = [d for d in subject._run_region(jpg, R, subject.REFINE_LONG) if d['mask'] is not None]
        if dets:
            gaps = [subject._mask_gap(d, c0) for d in dets]
            j = min(range(len(dets)), key=lambda q: (round(gaps[q]), -dets[q]['conf']))
            if gaps[j] <= GAP_MAX * L:  # the detector instance under the seed (a mask within GAP_MAX * L of its centre)
                d = dets[j]
                det = dict(
                    box=tuple(float(v) for v in d['box']),
                    conf=float(d['conf']),
                    cls=d.get('cls'),
                    mask=np.asarray(d['mask'], bool),
                    gap=gaps[j],
                    n=len(dets),
                )
    out['det'] = det
    out['t_det'] = time.perf_counter() - t0
    return out


if __name__ == '__main__':
    R = pickle.load(open(os.path.join(OUT, 'meta.pkl'), 'rb'))
    os.makedirs(os.path.join(OUT, 'cache'), exist_ok=True)
    idx = [int(v) for v in sys.argv[1:]] or range(len(R))
    for i in idx:
        m = R[i]
        f = os.path.join(OUT, 'cache', '%s_%s.pkl' % (m['set'], m['file']))
        if os.path.exists(f):
            continue
        t0 = time.perf_counter()
        try:
            o = fetch(m)
        except Exception as e:  # keep going: the frame is reported as a failure
            o = dict(error='%s: %s' % (type(e).__name__, e))
        pickle.dump(o, open(f, 'wb'))
        print(
            i,
            m['set'],
            m['file'],
            o.get('error')
            or 'win %s R %.0f t %.1fs det %s'
            % (o['win'].shape, o['R'], time.perf_counter() - t0, o['det'] and o['det']['cls']),
            flush=True,
        )
