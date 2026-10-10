"""THROWAWAY: log the detector calls and the association (track._pick_det) of the m_fast Detector Tracker on chosen
frames of burst 68: python debug_gate.py 1262 1273 (no Seed Merge, forward pass from the seed 1232 only matters)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

os.environ['MAGPIE_MODELS'] = c.MODELS
os.environ['MAGPIE_SUBJECT_MODEL'] = c.MODELS + '/yolo11m-seg.onnx'
os.environ['MAGPIE_DET_MODE'] = 'fast'
from field import cr3, track, tjdec

want = {int(a) for a in sys.argv[1:]}
ns = list(range(c.FIRST, c.LAST + 1))
jp = {n: cr3.read_cr3(c.path_of(n))[1] for n in ns}
who = {id(jp[n]): n for n in ns}
W, H = tjdec.header(jp[ns[0]])[:2]
od, op = track.detections, track._pick_det
cur = {}


def det(jpg, R):
    d = od(jpg, R)
    cur['n'] = who[id(jpg)]
    if cur['n'] in want:
        print(
            cur['n'],
            'detections in R',
            [int(v) for v in R],
            [([int(v) for v in x['box']], x['cls'], round(float(x['conf']), 2)) for x in d],
        )
    return d


def pick(dets, refs, bw, bh, coast, cls):
    r = op(dets, refs, bw, bh, coast, cls)
    if cur.get('n') in want:
        print(
            '   _pick_det refs',
            [[int(v) for v in x] for x in refs],
            'prev box side',
            int(bw),
            int(bh),
            'area',
            int(bw * bh),
            'coast',
            coast,
            '->',
            r and [int(v) for v in r['box']],
        )
        for d in dets:
            b = d['box']
            print(
                '     det',
                [int(v) for v in b],
                'area/prev',
                round((b[2] - b[0]) * (b[3] - b[1]) / (bw * bh), 2),
                'iou refs',
                [round(track.iou(b, x), 2) for x in refs],
            )
    return r


track.detections, track._pick_det = det, pick
track.track(lambda i: (jp[ns[i]], W, H), len(ns), 0, [2682, 1635, 3520, 2288], nn=True, merge=False)
