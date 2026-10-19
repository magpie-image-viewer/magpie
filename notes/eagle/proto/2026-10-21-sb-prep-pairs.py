#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Sharpness bias, pass 1c: JPEG greys and EXIF rows of the cached pair frames.
"""For the pair caches of the push-pull study (scores.json: judged crops, scores_af.json: camera AF boxes), pass 2 of the
sharpness-bias study also needs the embedded JPEG grey of each frame's region (the JPEG box below sn_ref 1.70) and the EXIF row the
Diffraction Correction reads. This resolves each frame by its set's scoped roots (validate.find), saves jg_<npz> next to the
window and writes rows.json {ck: {k: row}}. The CR3s are opened read only.

Labels: none read here.
usage: sb-prep-pairs.py --scores scores_af.json --npz DIR --out rows.json --root SET=DIR ... [--workers 8]"""

import argparse
import importlib.util
import json
import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


SB = _load('sbscore', os.path.join(HERE, '2026-10-21-sb-score.py'))
import validate as V  # noqa: E402


def one(job):
    ck, k, path, npz_dir, fn = job
    try:
        return ck, k, SB.save_jpeg_grey(path, npz_dir, fn)
    except Exception as e:
        return ck, k, dict(error=repr(e))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    cache = json.load(open(a.scores))
    jobs, miss = [], 0
    for ck, e in cache.items():
        sname, key, _crop = ck.split('|')
        for k, (fr, n) in enumerate(zip(e['frames'], e['names'])):
            if not fr.get('npz'):
                continue
            p = V.find(a.root, key, n, sname)
            if p is None:
                miss += 1
                continue
            jobs.append((ck, k, p, a.npz, fr['npz']))
    print(f'{len(jobs)} frames, {miss} unresolved', flush=True)
    out = {}
    with Pool(a.workers) as pool:
        for ck, k, row in pool.imap_unordered(one, jobs, chunksize=4):
            out.setdefault(ck, {})[str(k)] = row
    json.dump(out, open(a.out, 'w'))
    print('done', flush=True)


if __name__ == '__main__':
    main()
