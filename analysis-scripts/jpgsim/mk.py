import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os, io, subprocess

sys.path.insert(0, PATHS.REPO)
from core.af_bird import read_cr3
from PIL import Image
from concurrent.futures import ProcessPoolExecutor

SC = os.path.dirname(os.path.abspath(__file__))
SIZES = {'L': (8192, 5464), 'M': (6000, 4000), 'S1': (4176, 2784), 'S2': (2400, 1600)}


def one(f):
    src = os.path.join(SC, 'cr3', f)
    _, jpg = read_cr3(src)
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    for k, sz in SIZES.items():
        out = os.path.join(SC, k, f.replace('.CR3', '.JPG'))
        (im if sz == im.size else im.resize(sz, Image.LANCZOS)).save(out, quality=95)
        subprocess.run(
            ['exiftool', '-q', '-overwrite_original', '-tagsfromfile', src, '-all:all', '-makernotes:all', out],
            check=True,
        )


if __name__ == '__main__':
    for k in SIZES:
        os.makedirs(os.path.join(SC, k), exist_ok=True)
    fs = sorted(os.listdir(os.path.join(SC, 'cr3')))
    with ProcessPoolExecutor(16) as p:
        list(p.map(one, fs))
