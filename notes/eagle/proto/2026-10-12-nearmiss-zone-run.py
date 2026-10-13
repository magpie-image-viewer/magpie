# PROTOTYPE, not runtime code. eagle 2026-10-12.
"""Re-run the section-8 readings (RAW Box pruned and shrink, RAW Detail r2post, L0 features) of
2026-10-12-finest-level-run.py on the head/eye regions the user graded, instead of the AF box.

Regions come from the scratch rate viewer's tracker state (state/tracked.json, frame entry index 8): the runtime's eye
zone (fusion.fa_sm_zone, else parts.eye.zone) and the head box (parts.head.box), in image (crop) px, the same
coordinates as af_boxes. Only frames the user graded (ratings_rate.csv) are run. CR3s are opened read only through
the rate viewer's symbolic links.

Usage: py.sh 2026-10-12-nearmiss-zone-run.py <rate-viewer dir> OUT.csv [workers]
"""

import csv
import importlib.util
import json
import os
import sys
import time
import multiprocessing

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('flrun', os.path.join(HERE, '2026-10-12-finest-level-run.py'))
FL = importlib.util.module_from_spec(spec)
sys.modules['flrun'] = FL  # picklable by name in fork workers
spec.loader.exec_module(FL)


def box_of(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = [int(float(t)) for t in v.split(',')]
    return tuple(int(t) for t in v[:4])


def jobs(rv):
    graded = set()
    for r in csv.DictReader(open(os.path.join(rv, 'ratings_rate.csv'))):
        graded.add(r['path'])
    tr = json.load(open(os.path.join(rv, 'state', 'tracked.json')))
    out = []
    for folder, bursts in tr.items():
        for bv in bursts.values():
            for fn, x in bv['frames'].items():
                p = os.path.join(folder, fn)
                if p not in graded or len(x) < 9 or not isinstance(x[8], dict):
                    continue
                e = x[8]
                fu = e.get('fusion') or {}
                pa = e.get('parts') or {}
                eye = box_of(fu.get('fa_sm_zone')) or box_of((pa.get('eye') or {}).get('zone'))
                head = box_of((pa.get('head') or {}).get('box'))
                tag = os.path.basename(folder)
                if eye:
                    out.append((p, eye, f'{tag}|eye', True))
                if head:
                    out.append((p, head, f'{tag}|head', True))
    return out


def main():
    rv, dst = sys.argv[1], sys.argv[2]
    nw = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    os.nice(10)
    J = jobs(rv)
    print('jobs', len(J), flush=True)
    t0 = time.time()
    rows = []
    with multiprocessing.get_context('fork').Pool(nw) as pool:
        for i, r in enumerate(pool.imap_unordered(FL.frame_row, J, chunksize=1)):
            if 'err' in r:
                print('FAIL', r['path'], r['err'], flush=True)
            rows.append(r)
            if i % 50 == 0:
                print(i, len(J), '%.0f s' % (time.time() - t0), flush=True)
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    print('done', len(rows), '%.0f s' % (time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
