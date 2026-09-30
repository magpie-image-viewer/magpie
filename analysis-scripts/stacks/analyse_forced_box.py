#!/usr/bin/env python3
# THROWAWAY spike (stack-eval): prototype code, not part of the runtime.
"""First-pass analysis of frames that carry no AF box, with one fixed box supplied from outside.

The Olympus coffee stack is shot in manual focus, so the runtime gives its frames no AF box and scores
nothing. This script measures such frames exactly like the runtime's first pass (field.boxbackend.analyse,
backend cpp) after adding one constant box to the file's metadata, in this process only (field.orf.read is
wrapped; no runtime file is changed). Frames that already have an AF box keep it. The rows go to a
cache.json in the same format as af_field.py's, for score_stacks.py.

usage: analyse_forced_box.py FOLDER --box cx,cy,w,h --cache-out cache.json [--tiles DIR]
  --box  centre and size as fractions of the image width and height (the same box for every frame)
Set MAGPIE_ORF_CACHE to a scratch folder and MAGPIE_SHARPLIB to the sharplib build.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from field import boxbackend, orf   # noqa: E402
import af_field                      # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('folder')
    ap.add_argument('--box', required=True)
    ap.add_argument('--cache-out', required=True)
    ap.add_argument('--tiles', default=None)
    a = ap.parse_args()
    cx, cy, bw, bh = [float(v) for v in a.box.split(',')]
    orig = orf.read

    def read(path, *args, **kw):
        e = orig(path, *args, **kw)
        if not e.get('ValidAFPoints'):
            W, H = orf.crop_size(e, path)
            e['AFImageWidth'], e['AFImageHeight'] = W, H
            e['ValidAFPoints'] = e['NumAFPoints'] = 1
            e['AFAreaWidths'], e['AFAreaHeights'] = str(round(bw * W)), str(round(bh * H))
            e['AFAreaXPositions'], e['AFAreaYPositions'] = str(round((cx - .5) * W)), str(round((.5 - cy) * H))
        return e
    orf.read = read
    paths = af_field.find([a.folder])
    tiles = a.tiles or os.path.join(os.path.dirname(os.path.abspath(a.cache_out)), 'tiles')
    os.makedirs(tiles, exist_ok=True)
    boxbackend.worker_init('cpp')
    cache = {}
    for p in paths:
        r = boxbackend.analyse(p, tiles, 'cpp')
        if 'error' in r:
            print('error', p, r['error'], file=sys.stderr)
        cache[f'{af_field.CACHE_V}:{os.path.abspath(p)}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}'] = r
    json.dump(cache, open(a.cache_out, 'w'))
    print(len(cache), 'rows', file=sys.stderr)


if __name__ == '__main__':
    main()
