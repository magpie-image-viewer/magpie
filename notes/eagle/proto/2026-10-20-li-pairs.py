#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Low-ISO interim: turn the owner's frame grades into within-burst pairs.
"""Steps of notes/eagle/2026-10-20-lowiso-interim.md, section 2.

Sources (copies in the scratch folder, never the live state):
  G  the retired 854-frame graded set (G.csv; park1 era; revived as supplementary labels by the owner, 2026-10-20)
  N  the near-miss grades of 2026-10-12 (N.csv)
  W  the owner's level words on the reference stack 9641-9670 (relayed by magpie, notes/eagle/2026-10-18-stack-refit.md):
     9655, 9656 sharp; 9654 likely; 9657 soft; 9653, 9658 very soft
All are the owner's absolute judgements (HUMAN), ordered sharp < slight (or likely) < soft < verysoft.

items    every graded burst -> windows of at most WIN consecutive local frames with a single camera AF box (maker notes,
         build_lowiso_set.read_one); a frame whose local copy is missing, or whose AF box is not single, is left out. A window
         needs two frames of different grades. -> items.json
register per window: the pair page's own preparation (pairs.prepare, crop pinned on the reference frame's AF box, part 'af';
         build_lowiso_set.register_one), the reference = the frame of the highest box proxy (label free). -> registered.json
         (the input of 2026-10-20-li-score.py --graded)
pairs    per registered window: every pair of registered frames with different grades -> pairs.csv
         (set, item, a, b, y = 1 when a has the better grade, grade gap, iso)

The pair rule is the pair harness's: both frames are judged on the same registered crop of the reference's AF box. A grade
is the owner's judgement of the frame on its own AF box (G; N per burst: AF box, subject zone or head / eye, see
notes/2026-10-12-raw-signal-for-algos.md section 9), so a grade pair is a weaker label than a direct pick.

usage: li-pairs.py items --rows graded_rows.json --work DIR
       li-pairs.py register --work DIR
       li-pairs.py pairs --work DIR"""

import argparse
import csv
import importlib.util
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


BL = _load('buildlowiso', os.path.join(REPO, 'analysis-scripts', 'pairval', 'build_lowiso_set.py'))

GRADE = dict(sharp=0, slight=1, likely=1, soft=2, verysoft=3)  # the owner's grade words, best first
WIN = 12  # frames per window at most (as the low-ISO builder and the V windows)


def cmd_items(a):
    rows = json.load(open(a.rows))
    items = []
    for src in [k for k in ('G', 'N', 'W') if k in rows]:
        by_burst = {}
        for r in rows[src]:
            by_burst.setdefault(r['burst'], []).append(r)
        for burst, g in by_burst.items():
            keep = []
            for r in g:
                if not r.get('local'):
                    continue
                m = BL.read_one(r['local'])
                if m.get('error') or m.get('af_mode') != 'single' or not m.get('box'):
                    continue
                keep.append(
                    dict(
                        path=r['local'],
                        grade=r['grade'],
                        iso=float(r['iso']),
                        box=m['box'],
                        iso_file=m.get('iso'),
                        time=m.get('time'),
                        in_sets=r.get('in') or [],
                    )
                )
            keep.sort(key=lambda x: (str(x['time']), os.path.basename(x['path'])))
            for w0 in range(0, len(keep), WIN):
                win = keep[w0 : w0 + WIN]
                if len({GRADE[x['grade']] for x in win}) < 2:
                    continue
                items.append(dict(id=f'{src}-{burst.replace("/", "_")}-w{w0 // WIN}', set=src, burst=burst, frames=win))
            print(src, burst, len(g), 'graded,', len(keep), 'local single-box', flush=True)
    os.makedirs(a.work, exist_ok=True)
    json.dump(items, open(os.path.join(a.work, 'items.json'), 'w'), indent=1)
    print(len(items), 'windows with two grades', flush=True)


def cmd_register(a):
    items = json.load(open(os.path.join(a.work, 'items.json')))
    rp = os.path.join(a.work, 'registered.json')
    reg = json.load(open(rp)) if os.path.isfile(rp) else {}
    for it in items:
        if it['id'] in reg:
            continue
        fr = it['frames']
        c = dict(
            id=it['id'],
            paths=[x['path'] for x in fr],
            boxes=[x['box'] for x in fr],
            proxy=[BL.box_proxy(x['path'], x['box']) for x in fr],  # the reference pick, no label
            window=list(range(len(fr))),
        )
        try:
            r = BL.register_one(c)
        except Exception as ex:  # the content gate refused the window, or the frame is too small
            r = dict(error=repr(ex))
        r['set'] = it['set']
        r['grades'] = [x['grade'] for x in fr]
        r['iso'] = [x['iso'] for x in fr]
        reg[it['id']] = r
        print(it['id'], r.get('error') or f"{sum(r['ok'])}/{len(r['ok'])} registered, {r['s']} s", flush=True)
        json.dump(reg, open(rp, 'w'), indent=1)


def cmd_pairs(a):
    reg = json.load(open(os.path.join(a.work, 'registered.json')))
    out = []
    for gid, r in reg.items():
        if 'error' in r:
            continue
        ks = [k for k, ok in enumerate(r['ok']) if ok]
        for i in range(len(ks)):
            for j in range(i + 1, len(ks)):
                ga, gb = GRADE[r['grades'][ks[i]]], GRADE[r['grades'][ks[j]]]
                if ga == gb:
                    continue
                out.append(
                    dict(
                        set=r['set'],
                        item=gid,
                        crop=r['crop'],
                        a=os.path.basename(r['paths'][ks[i]]),
                        b=os.path.basename(r['paths'][ks[j]]),
                        y=int(ga < gb),
                        gap=abs(ga - gb),
                        iso=float(np.median([r['iso'][k] for k in ks])),
                    )
                )
    with open(os.path.join(a.work, 'pairs.csv'), 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]) if out else ['set'])
        w.writeheader()
        w.writerows(out)
    print(len(out), 'grade pairs', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('step', choices=('items', 'register', 'pairs'))
    ap.add_argument('--rows')
    ap.add_argument('--work', required=True)
    a = ap.parse_args()
    dict(items=cmd_items, register=cmd_register, pairs=cmd_pairs)[a.step](a)


if __name__ == '__main__':
    main()
