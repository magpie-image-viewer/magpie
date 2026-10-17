#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-18 -- disagreement list: the pairs where an algorithm was confident and the owner picked the other frame.

Reads only the picks.csv files named on the command line (copies of the owner's Pair Rating answers; never the live ratings
file). Replays each file with the read rules of notes/2026-10-17-nn-training-data-handoff.md section 3.1: an `undo` row cancels
the previous judgement of its burst (anchor rows count as judgements), the last judgement of a pair wins, a `rerate` row
restarts its burst, anchor rows and cannot-tell pairs are dropped, the bursts the owner excluded (--exclude, handoff 2.1 and
2.1b) are dropped, and so is a pair with a skipped frame (rows `skip` / `unskip`, the last row of a frame wins; a burst marked
`unratable` is dropped too). The frames are scored on the judged crop with validate.py's scoring cache and runtime functions
(field/pairscore.score_burst), so the numbers are the validator's.

A disagreement for an algorithm: its sharper frame is not the owner's pick and the |score gap| of the pair is in that
algorithm's confident band (the top --top share of |gap| over the decided pairs of the SET, default 0.25, a quartile). A case
is also flagged "all against" when every listed algorithm has a reading and every one of them picks the other frame. The
owner's answers are human answers; the `verdict` column is empty, for a reviewer (slip / close / blindspot / content).

Output in --out: disagreements.csv (one row per case), disagreements.html (one row per case: the two registered crops as the
owner saw them, rendered by the runtime's Burst.render_pair from the same cached pictures, the owner's pick marked, the
algorithms' choices and gaps; all-against first, then by the confidence of the gap), img/ (one 960x480 PNG per case),
scores.json (the scoring cache, shared with validate.py), summary.txt (the counts, also printed).

usage: python analysis-scripts/pairval/disagreements.py --set NAME=picks.csv [--set ...] --root DIR [--root DIR ...] --out DIR
  --root:    the folders the frame names are found under (as validate.py; MAGPIE_RAWS is added when set); NAME=DIR binds a
             folder to one set (frame names repeat across cards, so each set should name its own card)
  --pairset NAME=pair-set.json, --exclude NAME=b61,b145: the owner's exclusions by pair-set item id suffix (the burst number)
  --algo:    comma list of per-frame columns (default logit_crop,bl_rel,gd_z,logit_merged12; a column the runtime scores do
             not have, merged12 today, is skipped with a note)
  --top:     share of the most confident pairs per algorithm and set (default 0.25)
  --seed-cache FILE: scores.json of an earlier validate.py run, merged into the cache before scoring (repeatable)
  --no-images: write the CSV and the summary only

Prototype code, throwaway in the sense of the project's research-tool rule: it is not imported by the runtime."""

import argparse
import csv
import html
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import validate  # readers, finder, scoring cache and ISO bands of the validator

DEFAULT_ALGOS = (
    'logit_crop',
    'bl_rel',
    'gd_z',
    'logit_merged12',
)  # the Fusion logit on the crop, Band Ladder, Green Detail, merged12
LABELS = dict(
    logit_crop='Fusion',
    bl_rel='Band Ladder',
    gd_z='Green Detail',
    logit_merged12='merged12',
)  # the names shown in the HTML
NOT_JUDGEMENT = (
    'review',
    'motion',
    'unratable',
    'ratable',
    'rerate',
    'skip',
    'unskip',
)  # rows of picks.csv that are no pair judgement
VERDICTS = 'slip / close / blindspot / content'  # what the empty verdict column is for


def pair_set_keys(path, ids):
    """burst key prefixes '<folder>/<first>+' of the pair-set json's items whose id ends with one of ids (b61 ...) -> set"""
    with open(path, encoding='utf-8') as f:
        items = json.load(f)['bursts']
    want = set(ids)
    return {f'{it["folder"]}/{it["first"]}+' for it in items if str(it['id']).split('-')[-1] in want}


def replay(path, drop_prefixes):
    """picks.csv -> (judged, info). judged: {(burst, crop): {frozenset((a, b)): dict(a, b, pick, ms, part, answers, skipped)}}
    where pick is the final L or R of the pair (cannot-tell and anchor pairs are not kept), ms the answer time of the final
    row, answers the pair's effective answers (not undone) over the whole file, oriented to (a, b), oldest first, as a string
    of L R T; skipped: the pair has a skipped frame (it is dropped before this returns, so always False here). info: counts
    of the rows dropped by each rule"""
    with open(path, newline='', encoding='utf-8') as f:
        return replay_rows(list(csv.DictReader(f)), drop_prefixes)


def replay_rows(rows, drop_prefixes):
    """replay() on the rows of a picks.csv already read (dicts). The skip rule mirrors field/pairs.py in_force (branch
    pairs-skip, mirrored here because main's validate.py does not have it yet): a row pick skip / unskip names the frame in
    column a, the last row of a frame wins, an undo drops the last judgement that no skipped frame is in, and every
    judgement of a pair with a skipped frame is left out"""
    info = dict(rows=len(rows), anchor=0, cannot=0, excluded=0, skipped=0, unratable=0, undone=0)
    state = {}  # burst -> dict(seq, cur, hist, skip, unr)
    for r in rows:
        key, pick = r['burst'], r['pick']
        s = state.setdefault(key, dict(seq=[], cur={}, hist={}, skip={}, unr=False))
        if pick == 'rerate':  # restart: the burst's judgements before it are superseded, the answers log is kept
            s['seq'], s['cur'] = [], {}
            continue
        if pick in ('unratable', 'ratable'):
            s['unr'] = pick == 'unratable'
            continue
        if pick in ('skip', 'unskip'):  # a frame the owner skipped: column a is its name, the last row wins
            s['skip'][r['a']] = pick == 'skip'
            continue
        if pick in NOT_JUDGEMENT or pick not in ('L', 'R', 'T', 'undo'):
            continue
        if pick == 'undo':
            gone = {n for n, v in s['skip'].items() if v}
            at = next(
                (q for q in range(len(s['seq']) - 1, -1, -1) if not gone & {s['seq'][q][2]['a'], s['seq'][q][2]['b']}),
                None,
            )
            if at is not None:
                pk, prev, _ = s['seq'].pop(at)
                if prev is None:
                    s['cur'].pop(pk, None)
                else:
                    s['cur'][pk] = prev
                s['hist'][pk].pop()
                info['undone'] += 1
            continue
        reg = validate.parse_reg(r['reg'])
        pk = (r['crop'], frozenset((r['a'], r['b'])))
        prev = s['cur'].get(pk)
        rec = dict(a=r['a'], b=r['b'], pick=pick, ms=r.get('ms', ''), part=r['part'], reg=reg)
        s['cur'][pk] = rec
        s['seq'].append((pk, prev, rec))
        s['hist'].setdefault(pk, []).append(rec)
    judged = {}
    for key, s in state.items():
        if s['unr']:
            info['unratable'] += 1
            continue
        for (crop, fs), rec in s['cur'].items():
            a, b = rec['a'], rec['b']
            if a.startswith('anchor:') or b.startswith('anchor:'):
                info['anchor'] += 1
                continue
            if any(key.startswith(p) for p in drop_prefixes):
                info['excluded'] += 1
                continue
            if s['skip'].get(a) or s['skip'].get(b):
                info['skipped'] += 1
                continue
            if rec['pick'] == 'T':
                info['cannot'] += 1
                continue
            ans = ''
            for h in s['hist'][(crop, fs)]:
                p = h['pick']
                if h['a'] != a and p in 'LR':  # the pair was shown the other way round: L means b sharper here
                    p = 'R' if p == 'L' else 'L'
                ans += p
            judged.setdefault((key, crop), {})[fs] = dict(rec, answers=ans)
    return judged, info


def selftest():
    """a synthetic picks.csv: a skipped frame's pairs are dropped, an unskip brings them back, an undo passes over a pair
    with a skipped frame; raises AssertionError on a failure"""
    base = dict(burst='f/x+3', crop='0,0,480', part='', reg='0,0/0,0', ms='')

    def row(pick, a, b=''):
        return dict(base, pick=pick, a=a, b=b)

    j = [row('L', 'A'), row('R', 'B')]
    j[0]['b'], j[1]['b'] = 'B', 'C'
    n = lambda rows: len(replay_rows(rows, set())[0].get(('f/x+3', '0,0,480'), {}))
    assert n(j) == 2
    assert n(j + [row('skip', 'B')]) == 0  # both pairs have B
    assert n(j + [row('skip', 'C')]) == 1
    assert n(j + [row('skip', 'B'), row('unskip', 'B')]) == 2
    assert n(j + [row('skip', 'C'), row('undo', '')]) == 0  # the undo takes the A-B pair, C's pair stays out
    assert n(j + [row('skip', 'C'), row('unskip', 'C'), row('undo', '')]) == 1
    print('selftest OK')


def retest(ans):
    """the answers of one pair, oldest first (a string of L R T) -> 'none' (answered once), 'same' (every decided answer is
    the same), 'flipped' (a decided answer differs from another), 'cannot' (a cannot-tell and one decided pick, no conflict)"""
    if len(ans) < 2:
        return 'none'
    dec = {c for c in ans if c in 'LR'}
    if len(dec) > 1:
        return 'flipped'
    return 'cannot' if 'T' in ans else 'same'


def decide_algos(wanted):
    """the columns of --algo that the runtime scores have -> (kept, skipped); a skip is reported, not an error"""
    from field import pairscore

    kept = [c for c in wanted if c in pairscore.KEYS]
    return kept, [c for c in wanted if c not in pairscore.KEYS]


def case_table(sets, judged, cache, algos, top):
    """one record per decided pair with a scored frame pair: dict(set, key, crop, burst, a, b, pick (+1 a, -1 b), iso, part, ms,
    retest, answers, s {algo: (sa, sb)}) -> list. Then per set and algorithm the |gap| threshold of the confident band (the
    top share of |gap| over the pairs of the set that have both readings) and the rank of the gap (1 = largest) are added to
    each record: gap {algo: |gap|}, rank {algo: n}, conf {algo: bool}, against {algo: bool}"""
    recs = []
    for sname in sets:
        for (key, crop), pairs_ in judged[sname].items():
            e = cache.get(f'{sname}|{key}|{crop}')
            if not e:
                continue
            idx = {n: i for i, n in enumerate(e['names'])}
            for rec in pairs_.values():
                if rec['a'] not in idx or rec['b'] not in idx:
                    continue
                fa, fb = e['frames'][idx[rec['a']]], e['frames'][idx[rec['b']]]
                recs.append(
                    dict(
                        set=sname,
                        key=key,
                        crop=crop,
                        burst=f'{sname}|{key}|{crop}',
                        a=rec['a'],
                        b=rec['b'],
                        pick=1 if rec['pick'] == 'L' else -1,
                        iso=e.get('iso'),
                        part=rec['part'],
                        ms=rec['ms'],
                        retest=retest(rec['answers']),
                        answers=rec['answers'],
                        s={c: (fa.get(c), fb.get(c)) for c in algos},
                    )
                )
    for sname in sets:
        rs = [r for r in recs if r['set'] == sname]
        for r in rs:
            r.update(gap={}, rank={}, conf={}, against={}, n_rank={})
        for c in algos:
            ok = [
                r for r in rs if r['s'][c][0] is not None and r['s'][c][1] is not None and r['s'][c][0] != r['s'][c][1]
            ]
            if not ok:
                continue
            g = np.array([abs(r['s'][c][0] - r['s'][c][1]) for r in ok])
            thr = np.percentile(g, 100 * (1 - top))
            order = (-g).argsort(kind='stable')
            rank = np.empty(len(ok), int)
            rank[order] = np.arange(1, len(ok) + 1)
            for r, gv, rk in zip(ok, g, rank):
                sa, sb = r['s'][c]
                r['gap'][c] = float(gv)
                r['rank'][c] = int(rk)
                r['n_rank'][c] = len(ok)
                r['conf'][c] = bool(gv >= thr)
                r['against'][c] = (sa > sb) != (r['pick'] > 0)
    for r in recs:
        r['flag'] = {c: bool(r['conf'].get(c) and r['against'].get(c)) for c in algos}
        r['all_against'] = bool(algos) and all(r['against'].get(c) for c in algos)
    return recs


def band_of(iso):
    """the validator's ISO band name of an ISO, '?' when unknown"""
    for name, lo, hi in validate.BANDS:
        if iso is not None and lo <= iso < hi:
            return name
    return '?'


def summary(recs, sets, algos, top, info, skipped_algos):
    """the counts as text lines: per set, per ISO band, per algorithm, the all-against count, the test-retest agreement"""
    cases = [r for r in recs if is_case(r)]
    out = [
        f'disagreement list: confident band = top {100 * top:.0f} % of |gap| per algorithm and set; algorithms: {", ".join(algos)}'
    ]
    for c in skipped_algos:
        out.append(f'  algorithm {c} skipped: the runtime scores have no such column')
    out.append('')
    out.append(
        'read rules, rows dropped per set (anchor / cannot-tell pairs after the last judgement; others by rule):'
    )
    for n in sets:
        i = info[n]
        out.append(
            f'  {n}: {i["rows"]} rows, undone {i["undone"]}, anchor pairs {i["anchor"]}, cannot-tell pairs {i["cannot"]}, '
            f'excluded pairs {i["excluded"]}, skipped-frame pairs {i["skipped"]}, unratable bursts {i["unratable"]}'
        )
    out.append('')
    out.append(
        'per set: decided pairs scored, cases (some algorithm confident and against, or all-against), all-against among them, then per algorithm'
    )
    for n in sets + ['all sets']:
        rs = [r for r in recs if n == 'all sets' or r['set'] == n]
        cs = [r for r in rs if is_case(r)]
        per = ', '.join(
            f'{LABELS.get(c, c)} {sum(1 for r in rs if r["flag"][c])}/{sum(1 for r in rs if r["conf"].get(c))}'
            for c in algos
        )
        out.append(
            f'  {n}: {len(rs)} pairs, {len(cs)} cases, all-against {sum(1 for r in rs if r["all_against"])}; confident-and-against / confident: {per}'
        )
    out.append('')
    out.append('per ISO band (cases / decided pairs, all-against):')
    for b, _lo, _hi in validate.BANDS:
        rs = [r for r in recs if band_of(r['iso']) == b]
        cs = [r for r in rs if is_case(r)]
        out.append(f'  ISO {b}: {len(cs)} / {len(rs)}, all-against {sum(1 for r in rs if r["all_against"])}')
    out.append('')
    out.append(
        'test-retest on repeated pairs (same pair answered again, not undone; includes answers before a rerate):'
    )
    for n in sets + ['all sets']:
        rs = [r for r in recs if (n == 'all sets' or r['set'] == n) and r['retest'] != 'none']
        same = sum(1 for r in rs if r['retest'] == 'same')
        flip = sum(1 for r in rs if r['retest'] == 'flipped')
        cn = sum(1 for r in rs if r['retest'] == 'cannot')
        dec = same + flip
        out.append(
            f'  {n}: {len(rs)} repeated pairs, same {same}, flipped {flip}, cannot-tell involved {cn}'
            + (f'; agreement {100 * same / dec:.1f} % of {dec} decided' if dec else '')
        )
    cr = [r for r in cases if r['retest'] != 'none']
    out.append(f'  among the cases: {len(cr)} repeated, flipped {sum(1 for r in cr if r["retest"] == "flipped")}')
    return out


def csv_rows(cases, algos):
    """the output CSV header and rows (all-against first, then by confidence) -> (header, rows)"""
    head = ['set', 'burst', 'a', 'b', 'owner_pick', 'owner_frame']
    for c in algos:
        head += [f'{c}_a', f'{c}_b', f'{c}_gap', f'{c}_rank', f'{c}_confident', f'{c}_against']
    head += ['all_against', 'n_flagged', 'iso', 'crop', 'part', 'answer_ms', 'repeated', 'answers', 'verdict']
    rows = []
    for r in cases:
        row = [r['set'], r['key'], r['a'], r['b'], 'a' if r['pick'] > 0 else 'b', r['a'] if r['pick'] > 0 else r['b']]
        for c in algos:
            sa, sb = r['s'][c]
            f = lambda v: '' if v is None else f'{v:.4f}'
            row += [
                f(sa),
                f(sb),
                f(r['gap'].get(c)) if c in r['gap'] else '',
                f'{r["rank"][c]}/{r["n_rank"][c]}' if c in r['rank'] else '',
                int(r['conf'].get(c, False)),
                int(r['against'].get(c, False)),
            ]
        row += [
            int(r['all_against']),
            sum(r['flag'].values()),
            r['iso'] if r['iso'] is not None else '',
            r['crop'],
            r['part'],
            r['ms'],
            r['retest'],
            r['answers'],
            '',
        ]
        rows.append(row)
    return head, rows


def is_case(r):
    """a case of the list: some algorithm is confident and against the owner, or every algorithm is against"""
    return any(r['flag'].values()) or r['all_against']


def sort_cases(recs):
    """the cases (an algorithm confident and against, or all-against): all-against first, then by the smallest share rank/n of a
    flagged gap (of any gap with a reading for an all-against pair that no algorithm is confident about)"""
    cases = [r for r in recs if is_case(r)]

    def key(r):
        cs = [c for c in r['flag'] if r['flag'][c]] or list(r['rank'])
        share = min((r['rank'][c] / r['n_rank'][c] for c in cs), default=1.0)
        return (not r['all_against'], share, r['set'], r['key'], r['a'], r['b'])

    return sorted(cases, key=key)


def make_images(cases, roots, out_dir, cache, algos):
    """render each case's pair PNG (the runtime's Burst.render_pair of the registered, equalised, developed and toned crops).
    The burst is rebuilt once per (set, burst, crop) from the picks' crop and registration; the base is the frame with the
    highest Fusion logit on the crop (the owner's base is not in picks.csv). Returns {case index: file name or None}"""
    from field import framenoise, pairs, rawcrop, rawfeat_cpp

    files = {}
    by_burst = {}
    for i, r in enumerate(cases):
        by_burst.setdefault((r['set'], r['key'], r['crop']), []).append(i)
    os.makedirs(os.path.join(out_dir, 'img'), exist_ok=True)
    for (sname, key, crop), idxs in by_burst.items():
        e = cache[f'{sname}|{key}|{crop}']
        names = e['names']
        paths = [validate.find(roots[sname], key, n) for n in names]
        reg = cases[idxs[0]].get('reg_by_name')
        if any(p is None for p in paths) or reg is None:
            print(f'no frames found for {sname}|{key}: {len(idxs)} cases without a picture', flush=True)
            continue
        b = pairs.Burst(key, key, paths)
        b.set_ladder([])
        x0, y0, side = (int(v) for v in crop.split(','))
        BS = pairs.CS + 2 * pairs.PAD
        inf0 = rawcrop.info(paths[0])
        ph = inf0['ph']
        bx, by = x0 - pairs.PAD, y0 - pairs.PAD
        offs_b = [tuple(int(v) for v in o) for o in rawfeat_cpp.plane_offsets(ph, (bx, by))]
        ys, xs = (by + np.arange(BS)) % 2, (bx + np.arange(BS)) % 2
        b.meta = dict(
            cfa=np.asarray(ph)[ys[:, None], xs[None, :]],
            wb=np.asarray(inf0['wb'], np.float32),
            white=float(inf0['white']),
            black=tuple(inf0['black']),
            rgb_cam=np.asarray(inf0['rgb_cam'], np.float32),
            offs=offs_b,
            iso=inf0.get('iso'),
        )
        b.crop = crop
        noise = []
        for p in paths:
            try:
                r = framenoise.measure_file(p, rawcrop.info(p))
                noise.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None)
            except Exception:
                noise.append(None)
        got = [v for v in noise if v]
        if not got:
            continue
        fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got])))
        b.noise = [v or fill for v in noise]
        for k, p in enumerate(paths):
            dy, dx = reg[names[k]]
            sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
            inf = rawcrop.info(p)
            blk = rawcrop.sensor(p, sx - pairs.PAD, sy - pairs.PAD, sx - pairs.PAD + BS, sy - pairs.PAD + BS).astype(
                np.float32
            )
            for q, (oy, ox) in enumerate(offs_b):
                blk[oy::2, ox::2] -= float(inf['black'][q])
            b.mos.append(blk)
            b.ok.append(True)
        lg = [(f.get('logit_crop') if f.get('logit_crop') is not None else -1e9) for f in e['frames']]
        b.ref = int(np.argmax(lg))
        b.items = list(b.names)
        b.build_cache()
        for i in idxs:
            r = cases[i]
            ia, ib = names.index(r['a']), names.index(r['b'])
            fn = f'{i + 1:04d}.png'
            with open(os.path.join(out_dir, 'img', fn), 'wb') as f:
                f.write(b.render_pair(ia, ib))
            files[i] = fn
        print(f'rendered {sname}|{key}: {len(idxs)} cases', flush=True)
    return files


def write_html(path, cases, files, algos, summ):
    """disagreements.html: the summary, then one block per case (the pair PNG, the owner's pick marked, the algorithms)"""
    h = [
        '<!DOCTYPE html><meta charset="utf-8"><title>Disagreement list</title>',
        '<style>body{font:14px sans-serif;background:#1d1d1d;color:#ddd;margin:16px}pre{background:#111;padding:10px}'
        '.case{border-top:1px solid #444;padding:10px 0}.row{display:flex;gap:0}.pic{position:relative}'
        '.pic.win{outline:4px solid #4c4;outline-offset:-4px}.tag{position:absolute;top:4px;left:6px;background:#000a;padding:2px 6px}'
        '.aa{color:#f84;font-weight:bold}table{border-collapse:collapse}td,th{padding:2px 8px;border:1px solid #444}'
        '.ag{color:#f66}.ok{color:#8c8}</style>',
        '<h2>Disagreement list (research tool 2026-10-18)</h2><pre>' + html.escape('\n'.join(summ)) + '</pre>',
        '<p id="flt">Set: <a href="#" data-set="">all</a> '
        + ' '.join(
            f'<a href="#" data-set="{html.escape(s)}">{html.escape(s)}</a>' for s in sorted({r['set'] for r in cases})
        )
        + '</p><script>document.getElementById("flt").onclick=function(e){var s=e.target.getAttribute("data-set");'
        'if(s===null)return;e.preventDefault();document.querySelectorAll(".case").forEach(function(c){'
        'c.style.display=(!s||c.dataset.set===s)?"":"none"})}</script>',
        f'<p>{len(cases)} cases, all-against first, then those with a picture, then by the confidence of the gap. Left crop is a, right crop is b, as the owner saw '
        f'them; the green outline is the owner\'s pick. Verdicts for the reviewer: {VERDICTS}.</p>',
    ]
    for i, r in enumerate(cases):
        win = 'a' if r['pick'] > 0 else 'b'
        h.append(
            f'<div class="case" data-set="{html.escape(r["set"])}"><div><b>#{i + 1}</b> {html.escape(r["set"])} {html.escape(r["key"])} '
        )
        h.append(
            f'ISO {r["iso"]} part {html.escape(r["part"])} crop {html.escape(r["crop"])} answer {html.escape(str(r["ms"]))} ms '
        )
        h.append(f'repeated: {r["retest"]}{" (" + r["answers"] + ")" if r["retest"] != "none" else ""}')
        if r['all_against']:
            h.append(' <span class="aa">ALL ALGORITHMS AGAINST</span>')
        h.append('</div>')
        if i in files:
            h.append('<div class="row">')
            for side, nm in (('a', r['a']), ('b', r['b'])):
                h.append(
                    f'<div class="pic{" win" if side == win else ""}"><div class="tag">{side} {html.escape(nm)}{" (owner pick)" if side == win else ""}</div>'
                )
                h.append(
                    f'<img src="img/{files[i]}" style="object-fit:none;object-position:{"0" if side == "a" else "-480px"} 0;width:480px;height:480px"></div>'
                )
            h.append('</div>')
        else:
            h.append('<div><i>no picture: the frames were not found under the --root folders</i></div>')
        h.append(
            '<table><tr><th>algorithm</th><th>score a</th><th>score b</th><th>sharper</th><th>|gap|</th><th>rank in set</th><th>confident</th><th>vs owner</th></tr>'
        )
        for c in algos:
            sa, sb = r['s'][c]
            if sa is None or sb is None:
                h.append(f'<tr><td>{LABELS.get(c, c)}</td><td colspan="7">no reading</td></tr>')
                continue
            sh = 'tie' if sa == sb else ('a' if sa > sb else 'b')
            ag = r['against'].get(c)
            h.append(
                f'<tr><td>{LABELS.get(c, c)}</td><td>{sa:.3f}</td><td>{sb:.3f}</td><td>{sh}</td><td>{r["gap"].get(c, 0):.3f}</td>'
                f'<td>{r["rank"].get(c, "-")}/{r["n_rank"].get(c, "-")}</td><td>{"yes" if r["conf"].get(c) else "no"}</td>'
                f'<td class="{"ag" if ag else "ok"}">{"against" if ag else "agrees"}</td></tr>'
            )
        h.append('</table></div>')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(h))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--selftest', action='store_true', help='run the synthetic skip / undo check and exit')
    ap.add_argument('--set', action='append', default=[], help='NAME=picks.csv (a copy)')
    ap.add_argument('--root', action='append', default=[])
    ap.add_argument('--pairset', action='append', default=[], help='NAME=pair-set.json (resolves --exclude ids)')
    ap.add_argument('--exclude', action='append', default=[], help='NAME=b61,b145: bursts the owner excluded')
    ap.add_argument('--algo', default=','.join(DEFAULT_ALGOS))
    ap.add_argument('--top', type=float, default=0.25)
    ap.add_argument('--seed-cache', action='append', default=[])
    ap.add_argument('--no-images', action='store_true')
    ap.add_argument('--out')
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return
    if not a.out or not a.set:
        ap.error('--set and --out are required')
    names = [x.split('=', 1)[0] for x in a.set]
    roots = {
        n: [] for n in names
    }  # per set: a frame name repeats across cards, so a root can be bound to one set (NAME=DIR)
    for r in a.root:
        pre, _, rest = r.partition('=')
        for n in [pre] if rest and pre in roots else names:
            roots[n].append(rest if rest and pre in roots else r)
    if os.environ.get('MAGPIE_RAWS'):
        for n in names:
            roots[n].append(os.environ['MAGPIE_RAWS'])
    os.makedirs(a.out, exist_ok=True)
    algos, skipped_algos = decide_algos([c for c in a.algo.split(',') if c])
    psets = dict(s.split('=', 1) for s in a.pairset)
    drop = {}
    for s in a.exclude:
        name, ids = s.split('=', 1)
        if name not in psets:
            sys.exit(f'--exclude {name}: give --pairset {name}=<pair-set.json> too')
        want = [i for i in ids.split(',') if i]
        drop[name] = pair_set_keys(psets[name], want)
        print(f'{name}: exclusion ids {len(want)} -> {len(drop[name])} bursts of the pair set')
    sets, judged, info, frame_groups = {}, {}, {}, {}
    for s in a.set:
        name, path = s.split('=', 1)
        sets[name] = path
        judged[name], info[name] = replay(path, drop.get(name, set()))
        allg = validate.read_picks(path)  # the frames, registration and scoring-cache keys, as validate.py scores them
        frame_groups[name] = {k: g for k, g in allg.items() if k in judged[name]}
        print(
            f'{name}: {sum(len(v) for v in judged[name].values())} decided pairs in {len(judged[name])} (burst, crop) groups'
        )
    cache_path = os.path.join(a.out, 'scores.json')
    cache = {}
    for p in a.seed_cache + ([cache_path] if os.path.isfile(cache_path) else []):
        with open(p, encoding='utf-8') as f:
            for k, v in json.load(f).items():
                cache.setdefault(k, v)
    with open(cache_path + '.new', 'w', encoding='utf-8') as f:
        json.dump(cache, f)
    os.replace(cache_path + '.new', cache_path)
    for n in names:
        cache = validate.score_all({n: frame_groups[n]}, roots[n], cache_path)
    sets_list = list(sets)
    recs = case_table(sets_list, judged, cache, algos, a.top)
    for r in recs:  # the registration of the frames of the case's group, by name, for the image renderer
        r['reg_by_name'] = frame_groups[r['set']][(r['key'], r['crop'])]['reg']
    cases = sort_cases(recs)
    summ = summary(recs, sets_list, algos, a.top, info, skipped_algos)
    files = {} if a.no_images else make_images(cases, roots, a.out, cache, algos)
    order = sorted(
        range(len(cases)), key=lambda i: (not cases[i]['all_against'], not files.get(i))
    )  # stable: pictures first per tier
    files = {n: files[i] for n, i in enumerate(order) if files.get(i)}
    cases = [cases[i] for i in order]
    head, rows = csv_rows(cases, algos)
    with open(os.path.join(a.out, 'disagreements.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(rows)
    write_html(os.path.join(a.out, 'disagreements.html'), cases, files, algos, summ)
    with open(os.path.join(a.out, 'summary.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(summ) + '\n')
    print('\n'.join(summ))


if __name__ == '__main__':
    main()
