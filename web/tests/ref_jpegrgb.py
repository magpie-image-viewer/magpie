# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_jpegrgb.py - the native RGB decode of JPEG regions (field/tjdec.decode(jpg, region, 1, gray=False), the
decode of the Blur scale swatches) for web/tests/jpegrgb_check.mjs: the SHA-1 of the pixels of regions of the
full-size JPEG of each frame of DIR (af_viewer.full_bytes): large and small, at the image edges, on and off the MCU
grid, and the whole image of every fourth frame.

    python web/tests/ref_jpegrgb.py DIR OUT.json [N]

Needs turbojpeg (tjdec.available) and sharplib's sharp_jpeg_decode (the path the native viewer takes)."""

import hashlib
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import af_viewer as av
from field import cppbox, tjdec


def regions(W, H, rng, whole):
    out = [(0, 0, min(W, 640), min(H, 640)), (W - 300, H - 200, W, H), (0, H - 50, 77, H), (W - 13, 0, W, 9)]
    for _ in range(8):
        w, h = rng.randint(1, 1300), rng.randint(1, 1300)
        x0, y0 = rng.randint(0, W - min(w, W)), rng.randint(0, H - min(h, H))
        out.append((x0, y0, min(W, x0 + w), min(H, y0 + h)))
    if whole:
        out.append((0, 0, W, H))
    return out


def main():
    d, out, n = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1000
    assert tjdec.available, 'turbojpeg is missing'
    assert cppbox.load() is not None, cppbox.error
    assert tjdec.lib_decode is not None, 'sharplib has no sharp_jpeg_decode'
    rng = random.Random(11)
    rows = []
    names = sorted(f for f in os.listdir(d) if f.lower().endswith('.cr3'))[:n]
    for i, name in enumerate(names):
        try:
            jpg = av.full_bytes(os.path.join(d, name))
        except Exception as e:
            rows.append(dict(file=name, error=str(e)))
            continue
        W, H, ss = tjdec.header(jpg)
        for r in regions(W, H, rng, i % 4 == 0):
            px = tjdec.decode(jpg, r, 1, gray=False)
            assert px.shape == (r[3] - r[1], r[2] - r[0], 3), (name, r, px.shape)
            rows.append(dict(file=name, W=W, H=H, ss=ss, region=list(r), sha1=hashlib.sha1(px.tobytes()).hexdigest()))
    json.dump(dict(dir=os.path.abspath(d), rows=rows), open(out, 'w'))
    print(f'{len(names)} frames, {sum("sha1" in r for r in rows)} regions -> {out}')


if __name__ == '__main__':
    main()
