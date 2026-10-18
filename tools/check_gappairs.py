#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of Gap Pairs, ordered by Band Ladder (field/pairs.py: Burst.gap_next, gap_stop, gap_known, Manager.set_gap, pick, undo, gap_results),
numpy only, no raw file needed.

usage: python3 tools/check_gappairs.py

A synthetic 12-frame burst with given model logits and a scripted rater, a Manager on a scratch folder, the renders
replaced by empty PNGs. Checked: every burst gets exactly GAP_CAP (6) judgements, agreeing or not, stop 'cap'; the first
three pairs are the range pairs best-worst, best-median, median-worst by the model's order, the next three the sharp-end
pairs (rank 1 against 2, 2 against 3, 1 against 3, or the next pair of SHARP_PAIRS when the answers imply one), each row
carrying its role ('range' / 'sharp') in the note column; no pair that an earlier strict answer implies is asked again,
and a cannot-tell breaks the chain and counts as one of the 6; every answer is a normal row of picks.csv with the Gap
Pairs columns; an undo takes the last answer back and shows that pair again; replaying picks.csv restores the answers;
gap_results counts agreement per burst and by gap band; the end-of-burst review (Manager.review, review_done): the
frames in Band Ladder order with ranks, the review row for ok / skip / flag (order in column a, marked frames in column
b), no judgement counted for it, the extra pairs for the marked frames asked after the cap (neighbours at rank -1 and
+1, settled pairs skipped), the replay restoring the review; a set's gap key (top 4: 1v4, 2v4, 3v4 after the first pairs, cap 9; mode gapval: 2 range and 4 decision pairs, gd_ columns); a re-judge item ("ask": the listed pairs once each, no score, mode rejudge, the review after them). Exit status 1 on a failure.
"""

import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from field import pairs  # noqa: E402

FAIL = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok:
        FAIL.append(what)


pairs.Manager._timed_render = staticmethod(lambda b, i, j, rep: (b'', 0.0))  # no picture is needed


def make(m, key, logits, n_frames=12, fusion=None):
    """a ready burst of n_frames with the Band Ladder scores (None: no reading) and the Fusion logits (default: the
    reverse order, so the two models disagree on every pair), registered in the manager"""
    if fusion is None:
        fusion = [None if v is None else -v for v in logits]
    b = pairs.Burst(key, key, [f'f{i:02d}.CR3' for i in range(n_frames)])
    b.ok = [True] * n_frames
    b.mach = [None] * n_frames
    b.reg = [(0, 0)] * (n_frames + len(b.ladder))
    b.items = list(b.names) + [f'anchor:{d:g}' for d in b.ladder]
    b.crop, b.part = '0,0,480', 'head'
    b.scores = dict(
        frames=[dict(bl_rel=v, logit_crop=f) for v, f in zip(logits, fusion)], af_box=[None] * n_frames, ms=1
    )
    b.score_state = 'ready'
    b.state = 'ready'
    m.bursts[key] = b
    m.by_sid[b.sid] = b
    return b


def answer(m, b, how):
    """pick on the pending pair: how 'agree' (the model's side), 'dis' (the other side), 'tie' -> (i, j) asked"""
    p = b.pending
    i, j = p['i'], p['j']
    g = p['gap']
    ms = 'L' if g['la'] > g['lb'] else 'R'  # Band Ladder's side
    side = {'agree': ms, 'dis': 'R' if ms == 'L' else 'L', 'tie': 'T'}[how]
    r = m.pick(b.sid, p['token'], side)
    assert 'error' not in r, r
    return i, j


def finish(m, key, logits, how='agree'):
    """a gap burst answered to its end -> burst"""
    b = make(m, key, logits)
    m.set_gap(b.sid, True)
    while b.pending is not None:
        answer(m, b, how)
    return b


def names_of(b, ks):
    return ' '.join(b.names[k] for k in ks)


def review_checks(m, d, logits):
    """the end-of-burst review: Manager.review, review_done (ok, skip, flag), the extra pairs, the replay"""
    order = sorted(range(12), key=lambda k: -logits[k])
    b = finish(m, 'rv_ok', logits)
    r = m.review(b.sid, 'bl')
    check(
        'error' not in r
        and [f['bl'] for f in r['frames']] == list(range(1, 13))
        and [b.fid.index(f['id']) for f in r['frames']] == order
        and r['n'] == 12
        and not r['reviewed'],
        'review: 12 frames, ranks 1 to 12, Band Ladder order',
    )
    check(
        all(
            set(f) == {'id', 'name', 'you', 'bl', 'fu', 'bls', 'fus', 'px', 'lo', 'hi', 'n', 'compared'}
            for f in r['frames']
        )
        and sum(f['compared'] for f in r['frames']) == len({k for c in b.comps for k in c[:2]})
        and [f['name'] for f in r['frames']] == [b.names[k] for k in order],
        'review: names, ranks, scores and blur per frame, compared flags the judged frames',
    )
    check('error' in m.review_done(b.sid, 'maybe', []), 'review_done: a bad answer is an error')
    check('error' in m.review_done(b.sid, 'flag', []), 'review_done: flag with no frame is an error')
    r = m.review_done(b.sid, 'ok', [], 'bl')
    row = [x for x in m._read() if x['burst'] == 'rv_ok'][-1]
    check(
        row['pick'] == row['mode'] == pairs.REVIEW
        and row['note'] == 'ok=1;by=bl'
        and row['a'] == names_of(b, order)
        and row['b'] == ''
        and r.get('extra') == 0
        and r['done']
        and b.reviewed
        and b.gap_view()['reviewed']
        and not b.gap_view()['extra'],
        f'review ok: one row, order in column a, ok=1 ({row["note"]})',
    )
    check(m.judged('rv_ok') == 6 and b.gap_stats()[0] == 6, 'the review row is no judgement')
    check(len(m.gap_results({'rv_ok': 'X'})['bursts'][0]['picks']) == 6, 'gap_results ignores the review row')
    b = finish(m, 'rv_skip', logits)
    m.review_done(b.sid, 'skip', [], 'bl')
    row = [x for x in m._read() if x['burst'] == 'rv_skip'][-1]
    check(row['pick'] == pairs.REVIEW and row['note'] == 'ok=;by=bl' and b.reviewed, 'review skip: a row with ok blank')
    # flag: rank 3 and rank 6 out of place; the neighbours' pairs, the settled ones skipped
    b = finish(m, 'rv_flag', logits)
    ids = [b.fid[k] for k in order]
    r = m.review_done(b.sid, 'flag', [ids[2], ids[5]], 'bl')
    row = [x for x in m._read() if x['burst'] == 'rv_flag'][-1]
    check(
        row['note'] == 'ok=0;by=bl'
        and row['a'] == names_of(b, order)
        and row['b'] == names_of(b, [order[2], order[5]])
        and not b.reviewed,
        'review flag: ok=0, the marked frames in column b',
    )
    # ranks 2-3 are answered, so rank 3 gets only rank 4; rank 6 gets rank 5 and rank 7
    want = [(order[3], order[2]), (order[4], order[5]), (order[6], order[5])]
    check(
        r['extra'] == 3 and not r.get('done'), f'review flag: 3 extra pairs, the first asked at once ({r.get("extra")})'
    )
    got = []
    while b.pending is not None:
        got.append(answer(m, b, 'agree'))
    check(
        [(min(x), max(x)) for x in got] == [(min(x), max(x)) for x in want],
        f'extra pairs: neighbours of the marked frames ({got})',
    )
    rows = [x for x in m._read() if x['burst'] == 'rv_flag' and x['pick'] != pairs.REVIEW]
    check(
        len(rows) == 9 and [x['note'] for x in rows[6:]] == ['review'] * 3,
        'extra pairs: gap rows with the note review, after the 6',
    )
    check(not b.reviewed and b.gap_view()['extra'] is True, 'after the extra pairs the review is open again')
    check(b.gap_stop() == 'cap', 'the burst stays finished')
    m.review_done(b.sid, 'ok', [], 'bl')
    check(b.reviewed and b.rev_rows == 2, 'the second review is stored')
    # undo of an answer clears the reviewed state and asks the sixth pair again
    b = finish(m, 'rv_undo', logits)
    m.review_done(b.sid, 'ok', [], 'bl')
    m.undo(b.sid)
    check(
        not b.reviewed and b.gap_stats()[0] == 5 and b.pending is not None, 'undo after a review: the sixth pair again'
    )
    # an undo keeps the pair's role (range, sharp, review) in the re-asked pair and in its row, and the replay gives it back
    b = finish(m, 'rv_role', logits)
    want = ['range'] * 3 + ['sharp'] * 3
    check([e['role'] for _c, e in b.gaplog] == want, 'roles of the 6: 3 range, then 3 sharp')
    m.undo(b.sid)
    check(b.pending['gap']['role'] == 'sharp', 'undo of the 6th: the re-asked pair is sharp')
    answer(m, b, 'agree')
    check(
        [x['note'] for x in m._read() if x['burst'] == 'rv_role' and x['pick'] not in ('undo', pairs.REVIEW)][-1]
        == 'sharp',
        'undo: the re-asked pair is written with the note sharp',
    )
    for _ in range(4):
        m.undo(b.sid)
    check(b.pending['gap']['role'] == 'range' and b.gap_stats()[0] == 2, 'undo back to the 3rd: the pair is range')
    while b.pending is not None:
        answer(m, b, 'agree')
    check(b.gap_stats()[0] == 6 and b.gap_stop() == 'cap', 'after undoing past the review state the 6 are asked again')
    b = finish(m, 'rv_xrole', logits)
    m.review_done(b.sid, 'flag', [b.fid[order[5]]], 'bl')
    while b.pending is not None:
        answer(m, b, 'agree')
    m.undo(b.sid)
    check(b.pending['gap']['role'] == 'review', 'undo of an extra pair: the pair keeps the role review')
    answer(m, b, 'agree')
    # undo among the extra pairs keeps the queued ones: both extras of two marks are asked, the verdict stays hidden
    b = finish(m, 'rv_two', logits)
    r = m.review_done(b.sid, 'flag', [b.fid[order[2]], b.fid[order[8]]], 'bl')
    n_x = r['extra']
    check(n_x >= 2, f'two marks: {n_x} extra pairs queued')
    live = m.status(b.sid)['gap']
    check(
        'agree' not in live and 'disagree' not in live and 'tie' not in live,
        'status while pairs are asked: no agreement counts',
    )
    check(
        'agree' not in m.pick(b.sid, b.pending['token'], 'L')['gap'],
        'pick response while pairs are asked: no agreement counts',
    )
    m.undo(b.sid)
    check(b.pending is not None and b.pending['gap']['role'] == 'review', 'undo of the first extra: it is asked again')
    left = len(b.rev_extra)
    check(left == n_x - 1, f'undo of the first extra: the other extras stay queued ({left} left)')
    got = 0
    while b.pending is not None:
        answer(m, b, 'agree')
        got += 1
    check(got == n_x, f'after the undo all {n_x} extras are asked ({got})')
    done = m.status(b.sid)['gap']
    check(
        'agree' in done and done['agree'] + done['disagree'] + done['tie'] == 6 + n_x,
        'agreement counts back when no pair is left',
    )
    # redo (undo twice, then answer again) keeps them too
    m.undo(b.sid)
    m.undo(b.sid)
    got = 0
    while b.pending is not None:
        answer(m, b, 'agree')
        got += 1
    check(got == 2, f'two undos among the extras: both pairs are asked again ({got})')
    # replay of the stored rows
    m2 = pairs.Manager(d)
    for key, want_rows in (('rv_ok', 1), ('rv_flag', 2), ('rv_skip', 1)):
        c = pairs.Burst(key, key, [f'f{i:02d}.CR3' for i in range(12)])
        c.items = list(c.names) + [f'anchor:{x:g}' for x in c.ladder]
        c.crop, c.part = '0,0,480', 'head'
        m2._replay(c)
        check(c.rev_rows == want_rows and c.reviewed, f'replay {key}: {c.rev_rows} review rows, reviewed {c.reviewed}')
    for key, want in (
        ('rv_role', ['range'] * 3 + ['sharp'] * 3),
        ('rv_xrole', ['range'] * 3 + ['sharp'] * 3 + ['review']),
    ):
        c = pairs.Burst(key, key, [f'f{i:02d}.CR3' for i in range(12)])
        c.items = list(c.names) + [f'anchor:{x:g}' for x in c.ladder]
        c.crop, c.part = '0,0,480', 'head'
        m2._replay(c)
        got = [e['role'] for _c, e in c.gaplog]
        check(got[: len(want)] == want, f'replay {key}: the roles come back from the note column ({got})')
    check(m2.judged('rv_flag') == 9, 'replay: judged counts the 9 gap rows, not the review rows')


def review_basis_checks(m, d, logits):
    """the review's sort bases and ranks, the by= note, a classic burst's extra pairs, an old row without by"""
    b = finish(m, 'rv_by', logits)
    cnt = b.counts()
    r = m.review(b.sid)  # your fit: the default basis
    fr = r['frames']
    placed = [f for f in fr if f['you'] is not None]
    check(
        r['by'] == 'you'
        and r['nyou'] == len(placed)
        and [f['you'] for f in placed] == list(range(1, len(placed) + 1))
        and [f['you'] for f in fr[: len(placed)]] == [f['you'] for f in placed]
        and all(cnt[b.fid.index(f['id'])] > 0 for f in placed)
        and all(f['you'] is None for f in fr if cnt[b.fid.index(f['id'])] == 0),
        f'review by you: placed frames first, ranked 1 to {len(placed)}; unjudged frames not placed',
    )
    check(
        all(f['px'] is None and f['lo'] is None and f['hi'] is None for f in fr) and not r['scale'],
        'review: no blur in px while the anchors do not fix the scale',
    )
    rb, rf = m.review(b.sid, 'bl'), m.review(b.sid, 'fu')
    ranks = lambda x: {f['id']: (f['you'], f['bl'], f['fu']) for f in x['frames']}  # noqa: E731
    check(
        [f['bl'] for f in rb['frames']] == list(range(1, 13))
        and [f['fu'] for f in rf['frames']] == list(range(1, 13))
        and [f['id'] for f in rf['frames']] == [f['id'] for f in rb['frames']][::-1]
        and ranks(r) == ranks(rb) == ranks(rf),
        'review: the sort basis reorders the grid, the ranks stay the same (Fusion is the reverse of Band Ladder here)',
    )
    check('error' in m.review(b.sid, 'zz'), 'review: a bad sort basis is an error')
    m.review_done(b.sid, 'ok', [], 'fu')
    row = [x for x in m._read() if x['burst'] == 'rv_by'][-1]
    check(
        row['note'] == 'ok=1;by=fu' and row['a'] == names_of(b, b.review_shown('fu')),
        f'review row: ok=1;by=fu, the order shown in column a ({row["note"]})',
    )
    check(
        m.judged('rv_by') == 6 and len(m.gap_results({'rv_by': 'X'})['bursts'][0]['picks']) == 6,
        'by= rows are no judgement',
    )
    # an old row (no by) is read: ok=0 leaves the burst open
    m._append(
        dict(burst='rv_old', a='f00.CR3', pick=pairs.REVIEW, mode=pairs.REVIEW, note='ok=0', pipeline=pairs.VERSION)
    )
    c = pairs.Burst('rv_old', 'rv_old', [f'f{i:02d}.CR3' for i in range(12)])
    c.items = list(c.names) + [f'anchor:{x:g}' for x in c.ladder]
    m._replay(c)
    check(c.rev_rows == 1 and not c.reviewed, 'replay: an old review row (ok=0, no by) is read')
    # a long burst: an even sample of your order, the first and the last frame included
    b = make(m, 'rv_long', list(np.linspace(-6, 6, 20)), 20)
    m.set_gap(b.sid, True)
    while b.pending is not None:
        answer(m, b, 'agree')
    sh = b.review_shown('bl')
    check(len(sh) == pairs.REVIEW_MAX and sh[0] == 19 and sh[-1] == 0, f'review: 20 frames show {len(sh)}')
    # a classic burst (Gap Pairs off): the marked frames still get their neighbours' pairs, rows noted review, no gap columns
    b = finish(m, 'rv_cls', logits)
    b.gap_on = False
    order = b.review_shown('bl')
    r = m.review_done(b.sid, 'flag', [b.fid[order[5]]], 'bl')
    check(r['extra'] >= 1 and b.pending is not None, f'classic review flag: {r["extra"]} extra pairs asked')
    for _ in range(
        r['extra']
    ):  # this synthetic burst has no calibration: the classic pairs that follow are not checked
        m.pick(b.sid, b.pending['token'], 'L')
    rows = [x for x in m._read() if x['burst'] == 'rv_cls' and x['pick'] in ('L', 'R', 'T')][6 : 6 + r['extra']]
    check(
        len(rows) == r['extra'] and all(x['note'] == 'review' and x['mode'] == '' for x in rows),
        'classic review pairs: note review, no gap columns',
    )
    check(b.rev_extra is None, 'classic review pairs: the extra list is used up')


def top4_val_checks(m, logits):
    """a set's gap key: top 4 (1v4, 2v4, 3v4 follow 1v2, 2v3 and 1v3; cap 9) and the validation mode gapval (6 judgements,
    2 range pairs and 4 decision pairs from three scorers, the gd_ columns, no repeated pair)"""
    order = sorted(range(12), key=lambda k: -logits[k])
    b = make(m, 't4', logits)
    b.gap_top, b.gap_cap = 4, 9
    m.set_gap(b.sid, True)
    asked = []
    while b.pending is not None:
        i, j = answer(m, b, 'agree')
        asked.append((min(i, j), max(i, j)))
    sharp = [tuple(sorted((order[x], order[y]))) for x, y in ((0, 1), (1, 2), (0, 3), (1, 3), (2, 3))]
    check(
        asked[3:] == sharp and len(asked) == 8 and b.gap_view()['stop'] == 'out',
        f'top 4: 1-2, 2-3, then 1-4, 2-4, 3-4 (1-3 implied), all 6 pairs of the 4 settled ({asked[3:]})',
    )
    # validation mode: scorers that disagree, each frame read by all three
    rng = np.random.default_rng(5)
    bl = list(rng.permutation(np.linspace(-6, 6, 12)))
    fu = list(rng.permutation(np.linspace(-6, 6, 12)))
    gd = list(rng.permutation(np.linspace(-6, 6, 12)))
    v = make(m, 'val', bl)
    v.gap_mode, v.gap_top, v.gap_cap = pairs.GAP_VAL, 3, 6
    v.scores['frames'] = [dict(bl_rel=a, logit_crop=f, gd_z=g) for a, f, g in zip(bl, fu, gd)]
    m.set_gap(v.sid, True)
    seen = []
    while v.pending is not None:
        i, j = v.pending['i'], v.pending['j']
        r = m.pick(v.sid, v.pending['token'], 'L')
        assert 'error' not in r, r
        seen.append((min(i, j), max(i, j)))
    rows = [x for x in m._read() if x['burst'] == 'val']
    check(
        len(rows) == 6 and len(set(seen)) == 6 and all(x['mode'] == pairs.GAP_VAL for x in rows),
        f'gapval: 6 distinct judgements, mode gapval ({len(rows)})',
    )
    check(
        [x['note'] for x in rows[:2]] == ['range', 'range'] and all(x['note'] == 'decision' for x in rows[2:]),
        'gapval: 2 range pairs, then 4 decision pairs ' + str([x['note'] for x in rows]),
    )
    check(
        all(x['bl_a'] != '' and x['fu_a'] != '' and x['gd_a'] != '' and x['gd_b'] != '' for x in rows),
        'gapval: bl_, fu_ and gd_ columns carry the scores',
    )
    mean = v.val_ranks()[0]
    by = sorted(range(12), key=lambda k: (mean[k], k))
    want = [{by[0], by[-1]}, {by[0], by[6]}]
    got = [{seen_i, seen_j} for seen_i, seen_j in seen[:2]]
    check(got == want, 'gapval: range pairs are best against worst and best against the median by the mean rank')
    # a validation burst with a missing scorer: no gd_ values, still 6 judgements
    w = make(m, 'val2', bl)
    w.gap_mode, w.gap_top, w.gap_cap = pairs.GAP_VAL, 3, 6
    w.scores['frames'] = [dict(bl_rel=a, logit_crop=f, gd_z=None) for a, f in zip(bl, fu)]
    m.set_gap(w.sid, True)
    while w.pending is not None:
        m.pick(w.sid, w.pending['token'], 'L')
    rows = [x for x in m._read() if x['burst'] == 'val2']
    check(len(rows) == 6 and all(x['gd_a'] == '' for x in rows), 'gapval: a missing scorer gives blank gd_ columns')


def val2_make(m, key, sc, n=8, cap=12):
    """a ready validation burst of mode gapval2 whose three scorers all read the scores sc (higher is sharper)"""
    v = make(m, key, list(sc), n_frames=n)
    v.gap_mode, v.gap_top, v.gap_cap = pairs.GAP_VAL2, 3, cap
    v.scores['frames'] = [dict(bl_rel=a, logit_crop=a, gd_z=a) for a in sc]
    m.set_gap(v.sid, True)
    return v


def val2_run(m, v, truth, flip_repeat=False, tie=False):
    """answer the pending pairs by the true strengths (truth: higher is sharper; flip_repeat: the repeat gets the other side;
    tie: every answer a cannot-tell) -> list of (left, right, role) as shown"""
    seen = []
    while v.pending is not None:
        p = v.pending
        i, j, role = p['i'], p['j'], p['gap']['role']
        side = 'L' if truth[i] > truth[j] else 'R'
        if role == pairs.GAP_REPEAT and flip_repeat:
            side = 'R' if side == 'L' else 'L'
        r = m.pick(v.sid, p['token'], 'T' if tie else side)
        assert 'error' not in r, r
        seen.append((i, j, role))
    return seen


def val2_checks(m, d):
    """mode gapval2: two range pairs, the owner's top three put in order (a changing top is followed, pairs the answers imply are
    skipped, a cannot-tell is not asked again), one repeat of an answered pair with the sides swapped, the cap, the replay, the
    skip and Re-review"""
    rng = np.random.default_rng(11)
    sc = list(rng.permutation(np.linspace(-4, 4, 8)))
    by = sorted(range(8), key=lambda k: -sc[k])  # the scorers' order, sharpest first
    # 1. a rater who agrees with the scorers
    v = val2_make(m, 'v2a', sc)
    seen = val2_run(m, v, sc)
    pr = [frozenset(x[:2]) for x in seen]
    check(
        [x[2] for x in seen] == ['range', 'range', 'top', 'top', 'repeat'],
        'gapval2: roles range, range, top, top, repeat ' + str([x[2] for x in seen]),
    )
    check(
        pr[0] == {by[0], by[-1]} and pr[1] == {by[0], by[4]},
        'gapval2: range pairs are best against worst and best against the median by the mean rank',
    )
    check(
        pr[2] == {by[0], by[1]} and pr[3] == {by[1], by[2]} and frozenset((by[0], by[2])) not in pr[:4],
        'gapval2: the top three in order: 1v2, 2v3, and 1v3 is implied by transitivity (not asked)',
    )
    check(
        pr[4] in pr[2:4] and (seen[4][0], seen[4][1]) in [(a[1], a[0]) for a in seen[2:4]],
        'gapval2: the repeat is one top pair, sides swapped',
    )
    check(
        v.gap_stop() == 'out' and len(v.live_gaplog()) == 5,
        f'gapval2: stops when the top three is ordered and the repeat done ({v.gap_stop()})',
    )
    rows = [x for x in m._read() if x['burst'] == 'v2a']
    check(
        len(rows) == 5
        and all(x['mode'] == pairs.GAP_VAL2 and x['bl_a'] != '' and x['fu_a'] != '' and x['gd_a'] != '' for x in rows)
        and [x['note'] for x in rows] == [x[2] for x in seen],
        'gapval2: rows carry mode gapval2, the role in the note column and the bl_ fu_ gd_ columns',
    )
    check(
        sum(1 for x in rows if x['note'] == 'repeat') == 1,
        'gapval2: one repeat',
    )
    order, _st = v.val_order()
    check(order[:3] == by[:3], 'gapval2: the owner order agrees with the answers')
    # replay restores the roles and the answers
    c = pairs.Burst('v2a', 'v2a', [f'f{i:02d}.CR3' for i in range(8)])
    c.items = list(c.names) + [f'anchor:{x:g}' for x in c.ladder]
    c.crop, c.part = '0,0,480', 'head'
    c.gap_mode, c.gap_cap = pairs.GAP_VAL2, 12
    pairs.Manager(d)._replay(c)
    check(
        [e.get('role') for _c, e in c.gaplog] == [x[2] for x in seen] and len(c.comps) == 5,
        'gapval2: replay restores the answers with their roles (the role top is not the classic top round)',
    )
    # 2. the owner's top differs from the scorers': the top three changes after an answer and the new one is followed
    truth = list(sc)
    mid = by[4]
    truth[mid] = 10.0  # the median frame is the sharpest, the scorers' best only second
    w = val2_make(m, 'v2b', sc)
    ok, asked = True, []
    while w.pending is not None:
        p = w.pending
        top = w.val_order()[0][:3]
        if p['gap']['role'] == 'top':
            ok &= p['i'] in top and p['j'] in top
        asked.append(frozenset((p['i'], p['j'])))
        side = 'L' if truth[p['i']] > truth[p['j']] else 'R'
        m.pick(w.sid, p['token'], side)
    check(ok, 'gapval2: every top pair lies in the owner top three of that moment')
    check(
        mid in w.val_order()[0][:3], 'gapval2: the top three changed after the range answer (the median frame joined)'
    )
    t3 = w.val_order()[0][:3]
    kn = w.val_known()
    check(
        all(kn[a, b] or kn[b, a] for a in t3 for b in t3 if a < b),
        'gapval2: the final top three is fully ordered by answers and transitivity',
    )
    check(
        len(set(asked)) >= len(asked) - 1 and len(asked) <= 12,
        f'gapval2: no pair twice but the repeat ({len(asked)} asked)',
    )
    # 3. a repeat that flips: the flipped answer is the pair's answer, still one repeat
    f = val2_make(m, 'v2c', sc)
    seen = val2_run(m, f, sc, flip_repeat=True)
    last = f.val_answers()
    rp = seen[[x[2] for x in seen].index('repeat')]
    k = (min(rp[0], rp[1]), max(rp[0], rp[1]))
    check(
        sum(1 for x in seen if x[2] == 'repeat') == 1 and len(f.live_gaplog()) == len(seen),
        'gapval2: a flipping repeat is asked once',
    )
    check(
        (last[k][0], last[k][1]) == (rp[0], rp[1]) and last[k][2] == (0.0 if sc[rp[0]] > sc[rp[1]] else 1.0),
        'gapval2: the flipped repeat is the answer in force of its pair',
    )
    # 4. the cap
    q = val2_make(m, 'v2d', sc, cap=4)
    seen = val2_run(m, q, sc)
    check(len(seen) == 4 and q.gap_stop() == 'cap', f'gapval2: cap 4 stops after 4 ({len(seen)}, {q.gap_stop()})')
    # 5. cannot-tell on everything: each pair once, no implication, no repeat (no decided answer)
    t = val2_make(m, 'v2e', sc)
    seen = val2_run(m, t, sc, tie=True)
    pr = [frozenset(x[:2]) for x in seen]
    check(
        len(seen) == 5 and len(set(pr)) == 5 and 'repeat' not in [x[2] for x in seen] and t.gap_stop() == 'out',
        f'gapval2: cannot-tell is an answer, nothing is asked twice, no repeat ({[x[2] for x in seen]})',
    )
    # 6. a repeat answered cannot-tell leaves its pair unsettled
    r = val2_make(m, 'v2f', sc)
    while r.pending is not None:
        p = r.pending
        side = 'T' if p['gap']['role'] == 'repeat' else ('L' if sc[p['i']] > sc[p['j']] else 'R')
        m.pick(r.sid, p['token'], side)
    rep = [e for _c, e in r.gaplog if e['role'] == 'repeat'][0]
    check(
        r.val_answers()[(min(rep['i'], rep['j']), max(rep['i'], rep['j']))][2] == 0.5,
        'gapval2: a repeat answered cannot-tell is the last answer of its pair (unsettled)',
    )
    # 7. skip and Re-review: the top three is put in order again among the frames left
    s_ = val2_make(m, 'v2g', sc)
    val2_run(m, s_, sc)
    best = by[0]
    r1 = m.skip_frame(s_.sid, s_.fid[best], True)
    check('error' not in r1, 'gapval2: skip the best frame')
    r2 = m.rereview(s_.sid)
    check('error' not in r2 and s_.pending is not None, 'gapval2: Re-review asks pairs among the frames left')
    seen = val2_run(m, s_, sc)
    check(
        all(best not in x[:2] for x in seen) and len(seen) >= 1,
        f'gapval2: no pair with the skipped frame ({[x[2] for x in seen]})',
    )
    t3 = s_.val_order()[0][:3]
    kn = s_.val_known()
    check(
        best not in t3 and by[1] in t3 and all(kn[a, b] or kn[b, a] for a in t3 for b in t3 if a < b),
        'gapval2: the new top three (the old second to fourth) is fully ordered',
    )
    check(s_.gap_stop() in ('out', 'cap'), 'gapval2: stopped after Re-review')
    # 8. a whole burst of 3 frames
    h = val2_make(m, 'v2h', list(sc[:3]), n=3)
    seen = val2_run(m, h, sc)
    check(h.pending is None and len(seen) >= 3, f'gapval2: a burst of 3 frames ends ({[x[2] for x in seen]})')


def skip_checks(m, d, logits):
    """skipping frames in the review: a skipped frame leaves the fit, the gap pairs, the cap count and the order, an unskip
    restores them, Re-review asks the replacement pairs, the replay and in_force read the same rows"""
    order = sorted(range(12), key=lambda k: -logits[k])
    b = finish(m, 'sk', logits)
    base_n = len(b.comps)
    best, worst = order[0], order[-1]
    check(base_n == pairs.GAP_CAP and not b.gone, f'skip: burst finished with {base_n} judgements')
    check('error' in m.rereview(b.sid), 'rereview refused before any skip')
    r = m.skip_frame(b.sid, b.fid[best], True)
    check('error' not in r and best in b.gone and b.regone, 'skip: the best frame is marked')
    live = b.live_comps()
    check(
        len(live) < base_n and all(best not in (c[0], c[1]) for c in live),
        f'skip: judgements of the frame are left out of the fit ({len(live)} of {base_n})',
    )
    check(b.gap_stats()[0] == len(b.live_gaplog()) < base_n, 'skip: the cap counts only live judgements')
    check(not b.usable(best) and b.usable(order[1]), 'skip: usable() drops the frame')
    rows = [x for x in m._read() if x['burst'] == 'sk' and x['pick'] in pairs.SKIPS]
    check(
        len(rows) == 1
        and rows[0]['a'] == b.names[best]
        and rows[0]['pick'] == pairs.SKIP
        and rows[0]['note'] == pairs.REVIEW,
        'skip: one append-only row, a = the frame, pick skip, note review',
    )
    check(m.fit(b.sid)['frames'][best]['skipped'] is True, 'skip: the fit table marks the frame')
    r2 = m.skip_frame(b.sid, b.fid[worst], True)
    check('error' not in r2 and len(b.gone) == 2, 'skip: a second frame')
    # Re-review asks pairs among the frames left, never one with a skipped frame
    r3 = m.rereview(b.sid)
    check('error' not in r3 and b.pending is not None, 'rereview: a pair is asked')
    asked = []
    while b.pending is not None:
        i, j = answer(m, b, 'agree')
        asked.append((i, j))
    check(
        asked and all(best not in x and worst not in x for x in asked),
        f'rereview: no pair involves a skipped frame ({asked})',
    )
    check(
        len(b.live_gaplog()) == pairs.GAP_CAP and b.gap_stop() == 'cap',
        f'rereview: the cap counts live judgements only ({len(b.live_gaplog())})',
    )
    check('error' in m.rereview(b.sid), 'rereview refused again until the next skip')
    # undo ignores the hidden judgements: it drops the last live one
    n_all = len(b.comps)
    u = m.undo(b.sid)
    check('error' not in u and len(b.comps) == n_all - 1, 'undo drops the last judgement without a skipped frame')
    answer(m, b, 'agree')
    # replay and in_force agree with the live state
    m2 = pairs.Manager(d)
    c = pairs.Burst('sk', 'sk', [f'f{i:02d}.CR3' for i in range(12)])
    c.items = list(c.names) + [f'anchor:{x:g}' for x in c.ladder]
    c.crop, c.part = '0,0,480', 'head'
    m2._replay(c)
    check(c.gone == b.gone and len(c.live_comps()) == len(b.live_comps()), 'skip: replay restores the skipped set')
    rows = [x for x in m._read() if x['burst'] == 'sk']
    inf = pairs.in_force(rows)
    check(
        len(inf) == len(b.live_comps()) and all(b.names[best] not in (x['a'], x['b']) for x in inf),
        f'skip: in_force keeps the live judgements ({len(inf)})',
    )
    # unskip restores the judgements and the frames
    m.skip_frame(b.sid, b.fid[best], False)
    m.skip_frame(b.sid, b.fid[worst], False)
    check(not b.gone and len(b.live_comps()) == len(b.comps), 'unskip: every judgement counts again')
    check(b.regone, 'unskip: Re-review is offered')
    inf = pairs.in_force([x for x in m._read() if x['burst'] == 'sk'])
    check(len(inf) == len(b.comps), 'unskip: in_force keeps every judgement again')
    # at least two frames stay
    t = make(m, 'sk2', logits)
    r = {}
    for k in range(11):
        r = m.skip_frame(t.sid, t.fid[k], True)
        if 'error' in r:
            break
    check(sum(t.usable(i) for i in range(12)) == 2 and 'error' in r, 'skip: at least two frames stay')


def ask_checks(m, d):
    """a re-judge burst (an item with "ask"): no score is needed, the listed pairs are asked once each in the listed order with
    the sides drawn at random, the rows carry mode and note 'rejudge' and blank score columns, the cap is the pair count, the
    review follows, Gap Pairs cannot be turned off, an undo asks the pair again, the replay restores the answers, and
    gap_results leaves the rows out"""
    ask = [(3, 5), (7, 2), (0, 11), (5, 7)]
    b = make(m, 'rj', [None] * 12)
    b.scores, b.score_state = None, 'none'
    b.ask = list(ask)
    b.gap_on, b.gap_mode, b.gap_cap = True, pairs.GAP_ASK, len(ask)
    m._fill(b)
    check(b.gap_ready() and b.gap_view()['ask'] and b.pending is not None, 'ask: ready with no score, a pair is queued')
    check('error' in m.set_gap(b.sid, False) and b.gap_on, 'ask: Gap Pairs cannot be turned off')
    seen, sides = [], []
    while b.pending is not None:
        p = b.pending
        seen.append((p['i'], p['j']))
        check(p['gap']['la'] is None and p['gap']['role'] == pairs.GAP_ASK, 'ask: no score on the pair, role rejudge')
        sides.append(p['i'] < p['j'])
        r = m.pick(b.sid, p['token'], 'L' if len(seen) % 3 else 'T')
        assert 'error' not in r, r
    check(
        [(min(i, j), max(i, j)) for i, j in seen] == [(min(i, j), max(i, j)) for i, j in ask],
        f'ask: exactly the listed pairs, once each, in the listed order {seen}',
    )
    check(b.gap_stop() == 'cap' and b.gap_asked() == len(ask), 'ask: stops at the pair count')
    rows = [x for x in m._read() if x['burst'] == 'rj']
    check(
        len(rows) == len(ask) and all(x['mode'] == 'rejudge' and x['note'] == 'rejudge' for x in rows),
        'ask: rows carry mode rejudge and note rejudge',
    )
    check(
        all(not x[c] for x in rows for c in ('bl_a', 'bl_b', 'bl_gap', 'bl_choice', 'bl_agree', 'fu_a', 'fu_b')),
        'ask: the score columns are blank',
    )
    check(m._can_review(b), 'ask: the review opens after the last pair')
    rv = m.review(b.sid)
    check('error' not in rv and rv['n'] == 12, 'ask: the review lists the frames')
    check(
        all(x['label'] != 'RJ' for x in m.gap_results({'rj': 'RJ'})['bursts']),
        'ask: gap_results leaves rejudge rows out',
    )
    # an undo asks the same pair again
    last = seen[-1]
    r = m.undo(b.sid)
    check(
        'error' not in r and b.pending is not None and {b.pending['i'], b.pending['j']} == set(last),
        'ask: undo asks that pair again',
    )
    m.pick(b.sid, b.pending['token'], 'R')
    check(len(b.comps) == len(ask) and b.pending is None, 'ask: answered again, nothing more is asked')
    # the replay restores the answers
    m2 = pairs.Manager(d)
    c = pairs.Burst('rj', 'rj', list(b.names))
    c.ok, c.reg, c.items, c.crop, c.part = list(b.ok), list(b.reg), list(b.items), b.crop, b.part
    c.ask = list(ask)
    c.gap_on, c.gap_mode, c.gap_cap = True, pairs.GAP_ASK, len(ask)
    m2._replay(c)
    check(
        len(c.comps) == len(ask) and c.gap_asked() == len(ask) and c.gap_stop() == 'cap',
        'ask: replay restores the answers',
    )
    # a skipped frame drops its pairs
    t = make(m, 'rj2', [None] * 12)
    t.scores, t.score_state, t.ask = None, 'none', list(ask)
    t.gap_on, t.gap_mode, t.gap_cap = True, pairs.GAP_ASK, len(ask)
    t.gone = {7}
    check([p for p in t.ask if t.gap_next()[:2] == p][:1] == [(3, 5)], 'ask: first pair is the first listed')
    t.pair_n[(3, 5)] = 1
    check(t.gap_next()[:2] == (0, 11), 'ask: a pair with a skipped frame is not asked')


def main():
    rng = np.random.default_rng(3)
    logits = list(rng.permutation(np.linspace(-6, 6, 12)))
    with tempfile.TemporaryDirectory() as d:
        m = pairs.Manager(d)
        # an agreeing rater
        b = make(m, 'agree', logits)
        r = m.set_gap(b.sid, True)
        check('error' not in r and b.gap_on, 'set_gap on with scores ready')
        order = sorted(range(12), key=lambda k: -logits[k])
        asked = []
        while b.pending is not None:
            i, j = answer(m, b, 'agree')
            asked.append((min(i, j), max(i, j)))
        want = [
            (order[0], order[-1]),
            (order[0], order[6]),
            (order[6], order[-1]),
            (order[0], order[1]),
            (order[1], order[2]),
            (order[0], order[3]),  # rank 1 against 3 is implied by 1 > 2 > 3: the next sharp pair
        ]
        want = [(min(x), max(x)) for x in want]
        check(asked == want, f'agreeing rater: 3 range pairs, then 1-2, 2-3 and 1-4 (1-3 implied) ({asked})')
        check(b.gap_stop() == 'cap' and b.gap_stats()[:3] == (6, 6, 0), 'agreeing rater: 6 judgements, stop cap')
        rows = [r for r in m._read() if r['burst'] == 'agree']
        check([r['note'] for r in rows] == ['range'] * 3 + ['sharp'] * 3, 'note column: 3 range then 3 sharp')
        check(
            len(rows) == 6
            and all(
                r['mode'] == pairs.GAP_MODE
                and r['bl_agree'] == '1'
                and r['fu_agree'] == '0'
                and r['pipeline'] == pairs.VERSION
                for r in rows
            ),
            'six rows with mode gapbl, bl_agree 1 and fu_agree 0 (Fusion is reversed)',
        )
        r0 = rows[0]
        check(
            float(r0['bl_gap']) > 0
            and r0['bl_a'] != ''
            and r0['bl_b'] != ''
            and r0['bl_choice'] in ('L', 'R')
            and r0['fu_choice'] in ('L', 'R')
            and r0['fu_choice'] != r0['bl_choice']
            and abs(float(r0['fu_gap']) - float(r0['bl_gap'])) < 1e-3
            and abs(float(r0['fu_a']) + float(r0['bl_a'])) < 1e-3,
            'row has bl_a, bl_b, bl_gap, bl_choice and the fu_ columns of the other model',
        )
        check(m.status(b.sid)['done'] is True, 'status done after the stop')
        # undo, then the same pair again and the burst not finished
        u = m.undo(b.sid)
        check('error' not in u and b.pending is not None and b.gap_stats()[0] == 5, 'undo shows the last pair again')
        again = (min(b.pending['i'], b.pending['j']), max(b.pending['i'], b.pending['j']))
        check(again == asked[-1], 'the undone pair is the one asked')
        answer(m, b, 'agree')
        check(b.pending is None, 'answered again: done')
        # a disagreeing rater
        b2 = make(m, 'dis', logits)
        m.set_gap(b2.sid, True)
        asked2 = []
        while b2.pending is not None:
            i, j = answer(m, b2, 'dis')
            asked2.append((min(i, j), max(i, j)))
        check(
            b2.gap_stop() == 'cap' and len(asked2) == pairs.GAP_CAP,
            f'disagreeing rater goes to the cap ({len(asked2)})',
        )
        clean = True
        tmp = make(m, 'tmp', logits)
        for n, (i, j) in enumerate(asked2):
            tmp.comps = b2.comps[:n]  # the answers before the pair n
            k = tmp.gap_known()
            clean &= not k[i, j] and not k[j, i]
        check(clean, 'no pair asked that an earlier strict answer implied')
        # the stop rule counts Band Ladder, not Fusion: Fusion agreeing with the rater does not matter
        bf = make(m, 'fuagree', logits, fusion=list(logits))
        m.set_gap(bf.sid, True)
        askedf = []
        while bf.pending is not None:
            answer(m, bf, 'dis')  # disagrees with Band Ladder, and with Fusion (both order alike here)
            askedf.append(1)
        check(len(askedf) == pairs.GAP_CAP, 'disagreeing with Band Ladder goes to the cap')
        # a frame without a Band Ladder score is not paired; Fusion alone does not make gap mode available
        bn = make(m, 'nobl', [None] * 12, fusion=list(logits))
        check(not bn.gap_ready(), 'no Band Ladder score: gap mode not available')
        bp = make(m, 'partial', [None] * 5 + list(logits[5:]))
        m.set_gap(bp.sid, True)
        seen = set()
        while bp.pending is not None:
            seen |= {bp.pending['i'], bp.pending['j']}
            answer(m, bp, 'agree')
        check(all(k >= 5 for k in seen), 'frames with no Band Ladder score are never asked')
        # cannot-tell breaks the chain: three ties, no pair is implied, every pair asked is new
        b3 = make(m, 'tie', logits)
        m.set_gap(b3.sid, True)
        asked3 = []
        while b3.pending is not None:
            i, j = answer(m, b3, 'tie')
            asked3.append((min(i, j), max(i, j)))
        check(
            len(set(asked3)) == len(asked3) == pairs.GAP_CAP, f'cannot-tell: {len(asked3)} different pairs to the cap'
        )
        w3 = [(order[0], order[-1]), (order[0], order[6]), (order[6], order[-1])] + [
            (order[a], order[c]) for a, c in ((0, 1), (1, 2), (0, 2))
        ]
        check(asked3 == [(min(x), max(x)) for x in w3], 'cannot-tell: range pairs then 1-2, 2-3, 1-3 (nothing implied)')
        check(not b3.gap_known().any(), 'cannot-tell gives no implied pair')
        check(b3.gap_stats()[3] == pairs.GAP_CAP, 'cannot-tell counted as ties')
        # transitivity unit: A>B, B>C implies A>C
        b4 = make(m, 'trans', logits)
        b4.comps = [(0, 1, 1.0, 0), (1, 2, 1.0, 1)]
        k = b4.gap_known()
        check(k[0, 2] and not k[2, 0], 'transitive closure A>B, B>C gives A>C')
        b4.comps = [(0, 1, 1.0, 0), (1, 2, 0.5, 1)]
        check(not b4.gap_known()[0, 2], 'a tie breaks the chain')
        # gap off: classic flow resumes, the answers stay as comps
        r = m.set_gap(b2.sid, False)
        check(
            not b2.gap_on and len(b2.comps) == pairs.GAP_CAP and b2.pending is not None,
            'rate fully: classic pairs follow, answers kept',
        )
        m.pick(b2.sid, b2.pending['token'], 'L')
        check(not b2.gap_ready(), 'after a classic pick gap is not offered again')
        # replay
        m2 = pairs.Manager(d)
        c = pairs.Burst('agree', 'agree', [f'f{i:02d}.CR3' for i in range(12)])
        c.items = list(c.names) + [f'anchor:{d:g}' for d in c.ladder]
        c.crop, c.part = '0,0,480', 'head'
        m2._replay(c)
        check(c.gaplog and len(c.gaplog) == 6 and c.gap_stats()[:3] == (6, 6, 0), 'replay restores the gap answers')
        # results
        res = m2.gap_results({'agree': 'A', 'dis': 'D', 'tie': 'T'})
        o = res['overall']
        check(
            o['bursts'] == 5 and o['answers'] == 30 and o['agree'] == 12 and o['tie'] == 6,
            f'results overall {o}',
        )
        check(o['fdecided'] == 24 and o['fagree'] == 6, f'Fusion agreement counted beside it {o}')
        check(
            [b['fagree'] for b in res['bursts']] == [0, 6, 0, 0, 0],
            'Fusion agreement per burst',
        )
        check(
            sum(b['fdecided'] for b in res['bands']) == o['fdecided'],
            'bands carry the Fusion counts',
        )
        check(sum(b['decided'] for b in res['bands']) == o['decided'], 'bands cover the decided answers')
        check(res['bursts'][0]['label'] == 'A', 'burst labels')
        review_checks(m, d, logits)
        review_basis_checks(m, d, logits)
        top4_val_checks(m, logits)
        skip_checks(m, d, logits)
        val2_checks(m, d)
        ask_checks(m, d)
    print('FAILED: %d' % len(FAIL) if FAIL else 'all ok')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
