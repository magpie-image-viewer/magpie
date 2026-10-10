"""THROWAWAY: python grid.py N [N ...]: gridded crops of frames around the page track box, saved to OUT/grid_N.jpg"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

t = c.load_page_track()
for a in sys.argv[1:]:
    n = int(a)
    im, _ = c.grid_crop(n, t[n]['box'])
    im.save(f'{c.OUT}/grid_{n}.jpg', quality=85)
