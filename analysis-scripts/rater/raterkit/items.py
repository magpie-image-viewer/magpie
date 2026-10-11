"""The item builder: rows in, a servable round folder out.

`build(rows, cfg)` takes one row per frame (a dict, see ROW below) and the normalised config (`config.load`) and writes, in
`cfg['dir']`:

  items.json   served: per item idx, id, x (crop size and zone), h (1 when a highlight overlay exists), and in cards mode
               cards (key, value, verdict, sub, img) and info. Blind rounds carry nothing else, which build() checks.
  config.json  served: the display part of the config (config.page_config)
  server.json  private: the host and port of the config (read by `python -m raterkit serve`)
  strata.csv   hidden, never served: idx, id, identity, burst, source, box, orientation, every `strata` field of the rows
               (tap mode: also crop_win, the crop window in the stored frame, and frame_w, frame_h, the stored frame size)
               and the card readings (card_<key>_value / _verdict / _rank). The analysis helpers read it.
  img/         served: <n>_x.jpg the crop, <n>_h.png the aligned highlight, <n>_c<key>.jpg a card visual

ROW (keys of the dict of one frame):
  source      path of the CR3 (its embedded full-size JPEG is used) or of a JPEG; read only
  file, datetime   the frame identity (file name, time stamp); R52 file names wrap, the pair does not
  box         the zone (x0, y0, x1, y1) in the stored frame, a tuple or the string 'x0,y0,x1,y1'
  orientation EXIF orientation text of the frame ('Horizontal (normal)', 'Rotate 270 CW', ...; default none)
  burst       burst name: no two frames of one burst are next to each other in the shuffled order, and the analysis bootstraps
              over bursts
  strata      dict of hidden fields (stratum, iso, band, readings, ...); never sent to the page
  cards       cards mode: one dict per config card, in the same order: key, value (the big text), verdict (a word, also the
              CSS class of the verdict line, e.g. sharp / soft), sub (small text), image (a PIL image, array, bytes or file
              path of the card visual), rank (optional, a within-band rank 0..1 for the strict pick rule)
  info        cards mode: dict of the config's info fields (iso, gamma, ...)
  areas       optional list of (x0, y0, x1, y1, kind) boxes in the stored frame that the page's Area toggle (z) shows on the
              crop: kind 'measure' is the measured area (the rest of the crop is dimmed), 'af' the camera's AF box (red
              outline); without areas the zone is the measured area (policy subject: no area)
  highlight   optional image aligned to the frame (the stored frame size) or to the zone (the zone size), RGBA or L; it is
              cropped and rotated like the crop and saved as <n>_h.png

Tap mode: box is the subject box and the crop is that box padded (crop policy 'subject'); the page shows the whole crop.
The crop is the embedded JPEG at its native scale, cut around the zone (crop.py); the zone outline is drawn by the page
over it, never burned into the crop. The shuffle is seeded (cfg seed) with no two frames of a burst next to each other; with
no seed the row order is kept. Frames an earlier round showed are handled by cfg exclusion (error, drop, allow); the frames
of the built round are registered under its name. A round that already has a picks.csv is not rebuilt unless force.
"""

import csv
import json
import os
import time
from multiprocessing import get_context

import numpy as np

from . import config, crop, exclude

SERVED_BLIND = {
    'idx',
    'id',
    'x',
    'h',
}  # x holds geometry only: size, zone, m (the Area toggle's boxes)  # keys an item of a blind round may have


def parse_box(b):
    """(x0, y0, x1, y1) ints from a tuple, a list or the string 'x0,y0,x1,y1'"""
    v = [int(float(t)) for t in (b.split(',') if isinstance(b, str) else b)]
    if len(v) != 4 or v[2] <= v[0] or v[3] <= v[1]:
        raise ValueError('box %r: need x0, y0, x1, y1 with x1 > x0 and y1 > y0' % (b,))
    return tuple(v)


def shuffle(rows, seed):
    """rows in a seeded random order with no two frames of one burst next to each other (as the rounds 5-7 shuffle); an
    empty burst name counts as its own burst per frame"""
    rng = np.random.default_rng(seed)
    order = [rows[j] for j in rng.permutation(len(rows))]
    n = len(order)

    def bid(i):
        return order[i].get('burst') or ('#%d' % id(order[i]))

    def clash(i):
        return i + 1 < n and bid(i) == bid(i + 1)

    for _ in range(50 * n):
        bad = [i for i in range(n - 1) if clash(i)]
        if not bad:
            break
        i = bad[int(rng.integers(len(bad)))] + 1
        j = int(rng.integers(n))
        order[i], order[j] = order[j], order[i]
    if any(clash(i) for i in range(n - 1)):
        raise ValueError('shuffle left adjacent frames of one burst (too few bursts for %d frames)' % n)
    return order


def _job(job):
    """(n, source, box, orientation, crop table, img folder, highlight, cards, card_max) -> dict(n, x, h, cards): writes the
    files of one item (a process-pool worker)"""
    n, source, box, ori, ct, img, hl, cards, card_max, areas = job
    r = crop.make(source, box, ori, ct, os.path.join(img, '%d_x.jpg' % n),
                  os.path.join(img, '%d_h.png' % n) if hl is not None else None, hl)  # fmt: skip
    for c in cards:
        if c.get('image') is not None:
            crop.save_card(c['image'], os.path.join(img, '%d_c%s.jpg' % (n, c['key'])), card_max, ct['quality'])
    if areas is None:
        areas = [] if ct['policy'] == 'subject' else [r['zone'] + ['measure']]
    else:
        areas = [b + [str(a[4])] for a in areas if (b := crop.box_in_crop(a[:4], r['win'], ori))]
    if areas:
        r['m'] = areas  # geometry only: the areas the Area toggle draws
    extra = dict(win=r.pop('win'), frame=r.pop('frame'))  # private: not part of the served item
    return dict(n=n, x=r, h=hl is not None, **extra)


def _fmt(v):
    return '' if v is None else ('%.5g' % v if isinstance(v, float) else str(v))


def check_rows(rows, cfg):
    """normalise and check the rows (a new list of dicts); ValueError names the first problem"""
    out, seen = [], set()
    keys = [c['key'] for c in cfg['cards']]
    for k, r in enumerate(rows):
        for need in ('source', 'file', 'box'):
            if not r.get(need):
                raise ValueError('row %d: missing %s' % (k, need))
        r = dict(r, box=parse_box(r['box']), datetime=str(r.get('datetime', '') or ''))
        r.setdefault('orientation', '')
        r.setdefault('burst', '')
        r['strata'] = dict(r.get('strata') or {})
        ident = (r['file'], r['datetime'])
        if ident in seen:
            raise ValueError('row %d: the frame %s %s is in the rows twice' % (k, *ident))
        seen.add(ident)
        cards = list(r.get('cards') or [])
        if cfg['mode'] != 'cards' and (cards or r.get('info')):
            raise ValueError('row %d: a %s round takes no cards and no info' % (k, cfg['mode']))
        if cfg['mode'] == 'cards':
            if [c.get('key') for c in cards] != keys:
                raise ValueError('row %d: cards must have the keys %s in this order' % (k, keys))
            miss = [x['field'] for x in cfg['info'] if x['field'] not in (r.get('info') or {})]
            if miss:
                raise ValueError('row %d: info lacks %s' % (k, miss))
        r['cards'] = cards
        out.append(r)
    return out


def build(rows, cfg, force=False, jobs=6, registry=None, log=print):
    """build the round folder of cfg from rows (see the module docstring). registry is a registry file path to use instead of
    cfg['registry'] (for example an empty one in a reproduction check). -> dict(dir, items, dropped, seconds)."""
    t0 = time.time()
    out = cfg['dir']
    if os.path.isfile(os.path.join(out, 'picks.csv')) and not force:
        raise SystemExit('%s has picks.csv: not rebuilding a round that has answers (force=True to override)' % out)
    rows = check_rows(rows, cfg)
    reg = exclude.Registry(registry or cfg['registry'])
    reg.drop_round(cfg['name'])  # a rebuild of this round does not exclude its own frames
    old = [r for r in rows if not reg.is_new((r['file'], r['datetime']))]
    dropped = 0
    if old and cfg['exclusion'] == 'error':
        raise ValueError('%d frames were shown or graded before (exclusion = error): %s' % (
            len(old), ', '.join('%s %s' % (r['file'], r['datetime']) for r in old[:5])))  # fmt: skip
    if old and cfg['exclusion'] == 'drop':
        gone = {id(r) for r in old}
        rows = [r for r in rows if id(r) not in gone]
        dropped = len(old)
        log('dropped %d frames of earlier rounds' % dropped)
    if not rows:
        raise ValueError('no rows left to build')
    if cfg['seed'] is not None:
        rows = shuffle(rows, cfg['seed'])
    img = os.path.join(out, 'img')
    os.makedirs(img, exist_ok=True)
    ct = cfg['crop']
    todo = [(n, r['source'], r['box'], r['orientation'], ct, img, r.get('highlight') if cfg['highlight'] else None,
             r['cards'], ct['card_max'], r.get('areas')) for n, r in enumerate(rows)]  # fmt: skip
    if jobs > 1 and len(todo) > 1:
        with get_context('spawn').Pool(min(jobs, len(todo))) as P:
            res = {d['n']: d for d in P.imap_unordered(_job, todo, chunksize=2)}
    else:
        res = {d['n']: d for d in map(_job, todo)}
    width = 4 if len(rows) >= 1000 else 3
    items = []
    for n, r in enumerate(rows):
        it = dict(idx=n, id='i%0*d' % (width, n), x=res[n]['x'])
        if res[n]['h']:
            it['h'] = 1
        if cfg['mode'] == 'cards':
            it['cards'] = [dict(key=c['key'], value=str(c.get('value', '')), verdict=str(c.get('verdict', '')),
                                sub=str(c.get('sub', '')), img=int(c.get('image') is not None)) for c in r['cards']]  # fmt: skip
            it['info'] = {x['field']: r['info'][x['field']] for x in cfg['info']}
        elif set(it) - SERVED_BLIND:
            raise AssertionError('blind item carries %s' % sorted(set(it) - SERVED_BLIND))
        items.append(it)
    _dump(os.path.join(out, 'items.json'), dict(items=items))
    # build: a token the page puts into every image URL, so a phone never shows a cached image of another round served on
    # the same address and port (the image names repeat across rounds)
    _dump(
        os.path.join(out, 'config.json'), dict(config.page_config(cfg), build='%s-%x' % (cfg['name'], int(t0 * 1000)))
    )
    _dump(os.path.join(out, 'server.json'), dict(host=cfg['server']['host'], port=cfg['server']['port']))  # private
    fields = []
    for r in rows:
        fields += [k for k in r['strata'] if k not in fields]
    cols = ['idx', 'id', 'file', 'datetime', 'burst', 'source', 'box', 'orientation'] + fields
    tap = cfg['mode'] == 'tap'
    cols += ['crop_win', 'frame_w', 'frame_h'] if tap else []
    for c in cfg['cards']:
        cols += ['card_%s_%s' % (c['key'], s) for s in ('value', 'verdict', 'rank')]
    with open(os.path.join(out, 'strata.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for n, r in enumerate(rows):
            row = [n, items[n]['id'], r['file'], r['datetime'], r['burst'], r['source'], ','.join(str(v) for v in r['box']),
                   r['orientation']] + [_fmt(r['strata'].get(k)) for k in fields]  # fmt: skip
            if tap:
                row += [','.join(str(v) for v in res[n]['win']), *res[n]['frame']]
            for c in r['cards']:
                row += [_fmt(c.get('value')), _fmt(c.get('verdict')), _fmt(c.get('rank'))]
            w.writerow(row)
    for r in rows:
        reg.add((r['file'], r['datetime']), cfg['name'], 'shown', 'built')
    reg.save()
    log('round %s: %d items in %s (%.1f s)' % (cfg['name'], len(items), out, time.time() - t0))
    return dict(dir=out, items=len(items), dropped=dropped, seconds=time.time() - t0)


def _dump(path, obj):
    """json to a temporary file, then rename"""
    with open(path + '.tmp', 'w') as f:
        json.dump(obj, f)
    os.replace(path + '.tmp', path)
