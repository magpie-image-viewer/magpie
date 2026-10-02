import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, time, os, io, cProfile, pstats

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
import af_bird_fast as F

D = f'{PATHS.DATA}/batch13/'
fs = [D + 'R52_%d.CR3' % i for i in range(int(sys.argv[1]), int(sys.argv[2]))]
for p in fs:
    fd = os.open(p, os.O_RDONLY)
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    os.close(fd)
T = {}


def tm(k, f):
    w, c = time.perf_counter(), time.process_time()
    r = f()
    T.setdefault(k, [0, 0])
    T[k][0] += time.perf_counter() - w
    T[k][1] += time.process_time() - c
    return r


et = tm('exiftool start', F.ExifTool)
pr = cProfile.Profile()
for p in fs:
    head, jpg = tm('read_cr3 (cold IO)', lambda: F.read_cr3(p))
    e = tm('exif stay_open (wall incl perl)', lambda: et.meta(os.path.basename(p), head))

    def dec():
        im = Image.open(io.BytesIO(jpg))
        im.load()
        return F.Frame(im)

    full = tm('jpeg decode (PIL load)', dec)
    pr.enable()
    tm('analyse_image', lambda: F.analyse_image(full, e, os.path.basename(p)))
    pr.disable()
n = len(fs)
for k, (w, c) in T.items():
    print(f'{k:36s} per-file wall {1000 * w / n:7.1f} ms  python-cpu {1000 * c / n:7.1f} ms')
pstats.Stats(pr).sort_stats('tottime').print_stats(14)
et.close()
