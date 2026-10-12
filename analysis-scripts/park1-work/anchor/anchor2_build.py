#!/usr/bin/env python3
"""Round 2 of the user's anchor ratings: is the bird inside Canon's AF box in focus?

Each item is the AF box grown by MARGIN of its size on every side (at least MIN_SIDE
px per side), cut at true 1:1 from the full embedded JPEG, with the box outlined.
Any part of the bird counts (head, body, wings). No names, scores or settings.

Items (park1 single-box frames, at most one per burst per stratum, none of the
round-1 frames):
  - 112 stratified: ISO band (4) x box kind (head square / body rectangle) x box
    motion (box speed below / above the median), 7 per cell;
  - 28 where the old es and the new analysis-scripts/fieldlib/sharp2.py width disagree most (ranks),
    from a stratified pool of 480 frames;
  - 10 repeats under new IDs.
Key -> park1-blindkey/anchor2/anchor2_key.csv; images -> park1-work/anchor2_items/.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys, json, random, string
import numpy as np, pandas as pd
from PIL import Image, ImageDraw
from concurrent.futures import ProcessPoolExecutor

REPO = PATHS.REPO
sys.path.insert(0, REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
from core import af_bird
from field import tjdec, sharp
import sharp2

RAW = f'{PATHS.RAWS}/shoots/park1'
VIEW = PATHS.SCRATCH
KEY1 = f'{PATHS.RAWS}/park1-blindkey/anchor/anchor_key.csv'
OUT_ITEMS = f'{PATHS.RAWS}/park1-work/anchor2_items'
OUT_KEY = f'{PATHS.RAWS}/park1-blindkey/anchor2'
MARGIN, MIN_SIDE = 0.25, 768
CTX_W = 540
SEED = int.from_bytes(os.urandom(8), 'little')


def band(iso):
    return '<=1600' if iso <= 1600 else '1601-3200' if iso <= 3200 else '3201-6399' if iso < 6400 else '>=6400'


def load_frames():
    rows = []
    for d in ('100EOSR5', '101EOSR5'):
        fr = json.load(open(os.path.join(VIEW, 'f100.json' if d == '100EOSR5' else 'f101.json')))['frames']
        for f in fr:
            if f.get('af_mode') == 'single' and f.get('af_boxes') and f.get('iso'):
                rows.append(
                    dict(
                        dir=d,
                        file=f['file'],
                        iso=int(f['iso']),
                        burst=f['burst'],
                        es=f.get('es'),
                        box_speed=f.get('box_speed'),
                        af_boxes=f['af_boxes'],
                        kind=f['box_kind'],
                    )
                )
    df = pd.DataFrame(rows)
    b = df.af_boxes.str.split(',', expand=True).astype(float)
    df['x0'], df['y0'], df['x1'], df['y1'] = b[0], b[1], b[2], b[3]
    df['band'] = df.iso.map(band)
    df['bkey'] = df.dir + ':' + df.burst.astype(str)
    return df


def crop_of(r, W, H):
    w, h = r['x1'] - r['x0'], r['y1'] - r['y0']
    cw, ch = max(w * (1 + 2 * MARGIN), MIN_SIDE), max(h * (1 + 2 * MARGIN), MIN_SIDE)
    cw, ch = min(cw, W), min(ch, H)
    cx, cy = (r['x0'] + r['x1']) / 2, (r['y0'] + r['y1']) / 2
    x0 = int(round(min(max(cx - cw / 2, 0), W - cw)))
    y0 = int(round(min(max(cy - ch / 2, 0), H - ch)))
    return x0, y0, x0 + int(round(cw)), y0 + int(round(ch))


def score_new(r):
    """old es is known; new: sharp2.focus on the af_field decode region"""
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
        W, H, _ = tjdec.header(jpg)
        R, b = sharp.region((r['x0'], r['y0'], r['x1'], r['y1']), W, H)
        y = tjdec.decode_gray(jpg, R)
        o = sharp2.focus(y, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
        return o['w']
    except Exception:
        return float('nan')


def render(r):
    head, jpg = af_bird.read_cr3(os.path.join(RAW, r['dir'], r['file']))
    W, H, _ = tjdec.header(jpg)
    x0, y0, x1, y1 = crop_of(r, W, H)
    im = Image.fromarray(tjdec.decode(jpg, (x0, y0, x1, y1), gray=False))
    bx = [r['x0'] - x0 - 2, r['y0'] - y0 - 2, r['x1'] - x0 + 1, r['y1'] - y0 + 1]
    ImageDraw.Draw(im).rectangle(bx, outline=(255, 220, 0), width=2)  # outline just outside the box
    im.save(os.path.join(OUT_ITEMS, r['id'] + '.jpg'), quality=93)
    sm = Image.fromarray(tjdec.decode(jpg, scale=8, gray=False))
    sm = sm.resize((CTX_W, round(sm.height * CTX_W / sm.width)), Image.BILINEAR)
    s = CTX_W / W
    ImageDraw.Draw(sm).rectangle([x0 * s, y0 * s, x1 * s, y1 * s], outline=(255, 220, 0), width=2)
    sm.save(os.path.join(OUT_ITEMS, r['id'] + '_ctx.jpg'), quality=85)
    return dict(r, cx0=x0, cy0=y0, cx1=x1, cy1=y1)


def pick(df, n, rng, used):
    """n rows, at most one per burst, skipping bursts in `used`"""
    out = []
    for i in rng.sample(range(len(df)), len(df)):
        r = df.iloc[i]
        if r.bkey in used:
            continue
        used.add(r.bkey)
        out.append(r.to_dict())
        if len(out) == n:
            break
    return out


def main():
    rng = random.Random(SEED)
    os.makedirs(OUT_ITEMS, exist_ok=True)
    os.makedirs(OUT_KEY, exist_ok=True)
    if os.listdir(OUT_ITEMS):
        sys.exit('anchor2_items/ is not empty; refusing to overwrite')
    df = load_frames()
    k1 = pd.read_csv(KEY1)
    df = df[~(df.dir + '/' + df.file).isin(k1.dir + '/' + k1.file)]
    df = df[df.box_speed.notna()]  # first frame of a burst has no box speed
    med = df.box_speed.median()
    df['moving'] = np.where(df.box_speed > med, 'moving', 'static')
    items = []
    for (bd, kd, mv), g in df.groupby(['band', 'kind', 'moving']):
        used = set()
        items += [dict(r, sel=f'strat:{bd}:{kd}:{mv}') for r in pick(g, 7, rng, used)]
    chosen = set(r['dir'] + '/' + r['file'] for r in items)
    pool = []
    for _, g in df[~(df.dir + '/' + df.file).isin(chosen)].groupby(['band', 'kind']):
        pool += pick(g, 60, rng, set())
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        ws = list(ex.map(score_new, pool, chunksize=4))
    p = pd.DataFrame(pool)
    p['w_new'] = ws
    p = p[np.isfinite(p.es.astype(float)) & np.isfinite(p.w_new)]
    # es: higher = sharper; w: lower = sharper -> compare rank of es with rank of -w
    p['dis'] = (p.es.rank(pct=True) - (-p.w_new).rank(pct=True)).abs()
    top = p.sort_values('dis', ascending=False).head(28)
    items += [dict(r, sel='disagree') for r in top.drop(columns=['dis']).to_dict('records')]
    for it in rng.sample(items, 10):
        items.append(dict(it, sel='repeat:' + it['sel']))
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
    cols = [
        'id',
        'order',
        'sel',
        'dir',
        'file',
        'iso',
        'band',
        'kind',
        'moving',
        'box_speed',
        'es',
        'w_new',
        'x0',
        'y0',
        'x1',
        'y1',
        'cx0',
        'cy0',
        'cx1',
        'cy1',
    ]
    pd.DataFrame(done).reindex(columns=cols).to_csv(os.path.join(OUT_KEY, 'anchor2_key.csv'), index=False)
    with open(os.path.join(OUT_ITEMS, 'order.txt'), 'w') as f:
        f.write('\n'.join(it['id'] for it in done) + '\n')
    for fn in os.listdir(OUT_ITEMS):
        os.utime(os.path.join(OUT_ITEMS, fn), (1790000000, 1790000000))
    print(len(done), 'items;', pd.Series([it['sel'].split(':')[0] for it in done]).value_counts().to_dict())


if __name__ == '__main__':
    main()
