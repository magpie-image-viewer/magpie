"""Analyst-only (unblinded) scene overview: middle-frame context thumbnail of every burst >= 10 frames (WAT on),
labelled with burst id B, run and setting, in time order. Output an/scene_mosaic_N.jpg"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
from load import load, P

T = f'{PATHS.REPO}/field/park1/tiles/'
b = pd.read_csv(P + 'an/bursts_ge10.csv').sort_values('ts0')
f = load()
cols, W, H, LH = 10, 160, 107, 14
font = ImageFont.load_default()
per = 120
for k in range(0, len(b), per):
    part = b.iloc[k : k + per]
    rows = (len(part) + cols - 1) // cols
    im = Image.new('RGB', (cols * W, rows * (H + LH)), (20, 20, 20))
    d = ImageDraw.Draw(im)
    for i, (_, r) in enumerate(part.iterrows()):
        g = f[f.B == r.B]
        m = g.iloc[len(g) // 2]
        t = Image.open(T + m.tile + '_ctx.jpg')
        t.thumbnail((W, H))
        x, y = (i % cols) * W, (i // cols) * (H + LH)
        im.paste(t, (x, y))
        d.text(
            (x + 2, y + H), f"{r.B} r{r.run} {r.set.replace(' ', '')} {r.fd_m:.0f}m", fill=(255, 255, 255), font=font
        )
    im.save(P + f'an/scene_mosaic_{k // per + 1}.jpg', quality=85)
    print(im.size)
