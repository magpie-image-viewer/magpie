import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, time, glob, os

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/field')
from core.af_bird import read_cr3
import tjdec, numpy as np
from PIL import Image

try:
    import simplejpeg
except ImportError:
    simplejpeg = None
files = sorted(glob.glob(f'{PATHS.DATA}/batch13/*.CR3'))[1000:1020]
data = [read_cr3(f) for f in files]


def prvw(head):
    i = head.find(b'PRVW')
    j = head.find(b'\xff\xd8', i)
    return head[j:]


def t(name, fn, reps=1):
    ts = []
    for _ in range(reps):
        t0 = time.perf_counter()
        for h, j in data:
            fn(h, j)
        ts.append((time.perf_counter() - t0) / len(data) * 1000)
    print(f'{name:40s} {min(ts):7.1f} ms/file (min of {reps})')


t('PIL RGB full + asarray', lambda h, j: np.asarray(Image.open(io.BytesIO(j)).convert('RGB')), 2)


def pil_L(h, j):
    im = Image.open(io.BytesIO(j))
    im.draft('L', im.size)
    return np.asarray(im)


t('PIL draft L full', pil_L, 2)


def pil_d8(h, j):
    im = Image.open(io.BytesIO(j))
    im.draft('RGB', (im.size[0] // 8, im.size[1] // 8))
    return np.asarray(im)


t('PIL draft RGB 1/8', pil_d8, 2)
if simplejpeg:
    t('simplejpeg RGB full', lambda h, j: simplejpeg.decode_jpeg(j, 'RGB'), 2)
    t('simplejpeg GRAY full', lambda h, j: simplejpeg.decode_jpeg(j, 'GRAY'), 2)
t('tj gray full', lambda h, j: tjdec.decode_gray(j), 3)
t('tj RGB full', lambda h, j: tjdec.decode(j, gray=False), 2)
t('tj gray crop 576^2 @ centre', lambda h, j: tjdec.decode_gray(j, (3800, 2450, 4376, 3026)), 3)
t('tj gray crop 576^2 @ top', lambda h, j: tjdec.decode_gray(j, (3800, 100, 4376, 676)), 3)
t('tj gray crop 576^2 @ bottom', lambda h, j: tjdec.decode_gray(j, (3800, 4800, 4376, 5376)), 3)
t('tj gray crop 1500^2 @ centre', lambda h, j: tjdec.decode_gray(j, (3300, 2000, 4800, 3500)), 3)
t('tj gray full-width band 576 @ centre', lambda h, j: tjdec.decode_gray(j, (0, 2450, 8192, 3026)), 3)
t('tj gray 1/8 full', lambda h, j: tjdec.decode_gray(j, scale=8), 3)
t('tj RGB 1/8 full', lambda h, j: tjdec.decode(j, scale=8, gray=False), 3)
t('tj gray 1/4 full', lambda h, j: tjdec.decode_gray(j, scale=4), 3)
t('PRVW RGB decode (header preview)', lambda h, j: tjdec.decode(prvw(h), gray=False), 3)
print('PRVW size', Image.open(io.BytesIO(prvw(data[0][0]))).size)
t0 = time.perf_counter()
for f in files:
    read_cr3(f)
print(f'read_cr3 (warm cache) {(time.perf_counter() - t0) / len(files) * 1000:.1f} ms/file')
