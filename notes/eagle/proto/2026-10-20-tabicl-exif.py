#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). EXIF / maker-note readings of every frame of the pair crops.
"""Reads, per frame of the Pair Rating bursts of the sets named (the same --set / --root arguments as 2026-10-19-m14-score.py)
or of an explicit path list (--paths file, one CR3 per line), the camera data the TabICL study uses: ISO, f-number, focal
length, shutter, focus distance fd_mm (tag 0x4058 through meta.focus_mm), focus mode, image stabilisation, compression
(Quality: C-RAW or lossless), shutter mode, the AF area (size of the box that is measured, JPEG px, and the number of AF points),
the image size. From the file only (fastframe / pairscore.frame_row, read only), no body table.
Labels: none read (the frame lists of the pick copies only).
usage: tabicl-exif.py --set H=picks.csv ... --root SET=DIR ... --out exif.json   |   tabicl-exif.py --paths list.txt --out exif.json"""

import argparse
import json
import os
import sys

REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def read(path):
    from field import fastframe, frame, meta, pairscore, tjdec

    row, jpg, box, _origin = pairscore.frame_row(path)
    e, _head, _jpg = fastframe._meta(path, os.path.basename(path), False)
    W, H = row['img_w'], row['img_h']
    boxes = meta.af_boxes(e, W, H)
    out = {
        k: row.get(k)
        for k in (
            'iso',
            'fnum',
            'fl',
            'exp_s',
            'fd_mm',
            'FocusMode',
            'ImageStabilization',
            'Quality',
            'ShutterMode',
            'Model',
        )
    }
    out.update(
        img_w=W,
        img_h=H,
        n_af=len(boxes),
        box_w=None if box is None else box[2] - box[0],
        box_h=None if box is None else box[3] - box[1],
    )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--paths')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = {}
    if a.paths:
        for p in open(a.paths).read().split('\n'):
            p = p.strip()
            if p:
                try:
                    out[p] = read(p)
                except Exception as ex:
                    out[p] = dict(error=str(ex))
    else:
        import validate as V

        for spec in a.set:
            sname, path = spec.split('=', 1)
            for (key, crop), g in V.read_picks(path, sname).items():
                ck = f'{sname}|{key}|{crop}'
                rows = []
                for n in g['names']:
                    p = V.find(a.root, key, n, sname)
                    try:
                        rows.append(read(p) if p else dict(error='missing'))
                    except Exception as ex:
                        rows.append(dict(error=str(ex)))
                out[ck] = dict(names=g['names'], rows=rows)
            print('done', sname, flush=True)
    json.dump(out, open(a.out, 'w'))


if __name__ == '__main__':
    main()
