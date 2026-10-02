#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# THROWAWAY spike (flat-detail, 2026-09-30): prototype code, not part of the runtime.
"""First-pass analysis of a folder with the AF box replaced by a named region, per frame-number range.

Does what af_field.py's first pass does (field.boxbackend.analyse, backend cpp, the RAW step included, the gate
calibration file fixed to the one of the normal pass) after wrapping field.meta.af_boxes so it returns the named
region, in this process only. The rows go to a cache.json in af_field.py's format, for stackfeat.py.

usage: headbox_pass.py FOLDER --region LO-HI=x0,y0,x1,y1 [--region ...] --cache-out cache.json --calib gate_calib.json
  --region  frames whose file number is LO..HI use the box x0,y0,x1,y1 (image px)
Set MAGPIE_ORF_CACHE to a scratch folder and MAGPIE_SHARPLIB to the sharplib build.
"""

import argparse, json, os, re, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--region', action='append', required=True)
    ap.add_argument('--cache-out', required=True)
    ap.add_argument('--calib', required=True)
    a = ap.parse_args()
    regs = []
    for s in a.region:
        rng, box = s.split('=')
        lo, hi = (int(v) for v in rng.split('-'))
        regs.append((lo, hi, [float(v) for v in box.split(',')]))
    from field import boxbackend, meta, rawgate

    os.environ[rawgate.CAL_ENV] = a.calib
    cur = {}
    orig = meta.af_boxes

    def af_boxes(e, *args, **kw):
        if cur.get('box'):
            return [tuple(cur['box'])]
        return orig(e, *args, **kw)

    meta.af_boxes = af_boxes
    import af_field

    paths = af_field.find([a.folder])
    tiles = os.path.join(os.path.dirname(os.path.abspath(a.cache_out)), 'tiles')
    os.makedirs(tiles, exist_ok=True)
    boxbackend.worker_init('cpp')
    cache = {}
    for p in paths:
        n = int(
            re.findall(r'(\d+)', os.path.splitext(os.path.basename(p))[0])[-1]
        )  # stem: the extension CR3 has a digit
        cur['box'] = next((b for lo, hi, b in regs if lo <= n <= hi), None)
        r = boxbackend.analyse(p, tiles, 'cpp')
        if 'error' in r:
            print('error', p, r['error'], file=sys.stderr)
        cache[f'{af_field.CACHE_V}:{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'] = r
    json.dump(cache, open(a.cache_out, 'w'))
    print(len(cache), 'rows', file=sys.stderr)


if __name__ == '__main__':
    main()
