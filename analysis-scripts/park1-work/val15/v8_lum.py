"""Image brightness of perched stills, batch 7 TS twig series (CR3 embedded JPEG) vs batch 15 (M JPEG), read-only.
Median luminance of the central screen area (image centre 40%), and the mean of the whole frame."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import subprocess, io, sys
import numpy as np
from PIL import Image

SSD = PATHS.DATA
import csv


def pick(batch, n=8, fmt=None):
    rows = [
        r
        for r in csv.DictReader(open(f'{PATHS.REPO}/cr3/{batch}/bird_frames.csv'))
        if r['status'] == 'ok' and r['t_ms'] and int(r['t_ms']) < 0
    ]
    if fmt:
        rows = [r for r in rows if fmt(r)]
    step = max(1, len(rows) // n)
    return [r['file'] for r in rows[::step][:n]]


def lum(path):
    if path.endswith('.CR3'):
        b = subprocess.run(['exiftool', '-b', '-JpgFromRaw', path], capture_output=True).stdout
        im = Image.open(io.BytesIO(b))
    else:
        im = Image.open(path)
    im = im.convert('L')
    im.draft('L', (im.width // 8, im.height // 8))
    a = np.asarray(im.resize((im.width // 8, im.height // 8)), float)
    h, w = a.shape
    c = a[int(0.3 * h) : int(0.7 * h), int(0.3 * w) : int(0.7 * w)]
    return np.median(c), a.mean(), np.percentile(a, 99)


for batch, fmt in (
    ('batch7', lambda r: 'AD 0' in r['setting'] and ('TS -2' in r['setting'] or 'TS 2' in r['setting'])),
    ('batch15', None),
):
    v = [lum(f'{SSD}/{batch}/{f}') for f in pick(batch, 8, fmt)]
    v = np.array(v)
    print(batch, 'centre median lum %.1f  frame mean %.1f  p99 %.1f  (n=%d)' % (*np.median(v, axis=0), len(v)))
