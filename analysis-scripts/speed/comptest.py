"""components_fast vs components on the real marker masks (and int16 vs int mask)"""

import sys, os, io, time, numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import af_bird_fast as F
from PIL import Image

nt = nf = fb = bad = 0
for p in sys.argv[1:]:
    head, jpg = F.read_cr3(p)
    small = np.asarray(Image.open(io.BytesIO(jpg)))[::4, ::4]
    r, g, b = (small[..., k].astype(int) for k in range(3))
    mask = (np.minimum(r, b) > 55) & (g < 0.6 * np.minimum(r, b)) & (np.abs(r - b) < 0.5 * np.maximum(r, b))
    r, g, b = (small[..., k].astype(np.int16) for k in range(3))
    m2 = (np.minimum(r, b) > 55) & (g < 0.6 * np.minimum(r, b)) & (np.abs(r - b) < 0.5 * np.maximum(r, b))
    assert np.array_equal(mask, m2)
    t = time.perf_counter()
    A = [c for c in F.components(mask)[:8] if c[0] > 30][:4]
    nt += time.perf_counter() - t
    t = time.perf_counter()
    cs = F.components_fast(mask)
    nf += time.perf_counter() - t
    if cs is None:
        fb += 1
        continue
    B = [c for c in cs[:8] if c[0] > 30][:4]
    ok = len(A) == len(B) and all(
        a[0] == b[0] and np.array_equal(a[1], b[1]) and a[1].dtype == b[1].dtype for a, b in zip(A, B)
    )
    bad += not ok
print(
    f'{len(sys.argv) - 1} masks: mismatches {bad}, fallbacks {fb}, components {1000 * nt / (len(sys.argv) - 1):.1f} ms, fast {1000 * nf / (len(sys.argv) - 1):.1f} ms'
)
