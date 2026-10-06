# THROWAWAY spike code (RAW v3n, 2026-10-06). Not runtime. Raw files are opened read only (the embedded JPEG size only).
"""The common reference of the v3n spike: about 200 frames, 10 grid tiles of 256 px each (about 2000 tiles), the same for every
variant and for J5, RAW v1 and RAW v2, ranked within an ISO band.

Frames: the picker's v2.csv rows (they carry the pooled noise of RAW v2) that are not among the 854 graded frames and not among
the 336 frames of the round-2 picker; per ISO band (<1600, 1600-5000, >=6400) FRAMES_BAND frames, one per burst first and
then repeats of a burst, drawn with a seeded generator. Tiles: the picker's centred 256 px grid over the embedded JPEG
(picker/grid.geometry), TILES_FRAME random tiles of it per frame. Writes $V3N_OUT/ref_frames.csv and ref_tiles.csv (the file
list and the tile boxes, for the rater to reuse). Usage: select_ref.py"""

import csv
import io
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'picker'))

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
OUT = os.environ.get('V3N_OUT', os.path.join(RN, 'v3n'))
RAWS = os.environ.get('MAGPIE_RAWS', '')
SEED = 20261007
FRAMES_BAND = 67  # frames per ISO band (3 bands: about 200 frames)
TILES_FRAME = 10  # grid tiles per frame (about 2000 tiles)
TILE = 256  # tile side, embedded-JPEG px (the picker's)
BANDS = ('lt1600', '1600-5000', 'ge6400')


def path_of(r):
    """raw path of a frames.csv row"""
    for q in (
        os.path.join(RAWS, r['rel']),
        os.path.join(RAWS, r['folder'], r['file']),
        os.path.join(RAWS, r['folder'], r['dir'], r['file']),
    ):
        if os.path.isfile(q):
            return q
    raise FileNotFoundError(r['rel'])


def main():
    from PIL import Image
    from field import cr3
    import glob

    fr = {r['rel']: r for r in csv.DictReader(open(os.path.join(RN, 'base', 'frames.csv')))}
    v2 = {r['rel']: r for r in csv.DictReader(open(os.path.join(RN, 'pick', 'v2.csv')))}
    mv = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))
    root = RAWS.rstrip('/') + '/'
    rel854 = {r['path'][len(root) :] if r['path'].startswith(root) else r['path'] for r in mv}
    items = {i['rel'] for i in json.load(open(os.path.join(RN, 'pick', 'items.json')))}
    picks = {
        r['rel']
        for r in csv.DictReader(open(sorted(glob.glob(os.path.join(RN, 'pick', 'picks-round2-final-*.csv')))[-1]))
    }
    cand = [r for r in v2 if r in fr and r not in rel854 and r not in items and r not in picks]
    rng = np.random.default_rng(SEED)
    frames, tiles = [], []
    for band in BANDS:
        rels = sorted(r for r in cand if fr[r]['isoband'] == band)
        rng.shuffle(rels)
        seen, first, rest = set(), [], []
        for r in rels:
            (rest if fr[r]['bid'] in seen else first).append(r)
            seen.add(fr[r]['bid'])
        pick = (first + rest)[:FRAMES_BAND]
        for rel in pick:
            f = fr[rel]
            path = path_of(f)
            _, jpg = cr3.read_cr3(path)
            W, H = Image.open(io.BytesIO(jpg)).size
            nx, ny = W // TILE, H // TILE
            x0, y0 = (W - nx * TILE) // 2, (H - ny * TILE) // 2
            sel = rng.choice(nx * ny, size=min(TILES_FRAME, nx * ny), replace=False)
            frames.append(dict(rel=rel, path=path, burst=f['bid'], iso=f['iso'], isoband=band, W=W, H=H, af_box=f['af_boxes'].split(';')[0], es=f['es'], noise_a=v2[rel]['noise_a'], noise_nf=v2[rel]['noise_nf'], stratum=f['stratum']))  # fmt: skip
            for k in sorted(sel):
                cy, cx = divmod(int(k), nx)
                tiles.append(dict(rel=rel, isoband=band, iso=f['iso'], cell=int(k), x0=x0 + cx * TILE, y0=y0 + cy * TILE, x1=x0 + (cx + 1) * TILE, y1=y0 + (cy + 1) * TILE))  # fmt: skip
        print(band, 'candidates', len(rels), 'frames', len(pick), flush=True)
    os.makedirs(OUT, exist_ok=True)
    for name, rows in (('ref_frames.csv', frames), ('ref_tiles.csv', tiles)):
        with open(os.path.join(OUT, name), 'w', newline='') as fh:
            w = csv.DictWriter(fh, list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    print('frames', len(frames), 'tiles', len(tiles))


if __name__ == '__main__':
    main()
