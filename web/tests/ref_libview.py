# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_libview.py - the native Library View (field/libview.py analyse and info) of frames, for
web/tests/libview_check.mjs.

    python web/tests/ref_libview.py [--layers] ROWS.jsonl OUT [N]

ROWS.jsonl: the stored rows of the frames (the browser's first pass, which frame_check holds equal to native's: af_mode,
af_boxes, focus_pts, img_w, img_h, iso, path). Up to N rows (every k-th). Per row and decode (raw for a CR3, then jpeg)
the AF box view as the viewer's /api/libview makes it (libview.analyse, then the image centre when the box view is
unavailable, as its chain without a subject), and the centre view on its own: the reason when there is none, else
libview.info (blind and not), the result's region and image size, and the SHA-1 of every debug buffer (crop float32,
block_sigma / block_range / block_grey float32, block_used uint8, grain_sigma float32, edge_c / edge_n uint8, points
float32 n x 6 and their pass flags int32); the display grey (disp, the RAW decode) goes to OUT.bin whole, since the
browser's FFT may differ from numpy's in the last bit, and so do the edge maps (zlib), whose marks of tied pixels follow
an unstable sort. --layers: also every layer's pixels (zlib) and palette (libview._layer_src; not the Alias Map) and the
atlas layout. OUT.jsonl holds one line per view."""

import hashlib
import json
import os
import sys
import zlib

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

import af_viewer as av
from field import libview, native


def sha(a, dt):
    return hashlib.sha1(np.ascontiguousarray(np.asarray(a), dt).tobytes()).hexdigest()


def view(row, jpg, raw, path, centre, binf):
    try:
        res = libview.analyse(row, jpg, centre=centre, raw=raw, path=path)
    except libview.Unavailable as e:
        return dict(why=str(e))
    d = res['dbg']
    pts = d['points']
    out = dict(
        R=list(res['R']),
        img=list(res['img']),
        af_box=list(res['af_box']),
        info=libview.info(res, False),
        info_blind=libview.info(res, True),
        sha=dict(
            crop=sha(d['crop'], np.float32),
            block_sigma=sha(d['block_sigma'], np.float32),
            block_range=sha(d['block_range'], np.float32),
            block_grey=sha(d['block_grey'], np.float32),
            block_used=sha(d['block_used'], np.uint8),
            grain_sigma=sha(d['grain_sigma'], np.float32),
            edge_c=sha(d['edge_c'], np.uint8),
            edge_n=sha(d['edge_n'], np.uint8),
            points=sha(pts[:, :6] if len(pts) else np.zeros((0, 6)), np.float32),
            passed=sha(pts[:, 6] if len(pts) else np.zeros(0), np.int32),
        ),
        shape=list(d['crop'].shape),
        n_points=len(pts),
    )
    # the edge maps whole (zlib): the library's debug marks of tied candidates at a tile's cut follow std::sort,
    # which is not stable, so the browser's (libc++) may mark another of the tied pixels than native's (libstdc++)
    for k in ('edge_c', 'edge_n'):
        z = zlib.compress(np.ascontiguousarray(d[k], np.uint8).tobytes(), 6)
        out[k] = [binf.tell(), len(z)]
        binf.write(z)
    if (
        LAYERS
    ):  # each layer's pixels (libview._layer_src: palette indices or the crop's grey) and palette, the atlas layout
        out['layers'] = {}
        for name in libview.layers_for(res):
            if name == 'alias':
                continue
            idx, pal = libview._layer_src(res, name)
            z = zlib.compress(np.ascontiguousarray(idx, np.uint8).tobytes(), 6)
            out['layers'][name] = dict(
                at=[binf.tell(), len(z)], shape=list(idx.shape), pal=[list(c) for c in pal] if pal else None
            )
            binf.write(z)
        out['atlas'] = libview.atlas_layout(res)
    if res.get('disp') is not None:
        b = np.ascontiguousarray(res['disp'], np.uint8)
        out['disp'] = [binf.tell(), b.size, list(b.shape)]
        binf.write(b.tobytes())
    for k in ('ms', 'isa', 'library'):
        out['info'].pop(k, None), out['info_blind'].pop(k, None)
    return out


LAYERS = False


def main():
    global LAYERS
    if '--layers' in sys.argv:
        sys.argv.remove('--layers')
        LAYERS = True
    rows_p, outp = sys.argv[1], sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 10**9
    assert native.check(), 'field/native is not built'
    ok, why = libview.library_status()
    assert ok, why
    rows = [json.loads(line) for line in open(rows_p)]
    rows = rows[:: max(1, len(rows) // n)][:n]
    with open(outp + '.jsonl', 'w') as fo, open(outp + '.bin', 'wb') as binf:
        for row in rows:
            p = row['path']
            jpg = av.full_bytes(p)
            for dec in ('raw', 'jpeg') if p.lower().endswith('.cr3') else ('jpeg',):
                raw = p if dec == 'raw' else None
                box = view(row, jpg, raw, p, False, binf)
                rec = dict(path=p, dec=dec, box=box)
                if 'why' in box:
                    rec['chain'] = view(row, jpg, raw, p, True, binf)  # the viewer's last fallback: the image centre
                else:
                    rec['centre'] = view(row, jpg, raw, p, True, binf)
                fo.write(json.dumps(rec) + '\n')
                fo.flush()


if __name__ == '__main__':
    main()
