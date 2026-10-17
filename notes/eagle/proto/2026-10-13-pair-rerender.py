# PROTOTYPE, not runtime code.
# Re-render the Pair Rating crops of a few bursts with the runtime pipeline (field/pairs.py prepare + build_cache, pr4-png),
# without the subject networks: the part centre of each frame comes from the picks.csv row (the crop and the registration
# shift the page recorded). Writes side-by-side PNGs (100 % and a 200 % nearest-neighbour zoom of the centre) and prints
# per-item statistics of the served pictures: luma contrast, high-pass luma noise and the radial luma power spectrum,
# so that the anchors' look can be compared with the frames'.
#
# Usage: .venv/bin/python notes/eagle/proto/2026-10-13-pair-rerender.py <picks.csv> <out dir (scratch)>
# RAW files are only read.
import csv
import math
import os
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
from field import pairs, rawcrop  # noqa: E402

RAWS = os.path.join(os.environ['MAGPIE_RAWS'], 'shoots')
BURSTS = {  # picks.csv burst key -> reference frame (the one the page used: reg 0,0 and the set's es_rel maximum)
    'park30sep/R52_0907.CR3+5': 'R52_0908.CR3',
    'park30sep/R52_0963.CR3+12': 'R52_0974.CR3',
    'cam0929-card1/R52_9576.CR3+12': 'R52_9576.CR3',
    'park30sep/R52_0854.CR3+2': 'R52_0854.CR3',
}


def luma(rgb):
    x = rgb.astype(np.float64)
    return 0.299 * x[..., 0] + 0.587 * x[..., 1] + 0.114 * x[..., 2]


def radial_power(y, nb=12):
    """radial power spectrum of the mean-free, Hann-windowed luma (8-bit units^2), nb bins up to 0.5 cycles per px"""
    n = y.shape[0]
    w = pairs.hann2(n)
    F = np.fft.fft2((y - y.mean()) * w)
    P = np.abs(F) ** 2 / (w**2).sum()
    f = np.hypot(np.fft.fftfreq(n)[:, None], np.fft.fftfreq(n)[None, :])
    e = np.linspace(0, 0.5, nb + 1)
    return np.array([P[(f >= e[k]) & (f < e[k + 1])].mean() for k in range(nb)])


def hp_noise(y):
    """robust high-pass luma noise: MAD of y minus the mean of its 4 neighbours at distance 2, scaled to a sd"""
    r = y[2:-2, 2:-2] - 0.25 * (y[:-4, 2:-2] + y[4:, 2:-2] + y[2:-2, :-4] + y[2:-2, 4:])
    return 1.4826 * np.median(np.abs(r - np.median(r))) / math.sqrt(1.25)


def main():
    picks, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    rows = list(csv.DictReader(open(picks)))
    from PIL import Image

    for key, refname in BURSTS.items():
        rs = [
            r for r in rows if r['burst'] == key and r['pick'] not in ('undo', 'review') and r['pipeline'] != 'pr2-png'
        ]
        folder, rest = key.split('/')
        first, n = rest.split('+')
        num = int(first[4:8])
        names = [f'R52_{num + k:04d}.CR3' for k in range(int(n))]
        paths = [os.path.join(RAWS, folder, x) for x in names]
        x0, y0, cs = (int(v) for v in rs[0]['crop'].split(','))
        part = rs[0]['part']
        reg = {}
        for r in rs:
            ra, rb = r['reg'].split('/')
            for nm, s in ((r['a'], ra), (r['b'], rb)):
                if not nm.startswith('anchor'):
                    reg[nm] = tuple(int(v) for v in s.split(','))
        cx, cy = x0 + cs / 2, y0 + cs / 2  # the reference's part centre, sensor px

        def part_fn(p, reg=reg, cx=cx, cy=cy, part=part):
            nm = os.path.basename(p)
            cl, ct = rawcrop.info(p, measure=False)['crop'][:2]
            dy, dx = reg.get(nm, (0, 0))
            px, py = cx + 2 * dx - cl, cy + 2 * dy - ct
            box = (px - 40, py - 40, px + 40, py + 40)
            return {k: (box if k == part else None) for k in pairs.PART_ORDER}

        b = pairs.Burst(key, key, paths)
        pairs.prepare(b, names.index(refname), part_fn, None)
        tag = rest.split('.')[0]
        print(f'\n{key} part {part} crop {b.crop} (page {rs[0]["crop"]}) iso {b.meta["iso"]}')
        print('  reg (page / now):', {nm: (reg.get(nm), b.reg[k]) for k, nm in enumerate(names) if b.ok[k]})
        print(
            '  machine reading px vs reference:',
            {nm: (None if m is None else round(m, 2)) for nm, m in zip(names, b.mach)},
        )
        print('  noise (a, b) per frame:', [tuple(round(v, 2) for v in nn) for nn in b.noise[: len(names)]])
        print('  item       contrast(sd Y)  hp noise   radial power (bins 0..0.5 cyc/px, x1 = first bin)')
        for k, nm in enumerate(b.items):
            if b.pix[k] is None:
                continue
            y = luma(b.pix[k])
            P = radial_power(y)
            print('  %-13s %6.1f  %6.2f   %s' % (nm, y.std(), hp_noise(y), ' '.join('%.0f' % v for v in P)))
        np.save(
            os.path.join(out, f'{tag}-pix.npy'),
            np.stack([p if p is not None else np.zeros_like(b.pix[0]) for p in b.pix]),
        )
        with open(os.path.join(out, f'{tag}-items.txt'), 'w') as f:
            f.write('\n'.join(b.items))
        # pairs to look at: reference vs anchors 2.1 / 3 / 6, and the frame pairs named on the command line of the note
        ref = names.index(refname)
        want = [(ref, len(names) + 2), (ref, len(names) + 3), (ref, len(names) + 5)]
        for i, j in want:
            img = np.concatenate([b.pix[i], np.full((cs, 16, 3), 255, np.uint8), b.pix[j]], 1)
            Image.fromarray(img).save(os.path.join(out, f'{tag}-{b.items[i][:8]}-vs-{b.items[j].replace(":", "")}.png'))


if __name__ == '__main__':
    main()
