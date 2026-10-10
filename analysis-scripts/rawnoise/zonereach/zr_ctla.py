# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code.
"""Negative control A (JPEG Grow): the library's box features (the shipped contrast model, field/cppmodel.py) on the AF box grown by
GROW * L_box per side (L_box: the long side of the AF box), one read, no zone logic. -> <ZR_OUT>/ctla.pkl {row index: dict(level,
p, box)}; level is the box-only contrast model's level (soft, unsure, likely, sharp) or noedge / nodata."""

import math
import os
import pickle

from field import boxbackend, cr3, tjdec

OUT = os.environ['ZR_OUT']
GROW = 0.5  # per side, long sides of the AF box (my choice: the design names the control but not the growth)
MARGIN = 32  # the library's own decode margin (boxbackend.cpp_box_measure.margin)


def one(m):
    b = [float(v) for v in m['box']]
    W, H = m['img_w'], m['img_h']
    L = max(b[2] - b[0], b[3] - b[1])
    g = (
        max(0, int(b[0] - GROW * L)),
        max(0, int(b[1] - GROW * L)),
        min(W, int(b[2] + GROW * L)),
        min(H, int(b[3] + GROW * L)),
    )
    Rd = (max(0, g[0] - MARGIN) & ~1, max(0, g[1] - MARGIN) & ~1, min(W, g[2] + MARGIN), min(H, g[3] + MARGIN))
    _, jpg = cr3.read_cr3(m['path'])
    crop = tjdec.decode_gray(jpg, Rd)
    row = boxbackend.cpp_box_measure(crop, (g[0] - Rd[0], g[1] - Rd[1], g[2] - Rd[0], g[3] - Rd[1]), m['iso'])
    row.update(
        fl=m['fl'],
        fnum=m['fnum'],
        fd_mm=m['fd_mm'],
        img_w=W,
        img_h=H,
        sensor_diag=m['pitch_um'] * math.hypot(W, H) / 1000.0,
    )
    from field import cppmodel

    p, lv = cppmodel.lib_level(row)
    return dict(level=lv, p=float(p) if p is not None else float('nan'), box=g, tile75=row.get('fa_tile75'))


if __name__ == '__main__':
    R = pickle.load(open(os.path.join(OUT, 'meta.pkl'), 'rb'))
    res = {}
    for i, m in enumerate(R):
        try:
            res[i] = one(m)
        except Exception as e:
            res[i] = dict(error='%s: %s' % (type(e).__name__, e))
        print(i, m['file'], res[i].get('level') or res[i].get('error'), flush=True)
    pickle.dump(res, open(os.path.join(OUT, 'ctla.pkl'), 'wb'))
