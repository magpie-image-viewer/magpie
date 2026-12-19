# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_swatch.py - the native Blur scale swatches (field/blurscale.py) for web/tests/swatch_check.mjs.

    python web/tests/ref_swatch.py DIR FOLDER_JSON OUT [N]     the reference crops of N frames of DIR (default 40)
    python web/tests/ref_swatch.py --tables OUT                the tables: srgb_to_lin, lin_to_srgb on float32 values,
                                                               disc kernels, the star and line patterns

A frame (a row of the native /api/folder reply FOLDER_JSON with an AF box and no error): its decoded region
(blurscale._region with the decode the viewer uses, tjdec.decode at scale 1: sharplib's sharp_jpeg_decode), the window
pick_window chooses, the linear crop (crop_reference) and the clean swatches (swatch_rgb) of every diameter of DIAS at
size 96 and of the four grade sizes at 32 and 256. OUT.json holds the index, OUT.bin the bytes (crops as float32, swatches
as uint8), offsets in the index."""

import hashlib
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import af_viewer as av
from field import blurscale as bs
from field import cppbox, tjdec

DIAS = (0, 0.5, 1.0, 1.15, 1.16, 1.2, 1.25, 1.26, 1.3, 1.5, 2.25, 3.0, 4.5, 6.0, 7.3, 10.0, 14.1, 20.0, 27.9, 28.0)
REPS = (0.75, 2.25, 4.5, 6.0)


class Out:
    def __init__(self, path):
        self.f, self.o = open(path + '.bin', 'wb'), 0

    def put(self, a):
        b = np.ascontiguousarray(a).tobytes()
        self.f.write(b)
        r = [self.o, len(b)]
        self.o += len(b)
        return r


def frames(d, folder_json, n):
    j = json.load(open(folder_json))
    rows = j['frames'] if isinstance(j, dict) else j
    out = []
    for fr in rows:
        if fr.get('error') or not av.parse_box(fr.get('af_boxes')):
            continue
        out.append(fr)
    step = max(1, len(out) // n)
    return out[::step][:n]


def crops(d, folder_json, out, n):
    assert tjdec.available and cppbox.load() is not None and tjdec.lib_decode is not None
    dec = lambda j, r: tjdec.decode(j, r, 1, gray=False)
    w = Out(out)
    idx = []
    for fr in frames(d, folder_json, n):
        name, box = fr['file'], av.parse_box(fr.get('af_boxes'))
        jpg = av.full_bytes(os.path.join(d, name))
        e = dict(file=name, box=box, orientation=fr.get('Orientation'), sizes={})
        for size in (32, 96, 256):
            nn = size + 2 * bs.PAD
            try:
                rgb, rx0, ry0 = bs._region(jpg, box, nn, dec)
            except ValueError as x:
                e['sizes'][str(size)] = dict(error=str(x))
                continue
            # crop_reference's window, step by step
            x0, y0, x1, y1 = (int(round(v)) for v in box)
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            bx = (x0 - rx0 + bs.PAD, y0 - ry0 + bs.PAD, x1 - rx0 - bs.PAD, y1 - ry0 - bs.PAD)
            if bx[2] < bx[0] or bx[3] < bx[1]:
                bx = (cx - rx0, cy - ry0, cx - rx0, cy - ry0)
            y, x = bs.pick_window(rgb, nn, bx, None)
            lin = bs.crop_reference(jpg, box, size, fr.get('Orientation'), dec)
            s = dict(
                region=[rx0, ry0, rx0 + rgb.shape[1], ry0 + rgb.shape[0]],
                window=[y, x],
                rgb_sha1=hashlib.sha1(rgb.tobytes()).hexdigest(),
                lin=w.put(lin.astype(np.float32)),
                swatches={},
            )
            for dia in DIAS if size == 96 else REPS:
                s['swatches'][repr(dia)] = w.put(bs.swatch_rgb(lin, dia, size))
            e['sizes'][str(size)] = s
        idx.append(e)
    json.dump(dict(dir=os.path.abspath(d), frames=idx), open(out + '.json', 'w'))
    print(f'{len(idx)} frames -> {out}.json')


def tables(out):
    w = Out(out)
    rng = np.random.default_rng(5)
    v = np.concatenate(
        [
            rng.random(200000, dtype=np.float32),
            rng.random(20000, dtype=np.float32) * 0.01,
            np.array([-0.5, 0, 0.0031308, 0.00313, 0.0031309, 1, 1.5], np.float32),
        ]
    ).astype(np.float32)
    t = dict(
        lut=w.put(bs.srgb_to_lin(np.arange(256, dtype=np.uint8))),
        lin=w.put(v),
        srgb_f=w.put(bs.lin_to_srgb_f(v).astype(np.float32)),
        srgb=w.put(bs.lin_to_srgb(v)),
        kernels={},
        patterns={},
    )
    for d in DIAS + (0.3, 0.6, 2.0, 5.5, 13.0, 26.5):
        k = bs.disc_kernel(d)
        t['kernels'][repr(d)] = dict(m=k.shape[0], k=w.put(k.astype(np.float32)))
    for size in (32, 96, 256):
        n = size + 2 * bs.PAD
        for name, f in (('star', bs._star), ('lines', bs._lines)):
            t['patterns'][f'{name}:{size}'] = w.put(f(n))
    # np.rot90 of a 7 x 7 x 3 array by every display rotation
    a = np.arange(7 * 7 * 3, dtype=np.uint8).reshape(7, 7, 3)
    t['rot'] = {str(deg): w.put(np.ascontiguousarray(np.rot90(a, k))) for deg, k in bs.ROT.items()}
    # generated _region cases: image sizes, boxes (float, at the edges, past them, tiny), window sizes, half_max
    g = np.random.default_rng(9)
    regs = []
    for i in range(3000):
        W, H = int(g.integers(20, 3000)), int(g.integers(20, 3000))
        n = int(g.choice([16, 40, 64, 128, 288, 512]))
        x0, y0 = float(g.uniform(-50, W + 50)), float(g.uniform(-50, H + 50))
        if i % 5 == 0:
            x0, y0 = round(x0) + 0.5, round(y0) + 0.5
        bw, bh = float(g.choice([0.5, 3, 40, 300, 2000])), float(g.choice([0.5, 3, 40, 300, 2000]))
        box = (x0, y0, x0 + bw, y0 + bh)
        hm = int(g.choice([256, 640]))
        bs._jpeg_size = lambda j, W=W, H=H: (W, H)
        dec = lambda j, r: np.zeros((r[3] - r[1], r[2] - r[0], 3), np.uint8)
        try:
            _, rx0, ry0 = bs._region(b'', box, n, dec, hm)
            r = [rx0, ry0]
        except ValueError as e:
            r = str(e)
        regs.append(dict(W=W, H=H, box=box, n=n, half_max=hm, out=r))
    t['regions'] = regs
    # generated pick_window cases: random pictures (smooth and noisy), boxes inside, outside and degenerate
    picks = []
    for i in range(400):
        n = int(g.integers(4, 40))
        h, ww = n + int(g.integers(0, 60)), n + int(g.integers(0, 60))
        if i % 3 == 0:
            rgb = g.integers(0, 256, (h, ww, 3)).astype(np.uint8)
        else:
            rgb = (
                (
                    np.add.outer(np.arange(h), np.arange(ww))[..., None] * g.uniform(0.1, 3)
                    + g.integers(0, 4, (h, ww, 3))
                )
                .clip(0, 255)
                .astype(np.uint8)
            )
        bx = [float(v) for v in g.uniform(-20, max(h, ww) + 20, 4)]
        if i % 7 == 0:
            bx = [bx[0], bx[1], bx[0], bx[1]]
        y, x = bs.pick_window(rgb, n, tuple(bx), None)
        picks.append(dict(h=h, w=ww, n=n, box=bx, rgb=w.put(rgb), out=[y, x]))
    t['picks'] = picks
    # pattern swatches (the route's pattern: references)
    t['pswatch'] = {}
    for name in ('star', 'lines'):
        lin = bs.pattern(name, 96)
        for dia in REPS + (0, 28.0):
            t['pswatch'][f'{name}:{dia!r}'] = w.put(bs.swatch_rgb(lin, dia, 96))
    json.dump(t, open(out + '.json', 'w'))
    print(f'tables -> {out}.json')


if __name__ == '__main__':
    if sys.argv[1] == '--tables':
        tables(sys.argv[2])
    else:
        crops(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 40)
