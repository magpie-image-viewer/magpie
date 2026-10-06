# THROWAWAY spike code (not runtime): RAW Detail v2 + v1 features on the 854-frame study table (merged_v2.csv), AF box
# = the row's x0,y0,x1,y1. Reuses prep / comp of auc_v2feat.py. Pool key (model, ISO, shutter mode, bit depth), gain pooled
# by median over the table. Usage: m854_feat.py <merged_v2.csv> <out.csv> [workers]   (at most 4 workers; limit N rows with
# env M854_LIMIT). Reads CR3s read only.
import csv
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import rawdetail_v2 as R
from auc_v2feat import comp, prep


def main():
    src, dst = sys.argv[1], sys.argv[2]
    nw = min(int(sys.argv[3]) if len(sys.argv) > 3 else 4, 4)
    rows = list(csv.DictReader(open(src)))
    lim = int(os.environ.get('M854_LIMIT', '0'))
    if lim:
        rows = rows[:lim]
    jobs = [(r['path'], r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))) for r in rows]
    t0 = time.time()
    with Pool(nw) as p:
        prepared = []
        for i, x in enumerate(p.imap(prep, jobs, chunksize=2)):
            prepared.append(x)
            if i % 100 == 0:
                print('prepared', i, '%.0f s' % (time.time() - t0), flush=True)
        ok = [x for x in prepared if x[1] is not None]
        for x in prepared:
            if x[1] is None:
                print('FAIL', x[0], x[3], flush=True)
        keyf = {x[0]: R.pool_key(x[2], x[1]['iso'], x[1]) for x in ok}
        pool = R.pool_noise([(keyf[x[0]], x[1]['a_frame'], x[1]['nf_frame']) for x in ok])
        cj = [(x[0], x[1], pool[keyf[x[0]]][0], pool[keyf[x[0]]][1]) for x in ok]
        out = []
        for i, r in enumerate(p.imap(comp, cj, chunksize=2)):
            a, nf, n = pool[keyf[r['key']]]
            r.update(pool_key='|'.join(map(str, keyf[r['key']])), pool_n=n, pool_a=a, pool_nf=nf)
            out.append(r)
            if i % 100 == 0:
                print('computed', i, '%.0f s' % (time.time() - t0), flush=True)
    with open(dst, 'w', newline='') as f:
        w = csv.DictWriter(f, list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    print('done', len(out), 'of', len(jobs), '%.0f s' % (time.time() - t0))


if __name__ == '__main__':
    main()
