#!/usr/bin/env python3
"""Build the blind anchor set for the user's own head-sharpness ratings.

Items (one 1024 x 768 crop at true 1:1 from the full embedded JPEG, plus a small
context view with the crop outlined; no AF box, no names, no EXIF):
  - the 57 stage-2 REF frames that were chosen by max es_rel (placement from
    ref_rerate_key.csv);
  - 120 frames from the agent-rated population (sharp_audit/frames_rated.csv),
    single AF box, stratified 15 per ISO band x (perched / takeoff) cell, crop
    centred on the AF box; REF frames excluded;
  - 12 repeats of random items above under new IDs (rater self-consistency).

Key (ID -> file, kind, crop) goes to park1-blindkey/anchor/anchor_key.csv.
Images go to park1-work/anchor_items/ with random IDs only.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys, random, string, csv
import numpy as np, pandas as pd
from PIL import Image, ImageDraw
from concurrent.futures import ProcessPoolExecutor

REPO = PATHS.REPO
sys.path.insert(0, REPO)
from core import af_bird
from field import tjdec

RAW = f'{PATHS.RAWS}/shoots/park1'
AUDIT = f'{PATHS.RAWS}/park1-work/sharp_audit'
REFKEY = f'{PATHS.RAWS}/park1-blindkey/ref_rerate_key.csv'
OUT_ITEMS = f'{PATHS.RAWS}/park1-work/anchor_items'
OUT_KEY = f'{PATHS.RAWS}/park1-blindkey/anchor'
CW, CH = 1024, 768
CTX_W = 540
SEED = int.from_bytes(os.urandom(8), 'little')


def crop_box(cx, cy, W, H):
    x0 = int(round(min(max(cx - CW / 2, 0), W - CW)))
    y0 = int(round(min(max(cy - CH / 2, 0), H - CH)))
    return x0, y0, x0 + CW, y0 + CH


def render(item):
    head, jpg = af_bird.read_cr3(os.path.join(RAW, item['dir'], item['file']))
    W, H, _ = tjdec.header(jpg)
    x0, y0, x1, y1 = crop_box(item['cx'], item['cy'], W, H)
    rgb = tjdec.decode(jpg, (x0, y0, x1, y1), gray=False)
    Image.fromarray(rgb).save(os.path.join(OUT_ITEMS, item['id'] + '.jpg'), quality=95)
    small = tjdec.decode(jpg, scale=8, gray=False)
    im = Image.fromarray(small)
    k = CTX_W / im.width
    im = im.resize((CTX_W, round(im.height * k)), Image.BILINEAR)
    s = CTX_W / W
    ImageDraw.Draw(im).rectangle([x0 * s, y0 * s, x1 * s, y1 * s], outline=(255, 220, 0), width=2)
    im.save(os.path.join(OUT_ITEMS, item['id'] + '_ctx.jpg'), quality=85)
    return dict(item, x0=x0, y0=y0, x1=x1, y1=y1)


def main():
    rng = random.Random(SEED)
    os.makedirs(OUT_ITEMS, exist_ok=True)
    os.makedirs(OUT_KEY, exist_ok=True)
    if os.listdir(OUT_ITEMS):
        sys.exit('anchor_items/ is not empty; refusing to overwrite')
    items = []
    ref = pd.read_csv(REFKEY)
    ref = ref[ref.kind == 'ref_esrel']
    for r in ref.itertuples():
        items.append(dict(kind='ref_esrel', dir=r.dir, file=r.file, cx=float(r.cx), cy=float(r.cy), iso=int(r.iso)))
    refset = set(zip(ref.dir, ref.file))
    d = pd.read_csv(os.path.join(AUDIT, 'frames_rated.csv'))
    d = d[(d.af_mode == 'single') & d.af_boxes.notna()]
    d = d[[(a, b) not in refset for a, b in zip(d.dir, d.file)]]
    d['grp'] = np.where(d.phase == 'perched', 'perched', 'takeoff')
    for (band, grp), g in d.groupby(['iso_band', 'grp']):
        take = g.sample(min(15, len(g)), random_state=rng.randrange(2**31))
        for r in take.itertuples():
            b = [float(v) for v in r.af_boxes.split(',')]
            items.append(
                dict(
                    kind='sample_' + grp,
                    dir=r.dir,
                    file=r.file,
                    cx=(b[0] + b[2]) / 2,
                    cy=(b[1] + b[3]) / 2,
                    iso=int(r.iso),
                )
            )
    for it in rng.sample(items, 12):
        items.append(dict(it, kind='repeat:' + it['kind']))
    ids = set()
    for it in items:
        while True:
            i = ''.join(rng.choice(string.ascii_uppercase) for _ in range(5))
            if i not in ids:
                ids.add(i)
                it['id'] = i
                break
    rng.shuffle(items)
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        done = list(ex.map(render, items, chunksize=2))
    for n, it in enumerate(done, 1):
        it['order'] = n
    cols = ['id', 'order', 'kind', 'dir', 'file', 'iso', 'cx', 'cy', 'x0', 'y0', 'x1', 'y1']
    pd.DataFrame(done)[cols].to_csv(os.path.join(OUT_KEY, 'anchor_key.csv'), index=False)
    with open(os.path.join(OUT_ITEMS, 'order.txt'), 'w') as f:
        f.write('\n'.join(it['id'] for it in done) + '\n')
    for fn in os.listdir(OUT_ITEMS):
        os.utime(os.path.join(OUT_ITEMS, fn), (1790000000, 1790000000))
    print(len(done), 'items;', pd.Series([it['kind'] for it in done]).value_counts().to_dict())


if __name__ == '__main__':
    main()
