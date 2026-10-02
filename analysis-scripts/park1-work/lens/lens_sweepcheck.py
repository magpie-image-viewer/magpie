"""Search-sweep check (coordinator item c), after the eye check (lens_eyecheck_eval.py).
Rule fixed before viewing: every perched (NT / JAY / TO pre) exc1 episode with |peak| >= 3 DOF whose eye-check label says
nothing was sharp in the 1200 px context ('none') is re-checked on the FULL frame: a search sweep = the lens far beyond
both the bird and every object in the frame (nothing in the frame sharper at the peak than in the REF frame); a pull to
clutter = some region of the frame (typically the foreground ground at the bottom, outside the crop) sharp at the peak.
Shown per episode: PEAK and REF full frames at 1/5 (1638 px wide) one above the other, with the AF box, plus 1:1 crops
(400 px) of the bottom-centre and top-centre of both frames. Labelled with file names (not blind: this is a follow-up
on episodes already classified AWAY). Usage: python3 lens_sweepcheck.py -> lens/sweep_<B>.jpg, sweep.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from lens_load import OUT, RAW  # noqa: E402

FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 18)
W, H = 8192, 5464
d = pd.read_csv(OUT + 'eyecheck_eval.csv')
c = d[(d.stratum == 'S0') & (d.other == 'none')]
fr = pd.read_pickle(OUT + 'frames_lens.pkl')
out = []


for _, e in c.iterrows():
    pk_file = e.A_file if e.peak_is == 'A' else e.B_file
    rf_file = e.B_file if e.peak_is == 'A' else e.A_file
    panels = []
    for tag, pf in (('PEAK', pk_file), ('REF', rf_file)):
        dd, fn = pf.split('/')
        q = fr[(fr.dir == dd) & (fr.file == fn)].iloc[0]
        _, jpg = af_bird.read_cr3(os.path.join(RAW, dd, fn))
        full = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, None, 4, gray=False))).resize(
            (1638, 1093), Image.LANCZOS
        )
        dr = ImageDraw.Draw(full)
        if q.kind in ('head', 'body'):
            s = 1638 / W
            dr.rectangle(
                [
                    (q.box_cx - q.box_w / 2) * s,
                    (q.box_cy - q.box_h / 2) * s,
                    (q.box_cx + q.box_w / 2) * s,
                    (q.box_cy + q.box_h / 2) * s,
                ],
                outline=(255, 40, 40),
                width=2,
            )
        dr.text(
            (6, 4),
            f'{tag} B{int(e.B)} {pf} lens {q.fd2 / 1000:.2f} m ({q.o:+.1f} DOF from median)',
            fill=(255, 255, 0),
            font=FONT,
        )
        crops = []
        for cx, cy in (
            (W / 2, H - 200),
            (W / 2, 200),
            (
                q.box_cx if np.isfinite(q.box_cx) else W / 2,
                min(H - 200, (q.box_cy if np.isfinite(q.box_cy) else H / 2) + 900),
            ),
        ):
            x0 = int(min(max(0, cx - 200), W - 400))
            y0 = int(min(max(0, cy - 200), H - 400))
            crops.append(
                Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, (x0, y0, x0 + 400, y0 + 400), 1, gray=False)))
            )
        panels.append((full, crops))
        out.append(dict(E=e.E, B=e.B, tag=tag, file=pf, fd_m=q.fd2 / 1000, o=q.o))
    sheet = Image.new('RGB', (1638 + 404, 2 * 1097), (25, 25, 25))
    for k, (full, crops) in enumerate(panels):
        sheet.paste(full, (0, k * 1097))
        for i, cimg in enumerate(crops[:2]):
            sheet.paste(cimg, (1642, k * 1097 + i * 404))
        ImageDraw.Draw(sheet).text(
            (1646, k * 1097 + 812), 'right: 1:1 bottom-centre,\n top-centre', fill=(255, 255, 0), font=FONT
        )
    sheet.save(OUT + f'sweep_B{int(e.B)}_{e.E}.jpg', quality=88)
print(pd.DataFrame(out).round(2).to_string(index=False))
