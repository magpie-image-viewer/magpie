import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, os

sys.path.insert(0, PATHS.REPO)
from core.af_bird import read_cr3
from PIL import Image, ImageDraw
import json, subprocess

p = sys.argv[1]
out = sys.argv[2]
head, jpg = read_cr3(p)
im = Image.open(io.BytesIO(jpg))
print(im.size, im.mode, len(jpg))
e = json.loads(
    subprocess.run(
        [
            'exiftool',
            '-j',
            '-n',
            '-AFAreaWidths',
            '-AFAreaHeights',
            '-AFAreaXPositions',
            '-AFAreaYPositions',
            '-ValidAFPoints',
            '-AFImageWidth',
            '-AFImageHeight',
            p,
        ],
        capture_output=True,
        text=True,
    ).stdout
)[0]
from core.af_bird import af_boxes

b = af_boxes(e, *im.size)
print(b)
x0, y0, x1, y1 = b[0]
w = x1 - x0
h = y1 - y0
m = 1.5
crop = im.crop((int(x0 - m * w), int(y0 - m * h), int(x1 + m * w), int(y1 + m * h)))
d = ImageDraw.Draw(crop)
d.rectangle((m * w, m * h, m * w + w, m * h + h), outline=(255, 0, 0), width=3)
crop.save(out + '_crop.jpg', quality=92)
sm = im.reduce(8)
d = ImageDraw.Draw(sm)
d.rectangle([v / 8 for v in b[0]], outline=(255, 0, 0), width=2)
sm.save(out + '_small.jpg')
