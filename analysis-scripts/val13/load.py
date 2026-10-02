import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, numpy as np, collections

R = f'{PATHS.REPO}/cr3'


def f(v):
    try:
        return float(v)
    except:
        return np.nan


def load(b):
    out = []
    for r in csv.DictReader(open(f'{R}/{b}/bird_frames.csv')):
        if r['status'] != 'ok' or r['code_fmt'] != '5':
            continue
        r['_b'] = b
        out.append(r)
    return out


def takeoffs(rows):
    d = collections.defaultdict(list)
    for r in rows:
        d[(r['_b'], r['takeoff'])].append(r)
    for k in d:
        d[k].sort(key=lambda r: (r['time'], r['file']))  # camera order
    return d
