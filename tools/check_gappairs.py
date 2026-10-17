#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check of Gap Pairs, ordered by Band Ladder (field/pairs.py: Burst.gap_next, gap_stop, gap_known, Manager.set_gap, pick, undo, gap_results),
numpy only, no raw file needed.

usage: python3 tools/check_gappairs.py

A synthetic 12-frame burst with given model logits and a scripted rater, a Manager on a scratch folder, the renders
replaced by empty PNGs. Checked: the first three pairs are best-worst, best-median, median-worst by the model's order; a
rater who agrees with the model every time stops after 3 answers (GAP_RUN) with the stop 'agree'; a rater who disagrees
goes on to GAP_CAP and stops with 'cap'; no pair that an earlier strict answer implies is asked again, and a
cannot-tell breaks the chain; every answer is a normal row of picks.csv with the Gap Pairs columns; an undo takes the
last answer back and shows that pair again; replaying picks.csv restores the answers; gap_results counts agreement per
burst and by gap band. Exit status 1 on a failure.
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
        want = [(order[0], order[-1]), (order[0], order[6]), (order[6], order[-1])]
        want = [(min(x), max(x)) for x in want]
        check(asked == want, f'agreeing rater: best-worst, best-median, median-worst ({asked})')
        check(b.gap_stop() == 'agree' and b.gap_stats()[:3] == (3, 3, 0), 'agreeing rater stops after 3, stop agree')
        rows = [r for r in m._read() if r['burst'] == 'agree']
        check(
            len(rows) == 3
            and all(
                r['mode'] == pairs.GAP_MODE
                and r['bl_agree'] == '1'
                and r['fu_agree'] == '0'
                and r['pipeline'] == pairs.VERSION
                for r in rows
            ),
            'three rows with mode gapbl, bl_agree 1 and fu_agree 0 (Fusion is reversed)',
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
        check('error' not in u and b.pending is not None and b.gap_stats()[0] == 2, 'undo shows the last pair again')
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
        check(c.gaplog and len(c.gaplog) == 3 and c.gap_stats()[:3] == (3, 3, 0), 'replay restores the gap answers')
        # results
        res = m2.gap_results({'agree': 'A', 'dis': 'D', 'tie': 'T'})
        o = res['overall']
        check(
            o['bursts'] == 5 and o['answers'] == 3 + 6 + 6 + 6 + 3 and o['agree'] == 3 + 3 and o['tie'] == 6,
            f'results overall {o}',
        )
        check(o['fdecided'] == 3 + 6 + 6 + 3 and o['fagree'] == 6, f'Fusion agreement counted beside it {o}')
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
    print('FAILED: %d' % len(FAIL) if FAIL else 'all ok')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
