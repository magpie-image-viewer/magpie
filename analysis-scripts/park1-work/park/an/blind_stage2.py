"""Stage 2 of the blinded rating (optional): 1:1 crops where the rater found the head only in the wide panel.

Input: park_blind/ratings_frames.csv (written by the rater; columns per RATING-INSTRUCTIONS.md). Every row with a
head_zone in TL T TR L C R BL B BR (the 3 x 3 cell of that frame's *wide* panel that holds the head) gets a
512 x 512 1:1 crop centred on that cell of the wide region (the region is recomputed exactly as blind.py drew it).
Output (blind, same rules as blind.py): park_blind/stage2/<ID>_s2_<k>.jpg, 9 crops per sheet (3 x 3, 1560 x 1590),
labelled 'fr NN'; park_blind/stage2/manifest_stage2.csv (id, sheet, frames).
The key (park/blind_key_frames.csv) is read here and never written into park_blind.
Usage: python3 blind_stage2.py [--ratings park_blind/ratings_frames.csv] [--out park_blind/stage2]"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
import numpy as np, pandas as pd
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blind as BL  # centres(), clampbox(), constants, FONT
from load import load, P

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402

ZONES = {
    'TL': (0, 0),
    'T': (1, 0),
    'TR': (2, 0),
    'L': (0, 1),
    'C': (1, 1),
    'R': (2, 1),
    'BL': (0, 2),
    'B': (1, 2),
    'BR': (2, 2),
}
S2 = 512


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ratings', default=BL.OUT + 'ratings_frames.csv')
    ap.add_argument('--out', default=BL.OUT + 'stage2/')
    a = ap.parse_args()
    out = a.out.rstrip('/') + '/'
    os.makedirs(out, exist_ok=True)
    r = pd.read_csv(a.ratings, dtype=str).fillna('')
    r['head_zone'] = r.head_zone.str.strip().str.upper()
    r = r[r.head_zone.isin(ZONES)]
    if not len(r):
        sys.exit('no rows with a head_zone')
    kf = pd.read_csv(P + 'blind_key_frames.csv')
    f = load()
    man = []
    for aid, rr in r.groupby('id'):
        B = int(kf[kf.id == aid].B.iloc[0])
        g = f[f.B == B].sort_values('j')
        cs = BL.centres(g)
        crops = []
        for _, q in rr.sort_values('frame', key=lambda v: v.astype(int)).iterrows():
            k = int(q.frame)
            cx, cy, sz, b, kind, (bcx, bcy) = cs[k]
            wide = min(int(max(3 * BL.FP, 1.3 * sz)), BL.H)
            RW_ = BL.clampbox(bcx, bcy, wide, wide)
            zx, zy = ZONES[q.head_zone]
            px = RW_[0] + (zx + 0.5) * (RW_[2] - RW_[0]) / 3
            py = RW_[1] + (zy + 0.5) * (RW_[3] - RW_[1]) / 3
            R = BL.clampbox(px, py, S2, S2)
            row = g.iloc[k]
            _, jpg = af_bird.read_cr3(os.path.join(BL.RAW, row.dir, row.file))
            im = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, R, scale=1, gray=False)))
            BL.draw_box(ImageDraw.Draw(im), b, kind, R, 1.0)
            crops.append((k, q.head_zone, im))
        for s in range(0, len(crops), 9):
            part = crops[s : s + 9]
            rows = (len(part) + 2) // 3
            sheet = Image.new('RGB', (3 * (S2 + 8), 14 + rows * (S2 + BL.LAB + 4)), (40, 40, 40))
            d = ImageDraw.Draw(sheet)
            d.text(
                (4, 1),
                f'burst {aid}   stage 2: 1:1 pixels (512 x 512) at the head position you marked',
                fill=(255, 255, 255),
                font=BL.FONT,
            )
            for i, (k, z, im) in enumerate(part):
                x, y = (i % 3) * (S2 + 8) + 4, 14 + (i // 3) * (S2 + BL.LAB + 4)
                sheet.paste(im, (x, y))
                BL.label(d, x, y + S2, f'fr {k:02d}  (zone {z})', S2)
            nm = f'{aid}_s2_{s // 9 + 1}.jpg'
            sheet.save(out + nm, quality=90)
            man.append(dict(id=aid, sheet='stage2/' + nm, frames=';'.join(str(k) for k, _, _ in part)))
    pd.DataFrame(man).to_csv(out + 'manifest_stage2.csv', index=False)
    print(f'{len(r)} crops, {len(man)} sheets in {out}')


if __name__ == '__main__':
    main()
