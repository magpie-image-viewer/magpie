# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-26 -- THROWAWAY (sparrow-box2p): re-read the u_geo stack frames and the card-ladder frames with the runtime of this
checkout (readings.read_frame: the two-pass Box Edges as fa_tile75, box_src, sn_ref, airy) so refit_be2p.py can refit the level v3 Box Edges forward
line on them. Frames and boxes come from eagle's collections (rows_pair_r2.json, rows_card_r2.json, labels in eagle-level-v3/frames.json); no label is
used here. RAWs are read only. Use: collect_be2p.py OUT.json  (needs MAGPIE_DATA, the agent environment, and MAGPIE_SHARPLIB at the build with
sharp_measure_tile). Run with taskset -c 0-3."""

import json
import multiprocessing as mp
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from readings import read_frame  # noqa: E402

DATA = os.environ['MAGPIE_DATA']
EC = f'{DATA}/eagle-content-correction'


def work(job):
    """(key, record) of one frame: the runtime readings at job's path and box"""
    key, path, box = job
    f = read_frame(path, box)
    if 'err' in f:
        return key, dict(err=f['err'])
    keep = ('fa_tile75', 'sn_ref', 'box_src', 'airy', 'fa_p', 'es_n50')
    return key, {k: f.get(k) for k in keep}


def main():
    out_path = sys.argv[1]
    lab = json.load(open(f'{DATA}/eagle-level-v3/frames.json'))
    old = {(r['stack'], r['name']) for r in lab if r['kind'] == 'old'}
    jobs = []
    for r in json.load(open(f'{EC}/rows_pair_r2.json')):
        if 'err' not in r and (r['group'], r['name']) in old:
            jobs.append((f"old|{r['group']}|{r['name']}", r['path'], r['box_used']))
    for r in json.load(open(f'{EC}/rows_card_r2.json')):
        if 'err' not in r:
            jobs.append((f"card|{r['stack']}|{r['name']}", r['path'], r['box_used']))
    for j in jobs:
        if not os.path.exists(j[1]):
            raise SystemExit(f'missing input file {j[1]}')
    res = {}
    with mp.Pool(4) as pool:
        for i, (k, v) in enumerate(pool.imap_unordered(work, jobs, chunksize=4)):
            res[k] = v
            if i % 100 == 0:
                print(i, len(jobs), flush=True)
    json.dump(res, open(out_path, 'w'))
    print('done', len(res), 'errors', sum('err' in v for v in res.values()))


if __name__ == '__main__':
    main()
