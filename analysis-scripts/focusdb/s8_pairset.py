#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 8: a blind Pair Rating set from the clean pool (eagle 2026-10-22, research code). Optional last stage.

Input: manifest_current.csv, manifest_frames_current.csv, frames.csv, reread_points.csv, cache/subject/<burst>.json (stage 4, 6, 7
outputs; nothing is measured here). Every sub-burst of class clean or clean-subject is one item of the Pair Rating set
(af_viewer.pair_set format of lowiso-raw-2026-10-20-t2r.json): the frames are the linked frames of the sub-burst (roles sharp
and soft, shot order), `ask` lists 7-10 pairs (asked once each, sides random, scores hidden: mode GAP_ASK, no "gap" key, no rank
mode), the crop is pinned on the reference frame (the dataset's best sharp frame, es_rel 1.0; every other frame 0.5, so no
label leaks into the file) at the place the label refers to:

  read method        crop centre (sensor px)                               part
  AF box (no suffix) the reference frame's camera AF box (frames.csv)      af
  __sroi             subject centroid of the reference (cache/subject)     scene
  __auto             reread_points.csv x, y                                scene
  __shift-dy-dx      the AF box moved by dy box heights, dx box widths     scene

Pairs per item, in the order of `ask` (the easiest first: the sharp frame against the farthest soft one; the viewer then shows
a blind Preview of the burst in shot order before the first pair when the item's smallest gap is small):
  sharp-sharp   1 when the sub-burst has 2 sharp frames (expected: tie)
  sharp-soft    5 (6 with one sharp frame), spread over the soft frames by dA from the nearest (hardest) to the farthest
  soft-soft     2 neighbours in fd_mm on one side of the peak, one from the nearer half and one from the farther half by dA
  Draws are seeded by a hash of the sub_id: the same inputs give the same file.

Output (<magpie-data>/pair-sets/):
  focusdb-<date>.json         the set
  focusdb-<date>-labels.csv   the dataset's own labels, a side file the viewer never reads. Every label is an AGENT label (the
                              screen's dA / dC), label_source=agent; the owner's pair picks are the only human labels.
  Columns: item, a, b, pair_kind, expected (a / b / tie), dA_a, dA_b, dC_a, dC_b, gap_dA, small_gap (gap_dA < 1), fd_a, fd_b,
  band, class, read_method, sub_id, label_source. Expected: sharp-soft the sharp frame, sharp-sharp tie, soft-soft the lower dA
  unless |dA_a - dA_b| < 0.28 (the "as sharp" limit, stage 3), then tie.

Regeneration (policy): a later run keeps every item of the latest earlier focusdb set verbatim and first (and its label rows),
adds only sub-bursts that no earlier item names, compared by sub_id and frame list. A sub-burst whose frames changed after a rerun
becomes a NEW item `fdb-<sub_id>-v<k>` whose `why` says so; the earlier item is never replaced or dropped. An earlier
item is never edited, so a rated item (picks.csv, key = first frame folder/name + frame count) is never asked again. --picks takes
a SCRATCH COPY of the owner's picks.csv and only reports which items are rated (never a live state folder).

  python analysis-scripts/focusdb/s8_pairset.py [--out DIR] [--sets DIR] [--date YYYY-MM-DD] [--picks COPY.csv] [--fresh]
"""

import argparse
import csv
import glob
import hashlib
import json
import os
import re
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fdlib as L

N_SOFT = 5  # sharp-soft pairs per item (one more when the item has one sharp frame)
N_SS = 2  # soft-soft neighbour pairs
TIE_DA = 0.28  # |dA_a - dA_b| below it: a tie (the "as sharp" limit of stage 3)
SMALL_GAP = 1.0  # dA gap below it: small-gap pair (the owner had trouble with small differences)
ES_OTHER = 0.5  # es_rel of every frame but the reference
KINDS = ('clean', 'clean-subject')
COLS = ['item', 'a', 'b', 'pair_kind', 'expected', 'dA_a', 'dA_b', 'dC_a', 'dC_b', 'gap_dA', 'small_gap', 'fd_a', 'fd_b',
        'band', 'class', 'read_method', 'sub_id', 'label_source']  # fmt: skip


def rng_of(sub_id):
    return np.random.default_rng(int(hashlib.sha256(sub_id.encode()).hexdigest()[:8], 16))


def pair_key(files):
    """af_viewer.pair_key: first frame folder/name (links resolved) + frame count"""
    real = os.path.realpath(files[0])
    return f'{os.path.basename(os.path.dirname(real))}/{os.path.basename(real)}+{len(files)}'


def method_of(sub_id):
    if '__sroi' in sub_id:
        return 'subject-roi'
    if '__auto' in sub_id:
        return 'roi-point-auto'
    if '__shift-' in sub_id:
        return 'roi-shift'
    return 'af-box'


def centre_of(sub_id, burst_id, ref_file, ref_path, boxes, subj, points):
    """the sensor-px centre the label refers to on the reference frame, or None -> (cx, cy), part"""
    from field import rawcrop

    m = method_of(sub_id)
    box = boxes.get((burst_id, ref_file))
    if m == 'af-box' or m == 'roi-shift':
        if not box:
            return None
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if m == 'roi-shift':
            g = re.search(r'shift-dy(-?[\d.]+)-dx(-?[\d.]+)', sub_id)
            cy += float(g.group(1)) * (y1 - y0)
            cx += float(g.group(2)) * (x1 - x0)
        return (cx, cy), ('af' if m == 'af-box' else 'scene')
    if m == 'roi-point-auto':
        p = points.get(burst_id)
        return None if p is None else (p, 'scene')
    fr = {f['file']: f for f in (subj.get(burst_id) or {}).get('frames', [])}.get(ref_file)
    if not fr or fr.get('cx') is None:
        return None
    cl, ct = rawcrop.info(ref_path)['crop'][:2]  # the subject centroid is in JPEG px of the RAW crop
    return (fr['cx'] + cl, fr['cy'] + ct), 'scene'


def pin(path, cx, cy):
    """'x,y,size' of the 480 px crop centred on (cx, cy) sensor px of the reference frame, as pairs.prepare cuts it"""
    from field import pairs, rawcrop

    inf = rawcrop.info(path)
    fw = pairs.CS + 2 * pairs.PAD_R
    wx, wy = pairs._origin(cx, cy, inf['crop'], fw)
    return f'{wx + pairs.PAD_R},{wy + pairs.PAD_R},{pairs.CS}'


def spread(n, k):
    """k indices spread over range(n), the ends included"""
    return sorted({int(v) for v in np.rint(np.linspace(0, n - 1, min(k, n)))})


def choose_pairs(fr, rng):
    """fr: frames of the item (sharp and soft, shot order, DataFrame). -> list of (row a, row b, kind), the easiest first"""
    sharp = fr[fr.role == 'sharp'].sort_values(['dA', 'i'])
    soft = fr[fr.role == 'soft'].sort_values(['dA', 'i']).reset_index(drop=True)
    best = sharp.iloc[0]
    out = []
    k = N_SOFT + (len(sharp) < 2)
    ss = [(best, soft.iloc[j], 'sharp-soft') for j in spread(len(soft), k)]
    if ss:  # the easiest (farthest soft frame) first, then the rest from the nearest
        out.append(ss[-1])
        out += ss[:-1]
    if len(sharp) >= 2:
        out.append((sharp.iloc[0], sharp.iloc[1], 'sharp-sharp'))
    # soft-soft: neighbours in fd_mm (shot order without fd) on one side of the peak
    cand = []
    srt = soft.assign(o=soft.fd_mm.fillna(soft.i)).sort_values('o')
    for side, g in srt.groupby(srt.side.fillna('')):
        r = list(g.itertuples(index=False))
        cand += [(r[t], r[t + 1]) for t in range(len(r) - 1)]
    cand.sort(key=lambda p: (p[0].dA + p[1].dA) / 2)
    pick = []
    if len(cand) >= 2:
        half = len(cand) // 2
        pick = [cand[int(rng.integers(0, half))], cand[half + int(rng.integers(0, len(cand) - half))]]
    elif cand:
        pick = [cand[0]]
    for a, b in pick[:N_SS]:
        ra, rb = (soft[soft.file == a.file].iloc[0], soft[soft.file == b.file].iloc[0])
        out.append((ra, rb, 'soft-soft'))
    return out


def label_row(item, a, b, kind, c, rd):
    gap = abs(a.dA - b.dA)
    if kind == 'sharp-soft':
        exp = 'a'
    elif kind == 'sharp-sharp':
        exp = 'tie'
    else:
        exp = 'tie' if gap < TIE_DA else ('a' if a.dA < b.dA else 'b')
    f = lambda v, n=3: '' if pd.isna(v) else round(float(v), n)
    return dict(
        item=item, a=a.file, b=b.file, pair_kind=kind, expected=exp, dA_a=f(a.dA), dA_b=f(b.dA), dC_a=f(a.dC),
        dC_b=f(b.dC), gap_dA=f(gap), small_gap=int(gap < SMALL_GAP), fd_a=f(a.fd_mm, 1), fd_b=f(b.fd_mm, 1),
        band=c.band, **{'class': c.cls}, read_method=rd, sub_id=c.sub_id, label_source='agent',
    )  # fmt: skip


def read_csv_rows(path):
    if not os.path.isfile(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', default=L.default_out())
    ap.add_argument('--sets', default='', help='pair-set folder (default <out>/../pair-sets)')
    ap.add_argument('--date', default=time.strftime('%Y-%m-%d'))
    ap.add_argument(
        '--base',
        default='',
        help='earlier set to extend (default: the target if it exists, else the latest focusdb-*.json)',
    )
    ap.add_argument('--fresh', action='store_true', help='ignore earlier sets (a first set)')
    ap.add_argument(
        '--picks', default='', help='SCRATCH COPY of the owner picks.csv: only reports which items are rated'
    )
    a = ap.parse_args()
    sets = a.sets or os.path.join(os.path.dirname(os.path.abspath(a.out)), 'pair-sets')
    target = os.path.join(sets, f'focusdb-{a.date}.json')
    lab_path = target[:-5] + '-labels.csv'

    man = pd.read_csv(os.path.join(a.out, 'manifest_current.csv'), low_memory=False)
    mf = pd.read_csv(os.path.join(a.out, 'manifest_frames_current.csv'), low_memory=False)
    fcsv = pd.read_csv(os.path.join(a.out, 'frames.csv'), low_memory=False)
    boxes = {
        (r.burst_id, r.file): [float(v) for v in r.box.split(',')]
        for r in fcsv.itertuples()
        if isinstance(r.box, str) and r.box
    }
    pts = pd.read_csv(os.path.join(a.out, 'reread_points.csv'))
    points = {r.burst_id: (r.x, r.y) for r in pts.itertuples() if pd.notna(r.x)}
    subj = {}
    for p in glob.glob(os.path.join(a.out, 'cache', 'subject', '*.json')):
        subj[os.path.basename(p)[:-5]] = L.jload(p)

    # earlier set (policy: kept verbatim and first)
    base_path = ''
    if not a.fresh:
        cands = sorted(p for p in glob.glob(os.path.join(sets, 'focusdb-????-??-??.json')))
        base_path = a.base or (target if os.path.isfile(target) else (cands[-1] if cands else ''))
    base = json.load(open(base_path, encoding='utf-8')) if base_path else None
    old_items = list(base['bursts']) if base else []
    old_labels = read_csv_rows(base_path[:-5] + '-labels.csv') if base_path else []
    seen_ids = {b['id'] for b in old_items}
    by_sub = {}  # sub_id -> list of (item id, frame path list) of the earlier items
    for b in old_items:
        sid = b['id'][4:].split('-v')[0] if re.search(r'-v\d+$', b['id']) else b['id'][4:]
        by_sub.setdefault(sid, []).append((b['id'], [x['path'] for x in b['frames']]))

    pool = man[man.cls.isin(KINDS)].sort_values(['band', 'sub_id'])
    items, labels, skipped = [], [], []
    for c in pool.itertuples():
        fr = mf[(mf.sub_id == c.sub_id) & mf.role.isin(['sharp', 'soft'])].sort_values('i')
        fr = fr.dropna(subset=['dA']).reset_index(drop=True)
        if (fr.role == 'sharp').sum() < 1 or (fr.role == 'soft').sum() < 2:
            skipped.append((c.sub_id, 'fewer than 1 sharp or 2 soft frames'))
            continue
        paths = fr.path.tolist()
        iid, why_new = f'fdb-{c.sub_id}', ''
        if c.sub_id in by_sub:
            if any(p == paths for _i, p in by_sub[c.sub_id]):
                continue  # already in an earlier item, verbatim
            k = len(by_sub[c.sub_id]) + 1
            iid = f'fdb-{c.sub_id}-v{k}'
            why_new = f' Frames changed after a rerun: replaces nothing, earlier item {by_sub[c.sub_id][-1][0]} stays.'
        if iid in seen_ids:
            continue
        sharp = fr[fr.role == 'sharp'].sort_values(['dA', 'i'])
        ref_row = sharp.iloc[0]
        rd = method_of(c.sub_id)
        try:
            cen = centre_of(c.sub_id, c.burst_id, ref_row.file, ref_row.path, boxes, subj, points)
            if cen is None:
                skipped.append((c.sub_id, f'no read point for method {rd}'))
                continue
            (cx, cy), part = cen
            crop = pin(ref_row.path, cx, cy)
        except Exception as ex:
            skipped.append((c.sub_id, repr(ex)[:80]))
            continue
        if not fr.file.is_unique:
            skipped.append((c.sub_id, 'file names repeat inside the item'))
            continue
        pr = choose_pairs(fr, rng_of(c.sub_id))
        if not pr:
            skipped.append((c.sub_id, 'no pair'))
            continue
        names = fr.file.tolist()
        items.append(
            dict(
                id=iid,
                iso=None if pd.isna(c.iso) else float(c.iso),
                band=c.band,
                kind='focusdb-subject' if c.cls == 'clean-subject' else 'focusdb-clean',
                why=f'focusdb {c.cls} sub-burst, read method {rd}: the dataset best sharp frame against soft frames from the '
                'nearest to the farthest, plus sharp-sharp and soft-soft neighbours. Labels are agent labels (side file).'
                + why_new,
                n_burst=len(names),
                first=names[0],
                last=names[-1],
                crop=crop,
                part=part,
                ask=[[x.file, y.file] for x, y, _k in pr],
                frames=[dict(path=p, es_rel=1.0 if f == ref_row.file else ES_OTHER) for p, f in zip(paths, names)],
            )
        )
        labels += [label_row(iid, x, y, k, c, rd) for x, y, k in pr]

    all_items = old_items + items
    ids = [b['id'] for b in all_items]
    keys = [pair_key([x['path'] for x in b['frames']]) for b in all_items]
    dup = {k for k in keys if keys.count(k) > 1}
    if len(set(ids)) != len(ids) or dup:  # a shared key would replay one item's picks in the other
        drop = {
            b['id']
            for b in items
            if pair_key([x['path'] for x in b['frames']]) in dup
            and keys.count(pair_key([x['path'] for x in b['frames']])) > 1
        }
        for s in sorted(drop):
            skipped.append((s, 'picks key shared with another item'))
        items = [b for b in items if b['id'] not in drop]
        labels = [r for r in labels if r['item'] not in drop]
        all_items = old_items + items
        keys = [pair_key([x['path'] for x in b['frames']]) for b in all_items]
        if len(set(keys)) != len(keys):
            raise SystemExit('two earlier items share a picks key: fix by hand')
    about = (
        f'Pair Rating set focusdb-{a.date}: every clean or clean-subject sub-burst of the Magpie Focus Dataset '
        '(analysis-scripts/focusdb, notes/eagle/2026-10-22-focusdb.md). Target: the region the dataset label refers to (crop pinned '
        'on the reference frame: camera AF box, part af; subject centroid, reread point or moved AF box, part scene). Only the '
        'listed pairs are asked, once each, sides random, scores hidden; the order puts the easiest pair first. es_rel is 1.0 on '
        'the best sharp frame and 0.5 on every other frame (a reference pick, no label). The dataset labels are agent labels in the '
        f'side file focusdb-{a.date}-labels.csv. PAIRSET_V {L.PAIRSET_V}.'
    )
    if base and not items:  # nothing to add: the set is written as it was
        about = base['about']
    elif base:
        about = (
            base['about'].split(' PAIRSET_V')[0].split(' Extended ')[0]
            + f' Extended {a.date}: earlier items first, verbatim; new sub-bursts after them. PAIRSET_V {L.PAIRSET_V}.'
        )
    os.makedirs(sets, exist_ok=True)
    L.jdump(dict(about=about, bursts=all_items), target)
    rows = old_labels + labels
    with open(lab_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows([{k: r.get(k, '') for k in COLS} for r in rows])

    # report
    tab = pd.DataFrame(rows)
    L.log(a.out, 's8', f'set {target}: {len(all_items)} items ({len(old_items)} earlier kept, {len(items)} new), '
          f'{len(tab)} pairs; labels {lab_path}')  # fmt: skip
    if len(tab):
        for b, g in tab.groupby('band'):
            L.log(
                a.out,
                's8',
                f'  {b}: {g.item.nunique()} items, {len(g)} pairs, '
                + ', '.join(f'{k} {v}' for k, v in g.pair_kind.value_counts().items()),
            )
        L.log(a.out, 's8', '  pair kinds: ' + ', '.join(f'{k} {v}' for k, v in tab.pair_kind.value_counts().items())
              + f'; small-gap (dA < {SMALL_GAP}): {int((tab.small_gap.astype(int) == 1).sum())}')  # fmt: skip
    for s, why in skipped:
        L.log(a.out, 's8', f'  skipped {s}: {why}')
    if a.picks:
        rated = {r['burst'] for r in read_csv_rows(a.picks) if r.get('b')}
        done = [b['id'] for b, k in zip(all_items, keys) if k in rated]
        L.log(a.out, 's8', f'  rated in the picks copy: {len(done)} items ' + ' '.join(done[:20]))


if __name__ == '__main__':
    main()
