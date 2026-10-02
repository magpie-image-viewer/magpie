"""THROWAWAY diagnosis script (diag0930): every detection the subject network makes on the segment_box crop.

Usage: MAGPIE_MODELS=<models dir> python seg_dets.py <CR3 dir> <box x0,y0,x1,y1> <frame number> [<frame number> ...]
Re-runs the crop of field/subject.py:segment_box (tracked box grown by SEG_GROW) and prints every detection at or
above CONF_MIN (class, confidence, IoU with the tracked box, box, mask share over the box), marking the one
segment_box picks for the tracked class 0 and for no class. Saves nothing."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, subject  # noqa: E402

raws, box = sys.argv[1], [int(v) for v in sys.argv[2].split(',')]
W, H = 8192, 5464
x0, y0, x1, y1 = box
g = subject.SEG_GROW * max(x1 - x0, y1 - y0)
R = (int(max(0, x0 - g)), int(max(0, y0 - g)), int(min(W, x1 + g)), int(min(H, y1 + g)))
print('crop', R, 'session', subject.session() is not None)
for n in sys.argv[3:]:
    jpg = cr3.read_cr3(os.path.join(raws, 'R52_%04d.CR3' % int(n)))[1]
    dets = subject._run_region(jpg, R, subject.REFINE_LONG)
    print('R52_%04d' % int(n), len(dets), 'detections')
    for d in sorted(dets, key=lambda d: -d['conf']):
        m = d['mask']
        print(
            '  cls %s %-10s conf %.3f iou %.2f box %s mask %s share %.2f'
            % (
                d.get('cls'),
                subject.COCO[d['cls']],
                d['conf'],
                subject._iou(d['box'], box),
                [int(v) for v in d['box']],
                None if m is None else m.shape,
                0 if m is None else float(np.mean(m)),
            )
        )
    for c in (0, None):
        r = subject.segment_box(jpg, tuple(box), W, H, c)
        print('  segment_box cls=%s ->' % c, None if r is None else (r['cls'], round(r['conf'], 3), r['box']))
