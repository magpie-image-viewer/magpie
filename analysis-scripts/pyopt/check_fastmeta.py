#!/usr/bin/env python3
"""Check field/fastmeta.py against exiftool (field/meta.py) tag by tag on many CR3s.

usage: check_fastmeta.py --list files.txt [-j 4] [--cache exif.json]

For every CR3: af_bird.read_cr3 -> exiftool (meta.ExifTool.meta) and fastmeta.meta on the same
header bytes; every key/value exiftool returns (SourceFile excluded) must be equal (floats within
1e-9 relative). Prints the mismatching tags, the fallbacks (Unsupported) and the timing of both.
The exiftool results are cached (--cache) so re-checks after a fastmeta change are fast.
"""

import argparse, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
from core import af_bird  # noqa: E402
from field import fastmeta, meta  # noqa: E402

_ET = None


def _exif(p):
    global _ET
    if _ET is None:
        _ET = meta.ExifTool()
    head, _ = af_bird.read_cr3(p)
    t0 = time.perf_counter()
    e = _ET.meta(os.path.basename(p), head)
    return p, e, time.perf_counter() - t0


def same(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return a == b or abs(a - b) <= 1e-9 * max(abs(a), abs(b))
    return a == b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list', required=True)
    ap.add_argument('-j', type=int, default=4)
    ap.add_argument('--cache', default='')
    a = ap.parse_args()
    paths = [l.strip() for l in open(a.list) if l.strip()]
    cache = {}
    if a.cache and os.path.isfile(a.cache):
        cache = json.load(open(a.cache))
    todo = [p for p in paths if p not in cache]
    te = []
    if todo:
        with ProcessPoolExecutor(a.j) as pool:
            for p, e, dt in pool.map(_exif, todo, chunksize=8):
                cache[p] = e
                te.append(dt)
        if a.cache:
            json.dump(cache, open(a.cache, 'w'))
    bad, fall, tf = {}, [], []
    nbad = 0
    for p in paths:
        e = cache[p]
        head, _ = af_bird.read_cr3(p)
        t0 = time.perf_counter()
        try:
            f = fastmeta.meta(head)
        except fastmeta.Unsupported as x:
            fall.append((p, str(x)))
            continue
        tf.append(time.perf_counter() - t0)
        wrong = False
        for k, v in e.items():
            if k == 'SourceFile':
                continue
            if k not in f or not same(f[k], v):
                bad.setdefault(k, []).append((p, v, f.get(k, '<missing>')))
                wrong = True
        for k in f:
            if k not in e:
                bad.setdefault(k + ' (extra)', []).append((p, None, f[k]))
                wrong = True
        nbad += wrong
    print(
        f'{len(paths)} files: {len(paths) - len(fall) - nbad} identical, {nbad} with differences, '
        f'{len(fall)} fallbacks to exiftool'
    )
    if te:
        print(
            f'exiftool {1000 * sum(te) / len(te):.1f} ms/file (parallel -j {a.j}); '
            f'fastmeta {1000 * sum(tf) / max(len(tf), 1):.3f} ms/file'
        )
    elif tf:
        print(f'fastmeta {1000 * sum(tf) / len(tf):.3f} ms/file')
    for k, v in sorted(bad.items()):
        print(f'  {k}: {len(v)} files, e.g. {v[0][0]}: exiftool {str(v[0][1])[:80]!r} fast {str(v[0][2])[:80]!r}')
    for p, x in fall[:20]:
        print(f'  fallback {p}: {x}')


if __name__ == '__main__':
    main()
