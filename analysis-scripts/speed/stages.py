import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, time, os, io, subprocess, cProfile, pstats, resource

sys.path.insert(0, PATHS.REPO)
import numpy as np
from PIL import Image
from core import af_bird as A

D = f'{PATHS.DATA}/batch13/'
fs = [D + 'R52_%d.CR3' % i for i in range(int(sys.argv[1]), int(sys.argv[2]))]


def cpu():
    a = resource.getrusage(resource.RUSAGE_SELF)
    b = resource.getrusage(resource.RUSAGE_CHILDREN)
    return a.ru_utime + a.ru_stime + b.ru_utime + b.ru_stime


T = {}


def tm(k, f):
    w, c = time.perf_counter(), cpu()
    r = f()
    T.setdefault(k, [0, 0])
    T[k][0] += time.perf_counter() - w
    T[k][1] += cpu() - c
    return r


ex = tm('exif batch (1 call)', lambda: A.exif(fs))
tm('exif per-file spawn x2 (3 files)', lambda: [A.exif([f]) for f in fs[:3]])
tm('exiftool -ver spawn x5', lambda: [subprocess.run(['exiftool', '-ver'], capture_output=True) for _ in range(5)])
tm('python spawn true x5', lambda: [subprocess.run(['true']) for _ in range(5)])
pr = cProfile.Profile()
for f in fs:
    raw = tm(
        'jpg extract exiftool -b',
        lambda: subprocess.run(['exiftool', '-b', '-JpgFromRaw', f], capture_output=True).stdout,
    )
    full = tm('jpeg decode PIL+asarray', lambda: np.asarray(Image.open(io.BytesIO(raw)).convert('RGB')))
    pr.enable()
    r = tm('analyse_image', lambda: A.analyse_image(full, ex[os.path.basename(f)], os.path.basename(f)))
    pr.disable()
n = len(fs)
for k, (w, c) in T.items():
    print(f'{k:36s} wall {w:7.2f}s cpu {c:7.2f}s  per-file wall {1000 * w / n:7.1f} ms')
print('jpeg size', len(raw), full.shape)
pstats.Stats(pr).sort_stats('cumulative').print_stats(18)
