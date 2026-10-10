"""THROWAWAY (tracker size-change study): contact sheet of chosen frames with the boxes of two size_eval.py runs
(red = before, green = after, yellow = agent reference). python size_sheet.py OUTDIR TAG_A TAG_B BURST FRAME,FRAME,... OUT.jpg"""

import io
import json
import os
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import size_eval as S
from field import cr3

out, ta, tb, burst, frames, dst = sys.argv[1:7]
A = json.load(open(f'{out}/size_{ta}.json'))['bursts'][burst]
B = json.load(open(f'{out}/size_{tb}.json'))['bursts'][burst]
R = S.refs()[burst]
folder = dict((n, f) for n, f, a, b in S.D.BURSTS).get(burst)
ims = []
for n in (int(x) for x in frames.split(',')):
    i = n - A['first']
    p = f'{S.B68[1]}/R52_{n:04d}.CR3' if burst == 'b68' else S.D.path_of(folder, n)
    im = Image.open(io.BytesIO(cr3.read_cr3(p)[1]))
    k = 640 / im.size[0]
    im = im.convert('RGB').resize((640, round(im.size[1] * k)))
    d = ImageDraw.Draw(im)
    for b, col in ((R[i], 'yellow'), (A['track'][i], 'red'), (B['track'][i], 'lime')):
        if b is not None:
            d.rectangle([v * k for v in b], outline=col, width=3)
    d.text((6, 4), f'{burst} {n} before {A["how"][i]} after {B["how"][i]}', fill='white')
    ims.append(im)
cols = min(3, len(ims))
rows = (len(ims) + cols - 1) // cols
sh = Image.new('RGB', (640 * cols, ims[0].size[1] * rows))
for j, im in enumerate(ims):
    sh.paste(im, (640 * (j % cols), ims[0].size[1] * (j // cols)))
sh.save(dst, quality=88)
