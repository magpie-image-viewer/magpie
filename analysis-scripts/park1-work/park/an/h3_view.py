"""H3 analyst views (unblinded, colour): per burst, 18 frames per sheet (6 x 3); each frame = top 1:1 pixels (256 px,
centred on the AF box / predicted head, as blind.py), bottom = wider area (WIDE px square around the AF box, shown at
256 px) with the AF box (red) and, if --zone x0,y0,x1,y1 is given, that rectangle (cyan: the Flexible Zone AF 1 extent
read from the zone's 35 points in the multi-box frames). Label: frame j, file number, lens distance fd2 (tag at lag 2, m),
its offset from the burst median in DOF, box kind. Also a timeline PNG (fd2 +/- DOF/2, box kind, es_rel, bg_ratio).
Output park/h3/view/B<B>_<k>.jpg, B<B>_tl.png. Usage: python3 h3_view.py B [B ...] [--wide 768] [--zone ...]"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from load import load, P  # noqa: E402
import blind as BL  # noqa: E402  (centres, clampbox; nothing is written to park_blind)

FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 11)
OUT = P + 'h3/view/'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('B', nargs='+', type=int)
    ap.add_argument('--wide', type=int, default=768)
    ap.add_argument('--zone', default='')
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    zone = tuple(map(float, a.zone.split(','))) if a.zone else None
    f = load(keep=(190, 191))
    for B in a.B:
        g = f[f.B == B].sort_values('j').reset_index(drop=True)
        cs = BL.centres(g)
        med = np.nanmedian(g.fd2)
        cells = []
        for k, r in g.iterrows():
            cx, cy, sz, b, kind, (bcx, bcy) = cs[k]
            _, jpg = af_bird.read_cr3(os.path.join(BL.RAW, r.dir, r.file))
            R1 = BL.clampbox(cx, cy, 256, 256)
            one = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, R1, gray=False)))
            BL.draw_box(ImageDraw.Draw(one), b, kind, R1, 1.0)
            wide = min(max(a.wide, int(1.3 * sz)), BL.H)
            RW = BL.clampbox(bcx, bcy, wide, wide)
            sc = 1 if wide <= 1024 else 2 if wide <= 2048 else 4
            w = Image.fromarray(
                np.ascontiguousarray(
                    tjdec.decode(jpg, (RW[0] // sc, RW[1] // sc, RW[2] // sc, RW[3] // sc), scale=sc, gray=False)
                )
            ).resize((256, 256), Image.LANCZOS)
            s = 256 / (RW[2] - RW[0])
            d = ImageDraw.Draw(w)
            BL.draw_box(d, b, kind, RW, s)
            if zone:
                d.rectangle(
                    [(zone[0] - RW[0]) * s, (zone[1] - RW[1]) * s, (zone[2] - RW[0]) * s, (zone[3] - RW[1]) * s],
                    outline=(0, 230, 255),
                    width=1,
                )
            off = (r.fd2 - med) / r.dof2 if np.isfinite(r.fd2) else np.nan
            lab = (
                f'{k:02d} {r.file[4:8]} {r.fd2 / 1000:.2f}m {off:+.1f}D {r.box_kind[0]}'
                if np.isfinite(r.fd2)
                else f'{k:02d} {r.file[4:8]} fd2 n/a {r.box_kind[0]}'
            )
            cells.append((one, w, lab))
        per = 18
        for s0 in range(0, len(cells), per):
            part = cells[s0 : s0 + per]
            rows = (len(part) + 5) // 6
            im = Image.new('RGB', (6 * 260, 16 + rows * (512 + 14 + 2)), (40, 40, 40))
            d = ImageDraw.Draw(im)
            d.text(
                (4, 2),
                f'B{B} {g.dir.iloc[0]}/{g.file.iloc[0]} {g.set.iloc[0]} WAT {g.WholeAreaTracking.iloc[0]} '
                f'1/{1 / g.exp_s.iloc[0]:.0f}s ISO {int(g.iso.iloc[0])} {int(g.fl.iloc[0])}mm  median fd2 {med / 1000:.2f} m, '
                f'DOF {np.nanmedian(g.dof2):.0f} mm   top 1:1, bottom 1/{wide / 256:.1f}',
                fill=(255, 255, 255),
                font=FONT,
            )
            for i, (one, w, lab) in enumerate(part):
                x, y = (i % 6) * 260 + 2, 16 + (i // 6) * 528
                im.paste(one, (x, y))
                im.paste(w, (x, y + 256))
                d.rectangle([x, y + 512, x + 255, y + 525], fill=(15, 15, 15))
                d.text((x + 3, y + 512), lab, fill=(255, 255, 255), font=FONT)
            im.save(OUT + f'B{B}_{s0 // per + 1}.jpg', quality=90)
        fig, ax = plt.subplots(3, 1, figsize=(10, 7), sharex=True, gridspec_kw=dict(height_ratios=[2, 1, 1]))
        x = g.j.values
        fd = g.fd2.values / 1000
        dof = g.dof2.values / 1000
        ax[0].fill_between(x, fd - dof / 2, fd + dof / 2, color='#9ecae1', alpha=0.5, lw=0, label='+/- DOF/2')
        ax[0].plot(x, fd, '-', color='#3182bd', lw=1)
        for kind, mk, fc in (('head', 's', '#3182bd'), ('body', 's', 'none'), ('lost', 'x', '#3182bd')):
            mm = (g.box_kind == kind).values
            ax[0].plot(x[mm], fd[mm], mk, mfc=fc, mec='#3182bd', ms=6, ls='none', label=kind)
        ax[0].set_ylabel('lens distance (m), lag 2')
        ax[0].legend(fontsize=7)
        ax[0].set_title(
            f'B{B} {g.dir.iloc[0]}/{g.file.iloc[0]}..{g.file.iloc[-1]} {g.set.iloc[0]} WAT {g.WholeAreaTracking.iloc[0]}',
            fontsize=9,
        )
        ax[1].plot(x, g.es_rel, 'o-', color='#31a354', ms=3)
        ax[1].set_ylabel('es_rel box')
        ax[2].plot(x, g.bg_ratio, 'o-', color='#d95f0e', ms=3)
        ax[2].set_ylabel('ring/box')
        ax[2].set_xlabel('frame')
        fig.tight_layout()
        fig.savefig(OUT + f'B{B}_tl.png', dpi=100)
        plt.close(fig)
        print(B, len(g), 'frames')


if __name__ == '__main__':
    main()
