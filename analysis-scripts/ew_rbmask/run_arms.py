# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, branch sparrow-ew-rbmask). Not imported by the runtime.

Scores every frame the owner's pair picks name on the judged crop with the runtime functions (pairscore.score_burst, as
analysis-scripts/pairval/validate.py does) and, in the same pass, reads the RAW Edge Width variants x and x5 (ew_variants) on the
very window, noise line and edge_ok gate of the shipped reading: rawedge.read is wrapped so that the crop call of each frame also
runs ew_variants.variants on the same arguments, and pairscore._read marks which call is the crop call. Nothing in field/ changes.
Output: <out>/raw_<SET>.json {burst key: dict(v, iso, dtf, names, frames (the shipped score dicts), feats (the merged inputs per
frame, None without a reading), var (per frame: variants() result plus ms of the shipped read and of the variants), ms)}, written
after every burst and resumed on rerun. The picks files are read in place, read only (sha256 and mtime go to <out>/meta_<SET>.json).
usage: python run_arms.py --set H=picks.csv --root H=DIR ... --out DIR [--sample N] [--limit N]"""

import argparse
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pairval'))
sys.path.insert(0, HERE)

import validate  # noqa: E402
from field import pairscore, rawedge  # noqa: E402

import ew_variants  # noqa: E402

_CUR = {'path': None}  # the frame whose crop call is running
_CAP = {}  # path -> variants() result (+ timings) of that frame's crop call
_orig_read = rawedge.read
_orig__read = pairscore._read


def _read_hook(win, ph, origin, a, obv, black, white, mask=None):
    """rawedge.read, plus the variants on the same arguments when this is a crop call"""
    t0 = time.perf_counter()
    r = _orig_read(win, ph, origin, a, obv, black, white, mask=mask)
    t1 = time.perf_counter()
    p = _CUR['path']
    if p is not None:
        try:
            v = ew_variants.variants(win, ph, origin, a, obv, black, white)
        except Exception as e:  # noqa: BLE001 - recorded, not hidden
            v = dict(error=str(e), x=None, x5=None, state_x='error', rb_core=0)
        v['ms_ship'] = 1e3 * (t1 - t0)
        v['ms_var'] = 1e3 * (time.perf_counter() - t1)
        v['masked'] = mask is not None
        _CAP[p] = v
    return r


def _read_wrap(path, jpg, row, box, ro=None):
    _CUR['path'] = path if ro is not None else None
    try:
        return _orig__read(path, jpg, row, box, ro)
    finally:
        _CUR['path'] = None


rawedge.read = _read_hook
pairscore._read = _read_wrap


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--set', required=True, help='NAME=picks.csv (one set)')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--out', required=True)
    ap.add_argument('--sample', type=int, default=1, help='keep every Nth burst')
    ap.add_argument('--limit', type=int, default=0, help='stop after N scored bursts (timing run)')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    sname, path = a.set.split('=', 1)
    groups = validate.read_picks(path, sname)
    if a.sample > 1:
        groups = dict(list(groups.items())[:: a.sample])
    with open(path, 'rb') as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    meta = dict(set=sname, picks=os.path.basename(os.path.dirname(path)), sha256=sha, mtime=os.path.getmtime(path),
                bursts=len(groups), pairs=sum(len(g['rows']) for g in groups.values()), commit_v=pairscore.version())  # fmt: skip
    json.dump(meta, open(os.path.join(a.out, f'meta_{sname}.json'), 'w'))
    print(meta, flush=True)
    fp = os.path.join(a.out, f'raw_{sname}.json')
    cache = json.load(open(fp)) if os.path.isfile(fp) else {}
    done = 0
    for (key, crop), g in groups.items():
        ck = f'{sname}|{key}|{crop}'
        if ck in cache and cache[ck].get('v') == pairscore.version():
            continue
        names = g['names']
        paths = [validate.find(a.root, key, n, sname) for n in names]
        if any(p is None for p in paths):
            print('missing frames, burst left out:', ck, [n for n, p in zip(names, paths) if p is None][:3], flush=True)
            continue
        _CAP.clear()
        reg = [g['reg'][n] for n in names]
        res = pairscore.score_burst(paths, crop, reg, [True] * len(names))
        iso, dtf = None, None
        try:
            iso = pairscore.frame_row(paths[0])[0].get('iso')
            from field import fastframe

            dtf = str(fastframe._meta(paths[0], names[0], False)[0].get('SubSecDateTimeOriginal') or '') or None
        except Exception:  # noqa: BLE001
            pass
        cache[ck] = dict(
            v=pairscore.version(), iso=iso, dtf=dtf, names=names, frames=res['frames'], feats=res['feats'],
            var=[_CAP.get(p) for p in paths], ms=res['ms'],
        )  # fmt: skip
        print(f'scored {ck}: {len(names)} frames, {res["ms"]} ms, iso {iso}', flush=True)
        with open(fp + '.new', 'w', encoding='utf-8') as f:
            json.dump(cache, f)
        os.replace(fp + '.new', fp)
        done += 1
        if a.limit and done >= a.limit:
            break


if __name__ == '__main__':
    main()
