import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, subprocess, io, os

sys.path.insert(0, '.')
sys.path.insert(0, PATHS.REPO)
from core import af_bird as A
import numpy as np
from PIL import Image, ImageDraw
from lib import cache, R


def get(folder, fn):
    p = f'jpg/{fn}.jpg'
    if not os.path.exists(p):
        open(p, 'wb').write(
            subprocess.run(['exiftool', '-b', '-JpgFromRaw', R + folder + '/' + fn], capture_output=True).stdout
        )
    return np.asarray(Image.open(p).convert('RGB'))


def sheet(folder, fn, out, us=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9), extra=None):
    c = cache(folder)[fn]
    img = get(folder, fn)
    Hm = np.array(c['_H'])
    asp = c['_aspect']
    crops = []
    for u in us:
        x, y = A.apply(Hm, [(u, 0.025)])[0]
        x, y = int(x), int(y)
        cr = img[max(0, y - 60) : y + 60, max(0, x - 90) : x + 90]
        crops.append(Image.fromarray(cr).resize((360, 240), Image.NEAREST))
    W = len(crops) * 364
    S = Image.new('RGB', (W, 240 + 200), 'white')
    d = ImageDraw.Draw(S)
    for i, cr in enumerate(crops):
        S.paste(cr, (i * 364, 0))
        d.text((i * 364 + 5, 5), f'u={us[i]}', fill=(255, 0, 0))
    prof = np.array(c['_ruler'], float)
    u, v = prof[:, 0], prof[:, 1]
    X = lambda uu: int((uu - 0.0) / 1.0 * W)
    Y = lambda vv: int(430 - 180 * vv / np.nanmax(v))
    for a, b, p, q in zip(u, u[1:], v, v[1:]):
        d.line([(X(a), Y(p)), (X(b), Y(q))], fill=(0, 0, 0), width=2)
    uf = A.focus_on_ruler(list(zip(u, v)))[0]
    if uf:
        d.line([(X(uf), 250), (X(uf), 440)], fill=(255, 0, 0), width=2)
        d.text((X(uf) + 3, 250), 'focus', fill=(255, 0, 0))
    if extra:
        for name, uu, col in extra:
            d.line([(X(uu), 250), (X(uu), 440)], fill=col, width=2)
            d.text((X(uu) + 3, 265 if name == 'box' else 280), name, fill=col)
    S.save(out)


def uof(folder, fn, px):
    c = cache(folder)[fn]
    Hm = np.array(c['_H'])
    return A.apply(np.linalg.inv(Hm), [px])[0][0]
