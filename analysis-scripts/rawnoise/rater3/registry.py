# THROWAWAY research code (RAW noise spike, round-3 phone rater, 2026-10-06). Not runtime code.
"""Registry of the readings the rater shows: one entry per card and per button, in card order.

An entry is a dict:
  id      short key (picks.csv value, image file suffix, item key)
  name    label of the card and the button
  kind    'jpeg' or 'raw' (the selection d is rank_JPEG - rank of a 'raw' reading)
  value   f(res) -> raw score of the zone, higher = sharper, or None. res is measure.Measurer.measure_box(rel, box)
  ok      f(res) -> True when the zone has a usable value of this reading (a zone counts as content when every
          entry is ok and the JPEG has an edge tile)
  cell    f(res) -> (score, tint strength) of a sub-window for the map, or None for no tint
  image   f(ctx) -> uint8 RGB array of the card (ctx: dict M, rel, box, jpg, crop, iso, W, H, cells)

Ranks are not here: every reading is ranked against one common reference set of tiles (reference.py).

SLOT FOR RAW v3: a separate spike builds it (analysis-scripts/rawnoise/v3n/). Add one entry to READINGS with its
value/ok/cell/image functions (same shape as RAW v2, which also uses RAW windows) and put it AFTER the JPEG in the list
(card order: RAW v1, RAW v2, JPEG, RAW v3); rebuild with `build_rater3.py cand v2 tiles items`. Nothing else changes: the
page, the server, picks.csv and the selection read this list.
"""

import math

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
    def f(ctx):
        sc, k = ctx['cells'][rid]
        return viz.tint_map(ctx['crop'], ctx['rank_cells'](rid, sc), k)

    return f


def _image_jpeg(ctx):
    return viz.jpeg_card(ctx['jpg'], ctx['box'], ctx['iso'], ctx['W'], ctx['H'])


READINGS = [
    dict(id='v1', name='RAW v1', kind='raw', value=_score(1), ok=_ok_v1, cell=_cell_plain(1), image=_image_cells('v1')),
    dict(id='v2', name='RAW v2', kind='raw', value=_score(2), ok=_ok_v2, cell=_cell_v2, image=_image_cells('v2')),
    dict(id='jpeg', name='JPEG', kind='jpeg', value=_score(0), ok=_ok_jpeg, cell=_cell_plain(0), image=_image_jpeg),
    # RAW v3 goes here (see the module docstring)
]
BY_ID = {r['id']: r for r in READINGS}


def tile_record(res):
    """one zone's measurement as a record: {id: score or None, 'c': 1 when the zone is content}"""
    rec = {r['id']: r['value'](res) for r in READINGS}
    rec['c'] = 1 if all(r['ok'](res) for r in READINGS) else 0
    return rec
