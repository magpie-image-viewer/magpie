"""THROWAWAY diagnosis script (diag0930): what would the Subject Fusion p be with another mask on the same frame.

Usage: python whatif_mask.py <state dir copy> <burst> <CR3 dir> <frame number> [<frame number> ...]
For every frame: the stored mask (network), the stored mask clipped to the tracked box (intersection), and the Box
Ellipse of the tracked box are each measured as af_viewer.track_subject does (frame.subject_sources -> Subject-mode zone
-> track.measure_zone -> Fusion Score p). The row is the cache row of the frame with the viewer's lens floor left unset
(the stored p is re-measured the same way first, so the three are comparable; a difference to the stored p is the floor).
Needs MAGPIE_SHARPLIB. Prints p, zone and the zone's share on the AF box per variant."""

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import cr3, frame, subject, subject_cpu, track, tjdec  # noqa: E402

st, burst, raws = sys.argv[1:4]
d = list(json.load(open(os.path.join(st, 'tracked.json'))).values())[0][burst]['frames']
cache = {v['file']: v for v in json.load(open(os.path.join(st, 'cache.json'))).values()}
for n in (int(a) for a in sys.argv[4:]):
    k = 'R52_%04d.CR3' % n
    e = d[k]
    s = e[8]
    path = os.path.join(raws, k)
    jpg = cr3.read_cr3(path)[1]
    W, H, _ = tjdec.header(jpg)
    row = cache[k]
    iso = float(row.get('iso') or 0)
    tb = e[5]
    x0, y0, x1, y1, M = subject_cpu.unpack_mask(s['mask'])
    # intersection with the tracked box
    bx0, by0, bx1, by1 = max(x0, tb[0]), max(y0, tb[1]), min(x1, tb[2]), min(y1, tb[3])
    Mi = M[by0 - y0 : by1 - y0, bx0 - x0 : bx1 - x0]
    variants = {
        'stored': dict(box=(x0, y0, x1, y1), conf=s['conf'], cls=s['cls'], mask=M),
        'clipped': dict(box=(bx0, by0, bx1, by1), conf=s['conf'], cls=s['cls'], mask=Mi),
        'ellipse': subject.box_ellipse(tb, W, H),
    }
    af = [int(v) for v in row['af_boxes'].split(',')[:4]]
    for name, seg in variants.items():
        cols = frame.subject_sources(jpg, tb, seg, W, H, iso)
        z = cols.get('fa_sm_zone') or ''
        fu = track.measure_zone(path, jpg, row, z, None)
        zz = [int(v) for v in z.split(',')] if z else None
        ov = float('nan')
        if zz:
            ix = max(0, min(af[2], zz[2]) - max(af[0], zz[0])) * max(0, min(af[3], zz[3]) - max(af[1], zz[1]))
            ov = ix / ((af[2] - af[0]) * (af[3] - af[1]))
        print(
            k,
            '%-8s' % name,
            'p',
            None if fu['fa_sm_mg_p'] is None else round(fu['fa_sm_mg_p'], 4),
            'zone',
            z,
            'AFbox overlap %.2f' % ov,
            '(stored p %.4f)' % (e[0] or 0) if name == 'stored' else '',
        )
