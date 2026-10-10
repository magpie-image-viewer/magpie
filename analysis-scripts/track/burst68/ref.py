"""THROWAWAY: AGENT reference boxes (drawn by eye by the agent, NOT human labels) of the pigeon of burst 68.
Frames not listed in HAND take the Detector Tracker's page box after a visual check on the crop sheet (so for them
the reference is not independent of that tracker); HAND frames were placed on gridded full-resolution crops.
Boxes: full-resolution px x0, y0, x1, y1 (bird including the spread wings)."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

HAND = {
    1262: [4378, 1300, 4692, 2010],
    1264: [4160, 1209, 4710, 2046],
    1268: [4060, 1290, 4625, 2075],
    1272: [4204, 1230, 4690, 2165],
    1273: [4144, 1288, 4584, 2150],
    1277: [3985, 1350, 4420, 1965],
}


def reference():
    t = c.load_page_track()
    return {n: HAND.get(n, [float(v) for v in t[n]['box']]) for n in range(c.FIRST, c.LAST + 1)}


if __name__ == '__main__':
    r = reference()
    json.dump({str(k): v for k, v in r.items()}, open(c.OUT + '/reference.json', 'w'))
    t = c.load_page_track()
    c.crop_sheet({n: t[n]['box'] for n in t}, c.OUT + '/crops_ref.jpg', extra=r)
