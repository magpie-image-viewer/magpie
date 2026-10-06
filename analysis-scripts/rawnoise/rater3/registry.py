# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code.
"""Registry of the readings the rater shows: one entry per card and per button, in card order.

An entry is a dict:
  id      short key (picks.csv value, image file suffix, item key)
  name    label of the card and the button
  kind    'jpeg' or 'raw' (the selection d is rank_JPEG - rank of a 'raw' reading with select True)
  select  True: the reading takes part in the zone choice and in d (RAW v1, RAW v2). False: it is shown and recorded
          only (RAW v3 n1 and n4): measured on the item zones afterwards (v3.py), absent in the tile stage
  value   f(res) -> raw score of the zone, higher = sharper, or None. res is measure.Measurer.measure_box(rel, box)
  ok      f(res) -> True when the zone has a usable value of this reading (a zone counts as content when every
          entry is ok and the JPEG has an edge tile)
  cell    f(res) -> (score, tint strength) of a sub-window for the map, or None for no tint
  image   f(ctx) -> uint8 RGB array of the card (ctx: dict M, rel, box, jpg, crop, iso, W, H, cells)

Ranks are not here: every reading is ranked against one common reference set of tiles (reference.py).

RAW v3 (analysis-scripts/rawnoise/v3n/v3n.py), variants n1 and n4, are the last two entries (card order: RAW v1, RAW v2,
JPEG, v3 n1, v3 n4). They are measured by v3.py: on the content tiles of the reference frames (stage v3, which writes
ref_tiles_v3.json) and on the zone of every item (stage items). Another reading is one more entry here.
"""

import math

import numpy as np

import viz


def _fin(v):
    return v is not None and math.isfinite(v)


def _score(i):
    def f(res):
        v = res['readings'][i]['score']
        return float(v) if _fin(v) else None

    return f


def _cell_plain(i):
    def f(res):
        v = res['readings'][i]['score']
        return (float(v), 1.0) if _fin(v) else None

    return f


def _ok_any(res):
    return True  # v3 never gates the content flag


def _ok_jpeg(res):
    return _fin(res['readings'][0]['score']) and _fin(res['fa_tile75'])


def _ok_v1(res):
    return _fin(res['readings'][1]['score'])


def _ok_v2(res):
    r = res['readings'][2]
    return r.get('state') == 'detail' and _fin(r['score'])


def _cell_v2(res):
    r = res['readings'][2]
    st = r.get('state')
    if st in ('detail', 'lowsnr') and _fin(r['score']):
        return float(r['score']), 1.0 if st == 'detail' else 0.5
    return None


def _image_cells(rid):
    """the cell map of a reading; for v1 and n1 (nodetail True) the cells of the no-detail test (viz.py header) stay uncoloured"""

    def f(ctx):
        sc, k = ctx['cells'][rid]
        rk = ctx['rank_cells'](rid, sc)
        if rid in ('v1', 'n1') and ctx.get('nodetail') is not None:
            rk = np.where(ctx['nodetail'], np.nan, rk)
        return viz.tint_map(ctx['crop'], rk, k)

    return f


def _image_n4(ctx):
    """n4 on its real 128 px subtiles (viz.n4_map)"""
    sub = ctx['n4sub']
    return viz.n4_map(ctx['crop'], sub, ctx['rank_cells']('n4', sub['post']))


def _v3(i):
    def f(res):
        v = res.get('v3', {}).get(i)
        return float(v) if _fin(v) else None

    return f


def _image_jpeg(ctx):
    return viz.jpeg_card(ctx['jpg'], ctx['box'], ctx['iso'], ctx['W'], ctx['H'])


READINGS = [
    dict(
        id='v1',
        name='RAW v1',
        kind='raw',
        select=True,
        value=_score(1),
        ok=_ok_v1,
        cell=_cell_plain(1),
        image=_image_cells('v1'),
    ),
    dict(
        id='v2',
        name='RAW v2',
        kind='raw',
        select=True,
        value=_score(2),
        ok=_ok_v2,
        cell=_cell_v2,
        image=_image_cells('v2'),
    ),
    dict(
        id='jpeg',
        name='JPEG',
        kind='jpeg',
        select=False,
        value=_score(0),
        ok=_ok_jpeg,
        cell=_cell_plain(0),
        image=_image_jpeg,
    ),
    dict(
        id='n1',
        name='v3 n1',
        kind='raw',
        select=False,
        value=_v3('n1'),
        ok=_ok_any,
        cell=None,
        image=_image_cells('n1'),
    ),
    dict(
        id='n4',
        name='v3 n4',
        kind='raw',
        select=False,
        value=_v3('n4'),
        ok=_ok_any,
        cell=None,
        image=_image_n4,
    ),
]
BY_ID = {r['id']: r for r in READINGS}


def tile_record(res):
    """one zone's measurement as a record: {id: score or None, 'c': 1 when the zone is content}"""
    rec = {r['id']: r['value'](res) for r in READINGS}
    rec['c'] = 1 if all(r['ok'](res) for r in READINGS) else 0
    return rec
