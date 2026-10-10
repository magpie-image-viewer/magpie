"""Demo rounds on 10 frames: python make_demo.py <built round folder with strata.csv and work/links> [blind|cards|both]

THROWAWAY demo of raterkit. The frames, zones and readings come from the strata of an existing round (read only); the card
readings are those round's model p values, used only to give the cards something to show; the highlight is a synthetic
band across the zone to show the overlay alignment. Builds into $MAGPIE_SCRATCH/raterkit/demo-blind and demo-cards with an
empty temporary registry. Nothing here is a result.
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'round7'))

from PIL import Image  # noqa: E402
from raterkit import config, items  # noqa: E402
from rows import load_rows  # noqa: E402


def level(p):
    """a level word from a p (cuts 0.31 / 0.78 as the viewer's levels)"""
    return 'sharp' if p >= 0.78 else 'likely' if p >= 0.31 else 'soft'


def card_visual(p):
    """a small synthetic card picture: a bar as long as p"""
    a = np.full((60, 120, 3), 30, np.uint8)
    a[20:40, 6 : 6 + int(108 * p)] = (230, 200, 40)
    return Image.fromarray(a)


def main():
    src = os.path.abspath(sys.argv[1])
    which = sys.argv[2] if len(sys.argv) > 2 else 'both'
    rows = [r for r in load_rows(src) if all(r['strata'].get(k) not in ('', None) for k in ('p_m8', 'p_F1', 'p_M0'))][
        :10
    ]
    scratch = config.scratch()
    for mode in ('blind', 'cards'):
        if which not in (mode, 'both'):
            continue
        raw = config.read_file(os.path.join(HERE, mode + '.toml'))
        cfg = config.normalise(raw)
        reg = os.path.join(scratch, 'raterkit', 'demo-registry.csv')
        if os.path.isfile(reg):
            os.remove(reg)
        out = []
        for r in rows:
            r = dict(r)
            x0, y0, x1, y1 = [int(v) for v in r['box'].split(',')]
            if mode == 'blind':
                band = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
                h = (y1 - y0) // 5
                band[(y1 - y0) // 2 - h : (y1 - y0) // 2 + h, :] = (255, 40, 40, 110)
                r['highlight'] = Image.fromarray(band, 'RGBA')
            else:
                ps = [float(r['strata'][k]) for k in ('p_m8', 'p_F1', 'p_M0')]
                r['cards'] = [dict(key=k, value='%.2f' % p, verdict=level(p), sub='demo reading', image=card_visual(p), rank=p)
                              for k, p in zip('abc', ps)]  # fmt: skip
                r['info'] = dict(iso=r['strata']['iso'], gamma=0.12)
            out.append(r)
        items.build(out, cfg, force=True, registry=reg)


if __name__ == '__main__':
    main()
