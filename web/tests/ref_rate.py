# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_rate.py - the native ratings file for web/tests/rate_check.mjs: the same sequence of POST /api/rate
bodies as that check (STEPS below; rate_check.mjs reads them from this file's output) through af_viewer's own
parse_rating, rate_snapshot and Ratings.add, on the frames of a native /api/folder reply (the fixture folder.json of
DIR), into a scratch ratings file, with SCALE.record's columns (the Blur scale, default settings: load_config answers {},
no subject reference) computed before the row is added, as af_viewer does.

    python web/tests/ref_rate.py DIR FOLDER_JSON OUT.json      # the reference
    python web/tests/ref_rate.py --cols                        # web/app/ratecols.js, the constants the browser uses

OUT.json: {steps, replies, csv, folder (Ratings.folder(DIR)), rated, consts}. The ratings file goes to a temporary
folder that is removed; nothing of the viewer's state is read or written (the SQLite mirror is off, config.json is not
read)."""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import af_viewer as av
from field import blurscale, focus_abs

av.load_config = lambda: {}
av.sig = lambda p: ''
av.BlurScale.subject_ref = staticmethod(lambda *a: None)


class Store:
    def __init__(self, d, frames):
        st = dict(frames=frames, fmap={f['file']: f for f in frames})
        self.folders = {d: st}

    def loaded(self, d):
        return self.folders.get(d) or {}


# (file index in the folder's file list, body without p); the error steps are answered, not written
STEPS = [
    (0, dict(grade='sharp', tags=[], focus=None, shown=1, mode='box', rmode='auto', source='yolo')),
    (1, dict(grade='soft', tags=['motion'], focus=[100, 200], shown=0, mode='box', rmode='', source='yolo')),
    (0, dict(grade='slight', tags=['motion', 'wrongpart'], focus=[12.5, 7.5], shown=1, mode='sub', source='yolo')),
    (2, dict(grade='verysoft', tags=[], focus=None, shown=1, mode='mix')),
    (2, dict(grade='', tags=[], focus=[5, 5], shown=1, mode='box')),
    (3, dict(rating='nosubject', shown=0)),
    (3, dict(grade='blurry', tags=[])),
    (3, dict(grade='sharp', tags=['x'])),
    (3, dict(grade='sharp', tags=[], focus=[1])),
    (3, dict(grade='sharp', tags=[], focus=[1e6, 1])),
    (3, dict(rating='great')),
    (1, dict(grade='sharp', tags='nosubject;motion', focus=[0, 0], shown=1, mode='nope', rmode='x', source='nope')),
]


def consts():
    return dict(
        RATE_COLS=list(av.RATE_COLS),
        SCALE_COLS=list(av.SCALE_COLS),
        LEVEL_KEYS=list(av.LEVEL_KEYS),
        SOURCES=list(av.SOURCES),
        GRADE_KEYS=list(blurscale.GRADE_KEYS),
        TAGS=list(blurscale.TAGS),
        LABEL_TAG_ORDER=list(blurscale.LABEL_TAG_ORDER),
        SCALE_V=blurscale.SCALE_V,
        MODEL_FA=focus_abs.MODEL_V,
    )


def post(rates, fmap, d, files, i, body):
    """af_viewer's POST /api/rate after its path check, on the fixture's frame"""
    p = os.path.join(d, files[i])
    fr = fmap.get(files[i])
    q = dict(body, p=p)
    rt = av.parse_rating(q, fr)
    if isinstance(rt, str):
        return dict(status=400, error='bad path or rating: ' + rt)
    row = rates.add(p, *rt, q.get('shown'), av.rate_snapshot(fr, None, q), av.SCALE.record(p, fr, not q.get('shown')))
    return dict(
        status=200,
        ok=True,
        file=os.path.basename(p),
        rating=row['rating'],
        grade=row['grade'],
        tags=[t for t in row['tags'].split(';') if t],
        focus=[int(row['focus_x']), int(row['focus_y'])] if row['focus_x'] != '' else None,
    )


def main():
    if sys.argv[1:] == ['--cols']:
        c = consts()
        print('// SPDX-License-Identifier: GPL-3.0-or-later')
        print('// web/app/ratecols.js - written by web/tests/ref_rate.py --cols from af_viewer, field/blurscale.py and')
        print(
            '// field/focus_abs.py: the ratings file layout and the rating values. rate_check.mjs fails when they differ.'
        )
        for k, v in c.items():
            print(f'export const {k} = {json.dumps(v)};')
        return
    d, fx, out = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
    with open(fx, encoding='utf-8') as f:
        frames = json.load(f)['frames']
    fmap = {fr['file']: fr for fr in frames}
    files = sorted(fmap)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'ratings.csv')
        rates = av.Ratings(path, use_db=False)
        av.RATES, av.STORE = rates, Store(d, frames)
        replies = [post(rates, fmap, d, files, i, b) for i, b in STEPS]
        with open(path, encoding='utf-8', newline='') as f:
            text = f.read()
        res = dict(
            steps=[dict(file=files[i], body=b) for i, b in STEPS],
            replies=replies,
            csv=text,
            folder=rates.folder(d),
            rated=rates.rated(),
            consts=consts(),
        )
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(res, f)
    print(f'{len(STEPS)} steps, {sum(r["status"] == 200 for r in replies)} written, rated {res["rated"]}')


if __name__ == '__main__':
    main()
