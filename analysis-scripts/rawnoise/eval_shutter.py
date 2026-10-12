# THROWAWAY: does Electronic First Curtain differ from Electronic at the same ISO (R5 Mark II, cam0929-card1)? Per-frame a, b.
# Usage: eval_shutter.py <out.json>
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import numpy as np
import rawdetail_v2 as R

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')  # scratch area of this spike

rows = list(csv.DictReader(open(RN + '/base/af/cam0929-card1/frames.csv')))
efc = [r for r in rows if r['ShutterMode'] == 'Electronic First Curtain']
isos = sorted({r['iso'] for r in efc})
sel = list(efc)
for i in isos:
    sel += [r for r in rows if r['ShutterMode'] == 'Electronic' and r['iso'] == i][:8]
out = []
for r in sel:
    try:
        b = R.prepare(
            os.path.join(os.path.join(os.environ.get('MAGPIE_RAWS', '.'), 'shoots', 'cam0929-card1'), r['file']),
            [float(v) for v in r['af_boxes'].split(';')[0].split(',')],
        )
    except Exception as e:  # noqa
        print('skip', r['file'], e)
        continue
    out.append(
        dict(
            iso=b['iso'],
            shutter=b['shutter'],
            nbits=b['nbits'],
            a=b['a_frame'],
            a_iso=b['a_frame'] / (b['iso'] / 1000),
            b=0.5 * (b['obv'][1] + b['obv'][2]),
            nf=b['nf_frame'],
            tiles=b['noise_tiles'],
        )
    )
json.dump(out, open(sys.argv[1], 'w'), default=float)
for i in sorted({o['iso'] for o in out}):
    for sh in ('Electronic First Curtain', 'Electronic'):
        s = [o for o in out if o['iso'] == i and o['shutter'] == sh]
        if s:
            print(
                'ISO %5d %-25s n=%2d a/(ISO/1000) median %.3f sd %.3f  b median %.0f  nf %.3f'
                % (
                    i,
                    sh,
                    len(s),
                    np.median([o['a_iso'] for o in s]),
                    np.std([o['a_iso'] for o in s]),
                    np.median([o['b'] for o in s]),
                    np.nanmedian([o['nf'] for o in s]),
                )
            )
