"""Check of the tap coordinate map: for every orientation, a single bright pixel of a synthetic frame is found in the
displayed crop made by crop.make() and mapped back with crop.to_frame(); it must land on the stored pixel.

  python examples/demo/check_tap.py          (from analysis-scripts/rater; prints OK)
"""

import os
import sys
import tempfile

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from raterkit import config, crop

FW, FH = 600, 400
BOX = (210, 130, 330, 230)


def main():
    cfg = config.normalise(dict(name='taptest', mode='tap'))
    ok = True
    rng = np.random.default_rng(1)
    with tempfile.TemporaryDirectory() as d:
        for ori in ('Horizontal (normal)', 'Rotate 270 CW', 'Rotate 90 CW', 'Rotate 180'):
            for _ in range(20):
                win, _z = crop.window(BOX, ori, (FW, FH), cfg['crop'])
                px = int(rng.integers(win[0], win[2]))
                py = int(rng.integers(win[1], win[3]))
                a = np.zeros((FH, FW, 3), np.uint8)
                a[py, px] = 255
                src = os.path.join(d, 'f.png')
                Image.fromarray(a).save(src)
                out = os.path.join(d, 'c.png')
                crop.make(src, BOX, ori, dict(cfg['crop'], quality=100), out)
                c = np.asarray(Image.open(out).convert('L'))
                yy, xx = np.unravel_index(int(np.argmax(c)), c.shape)
                fx, fy = crop.to_frame(win, ori, xx + 0.5, yy + 0.5)
                if (
                    abs(fx - (px + 0.5)) > 1.0 or abs(fy - (py + 0.5)) > 1.0
                ):  # JPEG blur of one pixel: argmax within 1 px
                    print('FAIL', ori, (px, py), 'got', (fx, fy))
                    ok = False
    print('OK' if ok else 'FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
