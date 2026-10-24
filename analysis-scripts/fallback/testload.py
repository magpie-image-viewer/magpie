"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): load the owner-graded test frames (human grades, read only)
joined with the recomputed records of the three test folders. Key = folder + file (R52 names repeat between folders). The last ratings
row per frame wins; the tag 'nosubject' drops a frame; 'motion' frames are returned flagged (motion is out of scope, reported apart)."""

import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import envpaths  # noqa: E402

D = envpaths.data()
W = envpaths.work()
GRADES = (
    (os.path.join(D, 'eyebox-grading', 'ratings.csv'), 'eyebox'),
    (os.path.join(D, 'card2-grading', 'ratings.csv'), 'card2'),
)
FOLDERS = {'test_eyebox': 'card-eyebox-2026-10-25', 'test_c101': '101EOSR5', 'test_c102': '102EOSR5'}
OWN = {
    'sharp': 0,
    'slight': 1,
    'likely': 1,
    'soft': 2,
    'vsoft': 3,
    'verysoft': 3,
}  # the owner's grades as level indexes


def owner_grades():
    """{folder/file: dict(grade, tags, set)} of the last ratings row of each graded frame"""
    out = {}
    for path, name in GRADES:
        for r in csv.DictReader(open(path, newline='')):
            g = (r.get('grade') or r.get('rating') or '').strip()
            k = r['path'].rstrip('/').split('/')[-2] + '/' + r['file']
            out[k] = dict(grade=g, tags=(r.get('tags') or ''), set=name)
    return out


def load():
    """list of test records (collect.py records) with 'own' (dict) added for the graded frames of the three test folders"""
    og = owner_grades()
    res = []
    for sub in FOLDERS:
        for r in json.load(open(os.path.join(W, sub, 'records.json'))):
            r['sub'] = sub
            r['own'] = og.get(r['key'])
            res.append(r)
    return res
