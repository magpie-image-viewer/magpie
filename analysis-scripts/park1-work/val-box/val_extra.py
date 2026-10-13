"""Extra view for an ambiguous S3 panel: wide crop (4000 px) around the first-loss box, from the raw. usage: val_extra.py PID"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io
import pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, PATHS.REPO)
from core import af_bird

k = pd.read_csv(
    f'{PATHS.RAWS}/park1-work/box/eye/key_S3.csv', usecols=['pid', 'dir0', 'file0', 'boxes0', 'dir', 'file', 'af_boxes']
)
r = k[k.pid == sys.argv[1]].iloc[0]


def box(s):
    return [float(x) for x in s.split(';')[0].split(',')]


ims = []
for d, f, b in [(r.dir0, r.file0, r.boxes0), (r.dir, r.file, r.af_boxes)]:
    im = Image.open(io.BytesIO(af_bird.read_cr3(f'{PATHS.RAWS}/shoots/park1/%s/%s' % (d, f))[1])).convert('RGB')
    bb = box(b)
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    S = int(sys.argv[2]) if len(sys.argv) > 2 else 4000
    x0 = int(min(max(0, cx - S / 2), im.width - S))
    y0 = int(min(max(0, cy - S / 2), im.height - min(S, im.height)))
    c = im.crop((x0, y0, x0 + S, y0 + min(S, im.height)))
    dr = ImageDraw.Draw(c)
    dr.rectangle([bb[0] - x0, bb[1] - y0, bb[2] - x0, bb[3] - y0], outline=(255, 0, 0), width=8)
    ims.append(c.resize((900, int(900 * c.height / c.width))))
out = Image.new('RGB', (1810, ims[0].height), (30, 30, 30))
out.paste(ims[0], (0, 0))
out.paste(ims[1], (910, 0))
out.save(f'{PATHS.RAWS}/park1-work/val-box/panels/extra_%s.jpg' % sys.argv[1], quality=90)
