# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_engine.py - the native reference for web/tests/engine_check.mjs (never imported at runtime).

For each CR3 given, prints one JSON line with what the browser engine must reproduce, read through the native
crxfast library the viewer uses: the metadata JSON (field/fastmeta.meta, partial mode plus the second tier, from
the file so the CTMD keys are in), the render parameters of the RAW view with the camera's tag black
(rawcrop.info(measure=False); the viewer itself measures the dark strip), the tone LUTs (rawrender.lut_exposure at
0 and +1 EV, rawrender.lut) as SHA-256, and the SHA-256 of the RGB8 RAW view crxfast_render makes from those
parameters. Run from the repository root: python web/tests/ref_engine.py FILE.CR3 ...
"""

import ctypes as C
import hashlib
import json
import os
import sys

sys.path.insert(0, os.getcwd())
import numpy as np  # noqa: E402

from field import cr3, fastmeta, frame, imgapi, rawcrop, rawrender  # noqa: E402


def params(path):
    m = rawcrop.info(path, measure=False)
    cl, ct, cw, ch = rawrender._check_crop(m)
    M = rawrender.render_rgb_cam(m['wb'], m['rgb_cam'])
    return m, (cl, ct, cw, ch), M


def render_hash(path, m, crop, M, tone):
    lib = rawcrop._crxfast()
    if lib is None or not rawrender._binding(lib):
        return None
    f = rawcrop._frame(path)
    if not isinstance(f, rawcrop._CrxFrame):  # a body crxfast does not read (rawpy): no reference render
        return None
    cl, ct, cw, ch = crop
    p = rawrender._RenderParams()
    p.plane_mask = 15
    p.threads = 0
    for i, v in enumerate(m['black']):
        p.black[i] = v
    p.white = m['white']
    for i, v in enumerate(m['wb']):
        p.wb[i] = v
    for i, v in enumerate(M.ravel()):
        p.rgb_cam[i] = v
    p.lut = tone.ctypes.data
    out = np.empty((ch, cw, 3), np.uint8)
    im, _ = imgapi.view(out)
    with f.dec:
        r = lib.crxfast_render(f.h, C.byref(imgapi.box(cl, ct, cl + cw, ct + ch)), C.byref(p), C.byref(im))
    return None if r else hashlib.sha256(out.tobytes()).hexdigest()


def main():
    sha = lambda a: hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
    luts = dict(exp0=sha(rawrender.lut_exposure(0.0)), exp1=sha(rawrender.lut_exposure(1.0)), std=sha(rawrender.lut()))
    print(json.dumps(dict(luts=luts)))
    for path in sys.argv[1:]:
        row = dict(file=path)
        head = cr3.read_head(path)
        p = frame._prvw(head)
        row['prvw_sha'] = hashlib.sha256(p).hexdigest() if p is not None else None
        try:
            row['full_sha'] = hashlib.sha256(cr3.read_cr3(path)[1]).hexdigest()
        except ValueError as e:
            row['full_why'] = str(e)
        try:
            row['meta'] = fastmeta.meta(None, strict=False, extra=True, path=path)
        except Exception as e:  # noqa: BLE001 - the reason is the reference
            row['meta_err'] = str(e)
        try:
            m, crop, M = params(path)
            row['backend'] = m['backend']  # 'crxfast', or 'rawpy' for the bodies crxfast does not decode
            row.update(
                black=[float(v) for v in m['black']],
                white=float(m['white']),
                wb=[float(v) for v in m['wb']],
                rgb_cam=[float(v) for v in M.ravel()],
                crop=list(crop),
                rgb_sha=render_hash(path, m, crop, M, rawrender.lut_exposure(0.0)),
            )
        except rawcrop.Unavailable as e:
            row['why'] = str(e)
        print(json.dumps(row, default=float), flush=True)


if __name__ == '__main__':
    main()
