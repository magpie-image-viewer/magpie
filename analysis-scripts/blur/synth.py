# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike): known-truth check. Blur a sharp cached crop with a line PSF of
length L at angle th (OpenCV, research only), or with an isotropic Gaussian (defocus control), and run the estimators.
Usage: python synth.py <cache-dir> R52_0098 [R52_0103 ...]"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2
import numpy as np

import estimators as E


def line_psf(L, th):
    n = int(np.ceil(L)) | 1
    n = max(n + 2, 5)
    k = np.zeros((n, n), np.float32)
    c = n // 2
    dx, dy = np.cos(np.radians(th)) * (L - 1) / 2, np.sin(np.radians(th)) * (L - 1) / 2
    cv2.line(
        k,
        (int(round(c - dx * 16)), int(round(c - dy * 16))),
        (int(round(c + dx * 16)), int(round(c + dy * 16))),
        1.0,
        1,
        cv2.LINE_AA,
        4,
    )
    return k / k.sum()


def main():
    cache, names = sys.argv[1], sys.argv[2:]
    ests = ('e2b', 'e2g')
    print('frame     blur            ' + '   '.join(f'{e}:L  th  ms' for e in ests))
    for n in names:
        z = np.load(os.path.join(cache, n + '.npz'))
        g, m = z['g'], z['m']
        cases = (
            [('none', None)]
            + [(f'line L={L} th={th}', ('l', L, th)) for L in (4, 8, 16, 32, 64) for th in (0, 60)]
            + [(f'gauss s={s}', ('g', s)) for s in (1.5, 3, 6)]
        )
        for lab, c in cases:
            if c is None:
                gg = g
            elif c[0] == 'l':
                gg = np.clip(
                    cv2.filter2D(g.astype(np.float32), -1, line_psf(c[1], c[2]), borderType=cv2.BORDER_REFLECT), 0, 255
                ).astype(np.uint8)
            else:
                gg = cv2.GaussianBlur(g, (0, 0), c[1])
            row = []
            for e in ests:
                r = E.run(e, gg, m)
                row.append(f"{r['L']:6.1f} {r['th']:4.0f} {r['ms']:4.0f}")
            print(n, f'{lab:16s}', ' | '.join(row))


if __name__ == '__main__':
    main()
