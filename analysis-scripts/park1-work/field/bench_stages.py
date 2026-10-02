"""single-thread per-stage timing of af_field's per-file work (warm page cache)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os, time, glob, io

sys.path.insert(0, PATHS.REPO)
import numpy as np
from PIL import Image
from core import af_bird
from field import meta, sharp, tjdec, frame

files = sorted(glob.glob(sys.argv[1] + '/*.CR3'))[: int(sys.argv[2]) if len(sys.argv) > 2 else 40]
for f in files:
    af_bird.read_cr3(f)  # warm the cache
et = meta.ExifTool()
T = {
    k: []
    for k in ('read', 'exif', 'crop_decode', 'measures', 'preview+desc', 'full_gray_decode', 'full_rgb_PIL', 'tiles')
}
for f in files:
    t = time.perf_counter()
    head, jpg = af_bird.read_cr3(f)
    T['read'].append(time.perf_counter() - t)
    t = time.perf_counter()
    e = et.meta(os.path.basename(f), head)
    T['exif'].append(time.perf_counter() - t)
    W, H, _ = tjdec.header(jpg)
    boxes = meta.af_boxes(e, W, H)
    if len(boxes) != 1:
        continue
    R, b = sharp.region(boxes[0], W, H)
    t = time.perf_counter()
    crop = tjdec.decode_gray(jpg, R)
    T['crop_decode'].append(time.perf_counter() - t)
    t = time.perf_counter()
    sharp.measures(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
    T['measures'].append(time.perf_counter() - t)
    t = time.perf_counter()
    pg = tjdec.decode(frame._prvw(head), gray=False)
    from PIL import Image as I

    g = I.fromarray(pg).convert('L').convert('F')
    g.resize(frame.GDESC, I.BOX)
    frame._resample(g, (10, 10, 50, 50), 12)
    T['preview+desc'].append(time.perf_counter() - t)
    t = time.perf_counter()
    tjdec.decode_gray(jpg)
    T['full_gray_decode'].append(time.perf_counter() - t)
    t = time.perf_counter()
    np.asarray(Image.open(io.BytesIO(jpg)).convert('RGB'))
    T['full_rgb_PIL'].append(time.perf_counter() - t)
os.makedirs('/dev/shm/tiles_bench', exist_ok=True)
for f in files[:20]:
    t = time.perf_counter()
    frame.analyse(f, '/dev/shm/tiles_bench')
    T['tiles'].append(time.perf_counter() - t)
for k, v in T.items():
    print(f'{k:18s} median {np.median(v) * 1000:6.1f} ms  mean {np.mean(v) * 1000:6.1f} ms  n {len(v)}')
print('("tiles" = the whole frame.analyse() incl. exif, crop, measures, preview, tile JPEGs)')
