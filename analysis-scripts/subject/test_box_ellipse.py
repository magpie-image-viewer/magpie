"""Box Ellipse check (no test suite in the repo; run by hand: python analysis-scripts/subject/test_box_ellipse.py).

1. subject.box_ellipse: the ellipse inscribed in the box, clipped to the image.
2. af_viewer.track_subject with no detector mask (segment_box patched to None): the Subject Score comes from the
   ellipse (src 'ellipse'), and a detector mask, when the network gives one, wins (src 'mask')."""
import io
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import af_viewer
from field import subject


def fake_jpeg(w=1600, h=1200):
    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[0:h, 0:w]
    img = 90 + 60 * np.sin(xx / 6.0) * np.sin(yy / 7.0) + rng.normal(0, 4, (h, w))
    buf = io.BytesIO()
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert('RGB').save(buf, 'JPEG', quality=92)
    return buf.getvalue()


def main():
    e = subject.box_ellipse((100, 200, 500, 600), 1600, 1200)
    m = e['mask']
    assert e['box'] == (100, 200, 500, 600) and e['conf'] == 1.0 and e['cls'] is None
    assert m.dtype == bool and m[m.shape[0] // 2, m.shape[1] // 2] and not m[0, 0] and not m[-1, -1]
    assert 0.74 < m.mean() < 0.83, m.mean()                       # pi / 4 of the box
    c = subject.box_ellipse((-50, -50, 300, 3000), 1600, 1200)
    assert c['box'] == (0, 0, 300, 1200)
    assert subject.box_ellipse((10, 10, 14, 14), 1600, 1200) is None
    print('box_ellipse ok')

    jpg = fake_jpeg()
    box = (400, 300, 1000, 900)
    subject.available = lambda: True
    subject.segment_box = lambda *a, **k: None
    r = af_viewer.track_subject(jpg, 1600, 1200, box, 800.0)
    assert r['src'] == 'ellipse', r
    assert r['band'] and r['mask'] and r['sbox'] == list(box), r
    print('no detector mask ->', r['src'], r.get('band'), r.get('why'))
    det = dict(box=(450, 350, 950, 850), conf=0.7, cls=14, mask=np.ones((16, 16), bool))
    subject.segment_box = lambda *a, **k: det
    r2 = af_viewer.track_subject(jpg, 1600, 1200, box, 800.0)
    assert r2['src'] == 'mask' and r2['sbox'] == [450, 350, 950, 850], r2
    print('detector mask ->', r2['src'], r2.get('band'))
    print('OK')


if __name__ == '__main__':
    main()
