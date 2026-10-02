"""H3 by-eye check of large lens excursions (analyst, unblinded). For each burst with lens_range_all >= 2 DOF
(h3_bursts_any_h3.csv: eligible single-box frames, E-runs >= 6 frames), the frames at the nearest and farthest lens
distance inside that longest-range E-run are shown side by side: a 1200 px square around the AF box at 1/3 (400 px),
AF box drawn, label = frame, file, fd2, offset in DOF from the burst median. 8 bursts per sheet.
Output park/h3/extremes_<k>.jpg and extremes_list.csv. Usage: python3 h3_extremes.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from load import P  # noqa: E402
import blind as BL  # noqa: E402

FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 12)
b = pd.read_csv(P + 'h3/h3_bursts_any_h3.csv')
fr = pd.read_pickle(P + 'an/h2_frames_any_h3.pkl')
x = b[b.lens_range_all >= 2].sort_values(['tone', 'lens_range_all'], ascending=[True, False])
rows, cells = [], []
for _, r in x.iterrows():
    g = fr[(fr.B == r.B) & fr.elig]
    big = g.groupby('erun').filter(lambda v: len(v) >= 6)
    e = big.loc[big.fd2.idxmin()], big.loc[big.fd2.idxmax()]
    med, dof = np.median(big.fd2), np.median(big.dof2)
    pan = []
    for q in e:
        _, jpg = af_bird.read_cr3(os.path.join(BL.RAW, q.dir, q.file))
        cx, cy = q.box_cx, q.box_cy
        R = BL.clampbox(cx, cy, 1200, 1200)
        im = Image.fromarray(
            np.ascontiguousarray(tjdec.decode(jpg, (R[0] // 2, R[1] // 2, R[2] // 2, R[3] // 2), scale=2, gray=False))
        ).resize((400, 400), Image.LANCZOS)
        s = 400 / 1200
        w, h = q.box_size, q.box_size
        d = ImageDraw.Draw(im)
        d.rectangle(
            [(cx - w / 2 - R[0]) * s, (cy - h / 2 - R[1]) * s, (cx + w / 2 - R[0]) * s, (cy + h / 2 - R[1]) * s],
            outline=(255, 40, 40),
            width=1,
        )
        pan.append((im, f'j{int(q.j)} {q.file[4:8]} {q.fd2 / 1000:.2f}m {(q.fd2 - med) / dof:+.1f}D {q.box_kind[0]}'))
    cells.append((f'B{int(r.B)} {r.species} r{int(r.run)} range {r.lens_range_all:.1f} DOF', pan))
    rows.append(
        dict(
            B=int(r.B),
            species=r.species,
            tone=r.tone,
            near_file=e[0].file,
            near_fd=e[0].fd2,
            far_file=e[1].file,
            far_fd=e[1].fd2,
            range_dof=r.lens_range_all,
        )
    )
pd.DataFrame(rows).to_csv(P + 'h3/extremes_list.csv', index=False)
per = 8
for s0 in range(0, len(cells), per):
    part = cells[s0 : s0 + per]
    nrow = (len(part) + 1) // 2
    sh = Image.new('RGB', (1610, nrow * 432), (35, 35, 35))
    d = ImageDraw.Draw(sh)
    for i, (title, pan) in enumerate(part):
        X, Y = (i % 2) * 808, (i // 2) * 432
        d.text((X + 4, Y + 1), title, fill=(255, 255, 0), font=FONT)
        for k, (im, lab) in enumerate(pan):
            sh.paste(im, (X + k * 402, Y + 16))
            d.text((X + k * 402 + 3, Y + 417), ('NEAR ' if k == 0 else 'FAR ') + lab, fill=(255, 255, 255), font=FONT)
    sh.save(P + f'h3/extremes_{s0 // per + 1}.jpg', quality=88)
print(len(cells), 'bursts')
