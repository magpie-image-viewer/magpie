# THROWAWAY research code (part-stage spike, 2026-10-11). Not runtime code.
"""Scan the maker notes of folders of CR3s into one pickle: the camera's own eye / face / body target and its tracking area.

  python ps_scan.py OUT.pkl DIR [DIR ...]

Rows: dict(path, folder, file, target, parts, trk (cx, cy, w, h in AF-image px, or None), box (first AF box), W, H, ori, area_mode).
Read only: the CR3 heads are read, nothing is written next to them."""

import os
import pickle
import sys

from field import cr3, fastmeta, meta


def main(out, dirs):
    rows = []
    for d in dirs:
        for f in sorted(os.listdir(d)):
            if not f.lower().endswith('.cr3'):
                continue
            p = os.path.join(d, f)
            try:
                e, _ = fastmeta.get(None, f, cr3.read_head(p), extra=True, path=p)
            except Exception as ex:
                print('skip', p, str(ex)[:80])
                continue
            s = str(e.get('AFTrackingArea') or '').split()
            trk = None
            if len(s) == 4:
                try:
                    trk = tuple(float(v) for v in s)
                except ValueError:
                    pass
            bx = meta.af_boxes(e)
            rows.append(
                dict(
                    path=p,
                    folder=os.path.basename(d.rstrip('/')),
                    file=f,
                    target=str(e.get('AFTrackingTarget')),
                    parts=str(e.get('AFDetectedParts')),
                    trk=trk,
                    box=tuple(bx[0]) if bx else None,
                    W=int(e.get('AFImageWidth') or 0),
                    H=int(e.get('AFImageHeight') or 0),
                    ori=str(e.get('Orientation')),
                    area_mode=str(e.get('AFAreaMode')),
                )
            )
    pickle.dump(rows, open(out, 'wb'))
    import collections

    c = collections.Counter((r['folder'], r['target']) for r in rows)
    for k, v in sorted(c.items()):
        print(k, v)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])
