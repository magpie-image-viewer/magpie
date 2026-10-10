# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code.
"""Metadata of the spike frames: AF box, AF tracking area, detected parts, focus distance, focal length, aperture.

  zr_meta.py            writes <ZR_OUT>/meta.pkl for the 24 spot-9 and 50 round-7 (rescue + noedge_none) frames

Rows: dict per (set, file) with `path`, `set` ('s9' or 'r7'), `stratum`, `burst`, the strata.csv columns, and the metadata
`box` (AF box, x0 y0 x1 y1 in image px), `trk` (AFTrackingArea x0 y0 w h in image px, or None), `parts`, `target`, `fd_mm`,
`fl`, `fnum`, `img_w`, `img_h`, `ori`."""

import csv
import math
import os
import pickle

from field import cr3, fastmeta, meta, optics

SCR = os.environ['MAGPIE_SCRATCH']
OUT = os.environ['ZR_OUT']


def read_meta(path):
    """metadata dict of one CR3 (no image decode)"""
    head = cr3.read_head(path)
    e, _ = fastmeta.get(None, os.path.basename(path), head, extra=True, path=path)
    W, H = int(e['AFImageWidth']), int(e['AFImageHeight'])
    boxes = meta.af_boxes(e)
    trk = None
    s = str(e.get('AFTrackingArea') or '').split()
    if len(s) == 4:
        try:
            trk = tuple(float(v) for v in s)
        except ValueError:
            trk = None
    fd, src = meta.focus_mm(e)
    diag = e.get('FocalPlaneDiagonal') or optics.sensor_diag_of(head, None, W, H)
    pitch = optics.pitch_from_diag(diag, W, H)

    def f(k):
        try:
            return float(str(e.get(k)).split()[0])
        except (TypeError, ValueError, IndexError):
            return float('nan')

    return dict(
        boxes=boxes, trk=trk, parts=str(e.get('AFDetectedParts') or ''), target=str(e.get('AFTrackingTarget') or ''),
        fd_mm=fd, fd_src=src, fl=f('FocalLength'), fnum=f('FNumber'), img_w=W, img_h=H,
        ori=str(e.get('Orientation') or ''), iso=f('ISO'), pitch_um=pitch,
    )  # fmt: skip


def rows():
    out = []
    d9 = os.path.join(SCR, 'spot9', 'round')
    for r in csv.DictReader(open(os.path.join(d9, 'strata.csv'))):
        r['set'], r['path'] = 's9', r['source']
        out.append(r)
    d7 = os.path.join(SCR, 'rater7')
    for r in csv.DictReader(open(os.path.join(d7, 'strata.csv'))):
        if r['stratum'] in ('rescue', 'noedge_none'):
            r['set'], r['path'] = 'r7', os.path.join(d7, 'work', 'links', r['tag'], r['file'])
            out.append(r)
    return out


if __name__ == '__main__':
    R = rows()
    for r in R:
        r.update(read_meta(r['path']))
        r['box'] = tuple(int(v) for v in r['box'].split(','))
    os.makedirs(OUT, exist_ok=True)
    pickle.dump(R, open(os.path.join(OUT, 'meta.pkl'), 'wb'))
    print(len(R), 'rows')
    for r in R[:3] + R[24:27]:
        print(
            r['set'],
            r['file'],
            r['ori'],
            r['box'],
            r['trk'],
            r['boxes'],
            r['parts'],
            r['target'],
            r['fd_mm'],
            r['fl'],
            r['fnum'],
            r['img_w'],
            r['img_h'],
        )
