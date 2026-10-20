#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""focusdb stage 8: a blind Pair Rating set from the clean pool (eagle 2026-10-22, research code). Optional last stage.

Input: manifest_current.csv, manifest_frames_current.csv, frames.csv, reread_points.csv, cache/subject/<burst>.json (stage 4, 6, 7
outputs; nothing is measured here). Every sub-burst of class clean or clean-subject is one item of the Pair Rating set
(af_viewer.pair_set format of lowiso-raw-2026-10-20-t2r.json): the frames are the linked frames of the sub-burst (roles sharp
and soft, shot order), `ask` lists up to 16 pairs (asked once each, sides random, scores hidden: mode GAP_ASK, no "gap" key, no rank
mode), the crop is pinned on the reference frame (the dataset's best sharp frame, es_rel 1.0; every other frame 0.5, so no
label leaks into the file) at the place the label refers to:

  read method        crop centre (sensor px)                               part
  AF box (no suffix) the reference frame's camera AF box (frames.csv)      af
  __sroi             subject centroid of the reference (cache/subject)     scene
  __auto             reread_points.csv x, y                                scene
  __shift-dy-dx      the AF box moved by dy box heights, dx box widths     scene

Pairs per item (ps2, at most PAIR_CAP 16), in the order of `ask`; the owner wants the order of the sharpest 3-5 frames right,
the soft frames only roughly placed (the viewer asks only the listed pairs, so a frame compared with one frame only ties):
  control     the best frame (lowest agent dA) against the farthest soft frame, first (the easy pair)
  top         the top group (the labelled sharp frames plus the next-lowest dA frames, TOP_N 5 in all; every frame when the item
              has fewer than DENSE_MIN 7), sorted by dA: every adjacent pair and every skip-one pair
  soft-link   a chain over the soft frames in dA order (the first linked to the last top frame), every chained frame also against
              the last top frame, plus one or two skip links into the top group; when the cap leaves no room for all, the chain
              takes frames spread over the soft range (the rest stay unplaced: the readings order them)
  Sides random; draws seeded by a hash of the sub_id: the same inputs give the same file.

Output (<magpie-data>/pair-sets/):
  focusdb-<date>.json         the set
  focusdb-<date>-labels.csv   the dataset's own labels, a side file the viewer never reads. Every label is an AGENT label (the
                              screen's dA / dC), label_source=agent; the owner's pair picks are the only human labels.
  Columns: item, a, b, pair_kind, pair_group (control / top / soft-link; empty on ps1 rows), expected (a / b / tie), dA_a, dA_b, dC_a, dC_b, gap_dA, small_gap (gap_dA < 1), fd_a, fd_b,
  band, class, read_method, sub_id, label_source. Expected (ps2): the lower dA unless |dA_a - dA_b| < 0.28 (the "as sharp"
  limit, stage 3), then tie (ps1 rows: sharp-soft the sharp frame, sharp-sharp tie).

Regeneration (policy): items the owner rated (--picks, a SCRATCH COPY of picks.csv, key = first frame folder/name + frame
count) or settled with a verdict (--verdicts, a SCRATCH COPY of verdicts.csv, item id) are kept verbatim with their label rows and never re-asked; every unrated earlier item is rebuilt with the current design
under its own id (kept verbatim when the pool no longer has it, dropped when the owner excluded its sub-burst in overrides.csv:
class owner-excluded; a rated excluded item stays and is logged); sub-bursts no earlier item names are added after them. A rated
sub-burst whose frames changed gets a NEW item `fdb-<sub_id>-v<k>`. Without --picks and --verdicts every earlier item counts as rated.

  python analysis-scripts/focusdb/s8_pairset.py [--out DIR] [--sets DIR] [--date YYYY-MM-DD] [--name STEM] [--base SET.json]
      [--picks COPY.csv] [--verdicts COPY.csv] [--fresh]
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

TOP_N = 5  # top group: the labelled sharp frames and the next-lowest dA frames, densely paired
DENSE_MIN = 7  # an item with fewer frames is one top group (every frame densely paired)
PAIR_CAP = 16  # listed pairs per item at most
TIE_DA = 0.28  # |dA_a - dA_b| below it: a tie (the "as sharp" limit of stage 3)
SMALL_GAP = 1.0  # dA gap below it: small-gap pair (the owner had trouble with small differences)
ES_OTHER = 0.5  # es_rel of every frame but the reference
KINDS = ('clean', 'clean-subject')
COLS = ['item', 'a', 'b', 'pair_kind', 'pair_group', 'expected', 'dA_a', 'dA_b', 'dC_a', 'dC_b', 'gap_dA', 'small_gap', 'fd_a', 'fd_b',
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
    """fr: frames of the item (sharp and soft, shot order, DataFrame). -> list of (row a, row b, group), in `ask` order.

    ps2 design (owner 2026-10-20: get the order of the sharpest 3-5 frames right; the soft frames only roughly placed):
      top group  the labelled sharp frames plus the next-lowest dA frames, TOP_N in all (every frame when the item has fewer
                 than DENSE_MIN frames), sorted by dA: every adjacent pair (k, k+1) and every skip-one pair (k, k+2)
      control    the best frame against the farthest soft frame, asked first (the easy pair)
      soft-link  a chain over soft frames in dA order (each to its nearest-dA neighbour, the first to the last top frame),
                 every chained frame also against the last top frame (anchor), plus one or two skip links into the top
                 group; frames spread over the soft range (the farthest included) when the PAIR_CAP leaves no room for all
    Sides random (rng, seeded by the sub_id)."""
    allf = fr.sort_values(['dA', 'i']).reset_index(drop=True)
    sharp = allf[allf.role == 'sharp']
    k = len(allf) if len(allf) < DENSE_MIN else max(TOP_N, len(sharp))
    top_files = list(sharp.file) + [f for f in allf.file if f not in set(sharp.file)][: max(0, k - len(sharp))]
    top = allf[allf.file.isin(top_files)].reset_index(drop=True)  # dA order
    rest = allf[~allf.file.isin(top_files)].reset_index(drop=True)  # dA order
    out, seen = [], set()

    def add(a, b, group):
        key = frozenset((a.file, b.file))
        if a.file == b.file or key in seen or len(out) >= PAIR_CAP:
            return
        seen.add(key)
        out.append((b, a, group) if rng.random() < 0.5 else (a, b, group))

    far = rest.iloc[-1] if len(rest) else top.iloc[-1]
    add(top.iloc[0], far, 'control')
    for t in range(len(top) - 1):
        add(top.iloc[t], top.iloc[t + 1], 'top')
    for t in range(len(top) - 2):
        add(top.iloc[t], top.iloc[t + 2], 'top')
    room = PAIR_CAP - len(out)
    if len(rest) and room > 0:
        # 2 pairs per chained soft frame: its chain neighbour and the last top frame (the anchor). A chain alone let soft frames
        # float into ranks 3-4 under human-like answers (simulated: rank 3-4 wrong 31% chain only, 11% anchored)
        n_chain = min(len(rest), max(1, room // 2))
        chain = rest.iloc[spread(len(rest), n_chain)].reset_index(drop=True)
        add(top.iloc[-1], chain.iloc[0], 'soft-link')
        for t in range(len(chain) - 1):
            add(chain.iloc[t], chain.iloc[t + 1], 'soft-link')
            add(top.iloc[-1], chain.iloc[t + 1], 'soft-link')
        for t in (2, 3):  # skip links: the first soft frames against the top group (the second only if room is left)
            if len(top) >= t and len(chain) >= t - 1:
                add(top.iloc[-t], chain.iloc[t - 2], 'soft-link')
    return out


def kind_of(a, b):
    return '-'.join(sorted((a.role, b.role)))  # sharp-sharp, sharp-soft, soft-soft


def label_row(item, a, b, group, c, rd):
    """expected: the frame of the lower agent dA, a tie when the gap is below TIE_DA"""
    gap = abs(a.dA - b.dA)
    exp = 'tie' if gap < TIE_DA else ('a' if a.dA < b.dA else 'b')
    f = lambda v, n=3: '' if pd.isna(v) else round(float(v), n)
    return dict(
        item=item, a=a.file, b=b.file, pair_kind=kind_of(a, b), pair_group=group, expected=exp, dA_a=f(a.dA),
        dA_b=f(b.dA), dC_a=f(a.dC), dC_b=f(b.dC), gap_dA=f(gap), small_gap=int(gap < SMALL_GAP), fd_a=f(a.fd_mm, 1),
        fd_b=f(b.fd_mm, 1), band=c.band, **{'class': c.cls}, read_method=rd, sub_id=c.sub_id, label_source='agent',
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
    ap.add_argument('--name', default='', help='file stem of the set (default focusdb-<date>)')
    ap.add_argument(
        '--base',
        default='',
        help='earlier set to extend (default: the target if it exists, else the newest focusdb-*.json)',
    )
    ap.add_argument('--fresh', action='store_true', help='ignore earlier sets (a first set)')
    ap.add_argument(
        '--picks',
        default='',
        help='SCRATCH COPY of the owner picks.csv: its rated items stay verbatim, the unrated ones get the current design '
        '(without it and without --verdicts every earlier item is kept verbatim)',
    )
    ap.add_argument(
        '--verdicts',
        default='',
        help='SCRATCH COPY of the owner verdicts.csv (only its item column is read): an item with a verdict row is settled '
        'and stays verbatim like a rated one',
    )
    a = ap.parse_args()
    sets = a.sets or os.path.join(os.path.dirname(os.path.abspath(a.out)), 'pair-sets')
    stem = a.name or f'focusdb-{a.date}'
    target = os.path.join(sets, stem + '.json')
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

    # earlier set: rated items kept verbatim (and their label rows); unrated ones rebuilt under the same id
    base_path = ''
    if not a.fresh:
        cands = [p for p in glob.glob(os.path.join(sets, 'focusdb-*.json'))]
        base_path = a.base or (target if os.path.isfile(target) else max(cands, key=os.path.getmtime, default=''))
    base = json.load(open(base_path, encoding='utf-8')) if base_path else None
    old_items = list(base['bursts']) if base else []
    old_labels = read_csv_rows(base_path[:-5] + '-labels.csv') if base_path else []
    # rated = picked (picks key: first frame folder/name + count) or settled by a verdict (item id); neither file given:
    # every earlier item counts as rated
    know = bool(a.picks or a.verdicts)
    rated_keys = {r['burst'] for r in read_csv_rows(a.picks) if r.get('b')} if a.picks else set()
    verdict_ids = {r['item'] for r in read_csv_rows(a.verdicts) if r.get('item')} if a.verdicts else set()
    is_rated = {
        b['id']: not know or b['id'] in verdict_ids or pair_key([x['path'] for x in b['frames']]) in rated_keys
        for b in old_items
    }
    by_sub = {}  # sub_id -> list of (item id, frame path list, rated) of the earlier items
    sub_of = {}  # item id -> sub_id
    for b in old_items:
        sid = b['id'][4:].split('-v')[0] if re.search(r'-v\d+$', b['id']) else b['id'][4:]
        sub_of[b['id']] = sid
        by_sub.setdefault(sid, []).append((b['id'], [x['path'] for x in b['frames']], is_rated[b['id']]))
    excluded = set(man.sub_id[man.cls == 'owner-excluded'])  # HUMAN: the owner took these out (overrides.csv)

    pool = man[man.cls.isin(KINDS)].sort_values(['band', 'sub_id'])
    built, built_labels, skipped = {}, {}, []  # item id -> item, label rows
    new_ids = []  # ids no earlier item has, in pool order
    for c in pool.itertuples():
        fr = mf[(mf.sub_id == c.sub_id) & mf.role.isin(['sharp', 'soft'])].sort_values('i')
        fr = fr.dropna(subset=['dA']).reset_index(drop=True)
        if (fr.role == 'sharp').sum() < 1 or (fr.role == 'soft').sum() < 2:
            skipped.append((c.sub_id, 'fewer than 1 sharp or 2 soft frames'))
            continue
        paths = fr.path.tolist()
        earlier = by_sub.get(c.sub_id, [])
        if any(p == paths and r for _i, p, r in earlier):
            continue  # rated with these frames: the earlier item stays verbatim
        unrated = [i for i, p, r in earlier if not r]
        same = [i for i, p, r in earlier if not r and p == paths]
        why_new = ''
        if same or unrated:
            iid = (same or unrated)[0]  # never rated: rebuilt with the current design under its own id
        elif earlier:
            iid = f'fdb-{c.sub_id}-v{len(earlier) + 1}'
            why_new = f' Frames changed after a rerun: replaces nothing, earlier item {earlier[-1][0]} stays.'
        else:
            iid = f'fdb-{c.sub_id}'
        if iid in built:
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
        built[iid] = dict(
            id=iid,
            iso=None if pd.isna(c.iso) else float(c.iso),
            band=c.band,
            kind='focusdb-subject' if c.cls == 'clean-subject' else 'focusdb-clean',
            why=f'focusdb {c.cls} sub-burst, read method {rd}: the sharpest frames by agent dA paired densely (adjacent and '
            'skip-one), the best against the farthest soft frame first, the soft frames in a light chain. Labels are agent '
            f'labels (side file). PAIRSET_V {L.PAIRSET_V}.' + why_new,
            n_burst=len(names),
            first=names[0],
            last=names[-1],
            crop=crop,
            part=part,
            ask=[[x.file, y.file] for x, y, _g in pr],
            frames=[dict(path=p, es_rel=1.0 if f == ref_row.file else ES_OTHER) for p, f in zip(paths, names)],
        )
        built_labels[iid] = [label_row(iid, x, y, g, c, rd) for x, y, g in pr]
        if iid not in is_rated:
            new_ids.append(iid)

    # assemble: earlier items in their order (rated verbatim, unrated rebuilt or verbatim when the pool lost them), then new
    old_rows = {}
    for r in old_labels:
        old_rows.setdefault(r['item'], []).append(r)
    all_items, rows, n_kept, n_rebuilt, n_stale = [], [], 0, 0, 0
    dropped, kept_excluded = [], []
    for b in old_items:
        if sub_of[b['id']] in excluded:
            if not is_rated[b['id']]:
                dropped.append(b['id'])  # the owner excluded it and it was never rated: out of the set
                continue
            kept_excluded.append(b['id'])  # rated answers are never dropped
        if not is_rated[b['id']] and b['id'] in built:
            all_items.append(built[b['id']])
            rows += built_labels[b['id']]
            n_rebuilt += 1
        else:
            all_items.append(b)
            rows += old_rows.get(b['id'], [])
            n_kept += is_rated[b['id']]
            n_stale += not is_rated[b['id']]
    n_old = len(all_items)
    for iid in new_ids:
        all_items.append(built[iid])
        rows += built_labels[iid]
    ids = [b['id'] for b in all_items]
    keys = [pair_key([x['path'] for x in b['frames']]) for b in all_items]
    if len(set(ids)) != len(ids) or len(set(keys)) != len(
        keys
    ):  # a shared key would replay one item's picks in the other
        raise SystemExit('two items share an id or a picks key: fix by hand')
    about = (
        f'Pair Rating set {stem}: every clean or clean-subject sub-burst of the Magpie Focus Dataset '
        '(analysis-scripts/focusdb, notes/eagle/2026-10-22-focusdb.md). Target: the region the dataset label refers to (crop pinned '
        'on the reference frame: camera AF box, part af; subject centroid, reread point or moved AF box, part scene). Only the '
        'listed pairs are asked, once each, sides random, scores hidden; the order puts the easiest pair first, then the sharpest '
        'frames densely (adjacent and skip-one pairs by agent dA), then a light chain over the soft frames. es_rel is 1.0 on '
        'the best sharp frame and 0.5 on every other frame (a reference pick, no label). The dataset labels are agent labels in the '
        f'side file {stem}-labels.csv. Items the owner rated before are kept verbatim. PAIRSET_V {L.PAIRSET_V}.'
    )
    os.makedirs(sets, exist_ok=True)
    L.jdump(dict(about=about, bursts=all_items), target)
    with open(lab_path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows([{k: r.get(k, '') for k in COLS} for r in rows])

    # report
    tab = pd.DataFrame(rows)
    L.log(a.out, 's8', f'set {target} (base {base_path or "none"}): {len(all_items)} items ({n_kept} rated kept verbatim, '
          f'{n_rebuilt} unrated rebuilt, {n_stale} unrated kept (not in the pool), {len(dropped)} unrated dropped (owner-excluded), '
          f'{len(all_items) - n_old} new), '
          f'{len(tab)} pairs; labels {lab_path}')  # fmt: skip
    if len(tab):
        for b, g in tab.groupby('band'):
            L.log(
                a.out,
                's8',
                f'  {b}: {g.item.nunique()} items, {len(g)} pairs, '
                + ', '.join(f'{k} {v}' for k, v in g.pair_kind.value_counts().items()),
            )
        L.log(a.out, 's8', '  pair groups: ' + ', '.join(f'{k or "ps1"} {v}' for k, v in tab.reindex(columns=['pair_group']).pair_group.fillna('').value_counts().items())
              + '; pairs per item: ' + str(tab.groupby('item').size().describe()[['mean', 'min', 'max']].round(1).to_dict()))  # fmt: skip
        L.log(a.out, 's8', '  pair kinds: ' + ', '.join(f'{k} {v}' for k, v in tab.pair_kind.value_counts().items())
              + f'; small-gap (dA < {SMALL_GAP}): {int((tab.small_gap.astype(int) == 1).sum())}')  # fmt: skip
    for i in dropped:
        L.log(a.out, 's8', f'  dropped {i}: owner-excluded, unrated')
    for i in kept_excluded:
        L.log(a.out, 's8', f'  kept {i}: owner-excluded but already rated (rated answers are never dropped)')
    for s, why in skipped:
        L.log(a.out, 's8', f'  skipped {s}: {why}')
    if a.picks:
        done = [b['id'] for b, k in zip(all_items, keys) if k in rated_keys]
        L.log(a.out, 's8', f'  rated in the picks copy: {len(done)} items ' + ' '.join(done[:20]))
    if a.verdicts:
        done = [b['id'] for b in all_items if b['id'] in verdict_ids]
        L.log(a.out, 's8', f'  settled by a verdict: {len(done)} items ' + ' '.join(done[:20]))


if __name__ == '__main__':
    main()
