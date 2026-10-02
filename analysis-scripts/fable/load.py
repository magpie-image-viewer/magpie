import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, numpy as np, collections


def load(batches):
    rows = []
    for b in batches:
        for r in csv.DictReader(open(f'{PATHS.REPO}/cr3/{b}/bird_frames.csv')):
            if r.get('status') != 'ok':
                continue
            r['_b'] = b
            rows.append(r)
    return rows


def fl(r, k):
    v = r.get(k)
    return float(v) if v not in (None, '') else np.nan


def ser(r):
    return r['setting'].split(' | ')[0]


def key(r):
    return (r['_b'], r['takeoff'])


def group(rows):
    tk = collections.defaultdict(list)
    for r in rows:
        tk[key(r)].append(r)
    for v in tk.values():
        v.sort(key=lambda r: int(r['t_ms']))
    return tk
