# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code. Reads the card read only through scratch symlinks.
"""Appends the D4 rows (the 107 JPEG-noedge frames of the 861-frame card subset, noedge/frames4.pkl) to <ZR_OUT>/meta.pkl as set
'd4' (idempotent). The Noise Gate state of the viewer cache goes in 'gate' (the trigger needs it on)."""

import os
import pickle

import pandas as pd

import zr_meta as M

OUT = os.environ['ZR_OUT']
SCR = os.environ['MAGPIE_SCRATCH']

if __name__ == '__main__':
    fn = os.path.join(OUT, 'meta.pkl')
    R = [r for r in pickle.load(open(fn, 'rb')) if r['set'] != 'd4']
    f = pd.read_pickle(os.path.join(SCR, 'noedge', 'frames4.pkl'))
    ne = f[f.level == 'noedge']
    for r in ne.to_dict('records'):
        o = dict(set='d4', file=r['file'], path=os.path.join(SCR, 'noedge', 'links4', r['file']), iso=float(r['iso']), gate=r.get('raw_gate') == 'on',
                 burst='b%s' % r['burst'], stratum='d4')  # fmt: skip
        o.update(M.read_meta(o['path']))
        b = o['boxes'][0] if o['boxes'] else None
        o['box'] = tuple(int(round(v)) for v in b) if b is not None else None
        R.append(o)
    pickle.dump(R, open(fn, 'wb'))
    print(len(R), 'rows,', sum(r['set'] == 'd4' for r in R), 'd4')
