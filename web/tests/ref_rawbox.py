"""web/tests/ref_rawbox.py - the native stage readings of the RAW Box for the rows of a ref_frame.py file, the reference of
web/tests/rawbox_check.mjs (the end-to-end rb_* columns cannot see a wrong Noise Range Floor wherever it stays under the
library's fixed 40-level floor). python web/tests/ref_rawbox.py FRAME.jsonl N > RAWBOX.jsonl: N single rows spread over
the file. One JSON line a frame: path, dbg_gain (tone gain bits), dbg_grey (FNV-1a 64 of the scoring
grey), dbg_mos / dbg_lum / dbg_g (FNV of the Noise Range Floor's synthetic mosaic, its luma, its toned grey), dbg_lut
(the 256 float32 bits), lut_over40 (entries above 40). Run from the repository root with SHARP_ISA=scalar and the
crxfast build the refs used."""

import json
import sys

import numpy as np

sys.path.insert(0, '.')
from field import native, rawcrop, rawgate


def fnv(b):
    h = 1469598103934665603
    for x in b:
        h ^= x
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return f'{h:016x}'


cap = {}
_shrink = rawcrop.shrink_mosaic
_luma = native.luma


def shrink_spy(mosaic, origin, *a, **k):
    if tuple(origin) == (0, 0):
        cap['mos'] = np.ascontiguousarray(mosaic, np.uint16).copy()
    return _shrink(mosaic, origin, *a, **k)


def luma_spy(win, *a, **k):
    y = _luma(win, *a, **k)
    if 'mos' in cap and win.shape == cap['mos'].shape:
        cap['lum'] = np.asarray(y, np.float32).copy()
    return y


rawcrop.shrink_mosaic = shrink_spy
native.luma = luma_spy

with open(sys.argv[1]) as fh:
    rows = [json.loads(line) for line in fh if line.strip()]
rows = [r for r in rows if r.get('raw_gate') == 'on' and r.get('raw_dec') == 'crxfast' and r.get('af_mode') == 'single']
n = int(sys.argv[2])
step = max(1, len(rows) // n)
for r in rows[::step][:n]:
    path = r['path']
    cap.clear()
    out = {'path': path}
    try:
        rd = rawgate._noise_read(path, r, box_read=True)
        inf = rd['inf']
        sp = rawgate.shrink_plan(rd['est'], rd['obv'], rd['box_read'])
        reg = rawgate.box_region(rawgate._box(r), inf['crop'][2], inf['crop'][3])
        img, gain = rawcrop.box_grey_gain(path, reg[0], inf['black'], sp)
        out['dbg_gain'] = np.float64(gain).view(np.uint64).item().to_bytes(8, 'big').hex()
        out['dbg_grey'] = fnv(np.ascontiguousarray(img).tobytes())
        if sp is not None:
            lut = rawcrop.noise_range_floor(path, inf['black'], sp, gain)
            out['dbg_mos'] = fnv(cap['mos'].tobytes())
            lum = cap['lum']
            v = np.clip(lum.astype(np.float64) * float(gain), 0.0, 1.0)
            g = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)
            g = np.clip(np.rint(g * 255.0), 0, 255).astype(np.uint8)
            out['dbg_lum'] = fnv(lum.tobytes())
            out['dbg_g'] = fnv(g.tobytes())
            out['dbg_lut'] = ''.join(f'{u:08x}' for u in np.asarray(lut, np.float32).view(np.uint32))
            out['lut_over40'] = int((np.asarray(lut) > 40).sum())
        out['iso'] = r.get('iso')
    except Exception as e:  # noqa: BLE001
        out['error'] = repr(e)
    print(json.dumps(out), flush=True)
