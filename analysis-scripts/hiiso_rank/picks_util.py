# THROWAWAY analysis helper (model-improve spike, 2026-10-15). Not runtime. numpy only.
"""Parse the user's Pair Rating picks of the high-ISO shoot (a scratch copy of picks.csv, read only) into pair rows.

pick_rows(path) returns a list of dicts: series, a, b (frame index 0-29, or 30 + ladder index for an anchor image), pick
('a' = the item named a is sharper, 'b' = the item named b is, 't' = tie), top (True when the row carries the note `top`, the
top-frames round), n (how many times the same unordered pair was judged after undo), conflict (True when the repeats
disagreed). An `undo` row takes back the last live pick of its burst (frames and anchors alike). The last live verdict of a
pair wins. Frames: R52_<first + 30 s + k>.CR3, first frame of series 0 = 6178, 30 frames per series. Anchors:
`anchor:<D>` with D one of the ladder of the series (synthetic disc blur of D px), stored as image 30 + ladder index.
"""

import csv

BASE = 6178  # R52 number of series 0, frame 0
SERIES_N = 30  # frames per series
LADDER = (1.5, 2.1, 3.0, 4.2, 6.0, 8.5)  # anchor blur diameters (px) of every series, index i is image 30 + i
FLIP = {'a': 'b', 'b': 'a', 't': 't'}


def item(s):
    """'R52_6203.CR3' gives (series, k); 'anchor:4.2' gives (None, 30 + ladder index)"""
    if s.startswith('anchor:'):
        return None, SERIES_N + LADDER.index(float(s[7:]))
    n = int(s[4:-4]) - BASE
    return n // SERIES_N, n % SERIES_N


def pick_rows(path):
    live = {}  # burst -> list of row dicts, in order
    with open(path, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['pick'] in ('unratable', 'ratable', 'motion', 'review'):
                continue
            seq = live.setdefault(r['burst'], [])
            if r['pick'] == 'undo':
                if seq:
                    seq.pop()
                continue
            (sa, ka), (sb, kb) = item(r['a']), item(r['b'])
            s = sa if sa is not None else sb
            if s is None or (sa is not None and sb is not None and sa != sb):
                continue
            seq.append(
                dict(series=s, a=ka, b=kb, pick={'L': 'a', 'R': 'b', 'T': 't'}[r['pick']], top=r['note'] == 'top')
            )
    seen = {}
    for rows in live.values():
        for r in rows:
            key = (r['series'], min(r['a'], r['b']), max(r['a'], r['b']))
            v = r['pick'] if r['a'] < r['b'] else FLIP[r['pick']]  # verdict seen from the lower index
            if key in seen:
                d = seen[key]
                d['n'] += 1
                d['conflict'] |= d['_v'] != v
                d.update(a=r['a'], b=r['b'], pick=r['pick'], _v=v, top=d['top'] or r['top'])
            else:
                seen[key] = dict(r, n=1, conflict=False, _v=v)
    out = []
    for d in seen.values():
        d.pop('_v')
        out.append(d)
    return out
