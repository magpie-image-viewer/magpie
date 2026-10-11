# THROWAWAY research script (part-stage prototype): eye localisation of field/parts.py against the camera's AFTrackingArea
# on frames whose AF target is Eye. Stage 1 = subject.find_subject on the AF box; stage 2 = parts.run.
# Usage: $PY analysis-scripts/partstage/ps_eval.py META.pkl OUT.pkl N_PER_FOLDER [SEED] [TARGET]
import os
import pickle
import random
import sys
import time

import numpy as np

from field import cr3, parts, subject


def main(meta, out, n, seed=1, target='Eye'):
    rows = pickle.load(open(meta, 'rb'))
    rows = [r for r in rows if r['target'] == target and r.get('trk') and r.get('box')]
    by = {}
    for r in rows:
        by.setdefault(os.path.dirname(r['path']), []).append(r)
    rng = random.Random(seed)
    res = []
    for d, rs in sorted(by.items()):
        rng.shuffle(rs)
        for r in rs[:n]:
            try:
                _, jpg = cr3.read_cr3(r['path'])
            except Exception as e:
                res.append(dict(r, err=str(e)))
                continue
            W, H = r['W'], r['H']
            t0 = time.perf_counter()
            s = subject.find_subject(jpg, r['box'], None, W, H)
            ms1 = 1e3 * (time.perf_counter() - t0)
            o = dict(r, ms1=ms1, subj=None)
            if s is not None:
                o['subj'] = dict(box=s['box'], conf=s['conf'], cls=s['cls'])
                # warm twice: first call includes session opening
                p = parts.run(jpg, W, H, s['box'], s['cls'], s['mask'], r['box'])
                p = parts.run(jpg, W, H, s['box'], s['cls'], s['mask'], r['box'])
                o['pp'] = p
            res.append(o)
            print(
                d.split('/')[-2:],
                r['file'],
                None if s is None else s['cls'],
                None if not o.get('pp') else o['pp'].get('ms'),
                flush=True,
            )
    pickle.dump(res, open(out, 'wb'))


if __name__ == '__main__':
    a = sys.argv
    main(a[1], a[2], int(a[3]), int(a[4]) if len(a) > 4 else 1, a[5] if len(a) > 5 else 'Eye')
