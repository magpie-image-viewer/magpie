"""Bursts < 10 frames (never rated): timing relative to the neighbouring bursts, box state, lens metrics (lens_metrics.py
one-phase 'short'), and a thumbnail sheet (middle frame, 1200 px around the box or the frame centre, at 1/3) for a
by-eye description of the content (analyst, unblinded). Usage: python3 lens_short.py > short.txt  -> lens/short_sheet.jpg"""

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

W, H = 8192, 5464
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 14)
bt = pd.read_csv(OUT + 'bursts_all.csv').sort_values('ts0').reset_index(drop=True)
fr = pd.read_pickle(OUT + 'frames_lens.pkl')
ph = pd.read_csv(OUT + 'phases.csv')
last = fr.groupby('B').ts.max()
bt['tend'] = bt.B.map(last)
bt['gap_prev'] = bt.ts0 - bt.tend.shift()
bt['gap_next'] = bt.ts0.shift(-1) - bt.tend
bt['prev_cls'] = bt.cls.shift()
bt['next_cls'] = bt.cls.shift(-1)
s = bt[bt.cls == 'SHORT'].merge(
    ph[ph.cls == 'SHORT'][
        ['B', 'n_fd', 'sd', 'rng', 'med_step', 'n_rev05', 'n_exc1', 'head', 'body', 'lost', 'fd_m', 'dof_mm']
    ],
    on='B',
)
pd.set_option('display.width', 250)
print(
    s[
        [
            'B',
            'start',
            'first',
            'n',
            'set',
            'run',
            'gap_prev',
            'prev_cls',
            'gap_next',
            'next_cls',
            'fd_m',
            'dof_mm',
            'n_fd',
            'sd',
            'rng',
            'med_step',
            'n_rev05',
            'n_exc1',
            'head',
            'body',
            'lost',
        ]
    ]
    .round(2)
    .to_string(index=False)
)
print(
    f'\ngap to previous burst: median {s.gap_prev.median():.1f} s, < 3 s: {int((s.gap_prev < 3).sum())}; gap to next: median {s.gap_next.median():.1f} s, '
    f'< 3 s: {int((s.gap_next < 3).sum())}'
)
cells = []
for _, r in s.iterrows():
    g = fr[fr.B == r.B].sort_values('j')
    q = g.iloc[len(g) // 2]
    cx, cy = (q.box_cx, q.box_cy) if q.kind in ('head', 'body') and np.isfinite(q.box_cx) else (W / 2, H / 2)
    x0 = int(min(max(0, cx - 1200), W - 2400))
    y0 = int(min(max(0, cy - 1200), H - 2400))
    _, jpg = af_bird.read_cr3(os.path.join(RAW, q.dir, q.file))
    im = Image.fromarray(
        np.ascontiguousarray(tjdec.decode(jpg, (x0 // 4, y0 // 4, (x0 + 2400) // 4, (y0 + 2400) // 4), 4, gray=False))
    ).resize((300, 300))
    d = ImageDraw.Draw(im)
    if q.kind in ('head', 'body'):
        sc = 300 / 2400
        d.rectangle(
            [
                (q.box_cx - q.box_w / 2 - x0) * sc,
                (q.box_cy - q.box_h / 2 - y0) * sc,
                (q.box_cx + q.box_w / 2 - x0) * sc,
                (q.box_cy + q.box_h / 2 - y0) * sc,
            ],
            outline=(255, 40, 40),
            width=2,
        )
    d.text((3, 3), f'B{int(r.B)} n{int(r.n)} {q.file[4:8]}', fill=(255, 255, 0), font=FONT)
    cells.append(im)
cols = 8
sheet = Image.new('RGB', (cols * 302, -(-len(cells) // cols) * 302), (20, 20, 20))
for i, im in enumerate(cells):
    sheet.paste(im, ((i % cols) * 302, (i // cols) * 302))
sheet.save(OUT + 'short_sheet.jpg', quality=85)
