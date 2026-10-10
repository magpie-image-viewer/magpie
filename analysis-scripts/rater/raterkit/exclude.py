"""The exclusion registry: every frame ever shown in a rating round, so that a new round can pick new frames only.

One CSV file (default `<scratch>/raterkit/registry.csv`, columns file, datetime, round, kind, source) lists frames by their
identity (file name, time stamp): R52 file names wrap, so the name alone is not enough. A row with a blank time stamp is a
wildcard for that file name (a frame whose time stamp could not be found, for example one of rounds 1-4, which only
recorded a path). `kind` is `shown` (an item of a round), `graded` (a frame with a human grade in the ratings copy),
`854` (the 854-frame anchor set) or `excluded` (kept out by hand). `Registry.is_new(ident)` is true when no row matches.

`backfill()` rebuilds the rows of rounds 1-7 from their files (items.json, strata.csv, picks, exclude.txt), the 854 set and
the graded frames of the ratings copy in the scratch labels folder (never the live ratings file); frames given only as a
path are resolved to identities through the frame survey `<scratch>/rawnoise/fsurvey/frames.csv`. `items.build` registers the
frames of a round when it is built (`Registry.add`).
"""

import csv
import glob
import json
import os

from . import config

COLS = ['file', 'datetime', 'round', 'kind', 'source']


def ident_of(file, datetime=''):
    """(file name, time stamp) with both stripped"""
    return (str(file).strip(), str(datetime or '').strip())


class Registry:
    """The registry file in memory: rows, a set of full identities and a set of wildcard file names. save() writes it back."""

    def __init__(self, path=None):
        self.path = path or config.default_registry()
        self.rows = []
        self.full = set()
        self.wild = set()
        if os.path.isfile(self.path):
            with open(self.path, newline='') as f:
                for r in csv.DictReader(f):
                    self._index(r)

    def _index(self, r):
        self.rows.append(r)
        if r['datetime']:
            self.full.add((r['file'], r['datetime']))
        else:
            self.wild.add(r['file'])

    def is_new(self, ident):
        """True when the frame (file name, time stamp) was never registered. A blank time stamp in the query matches any
        registered time stamp of the file name; a wildcard row matches every time stamp."""
        file, dt = ident_of(*ident)
        if file in self.wild:
            return False
        if dt:
            return (file, dt) not in self.full
        return not any(f == file for f, _ in self.full)

    def add(self, ident, round_name, kind='shown', source=''):
        """register a frame unless the same (identity, round, kind) is there already; -> True when a row was added"""
        file, dt = ident_of(*ident)
        r = dict(file=file, datetime=dt, round=round_name, kind=kind, source=source)
        if any(
            x['file'] == file and x['datetime'] == dt and x['round'] == round_name and x['kind'] == kind
            for x in self.rows
        ):
            return False
        self._index(r)
        return True

    def drop_round(self, round_name):
        """remove every row of a round (a rebuild of that round registers it again); the index is rebuilt"""
        keep = [r for r in self.rows if r['round'] != round_name]
        self.rows, self.full, self.wild = [], set(), set()
        for r in keep:
            self._index(r)

    def counts(self):
        """{round: {kind: rows}}"""
        out = {}
        for r in self.rows:
            d = out.setdefault(r['round'], {})
            d[r['kind']] = d.get(r['kind'], 0) + 1
        return out

    def save(self):
        """write the file (temporary file, then rename); creates the folder"""
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(self.path + '.tmp', 'w', newline='') as f:
            w = csv.DictWriter(f, COLS)
            w.writeheader()
            w.writerows(self.rows)
        os.replace(self.path + '.tmp', self.path)


def is_new(ident, path=None):
    """module-level shortcut: True when the frame (file name, time stamp) is not in the registry file"""
    return Registry(path).is_new(ident)


def register(idents, round_name, kind='shown', path=None, source=''):
    """add frames to the registry file and save it; -> number of rows added"""
    reg = Registry(path)
    n = sum(reg.add(i, round_name, kind, source) for i in idents)
    reg.save()
    return n


# ---------------------------------------------------------------------------------------------- back-fill
def read_csv(p):
    with open(p, newline='') as f:
        return list(csv.DictReader(f))


class Survey:
    """The frame survey (path or location -> identity). Used to resolve rows that carry only a path or a folder and file name."""

    def __init__(self, path):
        self.byp, self.byfn = {}, {}
        if not os.path.isfile(path):
            return
        for r in read_csv(path):
            idt = (os.path.basename(r['path']), r['datetime'])
            for p in [r['path']] + r['locations'].split('|'):
                self.byp[p] = idt
                self.byfn.setdefault((os.path.basename(os.path.dirname(p)), os.path.basename(p)), set()).add(idt)

    def resolve(self, p, raws):
        """identities (a set) of a path or a rel under the raw root; {(file name, '')} (a wildcard) when unknown"""
        q = p if p.startswith('/') else os.path.join(raws, p)
        if q in self.byp:
            return {self.byp[q]}
        got = self.byfn.get((os.path.basename(os.path.dirname(q)), os.path.basename(q)))
        return set(got) if got else {(os.path.basename(q), '')}


def _items(path):
    js = json.load(open(path))
    return js['items'] if isinstance(js, dict) else js


def backfill(reg=None, scratch=None, raws=None, log=print):
    """rebuild the rows of rounds 1-7, the 854 set and the graded frames from the files in scratch (read only). Rows of these
    rounds are replaced; rows of other rounds stay. -> the Registry (not saved)."""
    sc = scratch or config.scratch()
    raws = raws or os.environ.get('MAGPIE_RAWS', '')
    reg = reg or Registry()
    rn = os.path.join(sc, 'rawnoise')
    survey = Survey(os.path.join(rn, 'fsurvey', 'frames.csv'))

    def by_path(rnd, kind, paths, src):
        for p in sorted(set(paths)):
            for idt in survey.resolve(p, raws):
                reg.add(idt, rnd, kind, src)

    def by_strata(rnd, p, src):
        for r in read_csv(p):
            reg.add((r['file'], r['datetime']), rnd, 'shown', src)

    for rnd in ('r1-r2', 'r3', 'r4', 'r5', 'r6', 'r7', '854', 'graded'):
        reg.drop_round(rnd)
    # rounds 1-2 (rawnoise/pick) and 3, 4: items give a rel (a path under the raw root), picks add the same rels
    for rnd, d in (('r1-r2', 'pick'), ('r3', 'rater3'), ('r4', 'rater4')):
        base = os.path.join(rn, d)
        paths = []
        for p in glob.glob(os.path.join(base, 'items.json')):
            paths += [it['rel'] for it in _items(p) if it.get('rel')]
        for p in glob.glob(os.path.join(base, 'picks*.csv')):
            paths += [r['rel'] for r in read_csv(p) if r.get('rel')]
        by_path(rnd, 'shown', paths, 'rawnoise/%s items+picks' % d)
        p = os.path.join(base, 'exclude.txt')
        if os.path.isfile(p):
            by_path(rnd, 'excluded', [ln.strip() for ln in open(p) if ln.strip()], 'rawnoise/%s/exclude.txt' % d)
    # rounds 5-7: strata.csv has file and datetime
    for rnd, p in (
        ('r5', os.path.join(rn, 'rater5')),
        ('r6', os.path.join(sc, 'rater6')),
        ('r7', os.path.join(sc, 'rater7')),
    ):
        s = os.path.join(p, 'strata.csv')
        if os.path.isfile(s):
            by_strata(rnd, s, os.path.relpath(s, sc))
        else:
            log('missing %s' % s)
    # the 854 set and the graded frames of the ratings copy
    p = os.path.join(rn, 'edge', 'feat854_edge.csv')
    if os.path.isfile(p):
        by_path('854', '854', [r['path'] for r in read_csv(p)], 'rawnoise/edge/feat854_edge.csv')
    p = os.path.join(rn, 'labels', 'ratings_user_2026-10-07.csv')
    if os.path.isfile(p):
        by_path(
            'graded', 'graded', [r['path'] for r in read_csv(p) if r.get('rating')], 'rawnoise/labels (ratings copy)'
        )
    return reg
