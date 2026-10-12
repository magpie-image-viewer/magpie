"""H3, analyst-only (unblinded) species-ID sheets: per candidate burst (>= 10 frames, WAT on) one colour crop of
the first frame with a single AF box (region = max(3 x box, 900) px square around the box, resized to 256 px; box
drawn), labelled 'B<id> r<run>'. 36 bursts per sheet in time order. Output park/h3/id_<k>.jpg.
Usage: python3 h3_idsheet.py [--only B,B,... --size PX --tag name]  (--only: crops of those bursts, frames 0,5,10,15)"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from load import load, P  # noqa: E402

RAW = f'{PATHS.RAWS}/shoots/park1/'
W, H = 8192, 5464
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 12)


def crop(task):
    d, fn, box, size, T = task
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    s = min(max(size, 3 * max(x1 - x0, y1 - y0)), H)
    R = (int(min(max(0, cx - s / 2), W - s)), int(min(max(0, cy - s / 2), H - s)))
    R = (R[0], R[1], int(R[0] + s), int(R[1] + s))
    _, jpg = af_bird.read_cr3(os.path.join(RAW, d, fn))
    sc = 1 if s <= 1200 else 2 if s <= 2400 else 4
    a = tjdec.decode(jpg, (R[0] // sc, R[1] // sc, R[2] // sc, R[3] // sc), scale=sc, gray=False)
    im = Image.fromarray(np.ascontiguousarray(a)).resize((T, T), Image.LANCZOS)
    k = T / s
    ImageDraw.Draw(im).rectangle(
        [(x0 - R[0]) * k, (y0 - R[1]) * k, (x1 - R[0]) * k, (y1 - R[1]) * k], outline=(255, 40, 40), width=1
    )
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', default='')
    ap.add_argument('--size', type=int, default=900)
    ap.add_argument('--tag', default='id')
    a = ap.parse_args()
    f = load()
    f = f[f.nB >= 10]
    b = pd.read_csv(P + 'an/bursts_ge10.csv').sort_values('ts0')
    tasks, labels = [], []
    Bs = [int(x) for x in a.only.split(',')] if a.only else list(b.B)
    for B in Bs:
        g = f[(f.B == B) & (f.af_mode == 'single') & (f.af_boxes != '0,0,0,0')].sort_values('j')
        if not len(g):
            continue
        rows = (
            [g.iloc[0]]
            if not a.only
            else [g.iloc[min(i, len(g) - 1)] for i in (0, len(g) // 4, len(g) // 2, 3 * len(g) // 4)]
        )
        for r in rows:
            box = tuple(map(float, r.af_boxes.split(',')))
            tasks.append((r.dir, r.file, box, a.size, 256))
            run = int(b[b.B == B].run.iloc[0])
            labels.append(f'B{B} r{run} {r.file[4:8]} j{int(r.j)}')
    with ProcessPoolExecutor(12) as pool:
        ims = list(pool.map(crop, tasks))
    per, cols = 36, 6
    for s in range(0, len(ims), per):
        part = ims[s : s + per]
        lab = labels[s : s + per]
        rows = (len(part) + cols - 1) // cols
        sh = Image.new('RGB', (cols * 260, rows * 272), (30, 30, 30))
        d = ImageDraw.Draw(sh)
        for i, (im, l) in enumerate(zip(part, lab)):
            x, y = (i % cols) * 260 + 2, (i // cols) * 272
            sh.paste(im, (x, y))
            d.text((x + 2, y + 257), l, fill=(255, 255, 255), font=FONT)
        sh.save(P + f'h3/{a.tag}_{s // per + 1}.jpg', quality=88)
    print(len(ims), 'crops')


if __name__ == '__main__':
    main()
